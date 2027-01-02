"""Run the selected, unmodified Django TestCases on one real database."""
import csv
from importlib.metadata import version
import inspect
import os
from pathlib import Path
import secrets
import sys
import time
import unittest


def run(kind, output, labels):
    import django
    from django.conf import settings

    source = Path(os.environ["BRIAR_DJANGO_SOURCE"]).resolve()
    if django.VERSION[:3] != (5, 2, 20) or Path(django.__file__).resolve().parent != source / "django":
        raise RuntimeError("The reference must use the pinned Django source tree")
    port = int(os.environ["BRIAR_TEST_PORT"])
    if not 1 <= port <= 65535:
        raise ValueError("Invalid database port")
    test_name = "briar_" + secrets.token_hex(8)
    if kind == "firebird":
        from firebird import driver

        driver.driver_config.fb_client_library.value = str(Path(os.environ["LD_LIBRARY_PATH"]) / "libfbclient.so.2")
        directory = "/var/lib/firebird/data/"
        test_name = directory + test_name + ".fdb"
        db = {"ENGINE": "django_firebird", "USER": "SYSDBA", "PASSWORD": os.environ["ISC_PASSWORD"],
              "NAME": directory + "main.fdb"}
        driver_name = "django-firebird"
        sql = "SELECT RDB$GET_CONTEXT('SYSTEM','ENGINE_VERSION') FROM RDB$DATABASE"
    elif kind == "clickhouse":
        db = {"ENGINE": "clickhouse_backend.backend", "USER": "default",
              "PASSWORD": os.environ["CLICKHOUSE_PASSWORD"], "NAME": "default"}
        driver_name = "django-clickhouse-backend"
        sql = "SELECT version()"
    else:
        raise ValueError(kind)
    # Synchronize all installed apps together so prefetch_related's generic
    # foreign keys see contenttypes at schema creation time on Firebird.
    db.update(HOST="127.0.0.1", PORT=str(port), TEST={"MIGRATE": False, "NAME": test_name})
    apps = sorted({name.partition(".")[0] for name in labels})
    settings.configure(DATABASES={"default": db}, SECRET_KEY=secrets.token_hex(32),
                       INSTALLED_APPS=["django.contrib.contenttypes", *apps], USE_TZ=False,
                       DEFAULT_AUTO_FIELD="django.db.models.AutoField")
    django.setup()
    from django.db import connection
    from django.test.runner import DiscoverRunner

    for attempt in range(60):
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                server = cursor.fetchone()[0]
            break
        except Exception:
            if attempt == 59:
                raise
            connection.close()
            time.sleep(1)

    def verify_features():
        features = connection.features
        if kind == "firebird":
            observed = (features.supports_over_clause, features.has_select_for_update,
                        features.has_select_for_update_nowait)
            if observed != (False, True, False):
                raise ValueError(f"Unexpected Firebird capabilities {observed}")
        elif features.supports_temporal_subtraction:
            raise ValueError("Unexpected ClickHouse temporal subtraction support")

    verify_features()
    observed = []

    class Results(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            verify_features()
            method = inspect.unwrap(getattr(type(test), test._testMethodName))
            path = Path(inspect.getsourcefile(method)).resolve().relative_to(source / "tests")
            if test.id() != f"{method.__module__}.{method.__qualname__}":
                raise ValueError("Unexpected defining method")
            observed.append([test.id(), kind, server, version(driver_name), path.as_posix(), "passed"])

    class Runner(DiscoverRunner):
        def get_resultclass(self):
            return Results

    failures = Runner(interactive=False, verbosity=1).run_tests(labels)
    if failures or sorted(row[0] for row in observed) != sorted(labels):
        raise RuntimeError("Expected success for every requested reference method")
    with output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["method", "backend", "version", "driver_version", "source", "outcome"])
        writer.writerows(sorted(observed))


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3:])
