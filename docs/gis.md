# GIS utilities for Blood

The optional GIS workspace reuses the [core point, geometry and bounding box types](../framework/gis_engine_ext.blood). The [test runner](../compatibility/gis_ports.py) assembles the core file and the [adapter sources](../gis) in a new directory. The regular polls service does not depend on GDAL.

See the [Places application](spatial-project.md) for a standalone consumer that compares persisted geometries, rollback and raster results with GeoDjango.

## Build and verify

Use the project's Blood 0.0.26 toolchain on Linux x86-64. On Ubuntu 24.04, install `libgdal-dev`, `libgeos-dev`, `libspatialite-dev`, `libsqlite3-dev`, `libsqlite3-mod-spatialite`, `binutils` and `clang-18` alongside the standard build dependencies. Run these commands from a checkout.

~~~sh
python3 compatibility/gis_ports.py --prepare /tmp/briar-gis-workspace
(cd /tmp/briar-gis-workspace && blood pkg fetch && blood test --frozen --engine native)
(cd compatibility && uv run --locked --extra postgres --extra gis python gis_ports.py)
python3 scripts/test_gis_ports.py
~~~

Choose a fresh workspace for `--prepare`. Both preparation and replay obtain seven GeoIP test databases from the hash-verified Django archive. To prepare offline, pass `--archive /path/to/django-5.2.20.tar.gz` to the first command as well as the replay. The last two commands replay the original Django cases and both Blood modes, then test the evidence checks. Pass `--archive` to use a local Django source distribution matching `compatibility/uv.lock`. Use `--reports` with a dedicated directory to keep raw native JSON. [Geometry templates](../gis/geometry_template.blood) can resolve explicitly bound sequences of OGR or GEOS objects and render escaped values such as `{{ polygons.0.wkt }}`. This small renderer supports dotted lookup in a geometry context. It has no application template loader, filters or arbitrary method calls.

[Schema inspection](../gis/spatial_catalog_ogr.blood) constructs an isolated SpatiaLite image from typed field descriptions and opens it through GDAL’s SQLite driver. The Django comparison uses a private, file-backed test database for `inspectapp` so that OGR can read the tables created by the original runner. Use a disposable directory and keep the databases local.

[Backend selection](../gis/postgis_backend.blood) uses plain PostgreSQL operations, capabilities and introspection for the maintenance alias. A configured spatial connection can select the PostGIS types. The tests exercise this dispatch offline. The [separate PostGIS suite](postgis.md) checks spatial queries and migrations on a live PostgreSQL server.

The [GIS report](../compatibility/reports/gis-ports.json) records distinct definitions, actual Django invocations, the complete Blood manifest and a digest over the source and build inputs.

## What the public methods do

* [Distance and area](../gis/measure.blood) use metres and square metres internally. `D(3.5,"km")?` creates a distance. Multiply two distances with `times` and call `get("ha")?` on the area. The [checked arithmetic adapter](../gis/measure_arithmetic.blood) accepts values whose dimension is known at runtime. The [conversion table](../gis/measure_units.blood) carries Robert Coup's redistribution notice.
* [GeoBox](../gis/envelope.blood) accepts extents in lower-left then upper-right order. `ogr()` returns the two x values followed by the two y values. `include_point` and `include_envelope` expand the receiver. Conversion of geometry extents uses the same types as `GeoGeometry.envelope()`.
* [GeoList](../gis/mutable_list.blood) supports slicing, extended assignments, item policies and a minimum size. The original Django test class and its subclass exercise different storage strategies. Each named Blood case runs both strategies. Ownership and mutable borrowing express in-place updates. The [slice oracle](../gis/mutable_list_oracle_tests.blood) contains expected results from Python lists.
* [GeometryReader](../gis/geometry.blood) validates WKT and WKB structure, handles SRID and dimension markers, and bounds collection depth. It returns metadata. It does not construct a GEOS object or verify polygon topology.
* [GdalDriver](../gis/drivers.blood) resolves named aliases and indices through the host's driver manager. The [C bridge](../gis/drivers.c) serializes registration and copies driver names into bounded buffers. Applications provide `DriverApi` and `GdalDrivers` as shown in the [driver tests](../gis/drivers_tests.blood). Installed drivers depend on the GDAL build.

