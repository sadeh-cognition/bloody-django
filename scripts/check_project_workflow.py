"""Compare a standalone generated Blood application with Django using identical inputs."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
HOST = "library.example"
TITLE = "L'été & <hiver>"
SHELF = "Arts & Letters"
HTML = "<p>{{ shelf }} / {{ title }} / {{ member }}</p>"
CASES = ("site.library fixture upload and staff workflow", "site.library reopen and render")
MODELS = """
from django.db import models

class Shelf(models.Model):
    title = models.CharField(max_length=60)

    class Meta:
        db_table = "shelf"

class Entry(models.Model):
    shelf = models.ForeignKey(Shelf, on_delete=models.CASCADE)
    owner = models.ForeignKey("auth.User", on_delete=models.CASCADE)
    title = models.CharField(max_length=60)
    attachment = models.FileField(max_length=120, upload_to="")

    class Meta:
        db_table = "entry"
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inputs(directory):
    directory.mkdir()
    (directory / "media").mkdir()
    fixture = [{"model": "library.shelf", "pk": 9, "fields": {"title": SHELF}}]
    (directory / "shelves.json").write_text(json.dumps(fixture))
    (directory / "attachment.txt").write_bytes("Café\n".encode())


def staff_policy(get_response):
    from django.http import HttpResponseForbidden

    def middleware(request):
        # The application chooses 403 over the stock admin login redirect.
        if request.path.startswith("/staff/") and not request.user.is_staff:
            return HttpResponseForbidden()
        return get_response(request)
    return middleware


