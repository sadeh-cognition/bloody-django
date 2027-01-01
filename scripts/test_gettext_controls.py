"""Negative controls require the precise expected native assertion failure."""
import unittest

from gettext_controls import verify


def report(failure=True):
    return dict(exit_code=int(failure), ok=not failure, executed=2, passed=2 - int(failure),
                failed=int(failure), cached=0, refused=0, skipped=0, omitted=0, choices=[
                    dict(name="target", observation=dict(engine="native", stop="Failed" if failure else "Complete",
                                                         detail="blood failure: assert failed in test", ran=1)),
                    dict(name="other", observation=dict(engine="native", stop="Complete", ran=1)),
                ])


class GettextControls(unittest.TestCase):
    def test_exact_assertion_and_clean_replay(self):
        verify(report(), {"target", "other"}, {"target"}, 1)
        verify(report(False), {"target", "other"}, set(), 0)
        with self.assertRaises(ValueError):
            verify(report(False), {"target", "other"}, {"target"}, 0)

    def test_unrelated_or_duplicate_failure(self):
        with self.assertRaises(ValueError):
            verify(report(), {"target", "other"}, {"other"}, 1)
        duplicate = report()
        duplicate["choices"].append(duplicate["choices"][1])
        with self.assertRaises(ValueError):
            verify(duplicate, {"target", "other"}, {"target"}, 1)

    def test_abnormal_exit_timeouts_and_cached_observations(self):
        for invalid in [dict(stop="Killed"), dict(detail="deadline exceeded"), dict(engine="interpreter"), dict(ran=0)]:
            data = report()
            data["choices"][0]["observation"].update(invalid)
            with self.assertRaises(ValueError):
                verify(data, {"target", "other"}, {"target"}, 1)
        for key in ["cached", "refused", "skipped", "omitted", "ok"]:
            with self.assertRaises(ValueError):
                verify(dict(report(), **{key: 1}), {"target", "other"}, {"target"}, 1)
        with self.assertRaises(ValueError):
            verify(report(), {"target", "other"}, {"target"}, -11)


if __name__ == "__main__":
    unittest.main()