* [GEOS I/O](../gis/formats.blood) converts WKT, WKB and hex to owned coordinate bytes. [Topology](../gis/topology.blood) calls GEOS for planar operations such as intersection, union, difference, buffering, validity and distance. Set operators use explicit Blood methods. Use `equals` for topological equivalence and compare coordinates separately when order matters.
* [SpatialReference](../gis/srs.blood) uses owned WKT snapshots and bounded GDAL calls. It accepts a limited grammar and EPSG identifiers. [CoordTransform](../gis/srs_transform.blood) transforms a single point with explicit axis order. Keep PROJ network access disabled.
* [Geometry form fields](../gis/geometry_fields.blood) parse WKT, EWKT and [GeoJSON](../gis/geojson.blood), enforce geometry kinds and reject external coordinate references before calling GDAL. GeoJSON geometry members are rebuilt without arbitrary properties. The [projection adapter](../gis/geometry_point.blood) supports XY and XYZ points with EPSG, SpatialReference and CoordTransform targets. The form change check allows a tolerance of 0.000001 for points. Non-point changes use structural comparison. Reprojection of non-point geometries is unsupported. Preserve the original feature separately if an application needs those properties.

* [Coordinate editing](../gis/edit_coordinates.blood) supports XY and XYZ points, XY lines, XY multipoints and polygons with XY rings. Edits replace owned data only after validation, preserving the SRID. A vertex index can be negative. A point can change dimensionality when its coordinates are replaced in full.
* [ByteRaster](../gis/raster.blood) reads a single gray byte band from a local GeoTIFF with internal georeferencing, an EPSG identifier and an empty band description. Reads are limited to 16 MiB and 16,777,216 pixels. The [bridge](../gis/raster.c) accepts bytes and uses GDAL's in-memory filesystem and GTiff driver. Only use trusted datasets. File snapshots are read-only. In-memory rasters support window writes, nearest-neighbor resampling, no-data values, affine parameters and population statistics. They cannot be saved as files with this API.

* [GEOS collections](../gis/geos_extra_parts.blood) expose detached, SRID-aware parts and support XY and XYZ coordinate replacement. [Prepared geometry](../gis/geos_extra_prepared.blood) reuses the GEOS index during one batch. The file-data adapter takes caller-supplied bytes. The value hash includes the SRID and WKT and is local to this implementation.
* [Geometry archives](../gis/geometry_archive.blood) preserve a signed spatial reference identifier and WKB coordinates. `Topology` and `OgrGeometry` have separate engine tags. The two `test_pickle` adaptations exercise the Django geometry round trips in a versioned Blood format. Python pickle streams, custom OGR spatial reference definitions, standalone linear rings and lossy OGR encodings are unsupported.
* [OGR geometry](../gis/ogr_extra.blood) provides GDAL geometry metadata, Z and M coordinates, collection access, curve conversions, predicates and overlays. WKB transport preserves ring precision. Reprojection uses EPSG identifiers. Inputs are limited to 8 MiB. GML input accepts a single Point fragment. Python pickle is unsupported.
* [Specialized fields](../gis/specialized_forms.blood) validate geometry types. [Map widgets](../gis/specialized_widgets.blood) generate escaped geometry, media references and per-field map controls. The host must provide OpenLayers and the referenced GIS static assets. The tests exercise serialization, projection, validation and rendered output. They do not execute the map client in a browser.

### Reference raster

The [GeoTIFF and pixel expectations](../gis/fixtures) come from Django 5.2.20 under its [BSD license](../compatibility/LICENSE.Django). The TIFF is unchanged. The byte array stores each integer in `tests/gis_tests/data/rasters/raster.numpy.txt` as one byte in row order. The runner compares both files against the locked source distribution before executing the native port. The native test checks all 28,362 pixels independently of the Python environment's optional NumPy package.

### Vector datasets and GEOS conversion