def django_app(directory, phase):
    import django
    from django.conf import settings
    require(django.get_version() == "5.2.20", "Run with the locked compatibility environment")
    sys.path.insert(0, str(directory))
    settings.configure(
        SECRET_KEY="ephemeral-test-key", ALLOWED_HOSTS=[HOST], ROOT_URLCONF=__name__,
        DEFAULT_AUTO_FIELD="django.db.models.AutoField", USE_TZ=True, TIME_ZONE="UTC",
        MEDIA_ROOT=directory / "media",
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3",
                               "NAME": directory / "library.sqlite3"}},
        INSTALLED_APPS=["django.contrib." + name for name in
                        ("auth", "contenttypes", "admin", "sessions", "messages")] + ["library"],
        MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                    "django.middleware.csrf.CsrfViewMiddleware",
                    "django.contrib.auth.middleware.AuthenticationMiddleware",
                    "django.contrib.messages.middleware.MessageMiddleware",
                    __name__ + ".staff_policy"],
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
                    "OPTIONS": {"context_processors": [
                        "django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth",
                        "django.contrib.messages.context_processors.messages"]}}],
    )
    django.setup()
    from django import forms
    from django.contrib import admin
    from django.contrib.admin.models import LogEntry
    from django.contrib.auth.models import User
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import IntegrityError, transaction
    from django.http import HttpResponse, HttpResponseForbidden
    from django.shortcuts import redirect
    from django.template import Context, RequestContext, Template
    from django.test import Client
    from django.urls import path
    from django.utils.translation import gettext, override
    from library.models import Entry, Shelf

    if phase == "reopen":
        item = Entry.objects.select_related("owner", "shelf").get()
        rendered = Template(HTML).render(Context({
            "shelf": item.shelf.title, "title": item.title, "member": item.owner.username,
        }))
        (directory / "catalog.html").write_text(rendered)
        require(LogEntry.objects.count() == 1, "Expected one admin action")
        return

    class Upload(forms.Form):
        title = forms.CharField(max_length=60)
        attachment = forms.FileField()

    def upload(request):
        if not request.user.is_authenticated:
            return HttpResponseForbidden()
        if request.method == "GET":
            with override("fr"):
                label = gettext("Add %(name)s") % {"name": "un livre"}
                html = Template('{% csrf_token %}<label>{{ label }}</label>').render(
                    RequestContext(request, {"label": label}))
                return HttpResponse(html)
        form = Upload(request.POST, request.FILES)
        if not form.is_valid():
            return HttpResponse(status=400)
        Entry.objects.create(shelf=Shelf.objects.get(pk=9), owner=request.user, **form.cleaned_data)
        return redirect("/catalog/")

    global urlpatterns
    urlpatterns = [path("fr/upload/", upload), path("staff/", admin.site.urls)]
    call_command("makemigrations", "library", verbosity=0, interactive=False)
    call_command("migrate", verbosity=0, interactive=False)
    call_command("loaddata", str(directory / "shelves.json"), verbosity=0)
    User.objects.create_superuser("curator", password="sample curator credential")
    member = User.objects.create_user("reader", password="sample reader credential")
    url = "/fr/upload/"
    change = f"/staff/auth/user/{member.pk}/change/"
    reader = Client(enforce_csrf_checks=True, HTTP_HOST=HOST)
    staff = Client(enforce_csrf_checks=True, HTTP_HOST=HOST)
    statuses = [reader.get(url, secure=True).status_code]
    require(reader.login(username="reader", password="sample reader credential"), "Reader login")
    page = reader.get(url, secure=True)
    statuses.append(page.status_code)
    require(b"<label>Ajouter un livre</label>" in page.content, "Missing French label")
    ref = "https://" + HOST
    statuses.append(reader.post(url, {"title": TITLE}, secure=True, HTTP_REFERER=ref+url).status_code)
    file = SimpleUploadedFile("notes.txt", (directory / "attachment.txt").read_bytes(), "text/plain")
    posted = reader.post(url, {"title": TITLE, "attachment": file,
                              "csrfmiddlewaretoken": reader.cookies["csrftoken"].value},
                         secure=True, HTTP_REFERER=ref+url)
    require(posted.get("Location") == "/catalog/", "Upload redirect")
    statuses.extend([posted.status_code, reader.get(change, secure=True).status_code])
    require(staff.login(username="curator", password="sample curator credential"), "Staff login")
    statuses.append(staff.get(change, secure=True).status_code)
    changes = {"username": "archivist", "is_active": "on", "_save": "1",
               "last_login_0": "2025-03-10", "last_login_1": "13:20:10",
               "date_joined_0": "2024-01-03", "date_joined_1": "10:30:00",
               "csrfmiddlewaretoken": staff.cookies["csrftoken"].value}
    statuses.append(staff.post(change, changes, secure=True, HTTP_REFERER=ref+change).status_code)
    try:
        with transaction.atomic():
            Entry.objects.update(title="must roll back")
            Shelf.objects.create(pk=9, title="duplicate")
    except IntegrityError:
        pass
    else:
        raise ValueError("Duplicate shelf id accepted")
    (directory / "status.txt").write_text(",".join(map(str, statuses)))


def reference(directory):
    inputs(directory)
    app = directory / "library"
    app.mkdir()
    (app / "__init__.py").touch()
    (app / "models.py").write_text(MODELS)
    for phase in ("write", "reopen"):
        subprocess.run([sys.executable, "-IB", SCRIPT, "--reference", phase, directory],
                       check=True, timeout=180)
    return observe(directory)


