/* Convert the geometry-only JSON assembled by Blood to WKB. No native
 * allocation or GDAL handle escapes. Blood supplies each slice length. */
#include <gdal/ogr_api.h>
#include <stdint.h>
#include <string.h>

int32_t briar_geojson_to_wkb(const unsigned char *src, uint64_t size,
                              unsigned char *out, uint64_t capacity) {
    if (!src || size < 3 || size > 8388609 || src[size - 1] ||
        memchr(src, 0, size - 1) || !out) return -1;
    OGRGeometryH geometry = OGR_G_CreateGeometryFromJson((const char *)src);
    if (!geometry) return -1;
    int32_t n = OGR_G_WkbSize(geometry);
    if (n > 0 && (uint64_t)n <= capacity &&
        OGR_G_ExportToWkb(geometry, wkbNDR, out) != OGRERR_NONE) n = -1;
    OGR_G_DestroyGeometry(geometry);
    return n;
}
