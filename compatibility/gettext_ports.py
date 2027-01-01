"""Verify GNU gettext commands against the pinned Django suite in isolated directories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request

import port_status as ports

ROOT = ports.HOME.parent
TOOLS = ROOT / "gettext"
MAIN = TOOLS / "cli/main.blood"
CATALOG = [ports.FRAMEWORK / f"i18n_{n}.blood" for n in ("mo", "plural", "catalog", "languages")]
TEMPLATE = ports.FRAMEWORK / "template_i18n.blood"
REPORT = ports.FILES / "gettext-ports.json"
sys.path.insert(0, str(ROOT / "scripts"))
import replay_skips

SCOPE = ("i18n.test_compilation.", "i18n.test_extraction.")
MERGE = "i18n.tests.TranslationTests.test_multiple_plurals_merge"


def source_hash():
    digest = hashlib.sha256()
    for path in [*sorted(TOOLS.glob("*.blood")), TOOLS / "package.lock", *CATALOG, MAIN, TEMPLATE, Path(__file__),
                 ports.HOME / "port_status.py", ports.HOME / "uv.lock", ports.HOME / "runtime_sqlite.py",
                 ROOT / "scripts/replay_settings.py", ROOT / "scripts/replay_skips.py"]:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def selection(index, sources):
    entries = {}
    manifest = set()
    for path, text in sources.items():
        for number, line in enumerate(text.splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            title = re.match(r'^test "([^"\\]+)"\s*\{', line)
            if not title or not path.name.endswith("_tests.blood") or title[1] in manifest:
                raise ValueError(f"{path}:{number} expected a unique literal test title")
            manifest.add(title[1])
        for match, line in ports.records(path, text):
            kind, name = match.groups()
            if (kind != "django" or name in entries or not (name.startswith(SCOPE) or name == MERGE)
                    or name not in index or index[name][0] != "pending-related"):
                raise ValueError(f"{path}:{line} not an unclaimed gettext method: {name}")
            entries[name] = (kind, path.name, line)
    if not entries:
        raise ValueError("Empty gettext selection")
    return entries, sorted("briar." + name for name in manifest)


def plan():
    return selection(ports.port_index(), {
        path: path.read_text(encoding="utf-8") for path in sorted(TOOLS.glob("*.blood"))
    })


def confirm(entries, results, reasons):
    actual = replay_skips.reconcile({n: n for n in entries}, results, reasons)
    for name, (status, details) in actual.items():
        if status != "passed":
            raise ValueError(f"Django gettext test {name} did not pass: {status} {details}")


def verify_native(directory, entries, manifest):
    for mode in ports.PRIMARY:
        actual = ports.validate_report(directory / f"{mode}.json", entries, mode)
        if sorted(actual) != manifest:
            raise ValueError(f"Incomplete gettext {mode} suite")


def prepare_command(workspace):
    cli = workspace / "cli"
    cli.mkdir()
    for path in workspace.glob("*.blood"):
        if not path.name.endswith("_tests.blood"):
            shutil.copyfile(path, cli / path.name)
    shutil.copyfile(workspace / "package.lock", cli / "package.lock")
    shutil.copyfile(MAIN, cli / "main.blood")
    return cli


def native(workspace, reports, entries, manifest):
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=workspace, env=env, check=True)
    # The command is a separate application. Build it from the same
    # library files and instrument subprocess tests in both modes.
    cli = prepare_command(workspace)
    reports.mkdir(parents=True, exist_ok=True)
    for mode in ports.PRIMARY:
        subprocess.run(["blood", "build", "--frozen", "--" + mode, "briar.main",
                        "-o", str((workspace / "briar-extract").resolve())],
                       cwd=cli, env=env, check=True)
        path = reports / f"{mode}.json"
        with path.open("wb") as stream:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native",
                                     "--" + mode, "--json"], cwd=workspace, env=env, stdout=stream)
        if result.returncode:
            if path.stat().st_size:
                for item in json.loads(path.read_bytes()).get("choices", []):
                    if item["observation"]["stop"] != "Complete":
                        print(item["name"], item["observation"].get("detail", "")[:400], file=sys.stderr)
            result.check_returncode()
    verify_native(reports, entries, manifest)


def summary(digest, entries, manifest):
    return {"source_sha256": digest, "methods": sorted(entries), "python_passed": len(entries),
            "native_tests": manifest, "release_passed": len(manifest), "asan_passed": len(manifest)}


def audit():
    entries, manifest = plan()
    if json.loads(REPORT.read_bytes()) != summary(source_hash(), entries, manifest):
        raise ValueError("Stale gettext report. Run compatibility/gettext_ports.py")
    return {name: record[1:] for name, record in entries.items()}


def prepare(archive, target, package):
    # Use a second extraction. Original Django tests may write under the first tree.
    with archive.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != package["sdist"]["hash"]:
            raise ValueError("Django archive differs from uv.lock")
        stream.seek(0)
        prefix = f'django-{package["version"]}/tests/i18n/'
        with tarfile.open(fileobj=stream, mode="r:gz") as source, tempfile.TemporaryDirectory() as work:
            locale = f'django-{package["version"]}/django/conf/locale/'
            extra = ("de/LC_MESSAGES/django.po", "es/LC_MESSAGES/django.po", "fr/LC_MESSAGES/django.mo")
            allowed = {locale + name for name in extra}
            source.extractall(work, members=(m for m in source if m.name.startswith(prefix)
                                              or m.name in allowed), filter="data")
            target.mkdir(parents=True, exist_ok=False)
            shutil.copytree(Path(work) / prefix, target / "fixtures")
            for name in extra:
                dst = target / "fixtures/defaults" / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(work) / locale / name, dst)
    for path in [*sorted(TOOLS.glob("*.blood")), TOOLS / "package.lock", *CATALOG]:
        if (target / path.name).exists():
            raise ValueError(f"Duplicate source {path.name}")
        shutil.copyfile(path, target / path.name)
    # Share the actual catalog declarations, omitting only the renderer and
    # context extensions, which require a complete template workspace.
    source = TEMPLATE.read_text(encoding="utf-8")
    first = source.index("/// The locale belongs to a request context")
    start = source.index("pub struct LanguageInfo", first)
    end = source.index("priv fn template_language_info(", start)
    with (target / TEMPLATE.name).open("x", encoding="utf-8") as stream:
        stream.write(source[:first] + source[start:end])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact pinned Django sdist")
    parser.add_argument("--reports", type=Path, help="Keep raw native JSON and Django outcomes")
    parser.add_argument("--prepare", type=Path, help="Set up a new workspace without running tests")
    args = parser.parse_args()
    digest = source_hash()
    entries, manifest = plan()
    lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
    package = next(p for p in lock["package"] if p["name"] == "django")
    with tempfile.TemporaryDirectory(prefix="briar-gettext-") as work:
        root = Path(work)
        archive = args.archive
        if not archive:
            archive = root / "django.tar.gz"
            sdist = package["sdist"]
            with urllib.request.urlopen(sdist["url"], timeout=45) as response:
                archive.write_bytes(response.read(sdist["size"] + 1))
        workspace = args.prepare or root / "native"
        prepare(archive, workspace, package)
        if args.prepare:
            prepare_command(workspace)
            return
        for program in ("msgfmt", "xgettext", "msgmerge", "msguniq", "msgattrib"):
            subprocess.run([program, "--version"], check=True, stdout=subprocess.DEVNULL)
        reference = root / "reference"
        reference.mkdir()
        results, reasons = replay_skips.run(archive, reference, sorted(entries))
        confirm(entries, results, reasons)
        reports = args.reports or root / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(reference / "results.csv", reports / "django.csv")
        native(workspace, reports, entries, manifest)
    if source_hash() != digest:
        raise ValueError("Sources changed during gettext verification")
    REPORT.write_text(json.dumps(summary(digest, entries, manifest), indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(f"gettext passed {len(entries)} original Django cases and {len(manifest)} tests in each native mode.")


if __name__ == "__main__":
    main()
