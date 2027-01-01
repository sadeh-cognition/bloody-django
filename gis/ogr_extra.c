/*
 * Scoped GDAL adapter. No native handle or allocation crosses the ABI.
 * The Blood layer validates WKT/WKB and owns all user-visible metadata.
 */
#include <gdal/ogr_api.h>
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_conv.h>
#include <gdal/cpl_error.h>
#include <stdint.h>
#include <string.h>
#include <strings.h>

/* Standalone LinearRings have no WKB tag. A private prefix on a standard
 * LineString WKB transports this exact sequence through a child operation,
 * avoiding the decimal truncation of WKT. Public WKB never uses this tag. */
static OGRGeometryH ogr_copy_line(OGRGeometryH source, OGRwkbGeometryType kind) {
    if (wkbFlatten(OGR_G_GetGeometryType(source)) != wkbLineString) return NULL;
    OGRGeometryH result = OGR_G_CreateGeometry(kind);
    if (!result) return NULL;
    int z = OGR_G_Is3D(source), m = OGR_G_IsMeasured(source);
    OGR_G_Set3D(result, z);
    OGR_G_SetMeasured(result, m);
    int n = OGR_G_GetPointCount(source);
    for (int i = 0; i < n; ++i) {
        double x = 0, y = 0, height = 0, measure = 0;
        OGR_G_GetPointZM(source, i, &x, &y, &height, &measure);
        if (z && m) OGR_G_AddPointZM(result, x, y, height, measure);
        else if (z) OGR_G_AddPoint(result, x, y, height);
        else if (m) OGR_G_AddPointM(result, x, y, measure);
        else OGR_G_AddPoint_2D(result, x, y);
    }
    if (OGR_G_GetPointCount(result) == n) return result;
    OGR_G_DestroyGeometry(result);
    return NULL;
}

static OGRGeometryH ogr_read(const uint8_t *src, uint64_t len) {
    OGRGeometryH geom = NULL;
    if (!src || !len || len > 8388608U) return NULL;
    if (*src == 255) {
        if (len < 10 || OGR_G_CreateFromWkb(src+1, NULL, &geom, (int)len-1) != OGRERR_NONE || !geom)
            goto failed;
        OGRGeometryH ring = ogr_copy_line(geom, wkbLinearRing);
        OGR_G_DestroyGeometry(geom);
        return ring;
    }
    if (*src <= 1) {
        if (OGR_G_CreateFromWkb(src, NULL, &geom, (int)len) != OGRERR_NONE)
            goto failed;
    } else {
        if (src[len-1] != 0 || memchr(src, 0, len-1)) return NULL;
        char *copy = CPLStrdup((const char *)src);
        if (!copy) return NULL;
        char *at = copy;
        OGRErr status = OGRERR_FAILURE;
        /* OGR's generic factory does not accept a standalone ring. */
        if (!strncasecmp(at, "LINEARRING", 10)) {
            geom = OGR_G_CreateGeometry(wkbLinearRing);
            if (geom) status = OGR_G_ImportFromWkt(geom, &at);
        } else status = OGR_G_CreateFromWkt(&at, NULL, &geom);
        int valid = status == OGRERR_NONE && at && !*at;
        CPLFree(copy);
        if (!valid) goto failed;
    }
    return geom;
failed:
    if (geom) OGR_G_DestroyGeometry(geom);
    return NULL;
}

int32_t briar_ogr_describe(const uint8_t *src, uint64_t len,
                           int32_t *meta, uint64_t count, double *measures, uint64_t n,
                           uint8_t *out, uint64_t capacity) {
    if (!meta || count < 8 || !measures || n < 5 || !out) return -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRGeometryH geom = ogr_read(src, len);
    int32_t result = -1;
    if (!geom) goto done;
    const char *name = OGR_G_GetGeometryName(geom);
    if (!name || strlen(name) > capacity || strlen(name) > INT32_MAX) goto done;
    meta[0] = (int32_t)OGR_G_GetGeometryType(geom);
    meta[1] = OGR_G_GetCoordinateDimension(geom);
    meta[2] = OGR_G_Is3D(geom);
    meta[3] = OGR_G_IsMeasured(geom);
    meta[4] = OGR_G_IsEmpty(geom);
    meta[5] = OGR_G_HasCurveGeometry(geom, 0);
    meta[6] = OGR_G_GetGeometryCount(geom);
    meta[7] = OGR_G_GetPointCount(geom);
    OGREnvelope box = {0};
    OGR_G_GetEnvelope(geom, &box);
    measures[0] = box.MinX;
    measures[1] = box.MinY;
    measures[2] = box.MaxX;
    measures[3] = box.MaxY;
    measures[4] = OGR_G_Area(geom);
    result = (int32_t)strlen(name);
    memcpy(out, name, (size_t)result);
done:
    if (geom) OGR_G_DestroyGeometry(geom);
    CPLPopErrorHandler();
    return result;
}

