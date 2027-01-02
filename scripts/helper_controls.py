"""Change one input to each consumer in a private Blood build and verify the resulting assertion."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FRAMEWORK = ROOT / "framework"
OUTPUT = "consumer_perturbation_tests.blood"

# Unique suffix, parent suffix if ambiguous, original input, alternate input,
# and the assertion that should detect the change. Assertions are never replaced.
CASES = [
    ("Article.test_from_model", "test_values_from_lookup_field", "let article = admin_util_article()",
     'let article = admin_util_article(); article.declaration.model_methods = [("test_from_model", |_obj: Record| -> str { "different" })]',
     "fmt.display_for_value"),
    ("test_from_model_with_override", "", "let article = admin_util_article()",
     "let article = admin_util_article(); article.descriptions = []", 'Name("test_from_model_with_override")'),
    ("test_label_for_field.test_callable", "", '.Callable("test_callable",', '.Callable("different",', "callable.text"),
    ("MockModelAdmin.test_from_model", "", '-> str { "nothing" }', '-> str { "different" }', "render(Record.new())"),
    ("MockModelAdmin.test_from_property", "", '("test_from_property", "property short description")',
     '("test_from_property", "alternate")', 'Name("test_from_property")'),
    ("test_add_action.test_action", "", "run: portal_test_action", "run: |_selection: AdminSelection| -> AdminEffect { .Delete }", "found.run"),
    ("test_lazy_model_operation.test_func", "", '("apps","lazyc"),("apps","lazya")',
     '("apps","lazyc"),("apps","lazyb")', "actual == [a.clone()"),
    ("test_other_create_with_suggested_username", "", """'operator'): ",""),("Email address: ","")""",
     """'operator'): ",""),("Email address: ","first@example.com")""", "@auth_superuser_command_tests.blood:55"),
    ("test_other_no_suggestion", "", '("Username: ","other"),("Email address: ","")',
     '("Username: ","other"),("Email address: ","second@example.com")', "@auth_superuser_command_tests.blood:55"),
    ("AlwaysFalseMixin.test_func", "test_default", "access_test_never", "access_test_always", "@auth_access_tests.blood:47"),
    ("AlwaysTrueMixin.test_func", "", "access_test_always", "access_test_never", "status == 200"),
    ("BaseTests.test_get", "test_session.SessionTests.test_get", 'session.set_json("_messages",', 'session.set_json("_other",', "messages_match"),
    ("AbstractPerson.test_property", "", 'name:"test_property",value:', 'name:"unlisted",value:', "meta.property_names"),
    ("test_no_body_returned_for_head_requests.test_app", "", "body: page.clone()", 'body: "short"', "replies[0].body"),
    ("test_non_zero_content_length_set_head_request.test_app", "", "declared_length: .Some(page.len())",
     "declared_length: .None", "replies[0].body"),
    ("test_strips_underscore_headers.test_app", "", 'normalize_asgi_headers(r.headers)', 'r.headers.clone()', "replies[0].body"),
    ("User.test_method", "", 'Object("user",sort_user)', 'Object("user",alternate_method)', "callable.required"),
    ("User.test_property", "", 'Object("user",sort_user)', 'Object("user",alternate_property)', 'a.b2.test_property'),
    ("test_response.test_processor", "test_render", "let _ = response.render()", "response.processors = []; let _ = response.render()", "response.content()"),
    ("test_assert_num_queries.test_func", "", 'TestingIssue.Value("ValueError")', 'TestingIssue.Value("different")', "result is .Err"),
    ("test_assert_num_queries_with_client.test_func", "", 'person.insert(mut db,[("name","test")])',
     'person.insert(mut db,[("name","other")])', "client.get(path)"),
    ("test_sensitive_post_parameters_not_called.test_func", "", ".View(view13_index)", '.Field("name")', "sensitive_post_parameters"),
    ("test_sensitive_variables_not_called.test_func", "", ".Function(view13_private_function)", '.Field("name")', "sensitive_variables"),
    ("test_reporting_frames_for_cyclic_reference.test_func", "", "try test_func(mut graph,site)",
     "try alternate_cycle(mut graph,site)", "warning.message"),
]


def helper_source(file, name, alternate, before, after):
    raw = (FRAMEWORK / file).read_text()
    start = raw.index("priv fn " + name + "(")
    code = raw[start:raw.index("\n}", start) + 2]
    if code.count(before) != 1:
        raise ValueError(f"Check the helper replacement for {name}")
    return code.replace("priv fn " + name + "(", "priv fn " + alternate + "(").replace(before, after)


