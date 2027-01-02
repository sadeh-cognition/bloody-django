"""Run Django and both native suites under a disposable Watchman service."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

import mariadb_ports
import platform_ports as platform

DRIVER = platform.ROOT / "watchman/replay.py"


def labels():
    replay = runpy.run_path(str(DRIVER))
    cases = [replay["PREFIX"] + name for name in replay["CASES"]]
    if len(cases) != 13 or len(set(cases)) != 13:
        raise ValueError("Missing or repeated Watchman tests")
    return cases


def plan():
    cases = labels()
    entries, summary = platform.identify("watchman", set(cases), [
        Path(__file__).resolve(), DRIVER, Path(mariadb_ports.__file__).resolve(),
    ])
    if set(entries) != set(cases):
        raise ValueError("Watchman replay and Blood names differ")
    summary.update(python_passed=len(cases), service="4.9.0")
    return entries, summary


def audit():
    return platform.audit("watchman", plan)


def run(archive, debs, work, reports):
    _, expected = plan()
    driver = runpy.run_path(str(DRIVER))
    source = mariadb_ports.django_source(archive, work)
    reports.mkdir(parents=True, exist_ok=False)
    native = platform.prepare("watchman", work)
    platform.check(native, dict(os.environ))
    sysroot, python = driver["dependencies"](work, debs)
    with driver["server"](sysroot, reports) as env:
        driver["originals"](source, reports, env, python, sysroot)
        if (reports / "labels.txt").read_text().splitlines() != labels():
            raise ValueError("Wrong set of Watchman references")
        # The daemon uses an isolated HOME. Keep the same verified Blood
        # dependency cache used by the frozen check outside the fixture.
        env.update(BLOOD_NO_VERDICT_CACHE="1",
                   XDG_CACHE_HOME=os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache"))
        for mode in platform.ports.PRIMARY:
            with (reports / (mode + ".json")).open("wb") as stream:
                subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                               cwd=native, env=env, stdout=stream, check=True)
        cli = driver["cli"]
        roots = cli(env, "watch-list")["roots"]
        if roots != [env["BRIAR_WATCHMAN_ROOT"]]:
            raise ValueError(f"Expected only the isolated project root, got {roots}")
        cli(env, "watch-del", roots[0])
    if json.loads((reports / "final-roots.json").read_bytes()) != []:
        raise ValueError("Watchman service still has a registered root")
    platform.finish(plan, "watchman", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--debs", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-watchman-") as tmp:
        work = Path(tmp)
        run(args.archive, args.debs, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
