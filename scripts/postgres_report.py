"""Cross-check backend-specific results and derive the cross-backend open list."""
import argparse
from collections import Counter
import csv
import io

import outstanding
from port_report import ports, audit as audit_primary
import cli_ports
import optional_ports
import changelist_ports
import mariadb_ports
import redis_ports
import memcached_ports
import gdal39_ports
import geomysql_ports
import postgis_ports
import thirdparty_ports
import oracle_ports
import georuntime_ports
import tracing_ports
import winpaths_ports
import mysql80_ports
import maria105_ports
import oldsqlite_ports
import watchman_ports
import zoned_ports
import doc_ports
import gettext_ports
import gis_ports
import postgres_ports
import smtp_ports
import replacement_report
import repeated_bodies


SERVICES = {"changelist": changelist_ports, "mariadb": mariadb_ports, "redis": redis_ports,
            "memcached": memcached_ports, "watchman": watchman_ports, "zoned": zoned_ports,
            "oldsqlite": oldsqlite_ports, "gdal39": gdal39_ports, "winpaths": winpaths_ports,
            "maria105": maria105_ports, "mysql80": mysql80_ports, "geomysql": geomysql_ports,
            "tracing": tracing_ports, "georuntime": georuntime_ports, "oracle": oracle_ports, "thirdparty": thirdparty_ports, "postgis": postgis_ports}
TIMEZONE_CASES = {"timezones.tests.ForcedTimeZoneDatabaseTests.test_" + action + "_datetime"
                  for action in ("read", "write")}


def extensions_audit():
    return {**optional_ports.audit(), **{name: module.audit() for name, module in SERVICES.items()}}


def combine(open_text, postgres, gis=None, translations=None, docs=None, smtp=None, cli=None, extensions=None):
    gis = gis or {}
    translations = translations or {}
    docs = docs or {}
    smtp = smtp or {}
    cli = cli or {}
    extensions = extensions or {}
    if set(extensions) - optional_ports.PACKAGES.keys() - SERVICES.keys():
        raise ValueError("Unknown optional extension")
    groups = (postgres, gis, translations, docs, smtp, cli, *extensions.values())
    optional_names = set().union(*extensions.values())
    decorated = zoned_ports.labels()
    if not set(extensions.get("zoned", {})) <= decorated:
        raise ValueError("Unexpected decorated case")
    if not set(extensions.get("oldsqlite", {})) <= set(oldsqlite_ports.labels()):
        raise ValueError("Unexpected SQLite 3.34 case")
    if not set(extensions.get("gdal39", {})) <= set(gdal39_ports.labels()):
        raise ValueError("Unexpected GDAL version-specific case")
    if not set(extensions.get("geomysql", {})) <= set(geomysql_ports.labels()):
        raise ValueError("Unexpected spatial MySQL case")
    if not set(extensions.get("georuntime", {})) <= georuntime_ports.CASES:
        raise ValueError("Unexpected GIS runtime case")
    if not set(extensions.get("thirdparty", {})) <= thirdparty_ports.labels():
        raise ValueError("Unexpected third-party backend case")
    oracle = set(oracle_ports.labels())
    if not set(extensions.get("oracle", {})) <= oracle:
        raise ValueError("Unexpected Oracle case")
    tracing = set(tracing_ports.CASES.values())
    if not set(extensions.get("tracing", {})) <= tracing:
        raise ValueError("Unexpected tracing case")
    spatial_pg = set(postgis_ports.labels())
    if not set(extensions.get("postgis", {})) <= spatial_pg:
        raise ValueError("Unexpected spatial PostgreSQL case")
    if not set(extensions.get("winpaths", {})) <= set(winpaths_ports.labels()):
        raise ValueError("Unexpected Windows case")
    for kind, module in (("mysql80", mysql80_ports), ("maria105", maria105_ports)):
        if not set(extensions.get(kind, {})) <= set(module.labels()):
            raise ValueError(f"Unexpected case for {kind}")
    all_labels = set().union(*groups)
    if len(all_labels) != sum(map(len, groups)):
        raise ValueError("Duplicate method across adapters")
    source = csv.DictReader(io.StringIO(open_text))
    if not source.fieldnames or "method" not in source.fieldnames:
        raise ValueError("Invalid baseline columns")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, source.fieldnames, lineterminator="\n")
    writer.writeheader()
    covered = set()
    seen = set()
    counts = Counter()
    for row in source:
        name = row["method"]
        if name in seen:
            raise ValueError(f"Duplicate unresolved method {name}")
        seen.add(name)
        if name in postgres:
            if name in postgres_ports.LEGACY_CASES:
                if row["django_sqlite"] != "skipped" or row["django_postgres"] != "skipped":
                    raise ValueError(f"Unexpected psycopg2 baseline: {name}")
            elif row["django_sqlite"] == "passed" or row["django_postgres"] != "passed":
                raise ValueError(f"Not a PostgreSQL-only passing original: {name}")
            covered.add(name)
            continue
        if name in optional_names:
            expected = "skipped"
            if name in georuntime_ports.CASES:
                if name not in extensions.get("georuntime", {}) or row["status"] != "unreviewed":
                    raise ValueError(f"Incorrect GIS runtime adapter: {name}")
                expected = "unobserved"
            if name in thirdparty_ports.labels():
                if name not in extensions.get("thirdparty", {}) or row["status"] != "unreviewed":
                    raise ValueError(f"Incorrect third-party database adapter: {name}")
            if name in oracle:
                if name not in extensions.get("oracle", {}) or row["status"] != "unreviewed":
                    raise ValueError(f"Incorrect Oracle adapter: {name}")
                if name.startswith("gis_tests."):
                    expected = "unobserved"
            if name in tracing:
                if name not in extensions.get("tracing", {}) or row["status"] != "unreviewed":
                    raise ValueError(f"Incorrect tracing adapter: {name}")
                expected = "passed"
            if name in decorated:
                if name not in extensions.get("zoned", {}):
                    raise ValueError(f"Incorrect class factory adapter: {name}")
                expected = "unobserved"
            if name in gdal39_ports.labels():
                if name not in extensions.get("gdal39", {}):
                    raise ValueError(f"Incorrect GDAL adapter: {name}")
                expected = "unobserved"
            if name in geomysql_ports.labels():
                if name not in extensions.get("geomysql", {}):
                    raise ValueError(f"Incorrect GeoDjango MySQL adapter: {name}")
                expected = "unobserved"
            if name in spatial_pg:
                if name not in extensions.get("postgis", {}):
                    raise ValueError(f"Incorrect PostGIS adapter: {name}")
                expected = "unobserved"
            if name in TIMEZONE_CASES:
                if name not in extensions.get("mariadb", {}):
                    raise ValueError(f"Incorrect time zone adapter: {name}")
                expected = "unobserved"
            if (row["django_sqlite"] != expected or row["django_postgres"] != expected
                    or row["status"] not in ("unreviewed", "partial")):
                raise ValueError(f"Not an optional original: {name}")
            covered.add(name)
            continue
        if name in cli:
            if (name not in cli_ports.FILES or row["django_sqlite"] != "skipped"
                    or row["django_postgres"] != "skipped" or row["status"] != "partial"):
                raise ValueError(f"Not a paired CLI method: {name}")
            covered.add(name)
            continue
        if name in docs:
            if (not name.startswith("admin_docs.") or row["django_sqlite"] != "skipped"
                    or row["django_postgres"] != "skipped" or row["status"] != "partial"):
                raise ValueError(f"Not a paired documentation method: {name}")
            covered.add(name)
            continue
        if name in smtp:
            if (not name.startswith(smtp_ports.SCOPE) or row["django_sqlite"] != "skipped"
                    or row["django_postgres"] != "skipped" or row["status"] != "unreviewed"):
                raise ValueError(f"Not an isolated SMTP original: {name}")
            covered.add(name)
            continue
        if name in translations:
            if (not name.startswith(gettext_ports.SCOPE) and name != gettext_ports.MERGE
                    or row["django_sqlite"] != "skipped" or row["django_postgres"] != "skipped"):
                raise ValueError(f"Not an isolated gettext original: {name}")
            covered.add(name)
            continue
        if name in gis:
            if not name.startswith("gis_tests.") or "passed" in (row["django_sqlite"], row["django_postgres"]):
                raise ValueError(f"Not an isolated GIS original: {name}")
            covered.add(name)
            continue
        writer.writerow(row)
        counts["open"] += 1
        counts["applicable"] += int("passed" in (row["django_sqlite"], row["django_postgres"]))
    if covered != all_labels:
        raise ValueError("Adapter labels absent from the open baseline")
    return output.getvalue(), counts


