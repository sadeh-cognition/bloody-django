"""Run six SQLite ORM negative controls. Linux, Python 3.11+."""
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


# Pin the six selected test files (including their shared helpers) and the
# three mutation targets. Other framework files can evolve independently.
# Record and verify the full input manifest for the duration of this run.
EXPECTED = {
    "relation_review_prefetch.blood": "c5fee05b1e210c40123ed8e47e053c528c83ffc003eec0ffca60ed9cb200083d",
    "relation_review_prefetch_tests.blood": "b78dc317035e7bec78cfe7877d3061a963bfa8b00c89e295b669f4ed0a19f648",
    "relation_review_queries.blood": "d6579419ade13ba851f9ccc26b27f6128af05c6f761b41d69b54b817a42db3b2",
    "relation_review_queries_tests.blood": "8bfcab23737ebdc4d4fe71a2d577a4e8879f39ac1a1c714e03af75e95fe62d5e",
    "relation_review_save_tests.blood": "f17267cc0167f1dad843a8e11c7cabf1598c3a379a4052ded0485326bec911c2",
    "relation_review_session.blood": "148dc10ef9f94044b4ce6a97472cf805ee7323ac0d47918a25c0a0ebff6f46fd",
    "relation_review_session_tests.blood": "5a180d7e31566c35c65a883346a979f908eb85ababcac131095526785c9ba363",
    "relation_review_snapshot_tests.blood": "98c1c7e76bcc80b4f915acbefd5f7fedd3a8705bff27b036949bcae5b1a61806",
    "relation_review_through_tests.blood": "c3a87cde0fb0704c52c0e833712e19191575f60083810674af890d2cb605cbf8",
}

SESSION = "relation_review_session_tests.blood"
PREFETCH = "relation_review_prefetch_tests.blood"
QUERIES = "relation_review_queries_tests.blood"
KNOWN = "django known_related_objects.tests.ExistingRelatedInstancesTests."
RELATED = "django prefetch_related.tests."
TEST_COUNT = 37
CASES = (
    ("baseline", None, "", "", ()),
    # Restrict the manager's related collection to a single object per parent.
    ("manager-limit", "relation_review_prefetch.blood",
     "                    lookups.push(Prefetch.using(lookup.path,manager.base,lookup.to_attr))\n",
     "                    let narrowed = manager.base.clone()\n"
     "                    narrowed.limit(1)\n"
     "                    lookups.push(Prefetch.using(lookup.path,narrowed,lookup.to_attr))\n",
     ((RELATED + "DefaultManagerTests.test_m2m_then_m2m", PREFETCH, 166),)),
    # Forget non-unique known parents contributed by the right side of AND/OR.
    ("known-parents", "relation_review_session.blood",
     "    for (key,owner) in right.parents { combined.parents.push((key.clone(),owner)) }\n",
     "    for (key,owner) in right.parents { if key.unique { combined.parents.push((key.clone(),owner)) } }\n",
     ((KNOWN + "test_queryset_and", SESSION, 69),
      (KNOWN + "test_queryset_or_different_cached_items", SESSION, 86),
      ("OR only reuses matching parents and separately loaded instances have separate identities", SESSION, 130))),
    # Hydrate the joined child, but forget the reverse-cache entry.
    ("joined-cache", "relation_review_session.blood",
     "            let child = relation_track(mut session,DbInstance { state: entry.clone() })\n"
     "            relation_remember(mut session,child,key,parent)\n",
     "            let _ = relation_track(mut session,DbInstance { state: entry.clone() })\n",
     ((KNOWN + "test_reverse_one_to_one_select_related", SESSION, 115),)),
    # Fall back to the original parent despite loading a nested projection.
    ("nested-owner", "relation_review_prefetch.blood",
     "        selected = relation_track(mut session,projected)\n",
     "        let _ = relation_track(mut session,projected)\n",
     ((RELATED + "NestedPrefetchTests.test_nested_prefetch_is_not_overwritten_by_related_object", PREFETCH, 239),)),
    # Reverse manager/QuerySet precedence when both define a method.
    ("manager-priority", "relation_review_queries.blood",
     "    for local in [true,false] {\n", "    for local in [false,true] {\n",
     (("django custom_managers.tests.CustomManagerTests.test_queryset_and_manager", QUERIES, 182),)),
    # Project a hidden alias as if the caller had requested an annotation.
    ("visible-alias", "relation_review_queries.blood",
     "            if hidden { return .Values(base.alias(name,value)?) }\n",
     "            if hidden { return .Values(base.annotate(name,value)?) }\n",
     (("django annotations.tests.AliasTests.test_alias_sql_injection", QUERIES, 72),)),
    ("restored", None, "", "", ()),
)
TOTALS = re.compile(r"executed=(\d+) passed=(\d+) failed=(\d+) skipped=(\d+) refused=(\d+)")
ASSERTION = re.compile(
    r"^briar\.(?P<label>[^\n]+) \(depth [^\n]+\) native\n"
    r"  fail cases=1: blood failure: assert failed in briar:briar\.(?P=label) "
    r"\((?P<file>[^:\n()]+\.blood):(?P<line>\d+)\)$", re.M
)


