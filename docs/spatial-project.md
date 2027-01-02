# Spatial consumer replay

The [Places project](../examples/spatial/app/places.blood) uses its own Blood package and namespace. It imports the public GIS package as `briar` and uses the pinned `bsqlite` package to save point IDs, names and hexadecimal EWKB in a private file. Each command reopens that database, reconstructs the geometries and sends typed spatial queries to SpatiaLite. The [GeoDjango application](../examples/spatial/reference.py) stores a `PointField` in its own SpatiaLite file.

Use the [GIS dependencies](gis.md), Python 3.12, uv and the repository's pinned Blood toolchain. Choose fresh paths and run from the repository root.

~~~sh
uv run --project compatibility --locked --extra postgres --extra gis python scripts/check_spatial_project.py --reports /tmp/briar-spatial-results
~~~

For offline replay, pass `--archive /path/to/django.tar.gz` for the pinned Django 5.2.20 source. Use `--prepare /tmp/briar-places` in place of `--reports` to create the standalone workspace without running the comparisons.

The [runner](../scripts/check_spatial_project.py) checks the GeoTIFF against the locked archive. It builds the bridge and application in release and AddressSanitizer modes. It checks the complete uncached [native test manifest](../examples/spatial/app/places_tests.blood) in each mode. The nine application commands run in separate processes for each implementation.

1. Insert the [four sites](../examples/spatial/sites.json) and reopen the database. Compare every ID, name and geometry. Check `within`, `intersects`, `touches` and `disjoint` for the polygon interior, edge, hole and exterior.
2. Reject a LineString assigned to a point field and verify the persisted rows remain unchanged.
3. Move one point inside a transaction, then insert a duplicate primary key. Check that the actual constraint failure rolls back the move on reopening.
4. Commit the move. Check that only one point changed and the new query results survive another restart.
5. Read Django's GeoTIFF and compare the driver, dimensions, SRID, band count, pixel count and sum.

The output directory contains `release.json`, `asan.json` and `spatial-project.json` with the reference and both native observations. A [recorded replay](../examples/spatial/observations.json) is included. The tests compare application results across different storage layouts. The Blood database uses plain SQLite rows with application-managed EWKB. The GIS package constructs an in-memory SpatiaLite database for predicates. This covers the explicit consumer workflow. It leaves generic spatial ORM migrations, spatial index persistence, other database backends, HTTP workers and production deployment unverified.
