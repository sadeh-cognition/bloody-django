"""Capture original expected failures without altering Django's discovery or tests."""
import json
import os
import re
from pathlib import Path
import traceback

from runtime_sqlite import (
    DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ, InventoryResult, InventoryRunner, identity,  # noqa: F401
)

if os.environ["BRIAR_FAILURE_BACKEND"] == "postgres":
    from pg_reference import DATABASES  # noqa: F401
else:
    from test_sqlite import DATABASES  # noqa: F401

TEST_RUNNER = "expected_reference.Replay"


class Observer(InventoryResult):
    def startTestRun(self):
        super().startTestRun()
        self.failures_seen = []

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        cls, error, tb = err
        runtime, source = identity(test)
        stack = traceback.extract_tb(tb)
        self.failures_seen.append(
            dict(runtime=runtime, source=source, exception=f"{cls.__module__}.{cls.__qualname__}",
                 detail=re.sub(r' object at 0x[0-9a-f]+>', '>', str(error).splitlines()[0]),
                 sqlstate=getattr(error.__cause__, 'sqlstate', None), frames=[f.name for f in stack])
        )

    def stopTestRun(self):
        super().stopTestRun()
        if self.wasSuccessful():
            Path(os.environ["BRIAR_FAILURE_EVENTS"]).write_text(json.dumps(self.failures_seen))


class Replay(InventoryRunner):
    def get_resultclass(self):
        return Observer
