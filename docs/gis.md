# GIS utilities for Blood

The optional GIS workspace reuses the [core point, geometry and bounding box types](../framework/gis_engine_ext.blood). The [test runner](../compatibility/gis_ports.py) assembles the core file and the [adapter sources](../gis) in a new directory. The regular polls service does not depend on GDAL.

## Build and verify

Use the project's Blood 0.0.26 toolchain on Linux x86-64. On Ubuntu 24.04, install `libgdal-dev`, `libgeos-c1t64`, `binutils` and `clang-18` alongside the standard build dependencies. Run these commands from a checkout.

~~~sh
python3 compatibility/gis_ports.py --prepare /tmp/briar-gis-workspace
(cd /tmp/briar-gis-workspace && blood pkg fetch && blood test --frozen --engine native)
(cd compatibility && uv run --locked python gis_ports.py)
python3 scripts/test_gis_ports.py
~~~

Choose a fresh workspace for `--prepare`. The last two commands replay the original Django cases and both Blood modes, then test the evidence checks. Pass `--archive` to use a local Django source distribution matching `compatibility/uv.lock`. Use `--reports` with a dedicated directory to keep raw native JSON. The [GIS report](../compatibility/reports/gis-ports.json) records distinct definitions, actual Django invocations, the complete Blood manifest and a digest over the source and build inputs.

## What the public methods do

* [Distance and area](../gis/measure.blood) use metres and square metres internally. `D(3.5,"km")?` creates a distance. Multiply two distances with `times` and call `get("ha")?` on the area. The [checked arithmetic adapter](../gis/measure_arithmetic.blood) accepts values whose dimension is known at runtime. The [conversion table](../gis/measure_units.blood) carries Robert Coup's redistribution notice.
* [GeoBox](../gis/envelope.blood) accepts extents in lower-left then upper-right order. `ogr()` returns the two x values followed by the two y values. `include_point` and `include_envelope` expand the receiver. Conversion of geometry extents uses the same types as `GeoGeometry.envelope()`.
* [GeoList](../gis/mutable_list.blood) supports slicing, extended assignments, item policies and a minimum size. The original Django test class and its subclass exercise different storage strategies. Each named Blood case runs both strategies. Ownership and mutable borrowing express in-place updates. The [slice oracle](../gis/mutable_list_oracle_tests.blood) contains expected results from Python lists.
* [GeometryReader](../gis/geometry.blood) validates WKT and WKB structure, handles SRID and dimension markers, and bounds collection depth. It returns metadata. It does not construct a GEOS object or verify polygon topology.
* [GdalDriver](../gis/drivers.blood) resolves named aliases and indices through the host's driver manager. The [C bridge](../gis/drivers.c) serializes registration and copies driver names into bounded buffers. Applications provide `DriverApi` and `GdalDrivers` as shown in the [driver tests](../gis/drivers_tests.blood). Installed drivers depend on the GDAL build.

## Limits

The adapter tests run without a spatial database. They do not establish PostGIS or SpatiaLite support, spatial migrations, model-field storage, projection transformations, overlay operations, raster processing or map administration. The [combined list](../compatibility/reports/combined-outstanding.csv) is authoritative for unresolved definitions. Core markers remain in place for adapter-only methods to preserve the SQLite inventory.

The full verification command with `--postgres` also runs the isolated GIS suite before updating the combined report. The GIS suite itself does not need PostgreSQL or Docker.
