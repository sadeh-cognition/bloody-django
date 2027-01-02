"""Replay the admin display negative controls in a disposable copy. Python 3.11+, Linux."""
import argparse
import csv
from datetime import datetime, timezone
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SUITE = "admin_observe_display_tests.blood"
EXPECTED = {
    SUITE: "bc5016f603518468a9c02aad6f8391480d0557aff0f543af3c67e3df3d370ee7",
    "admin_display_pages_tests.blood": "4f392d8ae7c69e8c69d4c6b17f467ce5b5f6994dcf6b3aaec02b97903b83c084",
    "admin_display_dispatch.blood": "5fe23a73454d52e3a92f4a67b0773c1ed4bde5f227364e0e155838f2b508782c",
    "admin_display_fields.blood": "9d270f6d6e148fcae8a69326e96eb305f3e9009a5b5186faf1aaeaf3a0cd1ac2",
    "admin_display_pages.blood": "ff12c74d30bcdd9cedd9a8f42394be40e572e5cf37ca3cd14e765c0d6e45a893",
    "admin_view_review_layout.blood": "55705848f4595662fb684381d33c024cdc63b7f82151974059cd916bfeea6370",
    "admin_view_review_read.blood": "87950e57f7cb24eaea7f466e4754a37cd0a52176bc7b6e31f8c9d91a34c1585e",
    "client_markup_assert.blood": "8dfc2715e21079106451d8fbd5cdf33535bda13f4deebf5f0862a44468fad69b",
    "template_render.blood": "41cb262eb82f558c161b08993b77e39176dae8d666bcd068bda20fc2e3ba1642",
}
NOTICE = "django admin_views.tests.AdminViewPermissionsTest.test_post_save_message_no_forbidden_links_visible"
# Only application code changes. The same ten tests must run in
# each phase, including the independent missing-variable regression.
CASES = (
    ("baseline", SUITE, "", "", ()),
    ("subtitle", "admin_view_review_layout.blood", '    data.set("subtitle",ctx.subtitle)\n', "", (
        "admin template debug captures unresolved expressions in the rendered sidebar",
        "django admin_views.test_nav_sidebar.AdminSidebarTests.test_included_app_list_template_context_fully_set",
        "django admin_views.tests.AdminViewBasicTest.test_render_delete_selected_confirmation_no_subtitle",
        "django admin_views.tests.AdminViewBasicTest.test_render_views_no_subtitle",
    )),
    ("readonly", "admin_view_review_read.blood",
     "        if !portal_object_change(entry,ctx,route.object_id) { item.perms.change = false }\n", "", (
         "django admin_views.tests.AdminViewPermissionsTest.test_change_view_without_object_change_permission",
     )),
    ("initial", "admin_display_fields.blood",
     "if cfg.initial_data.is_some() { custom.get(field.name) }",
     "if cfg.initial_data.is_some() { req.query.get(field.name) ?? custom.get(field.name) }", (
         "django admin_views.tests.AdminViewFormUrlTest.test_initial_data_can_be_overridden",
     )),
    ("notice", "admin_display_dispatch.blood",
     "    chain.saved = previous.context.saved.clone()\n", "    chain.saved = .None\n", (NOTICE,)),
    ("notice_link", "admin_display_pages.blood",
     "let can_open = current.perms.view && !current.admin_url.is_empty()",
     "let can_open = current.perms.view && current.admin_url.is_empty()", (NOTICE,)),
    ("restored", SUITE, "", "", ()),
)
# The suite digest fixes these line numbers. Blood reports assertions
# inside observe_clean as traps and in-test assertions as failures.
ASSERTIONS = {"subtitle": 18, "readonly": 151, "initial": 124, "notice_link": 212}
COMMAND = ["blood", "test", "--frozen", "--engine", "native", SUITE, "--json"]
ENV = {"BLOOD_JOBS": "2", "BLOOD_NO_VERDICT_CACHE": "1", "BLOOD_TEST_COHORT": "1"}
COUNTS = ("executed", "passed", "failed", "skipped", "refused", "cached", "omitted")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def verify_inputs(project):
    for name, digest in EXPECTED.items():
        path = project / name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Unexpected source for {name}")
    names = re.findall(r'^test "([^"\\]+)" \{', (project / SUITE).read_text(encoding="utf-8"), re.M)
    if len(set(names)) != 10 or len(names) != 10:
        raise RuntimeError(f"Review the test inventory in {SUITE}.")
    for case, name, before, after, failures in CASES:
        if not before:
            continue
        if (name.endswith("_tests.blood") or name not in EXPECTED or not failures
                or not set(failures).issubset(names) or before == after
                or (project / name).read_bytes().count(before.encode()) != 1):
            raise RuntimeError(f"Review the {case} mutation in {name}.")
    return {"briar." + name for name in names}


