"""Run class factories created by @translation.override(None) in Django's own runner."""
from importlib import import_module
import inspect
import os
from pathlib import Path
import unittest

from django.utils import translation
from replay_settings import DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ, Replay

TEST_RUNNER = "translation_settings.Translated"


class Translated(Replay):
    def build_suite(self, test_labels=None, **kwargs):
        cases = []
        for label in Path(os.environ["BRIAR_TRANSLATION_CASES"]).read_text().splitlines():
            module, cls, method = label.rsplit(".", 2)
            factory = getattr(import_module(module), cls)
            owner = inspect.unwrap(factory)
            if (not inspect.isfunction(factory) or not issubclass(owner, unittest.TestCase)
                    or method not in vars(owner) or not method.startswith("test_")):
                raise ValueError(f"Unexpected Django class factory for {label}")
            case = factory(method)
            if case.id() != label or type(case) is not owner:
                raise ValueError(f"Unexpected Django identity for {label}")
            cases.append(case)
        return unittest.TestSuite(cases)

    def run_suite(self, suite, **kwargs):
        # The class decorator normally wraps only construction, so apply
        # the same translation context while the original methods run.
        with translation.override(None):
            return super().run_suite(suite, **kwargs)
