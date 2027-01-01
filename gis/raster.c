/* Read an owned, bounded snapshot from an in-memory GeoTIFF.
 * Avoid opening GDAL connection strings or resolving auxiliary files.
 */
#include <gdal/gdal.h>
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_vsi.h>
#include <gdal/cpl_error.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>
#include <math.h>

extern void briar_driver_register(void);

int32_t briar_read_geotiff(const uint8_t *input, uint64_t length,
        double *fields, uint64_t n, uint8_t *pixels, uint64_t capacity) {
    if (!input || length < 8 || length > 16777216 || !fields || n != 12 ||
            !pixels || !capacity || capacity > 16777216) return -1;
    briar_driver_register();
    static _Atomic uint64_t seq = 0;
    char name[96];
    snprintf(name, sizeof name, "/vsimem/briar-%llu.tif",
        (unsigned long long)atomic_fetch_add(&seq, 1));
    const char *allowed[] = { "GTiff", NULL };
    const char *options[] = { "GEOREF_SOURCES=INTERNAL", NULL };
    CPLPushErrorHandler(CPLQuietErrorHandler);
    VSILFILE *file = VSIFileFromMemBuffer(name, (GByte *)input, length, FALSE);
    if (!file) {
        CPLPopErrorHandler();
        return -1;
    }
    VSIFCloseL(file);
    int32_t result = -1;
    GDALDatasetH ds = GDALOpenEx(name, GDAL_OF_READONLY | GDAL_OF_RASTER,
        allowed, options, NULL);
    if (!ds) goto cleanup;
    int w = GDALGetRasterXSize(ds), h = GDALGetRasterYSize(ds);
    if (w < 1 || h < 1 || (int64_t)w*h > 16777216 || GDALGetRasterCount(ds) != 1)
        goto cleanup;
    GDALRasterBandH band = GDALGetRasterBand(ds, 1);
    if (!band || GDALGetRasterDataType(band) != GDT_Byte ||
            GDALGetRasterColorInterpretation(band) != GCI_GrayIndex ||
            !GDALGetDescription(band) || *GDALGetDescription(band)) goto cleanup;
    OGRSpatialReferenceH srs = GDALGetSpatialRef(ds);
    const char *authority = srs ? OSRGetAuthorityName(srs, NULL) : NULL;
    const char *code = srs ? OSRGetAuthorityCode(srs, NULL) : NULL;
    if (!code || !authority || strcmp(authority, "EPSG") ||
            GDALGetGeoTransform(ds, fields) != CE_None) goto cleanup;
    fields[6] = w;
    fields[7] = h;
    fields[8] = strtol(code, NULL, 10);
    int exists = 0;
    double nodata = GDALGetRasterNoDataValue(band, &exists);
    if (exists && (!isfinite(nodata) || nodata < 0 || nodata > 255 || nodata != (int)nodata))
        goto cleanup;
    fields[9] = exists ? nodata : -1;
    fields[10] = GDALGetRasterDataType(band);
    fields[11] = GDALGetRasterColorInterpretation(band);
    if ((uint64_t)w*h <= capacity && GDALRasterIO(band, GF_Read, 0, 0, w, h,
            pixels, w, h, GDT_Byte, 0, 0) != CE_None) goto cleanup;
    result = w*h;
cleanup:
    if (ds) GDALClose(ds);
    VSIUnlink(name);
    CPLPopErrorHandler();
    return result;
}