The [dataset guide](gis-dataset.md) shows how to read trusted vector data and apply spatial filters. The test runner checks all components of the cities, test_point, test_poly, test_vrt and has_nulls datasets and the texas.dbf fixture against the pinned source archive. The adapter only accepts the restricted CSV-backed VRT profile with explicit opt-in. Keep untrusted uploads outside this path.

The [GEOS bridge](../gis/geos_final.c) checks geometry identity including measures. The Blood conversions cover KML and GeoJSON, Point GML fragments and point transformations. These interfaces do not provide general GML or Python object serialization.

### Raster conversion

The [raster adapter](../gis/raster_extra.blood) supports a single grayscale byte band with at most 1,048,576 cells and 16,384 cells per side. In-memory GeoTIFFs have a 16 MiB limit. Metadata edits change the snapshot. The [warp API](../gis/raster_extra_warp.blood) supports nearest-neighbor sampling, byte or Float32 output, and EPSG reprojection. [File writes](../gis/raster_extra_storage.blood) require a trusted directory and create new owner-only files. The [file adapter](../gis/raster_files.blood) supports PackBits compression, scoped GDAL virtual files and single-member ZIP archives created and verified by the application. The [statistics API](../gis/raster_files_stats.blood) can write a new PAM sidecar on explicit close. Raster representations use opaque identifiers. There is no general archive reader. Only use these interfaces in application-controlled directories.

### Field and compiler checks

The [field adapters](../gis/geo_field_models.blood) retain construction options, [prepare geometry values](../gis/geo_field_prepare.blood), forward collection limits to forms and [convert measurements](../gis/geo_field_measure.blood). The caller supplies backend capability and collection policies. The [validation helpers](../gis/geo_validation.blood) check nested input before JSON decoding and detect expression mutation across a compiler callback. A map widget and a text input both exercise the JSON nesting limit.

The [version adapters](../gis/geo_versions.blood) read the installed GDAL release and query a supplied scalar connection for a PostGIS version. The runner needs the locked postgres extra to import the PostgreSQL driver. Django's version tests simulate that connection. The expression compiler checks select a vendor through in-memory SQLite. Neither set requires a running spatial database. The native size check targets a 64-bit Linux ABI. [Geometry copies](../gis/geo_ownership.blood) use owned WKB buffers and the tests compare their storage identities without exporting addresses.

## Spatial databases

The [runner](../compatibility/gis_ports.py) verifies the locked Django source archive and compares fixture bytes before testing. It launches a separate Python process for each spatial application because several of them load different fixtures called `initial`. The layer mapping suite uses two database aliases. Ordinary GIS utility tests use a separate SQLite process. Inherited methods in the list and admin suites run under both configurations.

The optional Blood package creates temporary SQLite databases, loads SpatiaLite directly, binds values and returns owned snapshots. No external server or database credentials are required. The in-memory data is discarded at the end of each operation. Apply a mutation by retaining the returned snapshot.

* [SpatialTable](../gis/spatial_lookup.blood) supports typed predicates, subqueries, aggregates, field comparisons and changes to a single geometry column. [GeoCall](../gis/spatial_functions.blood) and [DistanceQuery](../gis/spatial_distances.blood) implement selected projections, transformations, grouped results, unit conversions and correlated distance queries. [Related queries](../gis/spatial_related.blood) use typed joins and aggregates.
* [SpatialSession](../gis/spatial_session.blood) groups operations into an isolated transaction. Collection input uses WKT on the model creation path. Native reads use structural WKB validation without the write-side depth setting. [SpatialSchema](../gis/spatial_schema.blood) replays typed create, add, remove and drop operations for inspection. Its equality check rebuild targets an indexed 2D WGS84 MultiPolygon. Test against a copy before adapting this API for persistent data.
* [Layer mapping](../gis/spatial_3d_layer.blood) handles selected 2D and 3D geometry, inheritance and relationships. The adapter limits inputs to eight geometry columns, UTF-8 data, 4,096 records and 16 MiB per batch. A router chooses a snapshot. [Catalog inspection](../gis/spatial_inspect.blood) accepts trusted standalone SQLite images up to 32 MiB without a WAL. [OGR inspection](../gis/spatial_inspect_ogr.blood) generates model text from bounded local data.
* [GeoJSON](../gis/spatial_export.blood), [feeds](../gis/spatial_export_feeds.blood) and [sitemaps](../gis/spatial_sitemaps.blood) use local typed inputs and in-process routing. [KMZ](../gis/spatial_export_kmz.blood) uses one built-in template and verifies the single `doc.kml` member before reading a generated archive. [Map admin](../gis/spatial_admin.blood) accepts grants from a host and renders change-list fields. Authorization, URL dispatch and browser integration with a deployed admin require separate work.

