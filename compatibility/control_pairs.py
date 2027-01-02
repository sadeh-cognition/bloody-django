"""Replay the seven pairs in the repeated-body review without assigning credit."""
import argparse
import ast
import csv
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request

import optional_ports as opt
import port_status as ports
import repeated_bodies
import replay_skips
import review_matches

ROOT = opt.ROOT
PAIRS = {
    "renderer": (
        "forms_tests.tests.test_forms.RendererTests.test_kwarg_class",
        "forms_tests.tests.test_forms.RendererTests.test_kwarg_instance",
    ),
    "languages": (
        "template_tests.syntax_tests.i18n.test_filters.I18nFiltersTests.test_i18n38_2",
        "template_tests.syntax_tests.i18n.test_get_language_info_list.GetLanguageInfoListTests.test_i18n38_2",
    ),
    "date": (
        "forms_tests.tests.test_input_formats.SimpleDateFormatTests.test_dateField",
        "forms_tests.tests.test_input_formats.SimpleDateFormatTests.test_localized_dateField",
    ),
    "datetime": (
        "forms_tests.tests.test_input_formats.SimpleDateTimeFormatTests.test_dateTimeField",
        "forms_tests.tests.test_input_formats.SimpleDateTimeFormatTests.test_localized_dateTimeField",
    ),
    "time": (
        "forms_tests.tests.test_input_formats.SimpleTimeFormatTests.test_timeField",
        "forms_tests.tests.test_input_formats.SimpleTimeFormatTests.test_localized_timeField",
    ),
    "sender": (
        "dispatch.tests.DispatcherTests.test_send_robust_ignored_sender",
        "dispatch.tests.DispatcherTests.test_send_robust_success",
    ),
    "savepoint": (
        "get_or_create.tests.UpdateOrCreateTests.test_manual_primary_key_test",
        "get_or_create.tests.UpdateOrCreateTestsWithManualPKs.test_create_with_duplicate_primary_key",
    ),
}


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def class_signatures(data):
    """Require the method to be declared directly on the expected Django test class."""
    signatures = review_matches.signatures(data)
    return {
        method.lineno: (*signatures[method.lineno], cls.name)
        for cls in ast.parse(data).body if isinstance(cls, ast.ClassDef)
        for method in cls.body if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def check_pairs(rows, original_index, sources, blood_index):
    """Match the exact seven pairs, both Blood locations and normalized Django syntax."""
    fields = {"method", "source", "line", "upstream", "body_sha256", "group_size"}
    if any(row.keys() != fields for row in rows):
        raise ValueError("Unexpected columns in the repeated-body review")
    by_name = {r["method"]: r for r in rows}
    expected = {name for pair in PAIRS.values() for name in pair}
    if set(by_name) != expected or len(rows) != len(expected):
        raise ValueError("Missing, duplicate or unreviewed methods in repeated-bodies.csv")
    seen = set()
    details = {}
    for control, pair in PAIRS.items():
        first, second = [by_name[name] for name in pair]
        digest = first["body_sha256"]
        if digest in seen or second["body_sha256"] != digest:
            raise ValueError(f"Different or mixed Blood pair for {control}")
        seen.add(digest)
        for row in (first, second):
            method = row["method"]
            module, cls, leaf = method.rsplit(".", 2)
            path = "tests/" + module.replace(".", "/") + ".py"
            original = original_index[method]
            line = int(original["line"])
            location = f"https://github.com/django/django/blob/5.2.20/{path}#L{line}"
            symbol = sources.get(path, {}).get(line)
            if (original["file"] != path or row["upstream"] != location or not symbol
                    or symbol[0] != leaf or symbol[2] != cls):
                raise ValueError(f"Unexpected Django method at {location}")
            expected_source = (row["source"], int(row["line"]), digest)
            if blood_index.get(row["method"]) != expected_source:
                raise ValueError(f"Blood source or location changed for {row['method']}")
        items = list(review_matches.compare([first, second], original_index, sources))
        if len(items) != 2 or any(row["django_syntax"] != "matching" for row in items):
            raise ValueError(f"Normalized Django syntax mismatch for {control}")
        meta = original_index[pair[0]]
        syntax = sources[meta["file"]][int(meta["line"])][1]
        details[control] = dict(methods=list(pair), blood_body_sha256=digest,
                                normalized_django_ast_sha256=hashlib.sha256(syntax.encode()).hexdigest())
    return details


def check_replacements(rows, blood, inventory, sources):
    baseline = {r["method"]: (r["source"], int(r["line"]), r["body_sha256"]) for r in rows}
    details = check_pairs(rows, inventory, sources, baseline)
    retired = {row["body_sha256"] for row in rows}
    current = set()
    for control, pair in PAIRS.items():
        changes = {}
        for method in pair:
            actual = blood.get(method)
            if actual is None or actual[0] != baseline[method][0] or actual[1] < 1:
                raise ValueError(f"Missing replacement for {method}")
            source, line, digest = actual
            if digest in retired or digest in current:
                raise ValueError(f"Retired or shared test body for {method}")
            changes[method] = dict(source=source, line=line, body_sha256=digest)
            current.add(digest)
        details[control]["replacements"] = changes
    return details


def audit_sources(archive):
    rows = repeated_bodies.shared_baseline(ports.FILES)
    originals = {r["source_name"]: r for r in read_csv(ports.FILES / "django-tests.csv")}
    paths = {originals[row["method"]]["file"] for row in rows}
    sources = review_matches.load_sources(archive, paths, inspect=class_signatures)
    blood = {}
    paths = {row["source"] for row in rows}
    for path in sorted(ports.FRAMEWORK.glob("*_tests.blood")):
        name = path.relative_to(ROOT).as_posix()
        if name not in paths:
            continue
        for method, line, body in repeated_bodies.bodies(name, path.read_text(encoding="utf-8")):
            if method in blood:
                raise ValueError(f"Duplicate Blood claim {method}")
            blood[method] = (name, line, hashlib.sha256(body.encode()).hexdigest())
    return check_replacements(rows, blood, originals, sources)


def fingerprint():
    selected, files = opt.inputs("controls")
    if len(selected) != 1 or selected[0].name != "review_tests.blood":
        raise ValueError("Expected the standalone review tests")
    paths = [
        *files.values(), Path(__file__).resolve(), ports.HOME / "optional_ports.py",
        ports.HOME / "port_status.py", ports.HOME / "runtime_sqlite.py", ports.HOME / "uv.lock",
        ports.HOME / "pyproject.toml", ports.FILES / "django-tests.csv", ports.FILES.parent / "audits/shared-5083def.csv",
        ROOT / "scripts/repeated_bodies.py", ROOT / "scripts/review_matches.py",
        ROOT / "scripts/replay_skips.py", ROOT / "scripts/replay_settings.py",
    ]
    digest = hashlib.sha256(ports.evidence_hash().encode())
    for path in paths:
        data = path.read_bytes()
        if path.suffix != ".so":
            data = data.replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return digest.hexdigest()


def django_controls(probe_slice=False):
    """Probe the behavioral distinctions that names alone cannot establish."""
    import django
    from django.conf import settings
    from django import forms
    from django.core.exceptions import ValidationError
    from django.db import IntegrityError, connection, models, transaction
    from django.dispatch import Signal
    from django.forms.renderers import DjangoTemplates
    from django.template import Context, Engine, Library
    from django.utils.translation import override

    settings.configure(
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        USE_TZ=False, LANGUAGE_CODE="en-us", USE_I18N=True, INSTALLED_APPS=["django.forms"],
    )
    django.setup()
    results = {}

    class DefaultRenderer(DjangoTemplates):
        def render(self, template_name, context, request=None):
            return "default:" + ",".join(field.name for field in context["form"])

    class ProvidedRenderer(DjangoTemplates):
        def render(self, template_name, context, request=None):
            return "provided:" + ",".join(field.name for field in context["form"])

    class LocationForm(forms.Form):
        default_renderer = DefaultRenderer
        province = forms.CharField()

    custom = ProvidedRenderer()
    explicit = LocationForm(renderer=custom)
    if explicit.renderer is not custom:
        raise ValueError("Renderer instance was not retained")
    results["renderer"] = "|".join((LocationForm().render(), explicit.render(), LocationForm().render()))

    filters = Library()

    @filters.filter
    def noop(value, arg):
        if arg != "x y":
            raise ValueError(f"Incorrect custom filter argument {arg!r}")
        return value

    engine = Engine(libraries={"i18n": "django.templatetags.i18n"})
    engine.template_libraries["custom"] = filters
    expression = 'choices|slice:"1:4"' if probe_slice else 'choices|noop:"x y"'
    codes = ["fa", "fr", "fa"]
    if probe_slice:
        codes = ["it", *codes, "en"]
    template = engine.from_string(
        "{% load i18n custom %}{% get_language_info_list for " + expression + " as selected %}"
        "{% for l in selected %}{{ l.code }}:{{ l.name_translated }}:{{ l.bidi }}|{% endfor %}"
    )
    with override("cs"):
        results["languages"] = template.render(Context({"choices": codes}))

    for name, cls, lang, text, bad in [
        ("time", forms.TimeField, "nl", "13.30:05", "25.30:05"),
        ("date", forms.DateField, "de", "29.02.2024", "29.02.2023"),
        ("datetime", forms.DateTimeField, "de", "29.02.2024 13:30", "29.02.2023 13:30"),
    ]:
        with override(lang):
            field = cls(localize=True)
            parsed = field.clean(text)
            localized = field.widget.format_value(parsed)
            try:
                field.clean(bad)
            except ValidationError:
                pass
            else:
                raise ValueError(f"{name} admitted invalid input")
        with override("en-us"):
            field = cls()
            try:
                field.clean(text)
            except ValidationError:
                pass
            else:
                raise ValueError(f"{name} lost locale isolation")
            results[name] = localized + "|" + field.widget.format_value(parsed)

    signal = Signal()
    calls = []

    def receiver(sender, value, **kwargs):
        calls.append(value)
        return value

    sender = object()
    signal.connect(receiver, sender=sender, weak=False)
    if (signal.send_robust(sender=object(), value="ignored") or calls or
            signal.send_robust(sender=sender, value="delivered") != [(receiver, "delivered")] or
            not signal.disconnect(receiver, sender=sender) or
            signal.send_robust(sender=sender, value="disconnected")):
        raise ValueError("Sender filtering or disconnection failed")
    results["sender"] = ",".join(calls)

    class ManualKey(models.Model):
        id = models.IntegerField(primary_key=True)
        data = models.CharField(max_length=100)

        class Meta:
            app_label = "paircheck"

    with connection.schema_editor() as editor:
        editor.create_model(ManualKey)
    try:
        with transaction.atomic():
            ManualKey.objects.create(id=1, data="Original")
            try:
                ManualKey.objects.update_or_create(id=1, data="Different")
            except IntegrityError:
                pass
            else:
                raise ValueError("Expected conflicting manual key")
            if not connection.in_atomic_block or ManualKey.objects.get(pk=1).data != "Original":
                raise ValueError("Failed update escaped its savepoint")
            row, created = ManualKey.objects.update_or_create(id=2, defaults={"data": "After"})
            if not created or row.pk != 2:
                raise ValueError("Could not write after conflict")
        results["savepoint"] = "|".join(ManualKey.objects.order_by("pk").values_list("data", flat=True))
    finally:
        with connection.schema_editor() as editor:
            editor.delete_model(ManualKey)
        connection.close()
    return results


def run(archive, work, reports, probe_slice=False):
    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    if package["version"] != "5.2.20" or version("Django") != package["version"]:
        raise ValueError("Recheck the seven pairs before upgrading Django")
    if not archive:
        download = package["sdist"]
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(download["url"], timeout=45) as response:
            archive.write_bytes(response.read(download["size"] + 1))
    start = fingerprint()
    pairs = audit_sources(archive)
    labels = sorted(name for pair in PAIRS.values() for name in pair)
    reference = work / "reference"
    reference.mkdir()
    original_results = replay_skips.run(archive, reference, labels)
    rows = replay_skips.reconcile({name: name for name in labels}, *original_results)
    if any(status != "passed" for status, _ in rows.values()):
        raise ValueError("Not every repeated method passed in Django")
    answers = django_controls(probe_slice)
    if set(answers) != set(PAIRS) or not all(answers.values()):
        raise ValueError("Missing independent control output")
    reports.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(reference / "results.csv", reports / "django.csv")
    native = work / "native"
    opt.prepare("controls", native)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1",
           "BRIAR_REVIEW_SLICE": "1" if probe_slice else "0",
           **{"BRIAR_REVIEW_" + key: value for key, value in answers.items()}}
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=native, env=env, check=True)
    for mode in ports.PRIMARY:
        path = reports / (mode + ".json")
        with path.open("wb") as stream:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                                    cwd=native, env=env, stdout=stream)
        if result.returncode:
            if path.stat().st_size:
                for choice in json.loads(path.read_bytes()).get("choices", []):
                    obs = choice["observation"]
                    if obs["stop"] != "Complete":
                        print(choice["name"], str(obs.get("detail", ""))[:400])
            result.check_returncode()
    manifest = sorted("briar.control " + key for key in PAIRS)
    opt.verify_native(reports, manifest)
    if start != fingerprint() or audit_sources(archive) != pairs:
        raise ValueError("Control sources changed during verification")
    evidence = dict(django=package["version"], archive=package["sdist"]["hash"], source_sha256=start,
                    pairs=pairs, probe_slice=probe_slice, observations=answers, django_originals=labels,
                    native_controls=manifest, modes=list(ports.PRIMARY), credit=0)
    (reports / "controls.json").write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("14 Django originals, 7 matching syntax pairs, 7 additional Django and Blood controls per mode. "
          "The shared bodies remain under review. No new credit.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path, help="New directory for the original replay, controls and raw Blood results")
    parser.add_argument("--probe-slice", action="store_true", help="Replace the noop filter with a sequence slice")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-controls-") as directory:
        work = Path(directory)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports", args.probe_slice)


if __name__ == "__main__":
    main()
