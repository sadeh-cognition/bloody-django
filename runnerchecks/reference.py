"""Observe nested loader and suite outcomes under the pinned Django test runner."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json

import django
from django.test.runner import DiscoverRunner, iter_test_cases


def measure(label, *, debug=False, durations=None, patterns=None, execute=True):
    runner = DiscoverRunner(verbosity=0, debug_sql=debug, durations=durations, test_name_patterns=patterns)
    log = io.StringIO()
    with redirect_stderr(log), redirect_stdout(io.StringIO()):
        suite = runner.build_suite([label])
        ids = [t.id() for t in iter_test_cases(suite)]
        if not execute:
            return ",".join(ids)
        result = runner.run_suite(suite)
    if result.testsRun != len(ids) or result.skipped:
        raise ValueError(f"Unexpected run for {label}")
    if durations is not None and "Slowest test durations" not in log.getvalue():
        raise ValueError(f"Missing timings for {label}")
    outcomes = {t.id(): name for name, entries in (
        ("failure", result.failures), ("error", result.errors), ("expected", result.expectedFailures)
    ) for t, *_ in entries}
    outcomes.update({t.id(): "unexpected" for t in result.unexpectedSuccesses})
    return ",".join(name + "=" + outcomes.get(name, "pass") for name in ids) + "|" + str(
        runner.suite_result(suite, result))


if __name__ == "__main__":
    django.setup()
    package = "test_runner_apps.sample.tests"
    data = {
        "package": measure(package, patterns=["test_sample"], execute=False),
        "missing": measure(package + ".Test.test_sample", patterns=["test_sample"], execute=False),
        "debug": measure("test_runner_apps.simple.SimpleCase1", debug=True, durations=10),
        "duration": measure("test_runner_apps.simple.tests.SimpleCase1", durations=10),
    }
    for case in ("Failure", "Error", "ExpectedFailure", "UnexpectedSuccess"):
        data[case] = measure("test_runner_apps.failures.tests_failures." + case + "TestCase")
    print(json.dumps(data, sort_keys=True))
