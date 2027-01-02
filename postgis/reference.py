"""Run one original GeoDjango application in a disposable PostGIS database."""
import csv
import os
from pathlib import Path
import sys
import unittest


def run(root, app, labels):
    sys.path[:0] = [str(root), str(root / "tests")]
    import django
    from django.conf import settings
    from django.test.utils import (
        setup_databases, setup_test_environment, teardown_databases, teardown_test_environment,
    )

    if django.get_version() != "5.2.20" or Path(django.__file__).resolve().parent != root / "django":
        raise RuntimeError("The reference must use the pinned Django source")
    libraries = {key: os.environ[key] for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH")
                 if key in os.environ}
    settings.configure(
        SECRET_KEY="postgis-comparison-only",
        INSTALLED_APPS=["django.contrib.gis", "django.contrib.sites", "django.contrib.sitemaps", app],
        DATABASES={"default": {
            "ENGINE": "django.contrib.gis.db.backends.postgis", "NAME": "postgres",
            "USER": "postgres", "HOST": "127.0.0.1",
            "PASSWORD": os.environ["BRIAR_REFERENCE_PASSWORD"], "PORT": os.environ["BRIAR_REFERENCE_PORT"],
            "TEST": {"TEMPLATE": "spatial_tpl"},
        }},
        STATIC_URL="/static/", SITE_ID=1, DEFAULT_AUTO_FIELD="django.db.models.AutoField", USE_TZ=False,
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}],
        **libraries,
    )
    django.setup()
    passed = []

    class Outcomes(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            passed.append(test.id())

    setup_test_environment()
    old = setup_databases(verbosity=0, interactive=False)
    try:
        cases = unittest.defaultTestLoader.loadTestsFromNames(labels)
        result = unittest.TextTestRunner(resultclass=Outcomes, verbosity=2).run(cases)
        if (sorted(passed) != sorted(labels) or not result.wasSuccessful() or result.skipped
                or result.expectedFailures or result.testsRun != len(labels)):
            raise RuntimeError(f"{app} passed only {len(passed)} of {len(labels)} requested cases")
    finally:
        teardown_databases(old, verbosity=0)
        teardown_test_environment()
    with Path(os.environ["BRIAR_RUNTIME_CSV"]).open("a", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerows((name, name, "passed") for name in passed)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3:])
