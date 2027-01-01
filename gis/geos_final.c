/* Borrowed geometry inputs validated by GeometryReader. This is the one
 * path retaining the original WKT with M/ZM dimensions for comparison. */
#include <geos_c.h>
#include <stdint.h>
#include <string.h>

#if GEOS_VERSION_MAJOR > 3 || (GEOS_VERSION_MAJOR == 3 && GEOS_VERSION_MINOR >= 12)
static GEOSGeometry *identity_parse(GEOSContextHandle_t ctx,
    const unsigned char *data, uint64_t size, int32_t text) {
    if (!data || size < 5 || size > 8388608) return NULL;
    if (text) {
        if (data[size - 1] || memchr(data, 0, size - 1)) return NULL;
        GEOSWKTReader *r = GEOSWKTReader_create_r(ctx);
        if (!r) return NULL;
        GEOSGeometry *shape = GEOSWKTReader_read_r(ctx, r, (const char *)data);
        GEOSWKTReader_destroy_r(ctx, r);
        return shape;
    }
    GEOSWKBReader *r = GEOSWKBReader_create_r(ctx);
    if (!r) return NULL;
    GEOSGeometry *shape = GEOSWKBReader_read_r(ctx, r, data, size);
    GEOSWKBReader_destroy_r(ctx, r);
    return shape;
}
#endif

int32_t briar_geos_identical(const unsigned char *left, uint64_t size, int32_t text,
    const unsigned char *right, uint64_t size2, int32_t text2) {
#if GEOS_VERSION_MAJOR > 3 || (GEOS_VERSION_MAJOR == 3 && GEOS_VERSION_MINOR >= 12)
    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1;
    GEOSGeometry *a = identity_parse(ctx, left, size, text);
    GEOSGeometry *b = identity_parse(ctx, right, size2, text2);
    int status = (a && b) ? GEOSEqualsIdentical_r(ctx, a, b) : -1;
    if (a) GEOSGeom_destroy_r(ctx, a);
    if (b) GEOSGeom_destroy_r(ctx, b);
    GEOS_finish_r(ctx);
    return status;
#else
    (void)left; (void)size; (void)text; (void)right; (void)size2; (void)text2;
    return -2;
#endif
}
