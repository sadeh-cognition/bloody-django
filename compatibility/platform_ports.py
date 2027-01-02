"""Source and report checks for workspaces requiring external test services."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

import optional_ports as opt

ROOT = opt.ROOT
ports = opt.ports


def identify(kind, allowed, dependency_files):
    """Check all declared tests, including non-port controls. No generated titles."""
    expected = []
    entries = {}
    index = ports.port_index()
    sources, inputs = opt.inputs(kind)
    for path in sources:
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            match = opt.TITLE.match(line)
            if not match or not path.name.endswith("_tests.blood") or match[1] in expected:
                raise ValueError(f"{path}:{i} invalid or duplicate title")
            expected.append(match[1])
            tag, _, label = match[1].partition(" ")
            if tag != kind:
                if tag in opt.RESERVED or tag in ("changelist", "mariadb"):
                    raise ValueError(f"{path}:{i} wrong suite")
                continue
            if (label not in allowed or label in entries or
                    index.get(label, ("",))[0] not in ("pending-related", "related")):
                raise ValueError(f"{path}:{i} invalid port label {label}")
            entries[label] = (path.name, i)
    if not entries:
        raise ValueError(f"No ports found in {kind}")
    digest = hashlib.sha256()
    digest.update(ports.evidence_hash().encode())
    dependencies = [*inputs.values(), *dependency_files, Path(__file__).resolve(), Path(opt.__file__).resolve(),
                    ports.HOME / "port_status.py", ports.HOME / "runtime_sqlite.py", ports.HOME / "uv.lock",
                    ports.HOME / "pyproject.toml", ROOT / "scripts/replay_settings.py", ROOT / "scripts/replay_skips.py",
                    ports.FILES / "django-runtime.csv", ports.FILES / "django-tests.csv"]
    for path in sorted(dependencies):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Expected regular file {path}")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return entries, dict(source_sha256=digest.hexdigest(), methods=sorted(entries),
                         native_tests=sorted("briar." + name for name in expected),
                         release_passed=len(expected), asan_passed=len(expected))


def prepare(kind, work):
    native = work / "native"
    opt.prepare(kind, native)
    if kind == "changelist":
        (native / "selenium_driver.py").write_bytes((ROOT / "changelist/selenium_driver.py").read_bytes())
    return native


def check(native, env):
    for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
        subprocess.run(["blood", *flags], cwd=native, env=env, check=True)


def finish(planner, kind, expected, reports):
    opt.verify_native(reports, expected["native_tests"])
    if planner()[1] != expected:
        raise ValueError(f"{kind} source changed during verification")
    opt.report(kind).write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(kind, len(expected["methods"]), "methods and", len(expected["native_tests"]), "native cases in both modes")


def audit(kind, planner):
    entries, expected = planner()
    if json.loads(opt.report(kind).read_bytes()) != expected:
        raise ValueError(f"Stale {kind} report")
    return entries
