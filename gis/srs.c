/* One GDAL operation per call. Handles and borrowed strings never escape
 * this translation unit. Blood validates the closed input grammars before
 * calling these low-level routines. No OSRSetFromUserInput entry point. */
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_conv.h>
#include <gdal/cpl_error.h>
#include <gdal/gdal_version.h>
#include <stdint.h>
#include <string.h>

static int terminated(const unsigned char *p, uint64_t size, uint64_t limit) {
    return p && size && size <= limit && p[size - 1] == 0 &&
           !memchr(p, 0, (size_t)size - 1);
}

/* -1 GDAL failure, -2 absent attribute, -3 insufficient output space. */
static int32_t copy_value(const char *text, unsigned char *out, uint64_t capacity) {
    if (!text) return -2;
    if (!out || !capacity || capacity > 262144) return -3;
    size_t n = strnlen(text, (size_t)capacity + 1);
    if (n > capacity) return -3;
    memcpy(out, text, n);
    return (int32_t)n;
}

static OGRSpatialReferenceH open_reference(const unsigned char *src, uint64_t size,
                                          int32_t format, int32_t epsg) {
    if (!terminated(src, size, 65537) || OSRGetPROJEnableNetwork()) return NULL;
    OGRSpatialReferenceH srs = OSRNewSpatialReference(NULL);
    if (!srs) return NULL;
    OGRErr result = OGRERR_FAILURE;
    if (format == 1 && epsg > 0) {
        result = OSRImportFromEPSG(srs, epsg);
    } else if (format == 2) {
        /* OSRImportFromWkt takes a mutable cursor. Supply owned storage. */
        char *buf = CPLStrdup((const char *)src);
        char *cursor = buf;
        if (buf) result = OSRImportFromWkt(srs, &cursor);
        CPLFree(buf);
    } else if (format == 3) {
        result = OSRImportFromProj4(srs, (const char *)src);
    }
    if (result == OGRERR_NONE) return srs;
    OSRDestroySpatialReference(srs);
    return NULL;
}

int32_t briar_srs_export(const unsigned char *src, uint64_t size, int32_t format,
                         int32_t epsg, int32_t operation,
                         unsigned char *out, uint64_t capacity) {
    int32_t written = -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRSpatialReferenceH srs = open_reference(src, size, format, epsg);
    if (srs) {
        OGRErr status = OGRERR_FAILURE;
        char *text = NULL;
        switch (operation) {
        case 1: status = OSRExportToWkt(srs, &text); break;
        case 2: status = OSRExportToPrettyWkt(srs, &text, 0); break;
        case 3: status = OSRExportToProj4(srs, &text); break;
#if GDAL_VERSION_NUM < GDAL_COMPUTE_VERSION(3, 9, 0)
        case 4: status = OSRExportToXML(srs, &text, NULL); break;
#endif
        case 5:
            if (OSRMorphToESRI(srs) == OGRERR_NONE)
                status = OSRExportToWkt(srs, &text);
            break;
        case 6:
            if (OSRMorphFromESRI(srs) == OGRERR_NONE)
                status = OSRExportToWkt(srs, &text);
            break;
        }
        if (status == OGRERR_NONE && text) written = copy_value(text, out, capacity);
        CPLFree(text);
        OSRDestroySpatialReference(srs);
    }
    CPLPopErrorHandler();
    return written;
}

int32_t briar_srs_field(const unsigned char *wkt, uint64_t size, int32_t operation,
                        const unsigned char *key, uint64_t key_size, int32_t child,
                        double *number, uint64_t count,
                        unsigned char *out, uint64_t capacity) {
    if (!terminated(key, key_size, 513) || !number || count != 1 || child < 0)
        return -1;
    int32_t written = -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRSpatialReferenceH srs = open_reference(wkt, size, 2, 0);
    if (srs) {
        const char *target = *key ? (const char *)key : NULL;
        const char *text = "";
        char *unit = NULL;
        switch (operation) {
        case 1: text = OSRGetName(srs); break;
        case 2: text = target ? OSRGetAttrValue(srs, target, child) : NULL; break;
        case 3: text = OSRGetAuthorityName(srs, target); break;
        case 4: text = OSRGetAuthorityCode(srs, target); break;
        case 5: *number = OSRGetAngularUnits(srs, &unit); text = unit; break;
        case 6: *number = OSRGetLinearUnits(srs, &unit); text = unit; break;
        case 7: *number = OSRIsProjected(srs); break;
        case 8: *number = OSRIsGeographic(srs); break;
        case 9: *number = OSRIsLocal(srs); break;
        case 10: *number = OSRValidate(srs); break;
        case 11: *number = GDAL_VERSION_NUM; break;
        default: goto done;
        }
        written = copy_value(text, out, capacity);
done:
        OSRDestroySpatialReference(srs);
    }
    CPLPopErrorHandler();
    return written;
}

int32_t briar_srs_transform(const unsigned char *source, uint64_t src_size, int32_t src_order,
                            const unsigned char *dest, uint64_t dst_size, int32_t dst_order,
                            double *point, uint64_t count) {
    if ((count != 0 && count != 3) || (count && !point) ||
        (src_order != 0 && src_order != 1) || (dst_order != 0 && dst_order != 1)) return -1;
    int32_t result = -1;
    CPLPushErrorHandler(CPLQuietErrorHandler);
    OGRSpatialReferenceH src = open_reference(source, src_size, 2, 0);
    OGRSpatialReferenceH dst = open_reference(dest, dst_size, 2, 0);
    if (src && dst) {
        OSRSetAxisMappingStrategy(src, src_order ? OAMS_AUTHORITY_COMPLIANT : OAMS_TRADITIONAL_GIS_ORDER);
        OSRSetAxisMappingStrategy(dst, dst_order ? OAMS_AUTHORITY_COMPLIANT : OAMS_TRADITIONAL_GIS_ORDER);
        OGRCoordinateTransformationH ct = OCTNewCoordinateTransformation(src, dst);
        if (ct) {
            if (!count || OCTTransform(ct, 1, &point[0], &point[1], &point[2])) result = 0;
            OCTDestroyCoordinateTransformation(ct);
        }
    }
    if (src) OSRDestroySpatialReference(src);
    if (dst) OSRDestroySpatialReference(dst);
    CPLPopErrorHandler();
    return result;
}
