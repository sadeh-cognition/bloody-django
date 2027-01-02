"""Replay and audit seven native GIS runtime contracts against locked Django."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import gis_ports as gis

ports = gis.ports
ROOT = gis.GIS.parent
SOURCE = ROOT / "georuntime"
DRIVER = ROOT / "tracing/trace.py"
CHILD = SOURCE / "support/trace_entry.blood"
CELL = SOURCE / "typed_pointer.c"
EVIDENCE = ports.FILES / "georuntime-ports.json"
CASES = {
    "gis_tests.test_ptr.CPointerBaseTests.test",
    "gis_tests.test_ptr.CPointerBaseTests.test_destructor_catches_importerror",
    "gis_tests.test_geoip2.GeoLite2Test.test_coords_deprecation_warning",
    "gis_tests.test_geoip2.GeoLite2Test.test_open_deprecation_warning",
    "gis_tests.test_geoip2.GeoLite2Test.test_del",
    "gis_tests.gdal_tests.test_geom.DeprecationTests.test_coord_setter_deprecation",
    "gis_tests.geos_tests.test_geos.GEOSTest.test_subclassing",
}
WARNINGS = {
    "dimension": ("OgrGeometry.set_coord_dim", "verify_coord_dim",
                  "coord_dim setter is deprecated. Use set_3d() instead.", [["3"]]),
    "open": ("GeoIp2.open_observed", "verify_open",
             "GeoIP2.open() is deprecated. Use GeoIP2() instead.", [["GB"]] * 3),
    "coords": ("GeoIp2.coords_observed", "verify_coords",
               "GeoIP2.coords() is deprecated. Use GeoIP2.lon_lat() instead.",
               [["-1.25", "51.75"], ["-1.25", "51.75"], ["-0.0714189", "51.5181"]]),
}
PROBES = (*WARNINGS, "polygon")


def plan():
    index = ports.port_index()
    sources = sorted(SOURCE.glob("*.blood"))
    entries, titles = {}, set()
    for path in sources:
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.match(r"^\s*test\b", line):
                continue
            match = re.match(r'^test "([^"\\]+)"\s*\{', line)
            if not match or not path.name.endswith("_tests.blood") or match[1] in titles:
                raise ValueError(f"{path}:{i} invalid or duplicate title")
            titles.add(match[1])
            tag, _, label = match[1].partition(" ")
            if tag == "GIS":  # Additional regressions carry no method credit.
                continue
            if (tag != "georuntime" or label not in CASES or label in entries or
                    index.get(label, ("",))[0] != "pending-related"):
                raise ValueError(f"{path}:{i} invalid GIS runtime method {label}")
            entries[label] = (path.name, i)
    if set(entries) != CASES:
        raise ValueError("Missing or unexpected GIS runtime cases")
    originals = {name: name for name in entries}
    for name in entries:
        if ".GeoLite2Test." in name:
            for cls in ("GeoIP2Test", "DBIPLiteTest"):
                originals[name.replace(".GeoLite2Test.", f".{cls}.")] = name
    # gis.source_hash covers the GIS runner, native sources, pinned package,
    # GIS framework dependency, fixtures, port index implementation and uv.lock.
    digest = hashlib.sha256(gis.source_hash().encode())
    dependencies = [
        *sources, CHILD, DRIVER, CELL, Path(__file__).resolve(), ports.HOME / "pyproject.toml",
        ports.FILES / "django-runtime.csv", ports.FILES / "django-tests.csv",
    ]
    for path in sorted(dependencies):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Expected regular file {path}")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
    return entries, dict(source_sha256=digest.hexdigest(), methods=sorted(entries),
                         native_tests=sorted("briar." + name for name in titles),
                         release_passed=len(titles), asan_passed=len(titles),
                         python_methods=originals, python_passed=len(originals),
                         observer="GDB Python, native DWARF", asan_child_opt=0, django="5.2.20")


def validate_observations(data):
    """Match caller frames, receiver types and observable results independently."""
    if set(data) != set(PROBES):
        raise ValueError("Incomplete native GIS trace events")
    caller = "geo_runtime_cases.blood"
    for probe, entry in data.items():
        events, rows = entry["raw"], entry["result"]
        if len(events) != len(rows):
            raise ValueError("Missing GIS runtime observations")
        for frames in events:
            for _, file, line, _ in frames:
                if file not in ("geo_observer.blood", caller):
                    raise ValueError("Unrecognized GIS trace source")
                if not 0 < int(line) <= len((SOURCE / file).read_text(encoding="utf-8").splitlines()):
                    raise ValueError("Invalid GIS trace line")
        if probe == "polygon":
            if len(events) != 1 or len(events[0]) != 1:
                raise ValueError("Missing live polygon receiver")
            frame = events[0][0]
            if frame[:2] != ["briar.verify_polygon_identity", caller] or frame[3] != "ExtendedPolygon":
                raise ValueError("Unexpected live polygon receiver")
            receiver, display, shape, wkt = rows[0]
            expected = {"type": "Polygon", "coordinates": [[[0, 0], [0, 1], [1, 1], [0, 0]]]}
            if (receiver != frame[3] or wkt != "POLYGON ((0 0, 0 1, 1 1, 0 0))"
                    or display != f"EXT_POLYGON - data: 3 - {wkt}" or json.loads(shape) != expected):
                raise ValueError("Lost the extended polygon type, custom rendering or GeoJSON")
        else:
            api, app, message, values = WARNINGS[probe]
            if rows != [["RemovedInDjango60Warning", message, caller, *value] for value in values]:
                raise ValueError(f"Wrong warning or result in {probe}")
            for frames in events:
                if [f[:2] for f in frames] != [["briar." + api, "geo_observer.blood"], ["briar." + app, caller]]:
                    raise ValueError(f"Unexpected warning caller in {probe}")


def audit():
    entries, expected = plan()
    report = json.loads(EVIDENCE.read_bytes())
    observations = report.pop("observations", {})
    if report != expected or set(observations) != set(ports.PRIMARY):
        raise ValueError("Stale or incomplete GIS runtime evidence")
    for data in observations.values():
        validate_observations(data)
    return entries


def prepare(native, datasets):
    native.mkdir()
    gis_sources = [p for p in gis.GIS.glob("*.blood") if not p.name.endswith("_tests.blood")]
    for path in [*gis_sources, gis.CORE, gis.GIS / "package.lock", *SOURCE.glob("*.blood"), CHILD, DRIVER]:
        if (native / path.name).exists():
            raise ValueError(f"Duplicate GIS runtime input {path.name}")
        shutil.copyfile(path, native / path.name)
    package = native / "package.blood"
    text = package.read_text(encoding="utf-8")
    if text.count("symbols: [") != 1:
        raise ValueError("Unrecognized GIS package manifest")
    symbols = "".join(f'"briar_geo_cell_{s}",' for s in ("new", "kind", "identity", "float", "drop"))
    package.write_text(text.replace("symbols: [", "symbols: [" + symbols), encoding="utf-8")
    (native / "fixtures").mkdir()
    for name in gis.GEOIP_FILES:
        (native / "fixtures" / name).write_bytes(datasets[name])


def build_bridge(native, sanitize):
    gis.build_bridge(native, sanitize=sanitize)
    flags = ["-fsanitize=address", "-fno-omit-frame-pointer"] if sanitize else []
    target = native / "native/typed_pointer.o"
    subprocess.run([os.environ.get("BLOOD_CC", "clang-18"), "-Wall", "-Wextra", "-Werror",
                    "-fPIC", *flags, "-c", CELL, "-o", target], check=True)
    subprocess.run(["ar", "rcs", native / "native/libbriargis.a", target], check=True)


def run(archive, work, reports):
    _, expected = plan()
    gdb = shutil.which("gdb")
    if not gdb:
        raise RuntimeError("The GIS runtime adapter requires Linux GDB with Python")
    datasets = gis.reference(archive, expected["python_methods"])
    native = work / "native"
    prepare(native, datasets)
    env = dict(os.environ, BLOOD_NO_VERDICT_CACHE="1", BRIAR_GEO_GDB=gdb, PROJ_NETWORK="OFF")
    reports.mkdir(parents=True, exist_ok=False)
    observations = {}
    for mode in ports.PRIMARY:
        folder = reports / mode
        for probe in PROBES:
            (folder / probe).mkdir(parents=True, exist_ok=False)
        env["BRIAR_GEO_REPORTS"] = str(folder)
        build_bridge(native, sanitize=mode == "asan")
        if mode == "release":
            for args in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
                subprocess.run(["blood", *args], cwd=native, env=env, check=True)
        # ASan's default optimization can remove the local receiver from DWARF.
        # Only the ASan child uses -O0. Both native test runners use stock flags.
        flags = ["--opt", "0"] if mode == "asan" else []
        subprocess.run(["blood", "build", "--frozen", "trace_entry.main", "--" + mode,
                        *flags, "--symbols", "-o", "geo-case"], cwd=native, env=env, check=True)
        with (reports / (mode + ".json")).open("wb") as stream:
            subprocess.run(["blood", "test", "--engine", "native", "--frozen", "--" + mode, "--json"],
                           cwd=native, env=env, stdout=stream, check=True)
        data = {probe: {key: json.loads((folder / probe / (key + ".json")).read_bytes())
                        for key in ("raw", "result")} for probe in PROBES}
        validate_observations(data)
        observations[mode] = data
    gis.verify_native(reports, {}, expected["native_tests"])
    if plan()[1] != expected:
        raise ValueError("GIS runtime source changed during verification")
    report = dict(expected, observations=observations)
    EVIDENCE.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("georuntime", len(CASES), "methods,", expected["python_passed"], "originals and",
          len(expected["native_tests"]), "native cases in both modes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="briar-georuntime-") as tmp:
        work = Path(tmp)
        run(args.archive, work, args.reports.resolve() if args.reports else work / "reports")


if __name__ == "__main__":
    main()