def verify_report(report, names, expected, code, phase):
    seen = set()
    failed = set()
    for entry in report["choices"]:
        name = entry["name"]
        obs = entry["observation"]
        if name not in names or name in seen or obs["ran"] != 1 or obs["engine"] != "native":
            raise RuntimeError(f"Missing, duplicate or non-native observation for {name}")
        seen.add(name)
        if obs["stop"] == "Complete":
            continue
        detail = obs.get("detail", "")
        if phase == "notice":
            # The pinned test calls assert_in_html once. It is the only
            # call in this method able to propagate the typed ClientIssue.
            # Blood 0.0.26 reports the error type without its inner text.
            valid = name == "briar." + NOTICE and detail.strip() == (
                f"blood failure: test {name} returned error briar.ClientIssue (tag 5), propagated by '?' or 'fail'"
            )
        else:
            line = ASSERTIONS.get(phase)
            if name == "briar.admin template debug captures unresolved expressions in the rendered sidebar":
                line = 43
            valid = (line is not None
                     and detail.startswith(("blood failure: assert failed in ", "blood trap: assertion_failed in "))
                     and re.search(rf"{re.escape(SUITE)}:{line}\b", detail.splitlines()[0]))
        if obs["stop"] != "Failed" or not valid:
            raise RuntimeError(f"Unexpected failure in {name}, inspect its raw report.")
        failed.add(name)
    if seen != names or failed != expected:
        raise RuntimeError(f"Unexpected missing tests {names - seen} or failures {failed}")
    if code != int(bool(expected)) or report["exit_code"] != code or report["ok"] != (code == 0):
        raise RuntimeError("Unexpected native test status.")
    if tuple(report[k] for k in COUNTS) != (len(names), len(names) - len(expected), len(expected), 0, 0, 0, 0):
        raise RuntimeError("Expected complete uncached observations.")


def execute(project, evidence):
    names = verify_inputs(project)
    env = {**os.environ, **ENV}
    versions = subprocess.check_output(["blood", "--version"], text=True)
    shell = " ".join(f"{key}={value}" for key, value in ENV.items())
    (evidence / "commands.txt").write_text(f"{shell} {' '.join(COMMAND)}\n{versions}", encoding="utf-8")
    (evidence / "inputs.sha256").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in sorted(EXPECTED.items())), encoding="utf-8")
    with (evidence / "status.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["phase", "utc_start", "utc_end", "source", "sha256", "exit", *COUNTS, "expected_failures"])
        for phase, name, before, after, failures in CASES:
            verify_inputs(project)
            path = project / name
            original = path.read_bytes()
            try:
                if before:
                    changed = original.replace(before.encode(), after.encode())
                    patch = unified_diff(original.decode().splitlines(True), changed.decode().splitlines(True),
                                         "a/framework/" + name, "b/framework/" + name)
                    (evidence / f"{phase}.patch").write_text("".join(patch), encoding="utf-8")
                    path.write_bytes(changed)
                digest = sha256(path.read_bytes()).hexdigest()
                start = now()
                result_path = evidence / f"{phase}.json"
                with result_path.open("xb") as output:
                    run = subprocess.run(COMMAND, cwd=project, stdout=output, env=env, timeout=420)
                end = now()
                report = json.loads(result_path.read_bytes())
                writer.writerow([phase, start, end, name, digest, run.returncode,
                                 *(report.get(k) for k in COUNTS), " | ".join(failures)])
                stream.flush()
                verify_report(report, names, {"briar." + n for n in failures}, run.returncode, phase)
                print(phase, report["passed"], "passed,", report["failed"], "expected failures", flush=True)
            finally:
                if before:
                    path.write_bytes(original)
                verify_inputs(project)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("evidence", type=Path, help="New folder outside the framework source tree")
    args = parser.parse_args()
    source = args.framework.resolve(strict=True)
    evidence = args.evidence.resolve()
    if evidence.is_relative_to(source):
        parser.error("Choose a separate evidence directory.")
    verify_inputs(source)
    evidence.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix="briar-display-control-") as work:
            project = Path(work) / "framework"
            shutil.copytree(source, project, symlinks=True, ignore=shutil.ignore_patterns(".blood", "__pycache__"))
            execute(project, evidence)
    finally:
        verify_inputs(source)


if __name__ == "__main__":
    main()
