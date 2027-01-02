"""Observe the pinned GeoDjango assertion without wrapping or replacing any method."""
import json
from pathlib import Path
import runpy
import sys


def run(root, script, case, output):
    original = root / "tests/gis_tests/geoapp/tests.py"
    geometry = root / "django/contrib/gis/geos/geometry.py"

    def record(frame, event, result):
        if event != "return" or frame.f_code.co_name != "equals_exact":
            return
        caller = frame.f_back
        if caller.f_code.co_name != case.rsplit(".", 1)[-1]:
            return
        if Path(frame.f_code.co_filename) != geometry or Path(caller.f_code.co_filename) != original:
            return
        values = frame.f_locals
        observation = dict(method=case, expected=values["self"].coords, actual=values["other"].coords,
                           tolerance=values["tolerance"], equals_exact=result,
                           test_line=caller.f_lineno)
        with output.open("x", encoding="utf-8") as file:
            json.dump(observation, file, indent=2)
            file.write("\n")

    sys.argv = [str(script), str(root), case]
    sys.setprofile(record)
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        sys.setprofile(None)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