## GeoIP lookup

[GeoIp2](../gis/geoip.blood) reads trusted local MaxMind DB v2 City and Country data in Blood. It accepts GeoLite2, GeoIP2 and DB-IP Lite editions. An explicit database path takes precedence. For a directory, the configured city file takes priority over the country file. The application supplies the data and any hostname resolver.

~~~blood
let database = GeoIp2.new(GeoIpOptions { path: "/var/lib/geoip" })?
let answer = database.country(.Text("2.125.160.216"))?
let code = answer.country_code
database.close()
~~~

Run this code in a scope with `std.sys.Fs` and handle `GeoIpError`. The query accepts literal IPv4 and IPv6 addresses. The `Address` variant bypasses hostname resolution. [City results](../gis/geoip_records.blood) include English names, coordinates and a country record. Missing fields are optional. A coordinate method needs both latitude and longitude. `geos` additionally needs `TopologyApi` and returns a point with SRID 4326.

[The decoder](../gis/mmdb.blood) reads one owned snapshot up to 512 MiB. Allow additional memory during loading. All supported cache flags use the same in-memory policy. Its node sizes are 24, 28 and 32 bits. Record decoding limits nesting, total values and payload bytes. Records are decoded on demand, so opening the file does not establish that every record is valid. Only use application-owned paths and a trusted database provider.

[The original cases](https://github.com/django/django/blob/5.2.20/tests/gis_tests/test_geoip2.py) run against all three database families for each inherited method. The native tests also check an explicit close and two warnings. Those checks cannot establish Python destructor behavior or automatic source attribution. The [fixture provenance](https://github.com/django/django/blob/5.2.20/tests/gis_tests/data/geoip2/README.md) is in Django. The package does not include the MMDB databases.

## Limits

[Geometry templates](../gis/geometry_template.blood) can resolve explicitly bound sequences of OGR or GEOS objects and render escaped values such as `{{ polygons.0.wkt }}`. This small renderer supports dotted lookup in a geometry context. It has no application template loader, filters or arbitrary method calls.

[Schema inspection](../gis/spatial_catalog_ogr.blood) constructs an isolated SpatiaLite image from typed field descriptions and opens it through GDAL’s SQLite driver. The Django comparison uses a private, file-backed test database for `inspectapp` so that OGR can read the tables created by the original runner. Use a disposable directory and keep the databases local.

[Backend selection](../gis/postgis_backend.blood) uses plain PostgreSQL operations, capabilities and introspection for the maintenance alias. A configured spatial connection can select the PostGIS types. The tests exercise this dispatch offline. The [separate PostGIS suite](postgis.md) checks spatial queries and migrations on a live PostgreSQL server.

The [GIS report](../compatibility/reports/gis-ports.json) counts only distinct methods whose original executions and both native modes passed. The verified environment uses GDAL 3.8.4 and GEOS 3.12.1. The [GDAL 3.10](../gdal39/README.md) profile runs two spatial-reference tests that require GDAL 3.9 or later. SpatiaLite uses geometry for geographic types and rejected a distance in miles for the geography `DWithin` case. The PostGIS comparison uses the original geography type. The [MySQL profile](database-versions.md) runs its six cases on a separate server. General migration inference, arbitrary reprojection pipelines and live browser map behavior remain outside these comparisons.

The [combined list](../compatibility/reports/combined-outstanding.csv) is authoritative for unresolved definitions. Core markers remain in place for adapter-only methods to preserve the SQLite inventory. The full verification command with `--postgres` also runs the isolated GIS suite before updating the combined report. Standalone GIS verification needs the PostgreSQL driver for Django imports. It does not need a PostgreSQL service or Docker.
