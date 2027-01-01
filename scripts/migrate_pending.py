"""Convert legacy executable placeholders to non-executable review markers.

Dry-run by default. The conversion accepts only the old single-line or
indented test layout. A substantive body must have a standalone regression
before its misleading upstream label can be removed.
"""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "compatibility"))
import port_status as ports


_BODY = re.compile(r'(?P<body>(?:[^\n]*|[ \t]*\n(?:[ \t][^\n]*\n|\n)*))\}[ \t]*$', re.MULTILINE)
OPTIONAL = "optional_integrations_related_tests.blood"
REGRESSIONS = "helper_regressions_tests.blood"
_HEADERS = {
    "// Quarantined labels. These checks do not represent the named Django scenarios.",
    "// Pending upstream cases. Smoke checks here do not count as Django ports.",
    "// Optional integrations, i18n gettext, admin_docs, and browser UI adaptations (521 tests).",
}


def normalized(body):
    return "\n" + "\n".join(line.strip() for line in body.strip().splitlines()) + "\n"


def rewrite(path, source, retained):
    """Match complete bodies only. Never remove a declaration on its name alone."""
    edits = []
    for match, line in ports.records(path, source, migrating=True):
        kind, name = match.groups()
        if match.re is ports.MARKER or kind == "django":
            continue
        placeholder = ports._OBVIOUS_PLACEHOLDER.match(source, match.end())
        if kind == "related" and path.name != OPTIONAL and not placeholder:
            continue
        end = _BODY.match(source, match.end())
        if not end:
            raise ValueError(f"{path}:{line} unsupported test layout for {name}")
        obvious = placeholder and placeholder.end() == end.end()
        if not obvious and normalized(end["body"]) not in retained:
            if kind == "related":
                # A replacement adaptation may already have landed.
                continue
            raise ValueError(f"{path}:{line} preserve or review {name} in {REGRESSIONS} before migration")
        marker = "pending" if kind == "pending" else "pending-related"
        edits.append((match.start(), end.end(), f'// {marker} "{name}"'))
    if not edits:
        return source
    for start, stop, text in reversed(edits):
        source = source[:start] + text + source[stop:]
    for old in _HEADERS:
        source = source.replace(old, "// Pending upstream definitions. These comments are not native tests.")
    # Keep one marker per line, without adding hundreds of blank separators.
    return re.sub(r'(^// pending(?:-related)? "[\w.]+")\n\n(?=// pending(?:-related)? ")', r'\1\n',
                  source, flags=re.MULTILINE)


# File-scoped Blood commands reject sources containing only comments.
# Keep one relevant, independently named helper check in each such file.
_STANDALONE = {
    "admin_batch18_tests.blood": "admin date hierarchy accepts date fields and rejects text",
    "admin_batch19_tests.blood": "admin script validation requires configured settings",
    "auth_batch17_tests.blood": "password salt validation rejects blank salts and separators",
    OPTIONAL: "gettext validates locale spelling and catalog byte prefixes",
}


def retain_checks(sources, updates):
    helper = next((p for p in sources if p.name == REGRESSIONS), None)
    if not helper:
        return
    remaining = sources[helper]
    for path in list(updates):
        title = _STANDALONE.get(path.name)
        if not title or re.search(r"^test ", updates[path], re.MULTILINE):
            continue
        start = remaining.find(f'test "{title}" {{')
        if start < 0:
            raise ValueError(f"Missing retained regression for {path}")
        stop = remaining.index("\n}", start) + 2
        updates[path] = updates[path].rstrip() + "\n\n" + remaining[start:stop] + "\n"
        remaining = remaining[:start] + remaining[stop:].lstrip("\n")
    if remaining != sources[helper]:
        updates[helper] = remaining.rstrip() + "\n"


def plan(sources):
    before = ports.port_index(sources, migrating=True)
    retained = normalized(next((s for p, s in sources.items() if p.name == REGRESSIONS), ""))
    updates = {}
    for path, source in sources.items():
        revised = rewrite(path, source, retained)
        if revised != source:
            updates[path] = revised
    retain_checks(sources, updates)
    after = ports.port_index(sources | updates)
    for name, (kind, path, _) in before.items():
        new, destination, _ = after[name]
        if path != destination or (kind != new and (kind, new) != ("related", "pending-related")):
            raise ValueError(f"Unexpected label change for {name}")
    return updates, Counter(kind for kind, _, _ in after.values())


def apply(sources, updates):
    # Finish validation and staging first. A failed parse or stale input
    # never silently rewrites a file another developer just changed.
    staged = {}
    try:
        for path, source in updates.items():
            raw = path.read_bytes()
            if raw.decode("utf-8").replace("\r\n", "\n") != sources[path]:
                raise ValueError(f"Source changed while preparing {path}")
            ending = "\r\n" if b"\r\n" in raw else "\n"
            with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8",
                                             newline=ending, delete=False) as out:
                staged[path] = Path(out.name)
                out.write(source)
            staged[path].chmod(path.stat().st_mode)
        for path, temp in staged.items():
            if path.read_text(encoding="utf-8") != sources[path]:
                raise ValueError(f"Source changed while preparing {path}")
            os.replace(temp, path)
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Apply the checked conversion")
    args = parser.parse_args()
    ports.inventory_hashes()
    sources = ports.framework_sources()
    updates, counts = plan(sources)
    print(f"{len(updates)} files to update. Resulting index {dict(counts)}")
    if args.write:
        apply(sources, updates)
        ports.port_index()
    elif updates:
        print("Dry run. To apply, run python3 scripts/migrate_pending.py --write")


if __name__ == "__main__":
    main()
