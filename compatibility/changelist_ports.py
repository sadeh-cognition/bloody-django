"""Pair Django's original changelist browser tests with native Blood cases."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

import platform_ports as platform
import changelist_replay as browser


def widget_inputs():
    root = platform.ROOT / "images"
    return [root / path for path in ("images_forms.blood", "images_parser.blood",
                                     "fixtures/files/test.png", "fixtures/files/brokenimg.png")]


def plan():
    allowed = set(browser.names())
    entries, summary = platform.identify("changelist", allowed, [
        Path(__file__).resolve(), Path(browser.__file__).resolve(), browser.BASELINE, *widget_inputs(),
        platform.ROOT / "changelist/selenium_driver.py", platform.ROOT / "scripts/browser_settings.py",
    ])
    if set(entries) != allowed:
        raise ValueError("Changelist browser coverage differs from Selenium replay")
    summary.update(sort_wait="sortable header document replacement",
                   submit_wait="same-tab POST document replacement", selenium=browser.SELENIUM,
                   browser=browser.BROWSER, python_passed=len(browser.cases(entries)),
                   tzdata="2026.6", pillow="13.0.0",
                   upload_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in widget_inputs() if p.suffix == ".png"})
    return entries, summary


def audit():
    return platform.audit("changelist", plan)


def run(archive, zip_dir, work, reports):
    entries, expected = plan()
    env = browser.environment(work / "browser", zip_dir)
    env["BLOOD_NO_VERDICT_CACHE"] = "1"
    reference = work / "reference"
    browser.run(archive, reference, sorted(entries), env)
    reports.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reference / "results.csv", reports / "django.csv")
    native = platform.prepare("changelist", work)
    # Use assets only from the same verified sdist as the paired Django run.
    source, = reference.glob("django-*/django/contrib/admin/static/admin")
    shutil.copytree(source, native / "admin-static")
    for path in widget_inputs():
        target = native / path.relative_to(platform.ROOT / "images")
        target.parent.mkdir(exist_ok=True, parents=True)
        if path.suffix == ".png":
            original = source.parents[4] / "tests/files" / path.name
            if original.read_bytes() != path.read_bytes():
                raise ValueError(f"{path.name} differs from Django's original fixture")
        shutil.copyfile(path, target)
    platform.check(native, env)
    # This one case opens five browser sessions and checks all 85 locales.
    calendar = "briar.changelist admin_widgets.tests.DateTimePickerSeleniumTests.test_calendar_show_date_from_input"
    if calendar not in expected["native_tests"]:
        raise ValueError("Missing calendar comparison")
    for mode in platform.ports.PRIMARY:
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json",
                            "--timeout=" + calendar + "=120"],
                           cwd=native, env=env, stdout=stream, check=True)
    platform.finish(plan, "changelist", expected, reports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--zip-dir", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-browser-") as tmp:
        directory = Path(tmp)
        run(args.archive, args.zip_dir, directory, args.reports or directory / "reports")


if __name__ == "__main__":
    main()
