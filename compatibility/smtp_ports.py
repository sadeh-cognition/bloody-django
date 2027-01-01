"""Pair local SMTP adaptations with the original Django loopback server tests.

From compatibility, run
    uv run --locked --with aiosmtpd==1.4.6 python smtp_ports.py --reports DIR
The optional overlay uses the core production sources and exposes the locked TLS packages directly.
The original suite supplies its own server on 127.0.0.1 and ephemeral ports.
"""
import argparse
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
TOOLS = ROOT / "smtp"
REPORT = ports.FILES / "smtp-ports.json"
AIOSMTPD = "1.4.6"
SCOPE = ("mail.tests.SMTPBackendTests.", "mail.tests.SMTPBackendStoppedServerTests.")
sys.path.insert(0, str(ROOT / "scripts"))
import replay_skips


def overlay():
    if any(TOOLS.glob("package.*")):
        raise ValueError("The SMTP overlay must use the framework package")
    return sorted(TOOLS.glob("*.blood"))


def source_hash():
    # Include the core tests as well. They carry the pending-related ownership
    # markers checked by plan(), even though we don't compile those tests here.
    paths = [*overlay(), TOOLS / "manifest/package.blood", TOOLS / "manifest/package.lock", *sorted(ports.FRAMEWORK.glob("*.blood")),
             ports.FRAMEWORK / "package.lock", ports.FRAMEWORK / "native/libsodium.so", ports.FRAMEWORK / "native/libbriar_crypto.so",
             ports.FRAMEWORK / "blood-lint.json",
             Path(__file__).resolve(), ports.HOME / "port_status.py", ports.HOME / "runtime_sqlite.py",
             ports.HOME / "uv.lock", ports.HOME / "pyproject.toml", ROOT / "scripts/replay_skips.py",
             ROOT / "scripts/replay_settings.py", ports.FILES / "django-runtime.csv",
             ports.FILES / "django-tests.csv"]
    digest = hashlib.sha256()
    for path in paths:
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
            if not title or not path.match("smtp*_tests.blood") or title[1] in manifest:
                raise ValueError(f"{path}:{number} expected a unique literal SMTP test title")
            manifest.add(title[1])
        for match, line in ports.records(path, text):
            kind, name = match.groups()
            if (kind != "django" or name in entries or not name.startswith(SCOPE)
                    or name not in index or index[name][0] != "pending-related"):
                raise ValueError(f"{path}:{line} not an unclaimed SMTP method: {name}")
            entries[name] = (kind, path.name, line)
    if not entries:
        raise ValueError("Empty SMTP selection")
    return entries, sorted("briar." + name for name in manifest)


def plan():
    return selection(ports.port_index(), {p: p.read_text(encoding="utf-8") for p in overlay()})


def confirm(entries, results, reasons):
    # The SMTP classes also inherit BaseEmailBackendTests. Require these
    # replays to be defined by the SMTP classes themselves, not a parent.
    actual = replay_skips.reconcile({n: n for n in entries}, results, reasons)
    for name, (status, details) in actual.items():
        if status != "passed":
            raise ValueError(f"Django SMTP test {name} did not pass: {status} {details}")


def verify_native(directory, entries, manifest):
    for mode in ports.PRIMARY:
        actual = ports.validate_report(directory / f"{mode}.json", entries, mode)
        if sorted(actual) != manifest:
            raise ValueError(f"Incomplete SMTP {mode} suite")


def check_manifest():
    # Keep compiler versions, package identities, hashes and capabilities
    # identical to the framework. Only promote the existing TLS dependencies.
    manifest = TOOLS / "manifest"
    core = (ports.FRAMEWORK / "package.blood").read_text()
    expected = core
    for name in ("tls", "tls.io"):
        caps = ".Fs" if name == "tls" else ".Fs, .Net"
        grant = f'        Grant {{ via: ["http", "{name}"], caps: [{caps}] }},\n'
        if expected.count(grant) != 1:
            raise ValueError(f"Unexpected core capability grant for {name}")
        expected = expected.replace(grant, "")
    expected = expected.replace("    deps: [\n", """    deps: [
        Dep { name: "tls", source: .Blood, caps: [.Fs] },
        Dep { name: "tls.io", source: .Blood, caps: [.Fs,.Net] },
""")
    if (manifest / "package.blood").read_text() != expected:
        raise ValueError("Unexpected change to the SMTP package capabilities")
    # Direct dependencies acquire the same source tag as http during the
    # offline lock operation. No other dependency change is permitted.
    lock = (ports.FRAMEWORK / "package.lock").read_text()
    tag = re.search(r'^      ref: "refs/tags/[^"]+"$', lock, re.M)
    if not tag:
        raise ValueError("Missing Blood tag")
    for name in ("tls", "tls.io"):
        block = '      name: "' + name + '"\n'
        if lock.count(block) != 1:
            raise ValueError(f"Missing locked dependency {name}")
        start = lock.index(block)
        insert = lock.index("      commit: ", start)
        lock = lock[:insert] + tag[0] + "\n" + lock[insert:]
    if (manifest / "package.lock").read_text() != lock:
        raise ValueError("Unexpected change to the locked SMTP dependencies")


