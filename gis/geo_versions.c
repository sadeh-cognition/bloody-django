/*
 * GDAL returns borrowed version text. Copy it before any further call into
 * GDAL, including cleanup. No library-owned object escapes into Blood.
 */
#include <gdal/gdal.h>
#include <gdal/ogr_api.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

int32_t briar_gdal_version(int32_t full, uint8_t *out, uint64_t capacity)
{
    if (!out || !capacity || capacity > INT32_MAX) return -1;
    const char *text = GDALVersionInfo(full ? "" : "RELEASE_NAME");
    if (!text) return -1;
    size_t n = strnlen(text, (size_t)capacity);
    if (n == capacity) return -1;
    memcpy(out, text, n);
    return (int32_t)n;
}

/*
 * Keep the size_t return of OGR_G_WkbSizeEx, not the signed int of the old
 * OGR_G_WkbSize. Callers pass only validated OgrGeometry representations.
 * A standalone linear ring has no WKB representation and is unsupported.
 */
size_t briar_ogr_wkb_size(const uint8_t *data, uint64_t len)
{
    if (!data || !len || len > 8388608 || data[0] == 255) return 0;
    OGRGeometryH shape = NULL;
    OGRErr result;
    if (data[0] <= 1) {
        result = OGR_G_CreateFromWkb(data, NULL, &shape, (int)len);
    } else {
        if (data[len - 1] || memchr(data, 0, len - 1)) return 0;
        char *copy = malloc(len);
        if (!copy) return 0;
        memcpy(copy, data, len);
        char *cursor = copy;
        result = OGR_G_CreateFromWkt(&cursor, NULL, &shape);
        if (result == OGRERR_NONE && (!cursor || *cursor)) result = OGRERR_FAILURE;
        free(copy);
    }
    size_t n = result == OGRERR_NONE && shape ? OGR_G_WkbSizeEx(shape) : 0;
    if (shape) OGR_G_DestroyGeometry(shape);
    return n;
}

/*
 * Equivalent of the Python ctypes.c_size_t restype check. These are type
 * identities, not comparisons of the widths of two different numeric types.
 * The Blood ABI for this optional package currently targets 64-bit Linux.
 */
_Static_assert(_Generic(OGR_G_WkbSizeEx(NULL), size_t: 1, default: 0),
               "OGR_G_WkbSizeEx must return size_t");
_Static_assert(_Generic(briar_ogr_wkb_size(NULL, 0), size_t: 1, default: 0),
               "The OGR bridge must preserve size_t");
_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0),
               "The OGR size_t binding requires the Blood u64 ABI");