def build():
    with (ROOT / "compatibility/audits/helper-observations.csv").open(newline="") as stream:
        links = [row for row in csv.DictReader(stream)
                 if not row["helper"].startswith(("test_runner", "test_utils.tests.Skipping", "gis_tests."))]
    chunks = ["namespace briar\n"]
    for name, old, new in (("alternate_method", "invoke:sort_user_method", "invoke:sort_user_method,required:1"),
                           ("alternate_property", 'text:"cde"', 'text:"xyz"')):
        chunks.append(helper_source("template_sort_property_tests.blood", "sort_user", name, old, new))
    chunks.append(helper_source("debug_chain_tests.blood", "test_func", "alternate_cycle", '"inner"', '"other"'))
    seen = set()
    expected = {}
    for suffix, parent_suffix, old, new, marker in CASES:
        matches = [r for r in links if r["helper"].endswith(suffix) and r["parent"].endswith(parent_suffix)]
        if len(matches) != 1:
            raise ValueError(f"Expected one helper and parent for {suffix}")
        row = matches[0]
        helper, parent = row["helper"], row["parent"]
        if helper in seen:
            raise ValueError(helper)
        seen.add(helper)
        filename = Path(row["parent_blood_file"]).name
        source = (FRAMEWORK / filename).read_text()
        title = f'test "django {parent}"'
        start = source.index(title)
        line = source.count("\n", 0, start) + 1
        test = source[start:source.index("\n}", start) + 2]
        if test.count(old) != 1:
            raise ValueError(f"Review mutation for {helper}")
        for phase in ("preserve", "alter"):
            label = f"{phase} {helper}"
            body = test.replace(title, f'test "{label}"')
            if phase == "alter":
                body = body.replace(old, new)
            first = sum(part.count("\n") + 1 for part in chunks) + 1
            if marker.startswith("@"):
                site = marker[1:]
                file, at = site.split(":")
                if "assert " not in (FRAMEWORK / file).read_text().splitlines()[int(at) - 1]:
                    raise ValueError(f"Moved assertion {site}")
                original = site
            else:
                index = next(i for i, text in enumerate(body.splitlines()) if marker in text and "assert " in text)
                site, original = f"{OUTPUT}:{first + index}", f"{filename}:{line + index}"
            expected["briar." + label] = (helper, parent, filename, line, old, new, original, site, phase)
            chunks.append(body)
    if {r["helper"] for r in links} != seen or len(seen) != 24:
        raise ValueError("Check the 24 application helper definitions")
    return "\n".join(chunks) + "\n", expected


def verify(data, status, expected):
    actual = data["choices"]
    if (len(actual) != 48 or len(expected) != 48 or data["requested_engine"] != "release"
            or data["sanitizer"] != "none" or not data["release"]
            or status != 1 or data["exit_code"] != 1 or data["ok"]
            or (data["picked"], data["executed"], data["passed"], data["failed"]) != (48, 48, 24, 24)
            or any(data[k] for k in ("refused", "skipped", "cached", "omitted"))):
        raise ValueError("Expected 24 successful controls and 24 specific assertion failures")
    if set(expected) != {item["name"] for item in actual}:
        raise ValueError("Wrong set of helper observations")
    rows = []
    for item in actual:
        label = item["name"]
        *record, site, phase = expected[label]
        obs = item["observation"]
        if (item["cached"] or item["path"] != OUTPUT or item["reason"] != "Direct"
                or obs["ran"] != 1 or obs["engine"] != "release"):
            raise ValueError(label)
        if phase == "preserve":
            if obs["stop"] != "Complete":
                raise ValueError(f"Original test failed for {label}")
            continue
        detail = obs.get("detail", "").partition("\n")[0]
        direct = detail.startswith("blood failure: assert failed in ") and detail.endswith(f"({site})")
        helper = detail.startswith("blood trap: assertion_failed in ") and detail.endswith(" at " + site)
        if obs["stop"] != "Failed" or not (direct or helper):
            raise ValueError(f"{label} should have failed at {site}, got {detail}")
        rows.append(record)
    return sorted(rows)


def run(folder):
    folder.mkdir(mode=0o700)
    env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
    code, expected = build()
    (folder / OUTPUT).write_text(code)
    with tempfile.TemporaryDirectory(prefix="briar-callbacks-") as work:
        root = Path(work)
        sums = []
        for source in sorted([*FRAMEWORK.glob("*.blood"), FRAMEWORK / "package.lock",
                              FRAMEWORK / "native/libsodium.so", FRAMEWORK / "native/libbriar_crypto.so"]):
            target = root / source.relative_to(FRAMEWORK)
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, target)
            sums.append(f"{hashlib.sha256(target.read_bytes()).hexdigest()}  {source.relative_to(ROOT)}\n")
        (folder / "inputs.sha256").write_text("".join(sums))
        (root / OUTPUT).write_text(code)
        subprocess.run(["blood", "pkg", "fetch"], cwd=root, env=env, check=True)
        with (folder / "verdict.json").open("xb") as out:
            result = subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--release", OUTPUT,
                                     "--json"], env=env, cwd=root, stdout=out)
    rows = verify(json.loads((folder / "verdict.json").read_bytes()), result.returncode, expected)
    with (folder / "helper-controls.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("helper", "parent", "file", "line", "original", "altered", "detected_at"))
        writer.writerows(rows)
    print("All 24 original controls passed and all 24 changes failed at the expected assertions.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    target = parser.parse_args().reports.resolve()
    if target.is_relative_to(FRAMEWORK):
        parser.error("Choose a new directory outside the framework")
    run(target)
