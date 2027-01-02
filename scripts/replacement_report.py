"""Trace the historical placeholder reviews through the current verification run."""

import csv
import hashlib
import io
from collections import Counter

REVIEWS = {
    "placeholders-d2b0845": (1929, "adc46a37f265b4c310c4442fbc888d217d52bccda8f628df002821e9be8dc055"),
    "repetitions-060d3ae": (1843, "d3afa374d5242967946a5a3747459ae3381e7e1138a931dca86ff2f23537b04e"),
    "literals-3faacd3": (176, "2fef604f3e212f8d6e85abd8ad3c658df1d5b4a5eb772c8c10d3adf27b5bc94c"),
    "fixtures-09cfa47": (129, "dba6e6650c32de4611cfbd9758237dc231a36fdc48ac33dab3760cfa6cbc8678"),
    "rechecks-ecff000": (387, "bcf726857017020cd73f3534d219e2552dfa4c054f45daaa869afbaeceb26435"),
}


def history(directory):
    for review, (size, digest) in REVIEWS.items():
        data = (directory / (review + ".csv")).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Historical audit {review} changed")
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
        if len({r["method"] for r in rows}) != size or len(rows) != size:
            raise ValueError(f"Wrong number of distinct methods in {review}")
        yield review, rows


def render(reviews, current, postgres, outstanding, gis=None, translations=None, docs=None, smtp=None, cli=None, extensions=None):
    """Call only after all paired reports have passed validation."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["review", "method", "finding", "status", "implementation", "source", "line",
                     "django", "release", "asan", "previous_source", "upstream"])
    counts = {}
    for review, rows in reviews:
        total = counts[review] = Counter()
        for row in rows:
            name = row["method"]
            source = current.get(name)
            if source is None or source["upstream"] != row["upstream"]:
                raise ValueError(f"Missing or mismatched reference for {name}")
            finding = row.get("original_check", "repeated helper")
            status = source["status"]
            path = "framework/" + source["native_file"]
            line = source["line"]
            results = [source["python"], source["release"], source["asan"]]
            implementation = "core" if status == "ported" else ""
            extras = [(entries, key, key) for key, entries in (extensions or {}).items()]
            for methods, folder, kind in (*extras, (cli, "framework", "CLI"), (smtp, "smtp", "SMTP"), (docs, "framework", "Admin documentation"),
                                          (gis, "gis", "GIS"), (translations, "gettext", "GNU gettext"),
                                          (postgres, "postgres", "PostgreSQL 16 and 17")):
                if not methods or name not in methods:
                    continue
                if status == "ported":
                    raise ValueError(f"Duplicate credit for {name}")
                if kind == "zoned" and methods[name][0] == "forms_input_formats_tests.blood":
                    folder = "framework"
                path = folder + "/" + methods[name][0]
                line = methods[name][1]
                status = "ported"
                implementation = kind
                results = ["pass"] * 3
            if (status == "ported") == (name in outstanding):
                raise ValueError(f"Contradictory outstanding status for {name}")
            if status == "ported" and results != ["pass"] * 3:
                raise ValueError(f"Incomplete port results for {name}")
            if status == "unreviewed" and any(results[1:]):
                raise ValueError(f"Unexpected native verdict on pending method {name}")
            total["adapted" if status == "ported" else "open"] += 1
            writer.writerow([review, name, finding, status, implementation, path, line,
                             *results, row["before"], source["upstream"]])
    return output.getvalue(), counts


def verify(directory, postgres, combined, write, gis=None, translations=None, docs=None, smtp=None, cli=None, extensions=None):
    with (directory / "port-status.csv").open(newline="", encoding="utf-8") as file:
        core = {r["source_name"]: r for r in csv.DictReader(file)}
    outstanding = {row["method"] for row in csv.DictReader(io.StringIO(combined))}
    report, counts = render(history(directory.parent / "audits"), core, postgres, outstanding, gis, translations, docs, smtp, cli, extensions)
    path = directory / "replacement-status.csv"
    if write:
        path.write_text(report, encoding="utf-8", newline="")
    elif path.read_text(encoding="utf-8") != report:
        raise ValueError("Stale replacement status. Run python3 scripts/postgres_report.py --write")
    for title, total in counts.items():
        print(f"{title} has {total['adapted']:,} named adaptations and {total['open']:,} open cases.")