def digest(path):
    if not path.is_file() or path.is_symlink():
        raise RuntimeError(f"Expected a regular file: {path}")
    return sha256(path.read_bytes()).hexdigest()


def verify(root, expected):
    for name, value in expected.items():
        if digest(root / name) != value:
            raise RuntimeError(f"Unexpected source for {name}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stage(source, project):
    """Use regular copies of the package, production files and focused ORM tests only."""
    project.mkdir()
    (project / "native").mkdir()
    paths = [source / "package.lock", source / "blood-lint.json"]
    paths.extend(source.glob("native/*.so"))
    paths.extend(path for path in source.glob("*.blood")
                 if not path.name.endswith("_tests.blood") or path.name in EXPECTED)
    origins = {str(path.relative_to(source)): digest(path) for path in paths}
    for name in origins:
        shutil.copyfile(source / name, project / name)
    verify(project, EXPECTED)
    verify(project, origins)
    return origins


def check_run(phase, result, failures, totals, actual):
    want = len(failures)
    if (result.returncode != int(bool(want)) or sorted(actual) != sorted(failures)
            or totals != (TEST_COUNT, TEST_COUNT - want, want, 0, 0)):
        raise RuntimeError(f"Unexpected test results for {phase}. See {phase}.log")


def execute(project, evidence, originals):
    tests = sorted(name for name in EXPECTED if name.endswith("_tests.blood"))
    command = ["blood", "test", "--frozen", "--engine", "native", *tests]
    settings = dict(BLOOD_JOBS="2", BLOOD_NO_VERDICT_CACHE="1", BLOOD_TEST_COHORT="1")
    env = dict(os.environ, **settings)
    prefix = " ".join(f"{key}={value}" for key, value in settings.items())
    (evidence / "commands.txt").write_text(
        prefix + " " + " ".join(command) + "\n"
        + subprocess.check_output(["blood", "--version"], text=True), encoding="utf-8")
    (evidence / "inputs.sha256").write_text(
        "".join(f"{value}  {name}\n" for name, value in sorted(originals.items())), encoding="utf-8")
    with ((evidence / "status.csv").open("w", newline="", encoding="utf-8") as report,
          (evidence / "failures.csv").open("w", newline="", encoding="utf-8") as detail):
        summary = csv.writer(report, lineterminator="\n")
        failed = csv.writer(detail, lineterminator="\n")
        summary.writerow(["phase", "utc_start", "utc_end", "source", "sha256", "exit",
                          "executed", "passed", "failed", "skipped", "refused"])
        failed.writerow(["phase", "label", "file", "line", "assertion"])
        for phase, name, before, after, failures in CASES:
            verify(project, originals)
            if name:
                path = project / name
                original = path.read_bytes().decode("utf-8")
                if name.endswith("_tests.blood") or original.count(before) != 1:
                    raise RuntimeError("The mutation requires one unique production line.")
                changed = original.replace(before, after)
                patch = unified_diff(original.splitlines(True), changed.splitlines(True),
                                     "a/framework/" + name, "b/framework/" + name)
                (evidence / f"{phase}.patch").write_text("".join(patch), encoding="utf-8")
            try:
                if name:
                    path.write_text(changed, encoding="utf-8")
                value = digest(path) if name else ""
                inputs = originals | ({name: value} if name else {})
                verify(project, inputs)
                start = now()
                result = subprocess.run(command, cwd=project, env=env, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, timeout=600)
                stop = now()
                (evidence / f"{phase}.log").write_text(result.stdout, encoding="utf-8")
                verify(project, inputs)
                rows = TOTALS.findall(result.stdout)
                if len(rows) != 1:
                    raise RuntimeError(f"Missing or ambiguous totals for {phase}. See {phase}.log")
                totals = tuple(map(int, rows[0]))
                actual = [(label, file, int(line)) for label, file, line in ASSERTION.findall(result.stdout)]
                summary.writerow([phase, start, stop, name or "", value, result.returncode, *totals])
                report.flush()
                print(phase, result.returncode, totals, actual, flush=True)
                check_run(phase, result, failures, totals, actual)
                for label, file, line in actual:
                    statement = (project / file).read_text(encoding="utf-8").splitlines()[line - 1].strip()
                    if not statement.startswith("assert "):
                        raise RuntimeError(f"Expected direct assertion at {file}:{line}")
                    failed.writerow([phase, label, file, line, statement])
                detail.flush()
            finally:
                if name:
                    path.write_text(original, encoding="utf-8")
                verify(project, originals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("evidence", type=Path, help="A new directory outside the package")
    args = parser.parse_args()
    source = args.framework.resolve(strict=True)
    target = args.evidence.resolve()
    if target.is_relative_to(source):
        parser.error("Choose a separate evidence folder.")
    verify(source, EXPECTED)
    target.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="briar-relation-control-") as work:
        project = Path(work) / "framework"
        manifest = stage(source, project)
        (target / "script.sha256").write_text(digest(Path(__file__)) + "  scripts/relation_controls.py\n", encoding="utf-8")
        try:
            execute(project, target, manifest)
        finally:
            verify(source, manifest)
