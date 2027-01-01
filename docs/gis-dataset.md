# Read vector datasets

The [optional GIS package](gis.md) can read trusted local Shapefiles, standalone DBFs, and GeoJSON files. The [Blood adapter](../gis/dataset.blood) returns an owned snapshot. A layer, feature, or field can outlive the dataset that supplied it.

Use the GIS workspace prepared by the [build instructions](gis.md#build-and-verify). This example reads the cities fixture and selects Pueblo.

~~~blood
provide { std.sys.Host,OgrDatasetApi,OgrApi } {
    let path = VectorPath.join("fixtures/cities","cities.shp")?
    let source = OgrDataSource.from_path(path)?
    let cities = source.layer(0)?
    cities.set_spatial_filter(.Extent([-105.609252,37.255001,-103.609252,39.255001]))?
    assert cities.get_fields("Name")? == [OgrFieldValue.Text("Pueblo")]
    cities.set_spatial_filter(.Clear)?
    assert cities.len() == 3
}
~~~

`OgrDataSource.open(path)` accepts a string. `from_path()` accepts a validated `VectorPath`. Use `source.layers`, `source.layer(index)` or `source.named(name)` to access layers. Use `layer.features()` for the visible rows and `layer.feature(fid)` for a feature ID. IDs can start at 1 or contain gaps. Following Django, `layer.slice(GeoSlice { ... })` generates a range of IDs.

`layer.columns` exposes names, OGR types, widths, precisions, and subtypes. `feature.get(name)` returns a typed `OgrFieldValue`. Nulls are explicit, 64-bit integers retain their full value, and Boolean-subtype integers become Boolean values. Date and time values use whole seconds and omit timezone information, following Django's GDAL field wrapper. This profile supports UTF-8 string fields and excludes binary and list-valued columns.

`layer.extent` and `layer.srs` can be absent. Layer WKT is retained, and geometries receive EPSG identifiers when GDAL reports them. `layer.get_geoms()` returns OGR geometries. `layer.get_geos()` additionally needs `GeosCodecApi` and converts to owned XY or XYZ GEOS geometries. A missing geometry raises a GDAL error on access. A spatial filter uses GDAL's intersection predicate in the layer's coordinate system and affects iteration. Direct ID lookup remains available across the original snapshot.

## Trust and limits

Use application-selected files under trusted local directories. Keep untrusted uploads and user-supplied paths out of this API. The input limits bound file reads and copied output. They cannot bound native driver allocations or processing time while GDAL parses a file.

- Supply a lowercase `.shp`, `.dbf`, or `.geojson` extension. Shapefiles require same-stem `.shx` and `.dbf` files. An optional readable `.prj` supplies the projection. The adapter omits inaccessible or over-limit projection sidecars. Other sidecar formats are ignored.
- The file stem allows up to 128 ASCII letters, digits, dots, underscores or hyphens and must start with a non-dot character. Paths have a 4096-byte limit. Parent components, connection strings, virtual filesystem paths, control characters, and Windows separators are rejected. Blood reads each file as a bounded regular file without following its final symlink. The caller controls the parent directories.
- VRT is disabled by default. For a trusted point layer, call `OgrDataSource.open("fixtures/test_vrt/test_vrt.vrt",.TrustedCsvVrt)?`. The restricted XML profile permits simple OGR layers referencing only a same-stem sibling `.csv` with `relativeToVRT="1"`. The CSV needs a plain comma-separated identifier header. SQL, XML declarations and entities, nested VRTs and external paths are rejected. The opt-in lasts for one call.
- The [native bridge](../gis/dataset.c) mounts only supplied bytes in a private GDAL memory directory. Its top-level driver allowlist selects ESRI Shapefile, GeoJSON, or explicitly authorized OGR VRT. All opens are read-only. Handles and temporary memory files are released before returning.
- Each source or sibling is limited to 8 MiB. VRT and PRJ inputs are limited to 64 KiB each. A dataset snapshot is limited to 4 MiB of serialized output, 16 layers, 4096 features in total, 128 columns per layer, and 65536 field values. Each geometry may occupy at most 1 MiB of WKB and each string value at most 128 KiB.

The [fixture comparisons](../gis/dataset_tests.blood) use Django 5.2.20's original data under its [BSD license](../compatibility/LICENSE.Django). The [boundary tests](../gis/dataset_limits_tests.blood) cover the restricted VRT profile, short output buffers, invalid paths, and snapshot limits.
