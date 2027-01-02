"""Differential datetime rendering around seasonal clock changes and midnight."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

import django
from django.conf import settings
from django.template import Context, Engine
from django.utils import translation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compatibility"))
import optional_ports

PROBE = r'''namespace briar

test "exchange timezone template inputs with Django" {
    provide { std.sys.Host } {
        let cases = std.sys.Fs.read_text("cases.tsv")?
        let answers = ""
        for line in cases.split("\n") {
            if line.is_empty() { continue }
            let p = line.split("\t")
            assert p.len() == 5
            let ctx = ZonedTemplate.new(ZoneContext.new(zoneinfo(p[0])?))
            ctx.scope.use_tz = p[1] == "True"
            ctx.set("dt",.Moment(zone_fixture(p[2])?))
            ctx.set("target",.Zone(zoneinfo(p[3])?))
            answers.push(ctx.render(p[4])?)
            answers.push("\n")
        }
        std.sys.Fs.write("answers.txt",std.bytes.of_str(answers))?
    }
}
'''

FORMATS = (
    "{{ dt }}|{{ dt|localtime }}|{{ dt|utc }}|{{ dt|timezone:target }}",
    "{% localtime off %}{{ dt }}|{{ dt|date:'Y-m-d H:i:s O' }}{% endlocaltime %}",
    "{% timezone target %}{{ dt }}|{{ dt|utc }}|{{ dt|time:'H:i:s' }}{% endtimezone %} {{ dt }}",
    "{% localtime on %}{{ dt|timezone:target|date:'Y-m-d H:i:s O' }}|{{ dt|localtime|utc }}{% endlocaltime %}",
)

PAIRS = (
    ("Africa/Nairobi", "Europe/Paris"),
    ("Europe/Paris", "America/New_York"),
    ("America/New_York", "Asia/Kathmandu"),
    ("Asia/Kathmandu", "Australia/Lord_Howe"),
    ("Australia/Lord_Howe", "Pacific/Chatham"),
    ("Pacific/Chatham", "Africa/Nairobi"),
)


def moments():
    for stamp in ("2024-03-10T07:00", "2024-03-31T01:00", "2024-04-06T15:00",
                  "2024-10-05T15:30", "2024-10-27T01:00", "2024-11-03T06:00"):
        base = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        yield base - timedelta(seconds=1)
        yield base
    yield datetime(2011, 9, 1, 13, 20, 30)
    yield datetime(2024, 3, 31, 2, 30)
    yield datetime(2024, 10, 27, 2, 30)
    yield datetime(2024, 12, 31, 23, 59, 59, 123456, timezone.utc)


def compare(work):
    engine = Engine(libraries={"tz": "django.templatetags.tz"})
    templates = {"{% load tz %}" + fmt: engine.from_string("{% load tz %}" + fmt) for fmt in FORMATS}
    cases, expected = [], []
    from django.test import override_settings
    from django.utils import timezone as tz
    for home, dest in PAIRS:
        for enabled in (True, False):
            with override_settings(TIME_ZONE=home, USE_TZ=enabled), tz.override(None), translation.override(None):
                for value in moments():
                    for source, template in templates.items():
                        ctx = Context({"dt": value, "target": ZoneInfo(dest)})
                        cases.append("\t".join((home, str(enabled), value.isoformat(), dest, source)))
                        expected.append(template.render(ctx))
    (work / "cases.tsv").write_text("\n".join(cases) + "\n")
    (work / "probe_tests.blood").write_text(PROBE)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1")
    subprocess.run(["blood", "pkg", "fetch"], cwd=work, env=env, check=True)
    subprocess.run(["blood", "test", "--frozen", "--engine", "native", "probe_tests.blood"],
                   cwd=work, env=env, check=True)
    actual = (work / "answers.txt").read_text().splitlines()
    if len(actual) != len(expected):
        raise ValueError(f"{len(actual)} answers for {len(expected)} cases")
    changes = [(i, cases[i], a, b) for i, (a, b) in enumerate(zip(expected, actual)) if a != b]
    if changes:
        for row in changes[:5]:
            print(row)
        raise ValueError(f"{len(changes)} differences out of {len(expected)} cases")
    print(f"{len(expected)} timezone templates matched Django {django.get_version()} across six zone pairs")


if __name__ == "__main__":
    if django.get_version() != "5.2.20":
        raise RuntimeError("Run with the locked release")
    settings.configure(SECRET_KEY="isolated comparison only", DATETIME_FORMAT="c", USE_I18N=True)
    django.setup()
    with tempfile.TemporaryDirectory(prefix="briar-time-render-") as directory:
        dest = Path(directory) / "probe"
        optional_ports.prepare("zoned", dest)
        compare(dest)
