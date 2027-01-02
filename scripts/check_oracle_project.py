"""Exercise an Oracle-backed public Blood site and compare with a Django ORM app."""
from concurrent.futures import ThreadPoolExecutor
from html import escape
import json
import os
from pathlib import Path
import subprocess
import tempfile

import library_http
from library_http import require
from start_oracle_project import create, ROOT
from oracle import client, service

HOST = "library.example"
PATH = "/catalog/"
TITLE = "L'été & <hiver>"
MORE = [f"Library {i}" for i in range(6)]


def django_reference(credentials):
    import django
    from django.conf import settings
    require(django.get_version() == "5.2.20", "Run with the locked compatibility environment")
    settings.configure(
        SECRET_KEY="ephemeral-catalog", ROOT_URLCONF=__name__, ALLOWED_HOSTS=[HOST],
        MIDDLEWARE=["django.middleware.csrf.CsrfViewMiddleware"],
        DATABASES={"default": {
            "ENGINE": "django.db.backends.oracle", "NAME": credentials["BRIAR_ORACLE_DSN"],
            "USER": credentials["BRIAR_ORACLE_USER"], "PASSWORD": credentials["BRIAR_ORACLE_PASSWORD"],
        }}, TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates"}],
    )
    django.setup()
    from django import forms
    from django.db import IntegrityError, connection, models, transaction
    from django.http import HttpResponse
    from django.shortcuts import redirect
    from django.template import RequestContext, Template
    from django.test import Client
    from django.urls import path

    class Publication(models.Model):
        title = models.CharField(max_length=60, unique=True)

        class Meta:
            app_label = "books"
            db_table = "publications"

    class Title(forms.Form):
        title = forms.CharField(max_length=60)

    def catalog(request):
        if request.method == "POST":
            form = Title(request.POST)
            if not form.is_valid():
                return HttpResponse(status=400)
            try:
                Publication.objects.create(**form.cleaned_data)
            except IntegrityError:
                return HttpResponse(status=409)
            return redirect(PATH)
        template = Template("{% csrf_token %}<ul>{% for item in items %}<li>{{ item.title }}</li>{% endfor %}</ul>")
        return HttpResponse(template.render(RequestContext(request, {"items": Publication.objects.order_by("pk")})))

    global urlpatterns
    urlpatterns = [path("catalog/", catalog)]
    with connection.schema_editor() as editor:
        editor.create_model(Publication)
    web = Client(enforce_csrf_checks=True, HTTP_HOST=HOST)
    page = web.get(PATH)
    statuses = [page.status_code, web.post(PATH, {"title": TITLE}).status_code]
    for title in ("", "A"*61, TITLE, TITLE, *MORE):
        reply = web.post(PATH, {"title": title, "csrfmiddlewaretoken": web.cookies["csrftoken"].value})
        statuses.append(reply.status_code)
    try:
        with transaction.atomic():
            require(Publication.objects.filter(pk=1).update(title="temporary") == 1, "Missing first row")
            Publication.objects.create(title="temporary")
    except IntegrityError:
        pass
    else:
        raise ValueError("Oracle accepted a duplicate")
    connection.close()
    html = web.get(PATH).content.decode()
    titles = list(Publication.objects.order_by("pk").values_list("title", flat=True))
    connection.close()
    require(titles == [TITLE, *MORE], "Reference rows changed")
    require(statuses == [200, 403, 400, 400, 302, 409] + [302]*len(MORE), f"Django {statuses}")
    require(f"<li>{escape(TITLE)}</li>" in html, "Django escaping changed")
    return statuses, titles


def blood_site(binary, env, workers, reference):
    import oracledb
    subprocess.run([binary, "migrate"], env=env, check=True, timeout=60)
    with library_http.serve(binary, env, workers) as port:
        web = library_http.Session(port, HOST)
        code, page, _ = web.request(PATH)
        statuses = [code, web.request(PATH, {"title": TITLE})[0]]
        token = library_http.token(page)
        for title in ("", "A"*61, TITLE, TITLE):
            code, _, location = web.request(PATH, {"title": title, "csrfmiddlewaretoken": token})
            statuses.append(code)
            if code == 302:
                require(location == PATH, "Unexpected redirect")

        def write(title):
            visitor = library_http.Session(port, HOST)
            code, page, _ = visitor.request(PATH)
            require(code == 200, f"Read form returned {code}")
            code, _, location = visitor.request(PATH, {
                "title": title, "csrfmiddlewaretoken": library_http.token(page),
            })
            require(location == PATH, f"Insert returned {code}")
            return code

        with ThreadPoolExecutor(max_workers=4) as threads:
            statuses.extend(threads.map(write, MORE))
        require(statuses == reference[0], f"Blood statuses {statuses} vs Django {reference[0]}")
    subprocess.run([binary, "rollback"], env=env, check=True, timeout=60)
    with oracledb.connect(user=env["BRIAR_ORACLE_USER"], password=env["BRIAR_ORACLE_PASSWORD"],
                          dsn=env["BRIAR_ORACLE_DSN"]) as db:
        with db.cursor() as cursor:
            rows = [title for title, in cursor.execute("SELECT title FROM publications ORDER BY id")]
    # Concurrent requests may commit in any order. Require the exact multiset
    # and require the native template to honor the server's actual id order.
    require(rows[0] == TITLE and sorted(rows) == sorted(reference[1]), f"Unexpected rows {rows}")
    with library_http.serve(binary, env, workers) as port:
        code, page, _ = library_http.Session(port, HOST).request(PATH)
        expected = "<ul>" + "".join(f"<li>{escape(title)}</li>" for title in rows) + "</ul>"
        require(code == 200 and page.endswith(expected), f"Unexpected page after restart {code}")
    return {"statuses": statuses, "titles_by_id": rows, "workers": workers}


def check(work):
    with service.database() as (container, dsn, version):
        runtime = client.client_env(container, work)
        project = work / "publications"
        polls = ROOT / "framework/polls"
        create(project, polls, Path(runtime["ORACLE_HOME"]))
        try:
            create(project, polls, Path(runtime["ORACLE_HOME"]))
        except FileExistsError:
            pass
        else:
            raise ValueError("Accepted an existing project path")
        (project / "app/main.blood").write_bytes((ROOT / "examples/oracle/site.blood").read_bytes())
        (project / "app/main_tests.blood").unlink()
        binary = project / "server"
        for command in (["pkg", "fetch"], ["check", "--frozen"], ["build", "--frozen", "site.main", "-o", binary]):
            subprocess.run(["blood", *command], cwd=project, check=True, timeout=1200)
        base = dict(BRIAR_ORACLE_DSN=dsn)
        ref = django_reference({**base, **service.create_user(container, "BRIARBOOKSREF")})
        observed = []
        for count in (0, 4):
            env = {**os.environ, **runtime, **base, **service.create_user(container, f"BRIARBOOKS{count}")}
            observed.append(blood_site(binary, env, count, ref))
        print(json.dumps({"oracle": version, "django": ref, "blood": observed}, ensure_ascii=False))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="briar-catalog-") as directory:
        check(Path(directory))
