"""Run Django's SQLite settings with a result class that records test identities."""
import csv
import os
from pathlib import Path
import unittest

from test_sqlite import DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ  # noqa: F401
from django.test.runner import DiscoverRunner

TEST_RUNNER = "runtime_sqlite.InventoryRunner"


def identity(test):
    """Use the class that defines the method, even if a subclass runs it."""
    method = getattr(test, "_testMethodName", None)
    if not method:
        return test.id(), ""
    cls = type(test)
    owner = next((base for base in cls.__mro__ if method in vars(base)), None)
    key = f"{owner.__module__}.{owner.__qualname__}.{method}" if owner else ""
    return f"{cls.__module__}.{cls.__qualname__}.{method}", key


class InventoryResult(unittest.TextTestResult):
    def startTestRun(self):
        super().startTestRun()
        self.rows = []
        self.pending = {}

    def startTest(self, test):
        super().startTest(test)
        self.pending[id(test)] = [*identity(test), ""]

    def addSuccess(self, test):
        super().addSuccess(test)
        self.pending[id(test)][2] = "passed"

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.pending[id(test)][2] = "expected failure"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        target = getattr(test, "test_case", test)
        if id(target) in self.pending:
            self.pending[id(target)][2] = "skipped"
        else:
            # setUpClass skips do not call startTest or add to testsRun.
            self.rows.append([*identity(test), "fixture skipped"])

    def stopTest(self, test):
        self.rows.append(self.pending.pop(id(test)))
        super().stopTest(test)

    def stopTestRun(self):
        super().stopTestRun()
        if not self.wasSuccessful():
            return
        if self.pending or any(not r[-1] for r in self.rows):
            raise RuntimeError("The test result did not classify every executed case")
        if sum(r[-1] != "fixture skipped" for r in self.rows) != self.testsRun:
            raise RuntimeError("Django execution count differs from recorded outcomes")
        with Path(os.environ["BRIAR_RUNTIME_CSV"]).open("x", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(("runtime_name", "defining_method", "python"))
            writer.writerows(sorted(self.rows))


class InventoryRunner(DiscoverRunner):
    def get_resultclass(self):
        return InventoryResult
