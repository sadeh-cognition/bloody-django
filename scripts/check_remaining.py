"""Cross-check maintainer notes against current open definitions and credited parents."""
import csv
from pathlib import Path


COMPAT = Path(__file__).resolve().parents[1] / "compatibility"


def keyed(path, key="method"):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    index = {row[key]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate {key} in {path}")
    return index


def verify():
    todo = keyed(COMPAT / "reports/combined-outstanding.csv")
    review = keyed(COMPAT / "audits/remaining-review.csv")
    discovery = keyed(COMPAT / "reports/discovery.csv")
    status = keyed(COMPAT / "reports/port-status.csv", "source_name")
    if todo.keys() != review.keys():
        raise ValueError(f"Update remaining-review.csv for {sorted(todo.keys() ^ review.keys())}")
    for method, original in todo.items():
        note = review[method]
        for field in ("evidence", "constraint", "detail"):
            if not note[field].strip():
                raise ValueError(f"Missing {field} for {method}")
        for field in ("sqlite", "postgres"):
            if note[field] != original["django_" + field]:
                raise ValueError(f"Stale {field} comparison for {method}")
        if note["upstream"] != original["upstream"]:
            raise ValueError(f"Stale upstream pointer for {method}")
        if method in discovery:
            context = discovery[method]["source_context"]
            group = "GIS" if context == "GIS" else "Discovery"
            if group == "Discovery" and context != note["detail"]:
                raise ValueError(f"Stale source classification for {method}")
        elif note["sqlite"] == note["postgres"] == "skipped":
            group = "Skipped"
        elif note["sqlite"] == note["postgres"] == "passed":
            group = "Runtime"
        else:
            raise ValueError(f"Review database outcomes for {method}")
        if note["category"] != group:
            raise ValueError(f"Stale group for {method}")
        if group == "Discovery" and note["detail"] != "expected failure" and not note["parents"]:
            raise ValueError(f"Check consuming tests for {method}")
        if note["parents"]:
            for name in note["parents"].split(" | "):
                if status.get(name, {}).get("status") != "ported":
                    raise ValueError(f"Missing or unverified parent {name} for {method}")
    return len(todo)


if __name__ == "__main__":
    print(f"Checked source, outcomes and parent links for {verify()} open definitions")