def verify(write=False):
    primary = audit_primary()
    areas, baseline, _ = outstanding.current()
    if primary != areas or baseline != (ports.FILES / "outstanding.csv").read_text(encoding="utf-8"):
        raise ValueError("Outdated baseline. Rebuild the method reports")
    labels = postgres_ports.audit()
    gis = gis_ports.audit()
    translations = gettext_ports.audit()
    docs = doc_ports.audit()
    smtp = smtp_ports.audit()
    cli = cli_ports.audit()
    extensions = extensions_audit()
    extra_count = sum(map(len, extensions.values()))
    combined, counts = combine(baseline, labels, gis, translations, docs, smtp, cli, extensions)
    dest = ports.FILES / "combined-outstanding.csv"
    if write:
        dest.write_text(combined, encoding="utf-8", newline="")
    elif dest.read_text(encoding="utf-8") != combined:
        raise ValueError("Stale combined list. Run python3 scripts/postgres_report.py --write")
    replacement_report.verify(ports.FILES, labels, combined, write, gis, translations, docs, smtp, cli, extensions)
    totals = sum(primary.values(), Counter())
    direct = totals["ported"] + len(labels) + len(gis) + len(translations) + len(docs) + len(smtp) + len(cli) + extra_count
    if direct + counts["open"] != sum(totals.values()):
        raise ValueError("Combined port accounting mismatch")
    print(f"{direct:,} named adaptations, including {len(labels):,} PostgreSQL-only, {len(gis):,} GIS, {len(translations):,} gettext, {len(docs):,} admin documentation, {len(smtp):,} SMTP, {len(cli):,} CLI and {extra_count:,} additional optional cases. "
          f"{counts['open']:,} unresolved, of which {counts['applicable']:,} passed in the original SQLite or PostgreSQL inventories.")
    repeated = repeated_bodies.verify(ports.FILES, labels, gis, write, translations, docs, smtp, cli, extensions)
    print(f"{repeated:,} named methods share test bodies. Review compatibility/reports/repeated-bodies.csv")
    return counts["open"] + repeated


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    if verify(write=args.write) and args.require_complete:
        raise SystemExit("Incomplete Django coverage. Check combined-outstanding.csv and repeated-bodies.csv")
