# GDAL input restrictions

This optional Linux x86-64 profile exercises the two spatial reference cases in Django 5.2.20 that require GDAL 3.9 or later. It runs in a separate process from the main GIS profile so that a newer GDAL cannot change the GDAL, PROJ or SpatiaLite ABI used there.

From the compatibility directory, run `uv run --locked python -B gdal39_ports.py`. Use `--reports PATH` for a new directory containing `django.csv`, `release.json` and `asan.json`. To supply local dependencies use `--archive PATH` for the Django source archive in `uv.lock` and `--wheel PATH` for the pinned pyogrio wheel. The Blood dependencies must also be available for package setup.

The runner requires the usual framework build tools, Python 3.12, clang-18, ar, glibc 2.28 or newer, libseccomp2, and the GEOS C library. Set `GEOS_LIBRARY_PATH` when GEOS is installed privately. No system GDAL headers are needed. Setup checks the size and SHA-256 of the [pyogrio 0.11.1 Linux wheel](https://pypi.org/project/pyogrio/0.11.1/#files), verifies the embedded GDAL 3.10.3 library separately, and extracts just that library and its PROJ database in a disposable directory. It never installs or imports pyogrio. The Django archive and the local `cities.prj` fixture are verified separately.

Both test programs run under an inherited seccomp filter blocking socket creation, connection, sends and io_uring. The runner stops if it cannot install and verify the filter. The URL in the original network case is just input text. No request or loopback service is required. Keep this check behind the runner. Use this safeguard only with trusted test code.

`Gdal39Reference.from_input(text, mut errors)` returns owned WKT for bounded, self-contained WKT1 and EPSG inputs. It calls `OSRSetFromUserInputEx` with both `ALLOW_FILE_ACCESS=NO` and `ALLOW_NETWORK_ACCESS=NO`. A temporary GDAL error handler copies the first failure diagnostic into the caller's error collection. These diagnostics may include the original input, so keep them private. Dictionaries, arbitrary PROJ programs and virtual file systems are unsupported. The two denial checks require a GDAL exception and the expected message from the real GDAL handler. A separate control parses the contents of the same projection file as inline WKT.

The reference tests are from Django 5.2.20 under its BSD license. See [LICENSE.Django](../compatibility/LICENSE.Django).
