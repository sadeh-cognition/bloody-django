"""Verify independent Blood extensions against the original optional Django cases."""
import argparse
import csv
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request

import port_status as ports

ROOT = ports.HOME.parent
sys.path.insert(0, str(ROOT / "scripts"))
import replay_skips

PACKAGES = {"images": ("Pillow", "13.0.0"), "yaml": ("PyYAML", "6.0.5"), "jinja": ("Jinja2", "3.1.6"),
            "arrays": ("numpy", "2.6.0"), "annotations": ("Django", "5.2.20"),
            "docviews": ("docutils", "0.23.2"), "hashers": ("argon2-cffi", "25.1.0")}
MODERN = {"arrays", "annotations"}
BCRYPT = "5.1.0"
REASONS = {"images": "pillow", "jinja": "jinja2", "yaml": "yaml",
           "arrays": "numpy", "annotations": "deferred annotations", "docviews": "docutils",
           "hashers": ("bcrypt", "argon2-cffi")}
AUDITS = ports.HOME / "audits"
HISTORY = {
    "py314-42e6c3b": "acb71218a6f98c2abd2c0b0b48202f85ee7175f47bae8c5a95ce3e4d135cd564",
    "skips-42e6c3b": "0c34916986f8433d39aea3bf1462f46b6503461595ccbfef2b275918df44dd34",
    "expanded-42e6c3b": "a353cf27bfa071b2deb645b6a3313c029dc9464e1e3cccd5d93bdfb3c22dea33",
}
SUPPORT = {"yaml": {"serializer_matrix_" + stem + "_tests.blood" for stem in ("schema", "storage", "values")}}
TITLE = re.compile(r'^test "([^"\\]+)"\s*\{')
RESERVED = {"django", "related", "postgres", "pending", "pending-related", *PACKAGES}


def selection(kind, index, sources):
    entries, manifest = {}, set()
    for path, text in sources.items():
        for number, line in enumerate(text.splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            title = TITLE.match(line)
            if not title or not path.name.endswith("_tests.blood") or title[1] in manifest:
                raise ValueError(f"{path}:{number} expected a unique literal test title")
            manifest.add(title[1])
            tag, _, name = title[1].partition(" ")
            if tag not in RESERVED:
                continue
            if tag != kind or name not in index or index[name][0] not in ("pending-related", "related") or name in entries:
                raise ValueError(f"{path}:{number} invalid or already credited label {title[1]}")
            entries[name] = (path.name, number)
    if not entries:
        raise ValueError(f"Empty {kind} selection")
    return entries, sorted("briar." + name for name in manifest)


def history(name):
    path = AUDITS / (name + ".csv")
    if hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != HISTORY[name]:
        raise ValueError(f"Changed reference history {name}")
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def cases_for(kind, entries):
    with (ports.FILES / "django-runtime.csv").open(newline="", encoding="utf-8") as f:
        runtime = list(csv.DictReader(f))
    targets = [dict(method=name, upstream="", django_sqlite="skipped", django_postgres="skipped") for name in entries]
    cases, _ = replay_skips.selected(targets, runtime)
    additional = "py314" if kind in MODERN else "expanded"
    for name in ("skips-42e6c3b", additional + "-42e6c3b"):
        found = set()
        for row in history(name):
            if row["runtime_name"] not in cases:
                continue
            if row["runtime_name"] in found:
                raise ValueError(f"Duplicated history: {row['runtime_name']}")
            found.add(row["runtime_name"])
            if cases[row["runtime_name"]] != row.get("method", row.get("defining_method")):
                raise ValueError(f"Wrong source method for {row['runtime_name']}")
            if name.startswith("skips"):
                reasons = REASONS[kind]
                allowed = (reasons,) if isinstance(reasons, str) else reasons
                if not any(reason in row["reason"].lower() for reason in allowed):
                    raise ValueError(f"Reference belongs to a different extension: {row['method']}")
            elif row.get("replay", row.get("python")) != "passed":
                raise ValueError(f"No historical optional pass: {row['runtime_name']}")
        if found != cases.keys():
            raise ValueError(f"Incomplete optional references for {kind}")
    return cases


def inputs(kind):
    overlay = ROOT / kind
    if any(overlay.glob("package.*")):
        raise ValueError("An extension must use the core package manifest")
    sources = sorted(overlay.glob("*.blood"))
    fixtures = sorted(p for p in (overlay / "fixtures").rglob("*") if p.is_file())
    core = sorted(p for p in ports.FRAMEWORK.glob("*.blood")
                  if not p.name.endswith("_tests.blood") or p.name in SUPPORT.get(kind, set()))
    core.extend(ports.FRAMEWORK / n for n in ("package.lock", "blood-lint.json",
                                             "native/libsodium.so", "native/libbriar_crypto.so"))
    paths = {}
    for folder, files in ((ports.FRAMEWORK, core), (overlay, [*sources, *fixtures])):
        for file in files:
            dest = file.relative_to(folder)
            if file.is_symlink() or not file.resolve().is_relative_to(folder.resolve()) or dest in paths:
                raise ValueError(f"Conflicting or unsafe extension input: {file}")
            paths[dest] = file
    if kind == "hashers":
        paths[Path("package.blood")] = overlay / "manifest/package.blood"
        linker = Path("native/libbriar_passwords.so")
        paths[linker] = overlay / linker
        for path in (paths[Path("package.blood")], paths[linker]):
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"Invalid extension dependency {path}")
    return sources, paths


