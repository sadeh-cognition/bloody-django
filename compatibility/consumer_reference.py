"""Record Python function entry for helpers in unmodified upstream consumer tests."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import unittest

from runtime_sqlite import (
    DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ, InventoryResult, InventoryRunner, identity,  # noqa: F401
)
from test_sqlite import DATABASES  # noqa: F401

if os.environ["BRIAR_CONSUMER_PROFILE"] == "gis":
    for setting in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH", "SPATIALITE_LIBRARY_PATH"):
        if setting in os.environ:
            globals()[setting] = os.environ[setting]
    DATABASES = {name: {"ENGINE": "django.contrib.gis.db.backends.spatialite"} for name in DATABASES}

TEST_RUNNER = "consumer_reference.Replay"
OUTPUT = Path(os.environ["BRIAR_CONSUMER_EVENTS"])
TARGETS = {
    (str(Path(file).resolve()), first, name): method
    for file, first, name, method in json.loads(os.environ["BRIAR_CONSUMER_TARGETS"])
}
MONITOR = sys.monitoring
TOOL = MONITOR.PROFILER_ID
active = ""
calls = Counter()
created = Counter()
initializer = unittest.TestCase.__init__.__code__


def entered(code, offset):
    if code is initializer:
        # This event precedes __init__ so the test name comes from its arguments.
        if active.startswith("test_runner."):
            arguments = sys._getframe(1).f_locals
            cls = type(arguments["self"])
            name = arguments["methodName"]
            owner = next((base for base in cls.__mro__ if name in vars(base)), cls)
            created[f"{owner.__module__}.{owner.__qualname__}.{name}", active] += 1
        return
    key = code.co_filename, code.co_firstlineno, code.co_name
    method = TARGETS.get(key)
    if method is None:
        return MONITOR.DISABLE
    calls[method, active] += 1


class Observer(InventoryResult):
    def startTest(self, test):
        global active
        super().startTest(test)
        active = identity(test)[1]

    def stopTest(self, test):
        global active
        active = ""
        super().stopTest(test)

    def stopTestRun(self):
        MONITOR.set_events(TOOL, 0)
        MONITOR.register_callback(TOOL, MONITOR.events.PY_START, None)
        MONITOR.free_tool_id(TOOL)
        super().stopTestRun()
        with OUTPUT.open("x", encoding="utf-8") as out:
            json.dump({key: [(name, parent, n) for (name, parent), n in sorted(values.items())]
                       for key, values in (("calls", calls), ("constructed", created))}, out, indent=2)


class Replay(InventoryRunner):
    def get_resultclass(self):
        return Observer


# Arm the observer before runtests.py imports the test modules and applies decorators.
MONITOR.use_tool_id(TOOL, "Briar consumer observations")
MONITOR.register_callback(TOOL, MONITOR.events.PY_START, entered)
MONITOR.set_events(TOOL, MONITOR.events.PY_START)
