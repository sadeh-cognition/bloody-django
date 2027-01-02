"""Re-run the user editor controls in a disposable copy. Python 3.11+, Linux."""
import argparse
import csv
from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

EXPECTED = {
    "admin_user_port.blood": "f0dee2065f28b627c3fd9aed4e05fda8c0e670a64cde4131fe6e125e3e665ede",
    "admin_user_port_write.blood": "26b172393192c4a1ba466216e0331ff66d41ab7df696c7a7e41b61a927659380",
    "admin_user_port_read.blood": "e4b94c80d08b0526b37ed769b866b110f9926104d1ff46e598575b2980bb56df",
    "admin_user_port_tests.blood": "978e81240267d4aa2ac9563a5fc089565233b87b39b389ee8fcff29d857f8b83",
}
WRITE = "admin_user_port_write.blood"
READ = "admin_user_port_read.blood"
CASES = (
    ("baseline", WRITE, "", "", []),
    ("notice", WRITE, "            if !set_session_data(mut tx,session,std.json.encode(data))? { fail AuthFormError.NotAuthorized }\n", "",
     ["django admin_views.tests.UserAdminTest.test_save_continue_editing_button"]),
    ("errors", WRITE, "        result.errors = form.error_data()\n", "",
     ["django admin_views.tests.UserAdminTest.test_password_mismatch",
      "user admin honors default policy and rejects inconsistent or unauthorized writes"]),
    ("assigned", READ, '    let granted = conn.query(mut db,select,db_text_args(["$id"]))?\n',
     "    let granted: Vec<Vec<str>> = []\n",
     ["django admin_views.tests.UserAdminTest.test_user_permission_performance",
      "django admin_views.tests.GroupAdminTest.test_group_permission_performance",
      "user admin assigned groups and grants render as selected without extra queries"]),
    ("owner", WRITE, "        if !internal { fail AuthFormError.Invalid }\n","        if !internal { continue }\n",
     ["user admin vetoes unregistered cascade before deleting then accepts an explicit unrouted model",
      "user admin follows ownership cascades and permits database SET NULL"]),
    ("rename", WRITE, "COLLATE NOCASE AND id<>? LIMIT 1", "COLLATE NOCASE AND ?>0 LIMIT 1",
     ["user admin permits case-only rename and rejects a different case-insensitive owner"]),
    ("restored", WRITE, "", "", []),
)


def verify(project):
    for name, digest in EXPECTED.items():
        path = project / name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Unexpected source for {name}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def execute(project, evidence):
    command = ["blood", "test", "--frozen", "--engine", "native", "admin_user_port_tests.blood"]
    env = dict(os.environ, BLOOD_JOBS="2", BLOOD_NO_VERDICT_CACHE="1")
    (evidence / "commands.txt").write_text(
        "BLOOD_JOBS=2 BLOOD_NO_VERDICT_CACHE=1 " + " ".join(command) + "\n"
        + subprocess.check_output(["blood", "--version"], text=True), encoding="utf-8")
    (evidence / "inputs.sha256").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in sorted(EXPECTED.items())), encoding="utf-8")
    with (evidence / "status.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["phase", "utc_start", "utc_end", "source", "sha256", "exit", "executed", "passed", "failed", "skipped", "refused"])
        for phase, name, before, after, failures in CASES:
            verify(project)
            path = project / name
            original = path.read_text(encoding="utf-8")
            if before:
                if original.count(before) != 1:
                    raise RuntimeError("The mutation requires one unique line.")
                changed = original.replace(before, after)
                patch = unified_diff(original.splitlines(True), changed.splitlines(True),
                                     "a/framework/" + name, "b/framework/" + name)
                (evidence / f"{phase}.patch").write_text("".join(patch), encoding="utf-8")
                path.write_text(changed, encoding="utf-8")
            try:
                digest = sha256(path.read_bytes()).hexdigest()
                start = now()
                result = subprocess.run(command, cwd=project, env=env, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, timeout=360)
                stop = now()
                (evidence / f"{phase}.log").write_text(result.stdout, encoding="utf-8")
                counts = re.search(r"executed=(\d+) passed=(\d+) failed=(\d+) skipped=(\d+) refused=(\d+)", result.stdout)
                if counts is None:
                    raise RuntimeError(f"Missing test totals for {phase}")
                totals = tuple(map(int, counts.groups()))
                writer.writerow([phase, start, stop, name, digest, result.returncode, *totals])
                fh.flush()
                actual = re.findall(r"^briar\.(.*?) \(depth .*?\) native\n  fail ", result.stdout, re.M)
                print(phase, result.returncode, totals, actual, flush=True)
                if (result.returncode != int(bool(failures)) or sorted(actual) != sorted(failures)
                        or totals != (19, 19 - len(failures), len(failures), 0, 0)):
                    raise RuntimeError(f"Unexpected test results for {phase}")
            finally:
                if before:
                    path.write_text(original, encoding="utf-8")
                verify(project)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("evidence", type=Path, help="A new directory outside the source tree")
    args = parser.parse_args()
    source = args.framework.resolve(strict=True)
    target = args.evidence.resolve()
    if target.is_relative_to(source):
        parser.error("Choose a separate evidence folder.")
    verify(source)
    target.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="briar-user-control-") as work:
        project = Path(work) / "framework"
        shutil.copytree(source, project, symlinks=True, ignore=shutil.ignore_patterns(".blood", "__pycache__"))
        execute(project, target)
    verify(source)