def prepare(kind, target):
    _, paths = inputs(kind)
    target.mkdir(parents=True, exist_ok=False)
    for dest, path in paths.items():
        (target / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target / dest)


def plan(kind):
    sources, inputs_by_name = inputs(kind)
    entries, manifest = selection(kind, ports.port_index(), {p: p.read_text(encoding="utf-8") for p in sources})
    cases = cases_for(kind, entries)
    digest = hashlib.sha256()
    digest.update(ports.evidence_hash().encode())
    for path in [*inputs_by_name.values(), Path(__file__).resolve(), ports.HOME / "port_status.py",
                 ports.HOME / "runtime_sqlite.py", ports.HOME / "uv.lock", ports.HOME / "pyproject.toml",
                 ROOT / "scripts/replay_skips.py", ROOT / "scripts/replay_settings.py",
                 ports.FILES / "django-runtime.csv", ports.FILES / "django-tests.csv"]:
        raw = path.read_bytes()
        if path.suffix in (".csv", ".blood", ".py", ".toml", ".lock", ".json"):
            raw = raw.replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(raw).digest())
    dependency, pinned = PACKAGES[kind]
    summary = dict(source_sha256=digest.hexdigest(), dependency=dependency, version=pinned,
                   methods=sorted(entries), python_passed=len(cases), cases=cases, native_tests=manifest,
                   release_passed=len(manifest), asan_passed=len(manifest))
    if kind in MODERN:
        summary["python"] = "3.14.2"
    if kind == "hashers":
        summary["bcrypt"] = BCRYPT
    return entries, summary


def report(kind):
    return ports.FILES / (kind + "-ports.json")


def audit():
    groups = {}
    for kind in PACKAGES:
        entries, expected = plan(kind)
        if json.loads(report(kind).read_bytes()) != expected:
            raise ValueError(f"Stale {kind} evidence. Run compatibility/optional_ports.py {kind}")
        groups[kind] = entries
    return groups


def verify_cases(kind, summary, rows, reasons):
    actual = replay_skips.reconcile(summary["cases"], rows, reasons)
    for label, (outcome, _) in actual.items():
        if outcome != "passed":
            raise ValueError(f"{kind}: {label} did not pass in Django")


def verify_native(directory, expected):
    for mode in ports.PRIMARY:
        actual = ports.validate_report(directory / (mode + ".json"), {}, mode)
        if sorted(actual) != expected:
            raise ValueError(f"Incorrect {mode} native extension suite")


def check_fixtures(kind, django):
    _, paths = inputs(kind)
    for dest, path in paths.items():
        if dest.parts[0] == "fixtures":
            rel = dest.relative_to("fixtures")
            original = (django if rel.parts[0] == "django" else django / "tests") / rel
            if original.read_bytes() != path.read_bytes():
                raise ValueError(f"Extension fixture differs from locked Django: {path}")


def run(kind, archive, work, reports):
    dependency, pinned = PACKAGES[kind]
    if version(dependency) != pinned:
        raise ValueError(f"Expected {dependency}=={pinned}")
    if kind in MODERN and sys.version_info[:3] != (3, 14, 2):
        raise ValueError("This overlay requires CPython 3.14.2")
    if kind == "hashers" and version("bcrypt") != BCRYPT:
        raise ValueError(f"Expected bcrypt=={BCRYPT}")
    _, expected = plan(kind)
    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    if not archive:
        sdist = package["sdist"]
        archive = work / "django.tar.gz"
        with urllib.request.urlopen(sdist["url"], timeout=45) as response:
            archive.write_bytes(response.read(sdist["size"] + 1))
    reference = work / "reference"
    reference.mkdir()
    verify_cases(kind, expected, *replay_skips.run(archive, reference, sorted(expected["cases"])))
    check_fixtures(kind, reference / ("django-" + package["version"]))
    reports.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reference / "results.csv", reports / "django.csv")
    workspace = work / "native"
    prepare(kind, workspace)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=workspace, env=env, check=True)
    for mode in ports.PRIMARY:
        path = reports / (mode + ".json")
        with path.open("wb") as stream:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native",
                                     "--" + mode, "--json"], cwd=workspace, env=env, stdout=stream)
        if result.returncode:
            if path.stat().st_size:
                for choice in json.loads(path.read_bytes()).get("choices", []):
                    obs = choice["observation"]
                    if obs["stop"] != "Complete":
                        print(choice["name"], str(obs.get("detail", ""))[:400], file=sys.stderr)
            result.check_returncode()
    verify_native(reports, expected["native_tests"])
    if plan(kind)[1] != expected:
        raise ValueError(f"{kind} inputs changed while testing")
    report(kind).write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{kind}: {expected['python_passed']} Django executions, {len(expected['methods'])} definitions, "
          f"{expected['release_passed']} native tests in each mode")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=PACKAGES)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    parser.add_argument("--prepare", type=Path, help="Stage a new private workspace without running tests")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.kind, args.prepare)
        return
    with tempfile.TemporaryDirectory(prefix="briar-" + args.kind + "-") as directory:
        work = Path(directory)
        run(args.kind, args.archive, work, args.reports or work / "reports")


if __name__ == "__main__":
    main()
