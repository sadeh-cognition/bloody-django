"""Independent pair controls must fail closed on stale or mismatched sources."""
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility"))
import control_pairs as review


class PairTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.inventory, self.sources, self.blood = [], {}, {}, {}
        files = {}
        for label, pair in review.PAIRS.items():
            digest = hashlib.sha256(label.encode()).hexdigest()
            for method in pair:
                module, cls, leaf = method.rsplit(".", 2)
                path = "tests/" + module.replace(".", "/") + ".py"
                lines = files.setdefault(path, [])
                lines.extend([f"class {cls}:", f"    def {leaf}(self): assert self.check()"])
                line = len(lines)
                url = f"https://github.com/django/django/blob/5.2.20/{path}#L{line}"
                self.inventory[method] = dict(file=path, line=line, upstream=url)
                number = len(self.rows) + 1
                self.blood[method] = ("framework/review_tests.blood", number, digest)
                self.rows.append(dict(method=method, upstream=url, body_sha256=digest, group_size="2",
                                      source=self.blood[method][0], line=str(number)))
        self.sources = {path: review.class_signatures("\n".join(lines).encode())
                        for path, lines in files.items()}

    def check(self, rows=None):
        return review.check_pairs(self.rows if rows is None else rows, self.inventory, self.sources, self.blood)

    def test_all_replacements_must_be_distinct_and_new(self):
        changed = {name: (source, line + 3, hashlib.sha256(name.encode()).hexdigest())
                   for name, (source, line, _) in self.blood.items()}
        def verify(current):
            return review.check_replacements(self.rows, current, self.inventory, self.sources)
        self.assertEqual(len(verify(changed)), 7)
        a, b = review.PAIRS["renderer"]
        for invalid in [self.blood, {k: v for k, v in changed.items() if k != a},
                        {**changed, a: self.blood[a]}, {**changed, a: changed[b]}]:
            with self.assertRaises(ValueError):
                verify(invalid)

    def test_exact_pairs(self):
        controls = self.check()
        self.assertEqual(len(controls), 7)
        for label, pair in review.PAIRS.items():
            self.assertEqual(controls[label]["methods"], list(pair))

    def test_omissions_duplicates_additions_and_overrides(self):
        for rows in [self.rows[1:], self.rows + [self.rows[1]], self.rows[1:] + [self.rows[1]],
                     [*self.rows[1:], dict(self.rows[0], method="invented")],
                     [*self.rows[1:], dict(self.rows[0], django_syntax="matching")]]:
            with self.subTest(count=len(rows)), self.assertRaises(ValueError):
                self.check(rows)

    def test_blood_pairs_and_locations_are_bound(self):
        for key, value in [("group_size", "3"), ("body_sha256", self.rows[-1]["body_sha256"]),
                           ("source", "elsewhere.blood"), ("line", "812")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check([dict(self.rows[0], **{key: value}), *self.rows[1:]])

    def test_django_method_class_and_syntax_are_bound(self):
        row = self.inventory[self.rows[0]["method"]]
        source = self.sources[row["file"]]
        leaf, syntax, cls = source[row["line"]]
        for symbol in [("other", syntax, cls), (leaf, syntax, "Other"), (leaf, "other", cls)]:
            source[row["line"]] = symbol
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                self.check()

    def test_source_reference_must_match_the_actual_django_module(self):
        for field in ("file", "line", "upstream"):
            current = self.inventory[self.rows[0]["method"]]
            old = current[field]
            current[field] = 123456 if field == "line" else "elsewhere"
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check()
            current[field] = old


if __name__ == "__main__":
    unittest.main()