int32_t briar_ogr_positions(const uint8_t *src, uint64_t len, double *positions, uint64_t count) {
    if (!positions || !count) return -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRGeometryH geom = ogr_read(src, len);
    int32_t result = -1;
    if (!geom) goto done;
    int n = OGR_G_GetPointCount(geom);
    if (n <= 0 || (uint64_t)n > count/4) goto done;
    for (int i = 0; i < n; ++i) {
        double *p = positions + 4*(size_t)i;
        OGR_G_GetPointZM(geom, i, p, p+1, p+2, p+3);
    }
    result = n;
done:
    if (geom) OGR_G_DestroyGeometry(geom);
    CPLPopErrorHandler();
    return result;
}

/* Return the number of bytes needed, or -1 on failure. Encoding 0 is
 * internal transport. Linear rings have no standalone WKB representation. */
static int32_t ogr_write(OGRGeometryH geom, int32_t format, uint8_t *out, uint64_t cap) {
    if (format == 0 && !strcmp(OGR_G_GetGeometryName(geom), "LINEARRING")) {
        OGRGeometryH line = ogr_copy_line(geom, wkbLineString);
        if (!line || !cap) { if (line) OGR_G_DestroyGeometry(line); return -1; }
        int32_t n = ogr_write(line, 2, out+1, cap-1);
        OGR_G_DestroyGeometry(line);
        if (n <= 0 || n >= INT32_MAX) return -1;
        if ((uint64_t)n < cap) *out = 255;
        return n+1;
    }
    if (format == 0) format = 2;
    if (format == 2) {
        int n = OGR_G_WkbSize(geom);
        if (n <= 0) return -1;
        if ((uint64_t)n > cap) return n;
        OGRErr err = OGR_G_IsMeasured(geom)
            ? OGR_G_ExportToIsoWkb(geom, wkbNDR, out)
            : OGR_G_ExportToWkb(geom, wkbNDR, out);
        return err == OGRERR_NONE ? n : -1;
    }
    char *text = NULL;
    if (format == 1) {
        OGRErr err = OGR_G_IsMeasured(geom)
            ? OGR_G_ExportToIsoWkt(geom, &text)
            : OGR_G_ExportToWkt(geom, &text);
        if (err != OGRERR_NONE) { CPLFree(text); return -1; }
    } else if (format == 3) text = OGR_G_ExportToGML(geom);
    else if (format == 4) text = OGR_G_ExportToJson(geom);
    if (!text) return -1;
    size_t n = strlen(text);
    if (n && n <= cap && n <= INT32_MAX) memcpy(out, text, n);
    CPLFree(text);
    return n && n <= INT32_MAX ? (int32_t)n : -1;
}