def observe(directory):
    with sqlite3.connect((directory / "library.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT s.id,s.title,e.title,e.attachment,u.username FROM entry e "
            "JOIN shelf s ON e.shelf_id=s.id JOIN auth_user u ON e.owner_id=u.id"
        ).fetchall()
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Database integrity")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), "Foreign key violation")
        require(db.execute("SELECT COUNT(*) FROM entry").fetchone() == (1,), "Extra entries")
    db.close()
    files = sorted(path.relative_to(directory / "media").as_posix()
                   for path in (directory / "media").rglob("*") if path.is_file())
    require(files == ["notes.txt"], f"Unexpected upload files {files}")
    return {
        "statuses": list(map(int, (directory / "status.txt").read_text().split(","))),
        "records": rows, "media": (directory / "media/notes.txt").read_bytes().decode(),
        "html": (directory / "catalog.html").read_text(),
    }


def validate_report(path, case, mode):
    """These are two selected runs, never label them a workspace suite."""
    result = json.loads(path.read_text())
    engine = "release" if mode == "release" else "native"
    fields = {
        "ok": True, "scope": "Reaching", "requested_engine": engine, "release": mode == "release",
        "sanitizer": "none" if mode == "release" else mode, "exit_code": 0, "picked": 1,
        "executed": 1, "passed": 1, "failed": 0, "cached": 0, "omitted": 0, "skipped": 0,
        "refused": 0, "refusals": [], "exclusions": [],
    }
    for key, value in fields.items():
        require(result.get(key) == value, f"Unexpected {key} in {path}")
    choice, = result["choices"]
    obs = choice["observation"]
    require(choice["name"] == case and choice["path"] == "app/workflow_tests.blood"
            and not choice["cached"] and choice["engine"] == engine
            and obs["stop"] == "Complete" and obs["ran"] == 1, f"Unexpected verdict in {path}")


def run(polls, work, reports):
    expected = reference(work / "django")
    require(expected["records"] == [(9, SHELF, TITLE, "notes.txt", "archivist")], str(expected))
    require(expected["statuses"] == [403, 200, 403, 302, 403, 200, 302], str(expected))
    require(expected["media"] == "Café\n", str(expected))
    site = work / "site"
    subprocess.run([polls, "startproject", site], cwd=polls.parent, check=True, timeout=60)
    manifest = site / "app/package.blood"
    package = manifest.read_text()
    require(package.count("Package {") == 1 and "ffi: Ffi" not in package, "Scaffold changed")
    manifest.write_text(package.replace("Package {", "Package {\n    ffi: Ffi {}"))
    shutil.copyfile(SCRIPT.with_name("library_site.blood"), site / "app/main.blood")
    shutil.copyfile(SCRIPT.with_name("library_tests.blood"), site / "app/workflow_tests.blood")
    (site / "app/main_tests.blood").unlink()  # The starter notebook has its own check_apps suite.
    reports.mkdir()
    for mode in ("release", "asan"):
        directory = work / mode
        inputs(directory)
        env = dict(os.environ, BRIAR_LIBRARY_RUN=str(directory), BLOOD_NO_VERDICT_CACHE="1")
        for case, phase in zip(CASES, ("write", "reopen"), strict=True):
            report = reports / f"{mode}-{phase}.json"
            with report.open("xb") as out:
                result = subprocess.run(
                    ["blood", "test", case, "--frozen", "--engine", "native", "--" + mode, "--json"],
                    cwd=site, env=env, stdout=out, timeout=1200)
            if result.returncode:
                print(report.read_text()[-1800:], file=sys.stderr)
                result.check_returncode()
            validate_report(report, case, mode)
        actual = observe(directory)
        require(actual == expected, f"{mode} differed from Django\n{actual}\n{expected}")
        print(f"{mode} matched Django through rollback and restart", flush=True)
    import library_http
    binary = site / "library-server"
    subprocess.run(["blood", "build", "--frozen", "site.main", "-o", binary],
                   cwd=site, check=True, timeout=1200)
    for count in (0, 4):
        directory = work / f"http-{count}"
        inputs(directory)
        library_http.exercise(binary, directory, count, HOST, TITLE, expected)
        actual = observe(directory)
        require(actual == expected, f"HTTP differed from Django with {count} workers\n{actual}")
        print(f"Loopback HTTP matched Django with {count} workers", flush=True)
    (reports / "observations.json").write_text(json.dumps(expected, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--polls", type=Path, default=ROOT / "framework/polls")
    parser.add_argument("--reports", type=Path, help="New directory for raw reports")
    parser.add_argument("--reference", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.reference:
        phase, root = args.reference
        require(phase in ("write", "reopen"), "Unknown phase")
        django_app(Path(root), phase)
    else:
        with tempfile.TemporaryDirectory(prefix="briar-library-") as tmp:
            run(args.polls.resolve(), Path(tmp), args.reports or Path(tmp) / "reports")
