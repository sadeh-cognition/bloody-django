"""Verify the frozen Django query examples and compare the Blood CLI's decoded pairs."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qsl

import django
from django.conf import settings
from django.http import QueryDict

from compare import BLOOD, HOME

FIXTURES = HOME / "fixtures" / "querydict.json"
# The first input comes from Django's QueryDictTests.test_multiple_keys. See LICENSE.Django.
INPUTS = [
    "vote=yes&vote=no",
    "",
    "name=zoe",
    "vote=red",
    "vote",
    "vote=",
    "vote=red&vote=",
    "vote=&other=2&vote=yes",
    "vote=first&vote=second&vote=third",
    "vote=%C3%A9+ok&vote=up%26down",
    "vo%74e=up%2Bdown",
    "vote=1&&vote=2",
    "vote=%FF",
    "x=one&y=two&x=three&y=four",
    "&&&",
    "=one&=two",
    "=",
    "a=b=c=d",
    "empty%20key=&%20=+",
    "q=two+words&plus=%2b&space=%20",
    "a=%3D%26%2F%23",
    "a=2020-12-01T10%3A15%3A00%2B09%3A00",
    "city=Zürich&emoji=☕",
    "%E7%8C%AB=%F0%9F%98%BA",
    "empty=%00",
    "r=a%0D%0Ab",
    "x=a;b=c",
    "q=%",
    "q=%A",
    "q=%GG",
    "q=%2B%XX%2b",
    "q=%E2%82",
    "%FF=%FE",
    "q=%F0%9F%93",
    "q=%E2%28%A1",
    "q=%FF%41",
    "x=%2526",
    "a=+&a&b=&a=%20",
]


def expected():
    if not settings.configured:
        settings.configure(DEFAULT_CHARSET="utf-8")
    rows = []
    for raw in INPUTS:
        query = QueryDict(raw)
        pairs = [list(pair) for pair in parse_qsl(raw, keep_blank_values=True, encoding="utf-8")]
        # QueryDict groups values by key. Keep the original pair order as a second check.
        grouped = {key: query.getlist(key) for key in query}
        if group(pairs) != grouped:
            raise RuntimeError(f"Python parse_qsl disagrees with Django on {raw!r}")
        rows.append(
            {
                "query": raw,
                "result": {
                    "pairs": pairs,
                    "keys": list(query),
                    "lists": list(grouped.values()),
                    "values": [query.get(key) for key in query],
                },
            }
        )
    return {"django": django.get_version(), "cases": rows}


def group(pairs):
    values = {}
    for key, value in pairs:
        values.setdefault(key, []).append(value)
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=BLOOD)
    parser.add_argument("--report", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true", help="Regenerate fixtures for manual review")
    mode.add_argument("--self-test", action="store_true", help="Check Django against saved fixtures only")
    args = parser.parse_args()
    reference = expected()
    if args.update:
        FIXTURES.parent.mkdir(exist_ok=True)
        rows = [json.dumps(row, ensure_ascii=False) for row in reference["cases"]]
        FIXTURES.write_text(
            '{\n  "django": '
            + json.dumps(reference["django"])
            + ',\n  "cases": [\n    '
            + ",\n    ".join(rows)
            + "\n  ]\n}\n",
            encoding="utf-8",
        )
        return 0
    saved = json.loads(FIXTURES.read_text(encoding="utf-8"))
    if reference != saved:
        parser.error("Django and saved examples disagree. Review differences before regenerating.")
    cases = saved["cases"]
    print(f"Django {saved['django']} matched {len(cases)} saved QueryDict examples.")
    if args.self_test:
        return 0
    if not args.blood.is_file():
        parser.error(f"Build the Blood app first. Missing executable {args.blood}")
    failed = 0
    results = []
    for case in cases:
        command = [str(args.blood.resolve()), "querydict", case["query"]]
        reply = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=10, check=False)
        try:
            actual = json.loads(reply.stdout)
        except ValueError:
            actual = repr(reply.stdout)
        results.append({"ok": not reply.returncode and actual == case["result"], "query": case["query"]})
        if reply.returncode or actual != case["result"]:
            failed += 1
            print(
                f"FAIL {case['query']!r}: expected {case['result']!r}, got {actual!r} "
                f"(exit {reply.returncode})"
            )
            if reply.stderr:
                print(reply.stderr[:500])
    print(f"Blood matched {len(cases) - failed}/{len(cases)} query decodings")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(results, indent=2) + "\n")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
