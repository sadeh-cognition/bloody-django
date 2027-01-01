/*
 * Reentrant GEOS C API adapter for the optional Briar GIS package.
 * The Blood layer validates structure, depth, options and formats. No GEOS
 * handle or native allocation crosses the ABI boundary. Each Blood [u8]
 * parameter passes its address and its actual length as a pair.
 */
#include <geos_c.h>
#include <stdint.h>
#include <string.h>

int32_t briar_geos_version(unsigned char *out, uint64_t capacity) {
    const char *version = GEOSversion();
    if (!version || !out) return -1;
    size_t size = strlen(version);
    if (size > INT32_MAX || size > capacity) return -1;
    memcpy(out, version, size);
    return (int32_t)size;
}

/* Return the required buffer size. A successful result has one byte of
 * metadata (bit 0 empty, bit 1 measured) followed by the chosen representation. If the
 * supplied buffer is too small, leave it untouched and let the caller retry.
 */
int64_t briar_geos_convert(const unsigned char *src, uint64_t size,
                           int32_t text_input, int32_t text_output,
                           int32_t dimensions, int32_t byte_order,
                           int32_t srid, int32_t include_srid,
                           int32_t trim, int32_t precision,
                           unsigned char *out, uint64_t capacity) {
    if (!src || !size || size > SIZE_MAX || !out) return -1;
    if (text_input && (src[size-1] != 0 || memchr(src, 0, size-1))) return -1;
    if ((dimensions != 2 && dimensions != 3) || byte_order < 0 ||
        byte_order > 1 || precision < -1 || precision > 100) return -1;

    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1;
    GEOSGeometry *geometry = NULL;
    unsigned char *encoded = NULL;
    size_t length = 0;
    int64_t result = -1;
    if (text_input) {
        GEOSWKTReader *reader = GEOSWKTReader_create_r(ctx);
        if (!reader) goto done;
        geometry = GEOSWKTReader_read_r(ctx, reader, (const char *)src);
        GEOSWKTReader_destroy_r(ctx, reader);
    } else {
        GEOSWKBReader *reader = GEOSWKBReader_create_r(ctx);
        if (!reader) goto done;
        geometry = GEOSWKBReader_read_r(ctx, reader, src, (size_t)size);
        GEOSWKBReader_destroy_r(ctx, reader);
    }
    if (!geometry) goto done;
    char empty = GEOSisEmpty_r(ctx, geometry);
    if (empty != 0 && empty != 1) goto done;
    char measured = 0;
#if GEOS_VERSION_MAJOR > 3 || (GEOS_VERSION_MAJOR == 3 && GEOS_VERSION_MINOR >= 12)
    measured = GEOSHasM_r(ctx, geometry);
    if (measured != 0 && measured != 1) goto done;
#endif
    GEOSSetSRID_r(ctx, geometry, srid);
    if (text_output) {
        GEOSWKTWriter *writer = GEOSWKTWriter_create_r(ctx);
        if (!writer) goto done;
        GEOSWKTWriter_setOutputDimension_r(ctx, writer, dimensions);
        GEOSWKTWriter_setTrim_r(ctx, writer, trim != 0);
        GEOSWKTWriter_setRoundingPrecision_r(ctx, writer, precision);
        encoded = (unsigned char *)GEOSWKTWriter_write_r(ctx, writer, geometry);
        if (encoded) length = strlen((const char *)encoded);
        GEOSWKTWriter_destroy_r(ctx, writer);
    } else {
        GEOSWKBWriter *writer = GEOSWKBWriter_create_r(ctx);
        if (!writer) goto done;
        GEOSWKBWriter_setOutputDimension_r(ctx, writer, dimensions);
        GEOSWKBWriter_setByteOrder_r(ctx, writer, byte_order);
        GEOSWKBWriter_setIncludeSRID_r(ctx, writer, include_srid != 0);
        encoded = GEOSWKBWriter_write_r(ctx, writer, geometry, &length);
        GEOSWKBWriter_destroy_r(ctx, writer);
    }
    if (!encoded || !length || length >= INT64_MAX) goto done;
    result = (int64_t)length + 1;
    if ((uint64_t)result <= capacity) {
        out[0] = (unsigned char)(empty | (measured << 1));
        memcpy(out+1, encoded, length);
    }
done:
    if (encoded) GEOSFree_r(ctx, encoded);
    if (geometry) GEOSGeom_destroy_r(ctx, geometry);
    GEOS_finish_r(ctx);
    return result;
}