int32_t briar_ogr_bytes(const uint8_t *src, uint64_t len, const uint8_t *other, uint64_t size,
                       int32_t operation, int32_t index, int32_t format, uint8_t *out, uint64_t cap) {
    if (!out || !cap) return -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRGeometryH geom = ogr_read(src, len), rhs = NULL, owned = NULL, value = geom;
    int32_t result = -1;
    if (!geom) goto done;
    switch (operation) {
    case 0: break;
    case 1: OGR_G_Set3D(geom, index != 0); break;
    case 2: OGR_G_SetMeasured(geom, index != 0); break;
    case 3: owned = OGR_G_CreateGeometry(wkbPoint);
        if (!owned || OGR_G_Centroid(geom, owned) != OGRERR_NONE) goto done;
        value = owned; break;
    case 4:
        if (index < 0 || index >= OGR_G_GetGeometryCount(geom)) goto done;
        value = OGR_G_GetGeometryRef(geom, index); break;
    case 5: owned = value = OGR_G_GetLinearGeometry(geom, 0.0, NULL); break;
    case 6: owned = value = OGR_G_GetCurveGeometry(geom, NULL); break;
    case 7: OGR_G_CloseRings(geom); break;
    case 8: case 9: case 10: case 11: case 12:
        rhs = ogr_read(other, size);
        if (!rhs) goto done;
        if (operation == 8) {
            if (OGR_G_AddGeometry(geom, rhs) != OGRERR_NONE) goto done;
        } else if (operation == 9) owned = value = OGR_G_Difference(geom, rhs);
        else if (operation == 10) owned = value = OGR_G_Intersection(geom, rhs);
        else if (operation == 11) owned = value = OGR_G_SymDifference(geom, rhs);
        else owned = value = OGR_G_Union(geom, rhs);
        break;
    default: goto done;
    }
    if (value) result = ogr_write(value, format, out, cap);
done:
    if (owned) OGR_G_DestroyGeometry(owned);
    if (rhs) OGR_G_DestroyGeometry(rhs);
    if (geom) OGR_G_DestroyGeometry(geom);
    CPLPopErrorHandler();
    return result;
}

int32_t briar_ogr_predicate(const uint8_t *src, uint64_t len, const uint8_t *other,
                           uint64_t size, int32_t operation) {
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRGeometryH a = ogr_read(src, len), b = ogr_read(other, size);
    int32_t result = -1;
    if (!a || !b) goto done;
    CPLErrorReset();
    switch (operation) {
    case 0: result = OGR_G_Equals(a,b); break;
    case 1: result = OGR_G_Contains(a,b); break;
    case 2: result = OGR_G_Crosses(a,b); break;
    case 3: result = OGR_G_Disjoint(a,b); break;
    case 4: result = OGR_G_Intersects(a,b); break;
    case 5: result = OGR_G_Overlaps(a,b); break;
    case 6: result = OGR_G_Touches(a,b); break;
    case 7: result = OGR_G_Within(a,b); break;
    }
    if (CPLGetLastErrorType() >= CE_Failure) result = -1;
done:
    if (a) OGR_G_DestroyGeometry(a);
    if (b) OGR_G_DestroyGeometry(b);
    CPLPopErrorHandler();
    return result;
}

/* Only numeric EPSG codes can reach the projection database. Never enable
 * network access. The caller chooses axis order explicitly at both ends. */
int32_t briar_ogr_transform(const uint8_t *src, uint64_t len, int32_t from, int32_t to,
                            int32_t source_axis, int32_t target_axis, uint8_t *out, uint64_t cap) {
    if (!out || !cap || from <= 0 || to <= 0 || OSRGetPROJEnableNetwork()) return -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRGeometryH geom = ogr_read(src, len);
    OGRSpatialReferenceH a = OSRNewSpatialReference(NULL), b = OSRNewSpatialReference(NULL);
    OGRCoordinateTransformationH ct = NULL;
    int32_t result = -1;
    if (!geom || !a || !b || OSRImportFromEPSG(a, from) != OGRERR_NONE ||
        OSRImportFromEPSG(b, to) != OGRERR_NONE) goto done;
    OSRSetAxisMappingStrategy(a, source_axis ? OAMS_AUTHORITY_COMPLIANT : OAMS_TRADITIONAL_GIS_ORDER);
    OSRSetAxisMappingStrategy(b, target_axis ? OAMS_AUTHORITY_COMPLIANT : OAMS_TRADITIONAL_GIS_ORDER);
    ct = OCTNewCoordinateTransformation(a,b);
    if (ct && OGR_G_Transform(geom, ct) == OGRERR_NONE) result = ogr_write(geom,0,out,cap);
done:
    if (geom) OGR_G_DestroyGeometry(geom);
    if (ct) OCTDestroyCoordinateTransformation(ct);
    if (a) OSRDestroySpatialReference(a);
    if (b) OSRDestroySpatialReference(b);
    CPLPopErrorHandler();
    return result;
}
