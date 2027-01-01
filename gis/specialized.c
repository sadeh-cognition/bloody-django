/* One OGR conversion. Blood supplies normalized WKB and integer EPSG codes.
 * Keep borrowed geometry and reference objects entirely inside the caller. */
#include <gdal/ogr_api.h>
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_error.h>
#include <gdal/cpl_conv.h>
#include <stdint.h>
#include <string.h>

static OGRSpatialReferenceH map_epsg(int32_t code) {
    OGRSpatialReferenceH ref = OSRNewSpatialReference(NULL);
    if (!ref) return NULL;
    if (OSRImportFromEPSG(ref, code) != OGRERR_NONE) {
        OSRRelease(ref);
        return NULL;
    }
    OSRSetAxisMappingStrategy(ref, OAMS_TRADITIONAL_GIS_ORDER);
    return ref;
}

/* Return the exact length on success or short capacity. Never partially
 * serialize a value. The input has already passed GEOS and WKB validation. */
int32_t briar_ogr_map_export(const unsigned char *data, uint64_t size,
                             int32_t source, int32_t target, int32_t json,
                             unsigned char *out, uint64_t capacity) {
    if (!data || size < 5 || size > 8388608 || !out || capacity > 33554432 ||
        source < 0 || target < 0 || (target && !source) ||
        (json != 0 && json != 1) || OSRGetPROJEnableNetwork()) return -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRSpatialReferenceH from = NULL, to = NULL;
    OGRGeometryH shape = NULL;
    char *text = NULL;
    int32_t written = -1;
    if (target && target != source) {
        from = map_epsg(source);
        to = map_epsg(target);
        if (!from || !to) goto done;
    }
    if (OGR_G_CreateFromWkb(data, from, &shape, (int)size) != OGRERR_NONE ||
        !shape) goto done;
    if (to && OGR_G_TransformTo(shape, to) != OGRERR_NONE) goto done;
    if (json) {
        text = OGR_G_ExportToJson(shape);
        if (!text) goto done;
        size_t length = strnlen(text, 33554433);
        if (length > 33554432) goto done;
        if (length <= capacity) memcpy(out, text, length);
        written = (int32_t)length;
    } else {
        const int length = OGR_G_WkbSize(shape);
        if (length <= 0 || length > 8388608) goto done;
        if ((uint64_t)length <= capacity &&
            OGR_G_ExportToWkb(shape, wkbNDR, out) != OGRERR_NONE) goto done;
        written = length;
    }
done:
    CPLFree(text);
    if (shape) OGR_G_DestroyGeometry(shape);
    if (to) OSRRelease(to);
    if (from) OSRRelease(from);
    CPLPopErrorHandler();
    return written;
}
