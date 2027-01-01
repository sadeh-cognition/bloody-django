/* Minimal GEOS reentrant ABI. Every call owns its context and all handles.
 * Inputs have already passed the Blood GeometryReader, including depth checks.
 * No pointer is retained. Return -1 on failure. Short output buffers get the
 * required byte count, with nothing copied. */
#include <geos_c.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

#define MAX_SPATIAL_BYTES (8u * 1024u * 1024u)

static GEOSGeometry *from_binary(GEOSContextHandle_t ctx,
                                 const unsigned char *data, uint64_t len) {
    if (!data || len < 5 || len > MAX_SPATIAL_BYTES) return NULL;
    GEOSWKBReader *r = GEOSWKBReader_create_r(ctx);
    if (!r) return NULL;
    GEOSGeometry *g = GEOSWKBReader_read_r(ctx, r, data, (size_t)len);
    GEOSWKBReader_destroy_r(ctx, r);
    return g;
}

static GEOSGeometry *from_text(GEOSContextHandle_t ctx,
                               const unsigned char *data, uint64_t len) {
    if (!data || len < 2 || len > MAX_SPATIAL_BYTES || data[len-1] ||
        memchr(data, 0, (size_t)len-1)) return NULL;
    GEOSWKTReader *r = GEOSWKTReader_create_r(ctx);
    if (!r) return NULL;
    GEOSGeometry *g = GEOSWKTReader_read_r(ctx, r, (const char *)data);
    GEOSWKTReader_destroy_r(ctx, r);
    return g;
}

int32_t briar_topology_apply(int32_t operation,
        const unsigned char *left, uint64_t left_len,
        const unsigned char *right, uint64_t right_len,
        double number, int32_t segments, int32_t cap_style, int32_t join_style,
        double mitre, unsigned char *output, uint64_t capacity) {
    if (!output || capacity > MAX_SPATIAL_BYTES || !isfinite(number) ||
        !isfinite(mitre)) return -1;
    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1;
    int32_t status = -1;
    GEOSGeometry *a = operation == 0 ? from_text(ctx, left, left_len)
                                      : from_binary(ctx, left, left_len);
    GEOSGeometry *b = NULL, *result = NULL;
    unsigned char *data = NULL;
    size_t size = 0;
    if (!a) goto done;
    if ((operation >= 1 && operation <= 4) || operation == 20) {
        b = from_binary(ctx, right, right_len);
        if (!b) goto done;
    }
    if ((operation == 9 || operation == 10) &&
        (segments < 1 || segments > 4096 || cap_style < 1 || cap_style > 3 ||
         join_style < 1 || join_style > 3)) goto done;
    switch (operation) {
    case 0:
    case 13: result = a; a = NULL; break;
    case 1: result = GEOSIntersection_r(ctx, a, b); break;
    case 2: result = GEOSUnion_r(ctx, a, b); break;
    case 3: result = GEOSDifference_r(ctx, a, b); break;
    case 4: result = GEOSSymDifference_r(ctx, a, b); break;
    case 5: result = GEOSUnaryUnion_r(ctx, a); break;
    case 6: result = GEOSLineMerge_r(ctx, a); break;
    case 7: result = GEOSMakeValid_r(ctx, a); break;
    case 8:
        if (GEOSNormalize_r(ctx, a) != 0) goto done;
        result = a; a = NULL; break;
    case 9: result = GEOSBuffer_r(ctx, a, number, segments); break;
    case 10:
        result = GEOSBufferWithStyle_r(ctx, a, number, segments,
                                        cap_style, join_style, mitre);
        break;
    case 11: result = GEOSInterpolate_r(ctx, a, number); break;
    case 12: result = GEOSInterpolateNormalized_r(ctx, a, number); break;
    case 14: result = GEOSGetCentroid_r(ctx, a); break;
    case 15: result = GEOSBoundary_r(ctx, a); break;
    case 16: result = GEOSConvexHull_r(ctx, a); break;
    case 17: result = GEOSEnvelope_r(ctx, a); break;
    case 20: data = (unsigned char *)GEOSRelate_r(ctx, a, b); break;
    case 21: data = (unsigned char *)GEOSisValidReason_r(ctx, a); break;
    case 22: {
        GEOSWKTWriter *writer = GEOSWKTWriter_create_r(ctx);
        if (!writer) goto done;
        GEOSWKTWriter_setTrim_r(ctx, writer, 1);
        GEOSWKTWriter_setOutputDimension_r(ctx, writer,
            GEOSGeom_getCoordinateDimension_r(ctx, a) == 3 ? 3 : 2);
        data = (unsigned char *)GEOSWKTWriter_write_r(ctx, writer, a);
        GEOSWKTWriter_destroy_r(ctx, writer);
        break;
    }
    default: goto done;
    }
    if (result) {
#if GEOS_VERSION_MAJOR > 3 || (GEOS_VERSION_MAJOR == 3 && GEOS_VERSION_MINOR >= 12)
        /* Never silently discard a measure in an XY/XYZ-only writer. */
        if (GEOSHasM_r(ctx, result)) {
            status = -2;
            goto done;
        }
#endif
        GEOSWKBWriter *writer = GEOSWKBWriter_create_r(ctx);
        if (!writer) goto done;
        GEOSWKBWriter_setByteOrder_r(ctx, writer, 1);
        GEOSWKBWriter_setOutputDimension_r(ctx, writer,
            GEOSGeom_getCoordinateDimension_r(ctx, result) == 3 ? 3 : 2);
        data = GEOSWKBWriter_write_r(ctx, writer, result, &size);
        GEOSWKBWriter_destroy_r(ctx, writer);
    } else if (data) {
        size = strnlen((const char *)data, MAX_SPATIAL_BYTES+1);
    }
    if (!data || !size || size > MAX_SPATIAL_BYTES) goto done;
    if (size <= capacity) memcpy(output, data, size);
    status = (int32_t)size;
done:
    if (data) GEOSFree_r(ctx, data);
    if (result) GEOSGeom_destroy_r(ctx, result);
    if (b) GEOSGeom_destroy_r(ctx, b);
    if (a) GEOSGeom_destroy_r(ctx, a);
    GEOS_finish_r(ctx);
    return status;
}