def prepare(target):
    # Filter by source file rather than passing a selector to blood test.
    # This preserves full workspace verdicts for validate_report(), with no
    # changed core test definitions or partial runs credited as complete.
    check_manifest()
    sources = overlay()
    for path in sources:
        if (ports.FRAMEWORK / path.name).exists():
            raise ValueError(f"SMTP source shadows framework file {path.name}")
    target.mkdir(parents=True, exist_ok=False)
    for path in sorted(ports.FRAMEWORK.glob("*.blood")):
        if path.name != "package.blood" and not path.name.endswith("_tests.blood"):
            shutil.copyfile(path, target / path.name)
    for name in ("package.blood", "package.lock"):
        shutil.copyfile(TOOLS / "manifest" / name, target / name)
    # Apply the same exported-library policy as the primary framework.
    shutil.copyfile(ports.FRAMEWORK / "blood-lint.json", target / "blood-lint.json")
    (target / "native").mkdir()
    for path in ("native/libsodium.so", "native/libbriar_crypto.so"):
        shutil.copyfile(ports.FRAMEWORK / path, target / path)
    for path in sources:
        shutil.copyfile(path, target / path.name)


def native(workspace, reports, entries, manifest):
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=workspace, env=env, check=True)
    reports.mkdir(parents=True, exist_ok=True)
    for mode in ports.PRIMARY:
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
    return {"source_sha256": digest, "aiosmtpd": AIOSMTPD,
            "methods": sorted(entries), "python_passed": len(entries),
            "native_tests": manifest, "release_passed": len(manifest), "asan_passed": len(manifest)}


def audit():
    check_manifest()
    entries, manifest = plan()
    if json.loads(REPORT.read_bytes()) != summary(source_hash(), entries, manifest):
        raise ValueError("Stale SMTP report. Run compatibility/smtp_ports.py")
    return {name: record[1:] for name, record in entries.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact pinned Django sdist")
    parser.add_argument("--reports", type=Path, help="Keep raw native JSON and Django outcomes")
    parser.add_argument("--prepare", type=Path, help="Set up a new workspace without running tests")
    args = parser.parse_args()
    digest = source_hash()
    entries, manifest = plan()
    if args.prepare:
        prepare(args.prepare)
        return
    if version("aiosmtpd") != AIOSMTPD:
        raise ValueError(f"Use aiosmtpd=={AIOSMTPD}")
    with tempfile.TemporaryDirectory(prefix="briar-smtp-") as directory:
        root = Path(directory)
        archive = args.archive
        if not archive:
            lock = tomllib.loads((ports.HOME / "uv.lock").read_text(encoding="utf-8"))
            sdist = next(p["sdist"] for p in lock["package"] if p["name"] == "django")
            archive = root / "django.tar.gz"
            with urllib.request.urlopen(sdist["url"], timeout=45) as response:
                archive.write_bytes(response.read(sdist["size"] + 1))
        reference = root / "reference"
        reference.mkdir()
        confirm(entries, *replay_skips.run(archive, reference, sorted(entries)))
        reports = args.reports or root / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(reference / "results.csv", reports / "django.csv")
        workspace = root / "native"
        prepare(workspace)
        native(workspace, reports, entries, manifest)
    if source_hash() != digest:
        raise ValueError("Sources changed during SMTP verification")
    REPORT.write_text(json.dumps(summary(digest, entries, manifest), indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(f"SMTP passed {len(entries)} original Django cases and {len(manifest)} tests in each native mode.")


if __name__ == "__main__":
    main()
