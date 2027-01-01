"""Report skip reasons without changing Django's test bodies or runtime criteria."""
import json
import os
from pathlib import Path
from runtime_sqlite import (
    DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ,  # noqa: F401
    InventoryResult, InventoryRunner, identity,
)

TEST_RUNNER = "replay_settings.Replay"


class Outcome(InventoryResult):
    def startTestRun(self):
        super().startTestRun()
        self.reasons = []

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        target = getattr(test, "test_case", test)
        self.reasons.append([*identity(target), str(reason)])

    def stopTestRun(self):
        super().stopTestRun()
        Path(os.environ["BRIAR_REASONS"]).write_text(json.dumps(self.reasons, indent=2))


class Replay(InventoryRunner):
    def get_resultclass(self):
        return Outcome