/* Return a nonnegative measurement or boolean. GEOS boolean exception code
 * 2 and unsuccessful scalar calls are translated to the failure sentinel. */
double briar_topology_measure(int32_t operation,
        const unsigned char *left, uint64_t left_len,
        const unsigned char *right, uint64_t right_len,
        const unsigned char *pattern, uint64_t pattern_len) {
    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1.0;
    GEOSGeometry *a = from_binary(ctx, left, left_len);
    GEOSGeometry *b = NULL;
    double value = -1.0;
    char truth = 2;
    if (!a) goto done;
    if (operation < 20) {
        b = from_binary(ctx, right, right_len);
        if (!b) goto done;
    }
    switch (operation) {
    case 1: truth = GEOSEquals_r(ctx, a, b); break;
    case 2: truth = GEOSEqualsExact_r(ctx, a, b, 0.0); break;
    case 3: truth = GEOSIntersects_r(ctx, a, b); break;
    case 4: truth = GEOSCovers_r(ctx, a, b); break;
    case 5:
        if (pattern && pattern_len == 10 && !pattern[9] && !memchr(pattern, 0, 9))
            truth = GEOSRelatePattern_r(ctx, a, b, (const char *)pattern);
        break;
    case 6: if (!GEOSDistance_r(ctx, a, b, &value)) value = -1.0; break;
    case 7: value = GEOSProject_r(ctx, a, b); break;
    case 8: value = GEOSProjectNormalized_r(ctx, a, b); break;
    case 9: truth = GEOSContains_r(ctx, a, b); break;
    case 10: truth = GEOSWithin_r(ctx, a, b); break;
    case 11: truth = GEOSDisjoint_r(ctx, a, b); break;
    case 12: truth = GEOSCrosses_r(ctx, a, b); break;
    case 13: truth = GEOSOverlaps_r(ctx, a, b); break;
    case 14: truth = GEOSTouches_r(ctx, a, b); break;
    case 20: truth = GEOSisValid_r(ctx, a); break;
    case 21: truth = GEOSisClosed_r(ctx, a); break;
    case 22: if (!GEOSLength_r(ctx, a, &value)) value = -1.0; break;
    case 23: if (!GEOSArea_r(ctx, a, &value)) value = -1.0; break;
    case 24: truth = GEOSisSimple_r(ctx, a); break;
    case 25: truth = GEOSisRing_r(ctx, a); break;
    case 26: truth = GEOSisEmpty_r(ctx, a); break;
    case 27: value = GEOSGeomTypeId_r(ctx, a); break;
    default: break;
    }
    if (truth == 0 || truth == 1) value = truth;
done:
    if (b) GEOSGeom_destroy_r(ctx, b);
    if (a) GEOSGeom_destroy_r(ctx, a);
    GEOS_finish_r(ctx);
    return isfinite(value) && value >= 0.0 ? value : -1.0;
}
