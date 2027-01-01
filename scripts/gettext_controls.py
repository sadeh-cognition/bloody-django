"""Prove selected Django ports detect a missing production behavior in a temporary copy."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility"))
import gettext_ports as gt


# Every change must have exactly one target. Production code alone changes.
# Expect the named assertion to fail, never a build error, signal or timeout.
CASES = {
    "fuzzy": ("compile.blood", 'if options.fuzzy { cmd.args.push("-f") }', "",
              "i18n.test_compilation.FuzzyTranslationTest.test_fuzzy_compiling"),
    "location": ("extract_gettext.blood", 'if options.no_location { flags.push("--no-location") }', "",
                 "i18n.test_extraction.LocationCommentsTests.test_no_location_enabled"),
    "charset": ("extract_gettext.blood", '"charset=CHARSET","charset=UTF-8"', '"charset=CHARSET","charset=CHARSET"',
                "i18n.test_extraction.BasicExtractorTests.test_pot_charset_header_is_utf8"),
    "comment": ("templatize.blood", 'if content.starts_with("Translators")', 'if content.starts_with("Translator:")',
                "i18n.test_extraction.BasicExtractorTests.test_template_comments"),
    "trim": ("templatize.blood", 'state.trimmed = words.contains("trimmed")', "state.trimmed = false",
             "i18n.test_extraction.BasicExtractorTests.test_blocktranslate_trimmed"),
}


def verify(report, names, expected, code):
    failures = set()
    seen = set()
    for item in report["choices"]:
        name = item["name"]
        obs = item["observation"]
        if name in seen or name not in names or obs["ran"] != 1 or obs["engine"] != "native":
            raise ValueError(f"Unexpected execution of {name}")
        seen.add(name)
        if obs["stop"] == "Complete":
            continue
        if obs["stop"] != "Failed" or "assert failed" not in obs.get("detail", ""):
            raise ValueError(f"Unexpected failure in {name}")
        failures.add(name)
    if failures != expected or seen != names:
        raise ValueError(f"Wrong failed or missing tests: {failures}, {names - seen}")
    if code != int(bool(expected)) or report["exit_code"] != code or report["ok"] != (code == 0):
        raise ValueError("Unexpected native test status")
    counts = dict(executed=len(names), passed=len(names) - len(expected), failed=len(expected),
                  skipped=0, refused=0, cached=0, omitted=0)
    if any(report[k] != v for k, v in counts.items()):
        raise ValueError("Stale, skipped or incomplete observations")


def run(work, output, entries):
    for case, (filename, target, replacement, method) in CASES.items():
        suite = entries[method][0]
        names = {"briar.django " + n for n, (file, _) in entries.items() if file == suite}
        source = work / filename
        if source.is_symlink() or source.parent != work or filename.endswith("_tests.blood"):
            raise ValueError(f"Expected a local production file for {case}")
        original = source.read_bytes()
        if original.count(target.encode()) != 1:
            raise ValueError(f"Refresh {case} control for {filename}")
        for phase in ("original", "changed", "restored"):
            expected = set()
            if phase == "changed":
                expected.add("briar.django " + method)
                source.write_bytes(original.replace(target.encode(), replacement.encode()))
            try:
                path = output / f"{case}-{phase}.json"
                with path.open("xb") as stream:
                    test = subprocess.run(
                        ["blood", "test", "--frozen", "--engine", "native", suite, "--json"],
                        cwd=work, stdout=stream, timeout=300,
                        env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"},
                    )
                verify(json.loads(path.read_bytes()), names, expected, test.returncode)
                print(case, phase, len(names), "tests,", len(expected), "expected failures", flush=True)
            finally:
                if phase == "changed":
                    source.write_bytes(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    args = parser.parse_args()
    entries = gt.audit()
    lock = tomllib.loads((gt.ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    with tempfile.TemporaryDirectory(prefix="briar-controls-") as tmp:
        work = Path(tmp) / "native"
        gt.prepare(args.archive, work, package)
        args.reports.mkdir(parents=True)
        run(work, args.reports, entries)


if __name__ == "__main__":
    main()
