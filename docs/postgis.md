# Live PostGIS comparison

This separate Linux x86-64 profile uses PostgreSQL 17.5, PostGIS 3.5.2 and its raster extension. It requires Docker, the PostgreSQL driver from `compatibility/uv.lock`, and the ordinary GDAL and GEOS libraries described in the [GIS guide](gis.md). The versions reproduce specific Django tests. Keep them isolated from production data.

From the `compatibility` directory, run the following command.

```sh
uv run --locked --extra postgres python -B postgis_ports.py --reports NEWDIR
```

The [runner](../compatibility/postgis_ports.py) retrieves the digest-pinned image if absent. It starts a disposable loopback-only server with a random password and an in-memory data directory. It verifies the extension versions in both the application database and the template used for Django tests. Use `--archive PATH` to supply the pinned Django source locally. Never supply an existing database or application secrets to this profile.

The [reference runner](../postgis/reference.py) loads one application at a time from the verified Django archive. Its CSV requires every selected method exactly once. Native tests use `sql.pg` and temporary relations in transactions. The Blood workspace combines the [PostgreSQL manifest](../postgres/package.blood) and lock with the files in [postgis](../postgis). The runner verifies the two data fixtures against the source archive. It requires matching native test names, no cached verdicts and passing release and ASan results.

## Verified behavior and limits

| Django application | Methods | Coverage |
| --- | ---: | --- |
| geo3d | 9 | 3D geometry, aggregates, length, perimeter, transformation and export |
| geogapp | 4 | Geography lookups, distance, casts and uniqueness |
| geoapp | 9 | Geometry functions, predicates, empty geometries, index naming and namespaced DDL |
| gis_migrations | 8 | Adding and removing columns, GiST indexes, SRID and dimension changes |
| rasterapp | 21 | Raster input, band data, transformations, query lookups and validation |

* [Geometry](../postgis/pg_geoapp.blood) and [geography](../postgis/pg_geo3_fields.blood) use typed operations for these projections and predicates. A successful DDL generation test for a namespace does not verify management of an existing production schema.
* [Spatial migrations](../postgis/spatial_schema.blood) require a transaction and an explicit schema. Supply the actual previous column state. The API accepts simple ASCII identifiers and checks length limits. It handles point, multipolygon and raster fields. Geometry dimension reduction discards Z. Changing a geometry SRID transforms its coordinates. Back up the data before applying a destructive change. Raster reprojection during a column alteration and changing the field kind are unsupported.
* The [raster implementation](../postgis/pg_raster.blood) decodes inline raster WKB with Float32 bands. It accepts dimensions up to 4,096 by 4,096, at most 32 bands and at most 1,048,576 total samples. Keep external bands disabled. The [lookup compiler](../postgis/pg_raster_lookups.blood) distinguishes distance tuples with and without a band selection. The raster model covers one point field and a single reverse relation. Projected kilometre conversion targets SRID 3086. Geodetic inputs use WGS84. The GeoTIFF test enables only GTiff in its transaction and uses temporary test data. Export only to a new file within a private trusted directory.

These cases do not establish full GeoDjango interoperability or suitability for an Internet-facing deployment. See [remaining cases](remaining.md).
