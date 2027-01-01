/* Borrow only canonical WKB first validated by Blood's GeometryReader. */
#include <geos_c.h>
#include <stdint.h>
#include <math.h>

#define EXTRA_LIMIT (8u * 1024u * 1024u)

int32_t briar_geos_inspect(const unsigned char *data, uint64_t size,
        int32_t query, double *out, uint64_t available) {
    if (!data || size < 5 || size > EXTRA_LIMIT || !out || available != 4) return -1;
    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1;
    int32_t status = -1;
    GEOSWKBReader *r = GEOSWKBReader_create_r(ctx);
    GEOSGeometry *g = r ? GEOSWKBReader_read_r(ctx, r, data, size) : NULL;
    if (!g) goto done;
    if (query == 0) {
        int dim = GEOSGeom_getDimensions_r(ctx, g);
        if (dim >= -1 && dim <= 2) {
            out[0] = dim;
            status = 0;
        }
    } else if (query == 1) {
        if (GEOSGeom_getExtent_r(ctx, g, out, out+1, out+2, out+3) &&
            isfinite(out[0]) && isfinite(out[1]) && isfinite(out[2]) && isfinite(out[3]))
            status = 0;
    } else if (query == 2) {
        const GEOSCoordSequence *seq = GEOSGeom_getCoordSeq_r(ctx, g);
        char ccw = 0;
        if (seq && GEOSCoordSeq_isCCW_r(ctx, seq, &ccw)) {
            out[0] = ccw;
            status = 0;
        }
    }
done:
    if (g) GEOSGeom_destroy_r(ctx, g);
    if (r) GEOSWKBReader_destroy_r(ctx, r);
    GEOS_finish_r(ctx);
    return status;
}

/* Prepare one target once per batch. Dependents are destroyed before their
 * owners. Return no partial result to Blood if any predicate fails. */
int32_t briar_geos_prepared_batch(const unsigned char *target,uint64_t size,
        const unsigned char *group,uint64_t group_size,int32_t test,
        unsigned char *results,uint64_t count) {
    if (!target || size < 5 || size > EXTRA_LIMIT || !group || group_size < 9 ||
        group_size > EXTRA_LIMIT || !results || !count || count > EXTRA_LIMIT/5)
        return -1;
    GEOSContextHandle_t ctx = GEOS_init_r();
    if (!ctx) return -1;
    int32_t status = -1;
    GEOSWKBReader *r = GEOSWKBReader_create_r(ctx);
    GEOSGeometry *a = r ? GEOSWKBReader_read_r(ctx, r, target, size) : NULL;
    GEOSGeometry *b = r ? GEOSWKBReader_read_r(ctx, r, group, group_size) : NULL;
    const GEOSPreparedGeometry *p = a ? GEOSPrepare_r(ctx, a) : NULL;
    if (!p || !b || GEOSGeomTypeId_r(ctx, b) != GEOS_GEOMETRYCOLLECTION ||
        GEOSGetNumGeometries_r(ctx, b) != (int)count) goto done;
    for (int i = 0; i < (int)count; ++i) {
        const GEOSGeometry *q = GEOSGetGeometryN_r(ctx, b, i);
        char value;
        if (!q) goto done;
        switch (test) {
        case 0: value = GEOSPreparedContains_r(ctx,p,q); break;
        case 1: value = GEOSPreparedIntersects_r(ctx,p,q); break;
        case 2: value = GEOSPreparedCovers_r(ctx,p,q); break;
        case 3: value = GEOSPreparedCrosses_r(ctx,p,q); break;
        case 4: value = GEOSPreparedDisjoint_r(ctx,p,q); break;
        case 5: value = GEOSPreparedOverlaps_r(ctx,p,q); break;
        case 6: value = GEOSPreparedTouches_r(ctx,p,q); break;
        case 7: value = GEOSPreparedWithin_r(ctx,p,q); break;
        default: goto done;
        }
        if (value != 0 && value != 1) goto done;
        results[i] = (unsigned char)value;
    }
    status = 0;
done:
    if (p) GEOSPreparedGeom_destroy_r(ctx,p);
    if (b) GEOSGeom_destroy_r(ctx,b);
    if (a) GEOSGeom_destroy_r(ctx,a);
    if (r) GEOSWKBReader_destroy_r(ctx,r);
    GEOS_finish_r(ctx);
    return status;
}
