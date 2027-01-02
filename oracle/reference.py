"""Run a selected group of unmodified Django tests in one disposable Oracle schema."""
import csv
from importlib.metadata import version
import os
from pathlib import Path
import re
import sys
import unittest


def run(root, labels):
    sys.path[:0] = [str(root), str(root / "tests")]
    import django
    from django.conf import settings
    from django.test.runner import DiscoverRunner

    if django.get_version() != "5.2.20" or Path(django.__file__).resolve().parent != root / "django":
        raise RuntimeError("The reference must use the pinned Django source")
    dsn = os.environ["BRIAR_ORACLE_DSN"]
    username = os.environ["BRIAR_ORACLE_USER"]
    free = os.environ.get("BRIAR_ORACLE_PROFILE") == "free"
    service = "FREEPDB1" if free else "XEPDB1"
    expected_major = 23 if free else 21
    if not re.fullmatch(rf"127\.0\.0\.1:\d+/{service}", dsn) or not re.fullmatch("BRIARREF[A-Z0-9]+", username):
        raise ValueError("Expected disposable local reference schema")
    spatial = labels[0].startswith("gis_tests.")
    if any(n.startswith("gis_tests.") != spatial for n in labels):
        raise ValueError("Mixed ordinary and GIS environments")
    legacy = "BRIAR_ORACLE_LEGACY" in os.environ
    driver, pinned = ("cx-Oracle", "8.3.0") if legacy else ("oracledb", "26.2.0")
    if version(driver) != pinned:
        raise RuntimeError(f"Expected {driver} {pinned}")
    if spatial and not legacy:
        raise ValueError("The GeoDjango fixture requires the cx_Oracle CLOB binding profile")
    credentials = {"USER": username, "PASSWORD": os.environ["BRIAR_ORACLE_PASSWORD"]}
    db = {
        "ENGINE": "django.contrib.gis.db.backends.oracle" if spatial else "django.db.backends.oracle",
        "NAME": dsn, **credentials,
        "TEST": {"CREATE_DB": False, "CREATE_USER": False, **credentials},
    }
    settings.configure(
        SECRET_KEY="local-reference-only", DEFAULT_AUTO_FIELD="django.db.models.AutoField",
        USE_TZ=False,
        DATABASES={"default": db, "other": {**db, "TEST": {"MIRROR": "default"}}},
        **{key: os.environ[key] for key in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH") if key in os.environ},
    )
    import tempfile
    os.environ.setdefault("TMPDIR", tempfile.gettempdir())
    if any(n.startswith("backends.oracle.test_creation.") for n in labels):
        db["TEST"] = {"USER": "T" + username, "PASSWORD": credentials["PASSWORD"],
                      "CREATE_DB": True, "CREATE_USER": True, "TBLSPACE": "TS" + username,
                      "TBLSPACE_TMP": "TT" + username}
    if legacy:
        from django.db.backends.oracle.oracledb_any import is_oracledb
        if is_oracledb:
            raise RuntimeError("Legacy profile requires cx_Oracle")
    import runtests
    from django.db import connection

    names, state = runtests.setup_run_tests(1, None, None, labels)
    successes = []

    class Results(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            successes.append(test.id())

    class Runner(DiscoverRunner):
        def get_resultclass(self):
            return Results

    try:
        if connection.vendor != "oracle" or connection.get_database_version()[0] != expected_major:
            raise RuntimeError(f"Expected Oracle {expected_major}")
        print(f"Reference Django {django.get_version()} on Oracle {connection.get_database_version()} via {driver} {pinned}")
        failed = Runner(verbosity=1, interactive=False, parallel=1).run_tests(names)
        if failed or sorted(successes) != sorted(labels):
            raise RuntimeError(f"Unpaired references: {sorted(set(labels) - set(successes))}")
    finally:
        runtests.teardown_run_tests(state)
    with Path(os.environ["BRIAR_RUNTIME_CSV"]).open("a", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerows((name, name, "passed") for name in successes)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2:])
