"""Observe ORM calls only while an original Django test body is active."""
from collections import Counter
import json
import os
from pathlib import Path
import sys

from runtime_sqlite import (
    DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ, InventoryResult, InventoryRunner, identity,  # noqa: F401
)
from test_sqlite import DATABASES  # noqa: F401

if os.environ.get("BRIAR_SQL_PROFILE") == "membership-postgres":
    from pg_reference import DATABASES  # noqa: F811

TEST_RUNNER = "sql_reference.SQLRunner"
TARGETS = json.loads(Path(os.environ["BRIAR_SQL_SOURCE"]).read_bytes())
OUTPUT = Path(os.environ["BRIAR_SQL_EVENTS"])


class SQLResult(InventoryResult):
    def startTestRun(self):
        super().startTestRun()
        self.events = {}

    def startTest(self, test):
        super().startTest(test)
        _, key = identity(test)
        filename, first, leaf = TARGETS[key]
        active = None
        row = dict(entries=0, calls=Counter(), statements=0)
        if key in self.events or sys.getprofile() is not None:
            raise RuntimeError(f"Duplicate observation or existing profiler for {key}")
        self.events[key] = row

        def profile(frame, event, arg):
            nonlocal active
            if event == "return" and frame is active:
                active = None
            if event != "call":
                return
            code = frame.f_code
            if active is None:
                if (code.co_name == leaf and code.co_firstlineno == first
                        and code.co_filename.endswith("/" + filename)):
                    row["entries"] += 1
                    active = frame
                return
            module = frame.f_globals.get("__name__", "")
            if module == "django.db.backends.utils" and code.co_qualname in (
                    "CursorWrapper._execute", "CursorWrapper._executemany"):
                row["statements"] += 1
            if module in ("django.db.models.query", "django.db.models.base", "django.db.transaction",
                          "django.db.backends.base.schema", "django.db.models.sql.query",
                          "django.db.models.query_utils", "django.db.models.manager"):
                if not code.co_name.startswith(("_", "<")) and "<locals>" not in code.co_qualname:
                    row["calls"][code.co_qualname] += 1

        sys.setprofile(profile)

    def stopTest(self, test):
        sys.setprofile(None)
        super().stopTest(test)

    def stopTestRun(self):
        sys.setprofile(None)
        super().stopTestRun()
        with OUTPUT.open("x", encoding="utf-8") as out:
            json.dump(self.events, out, sort_keys=True, indent=2)


class SQLRunner(InventoryRunner):
    def get_resultclass(self):
        return SQLResult
