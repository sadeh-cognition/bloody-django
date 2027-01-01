/* Bounded, synchronous adapters. No pointers cross calls. Paths are generated
 * internally, GDAL only opens the GTiff driver in our own /vsimem namespace.
 * Grid: six affine coefficients, width, height, EPSG code and optional byte
 * nodata (-1 means absent). Decisions about names, clones and metadata are in
 * Blood. The native side validates every slice and allocates GDAL resources.
 */
#include <gdal/gdal.h>
#include <gdal/gdal_utils.h>
#include <gdal/gdalwarper.h>
#include <gdal/ogr_srs_api.h>
#include <gdal/cpl_error.h>
#include <gdal/cpl_conv.h>
#include <gdal/cpl_vsi.h>
#include <stdatomic.h>
#include <stdint.h>
#include <math.h>
#include <string.h>
#include <stdio.h>

extern void briar_driver_register(void);

enum { CELLS = 1048576, TIFF_LIMIT = 16777216, TEXT_LIMIT = 262144 };

static void reserved_name(char name[96]) {
    static _Atomic uint64_t serial = 0;
    snprintf(name, 96, "/vsimem/briar-raster-extra-%llu.tif",
             (unsigned long long)atomic_fetch_add(&serial, 1));
}

static int whole(double d, int low, int high) {
    return d >= low && d <= high && d == (int)d;
}

static int cells(const double *g) {
    if (!whole(g[6], 1, 16384) || !whole(g[7], 1, 16384) ||
        g[6] * g[7] > CELLS || !whole(g[8], 1, 999999) || !whole(g[9], -1, 255))
        return 0;
    for (int i = 0; i < 6; i++)
        if (!isfinite(g[i]) || fabs(g[i]) > 1e15) return 0;
    return (int)(g[6] * g[7]);
}

static OGRSpatialReferenceH make_srs(int code) {
    OGRSpatialReferenceH srs = OSRNewSpatialReference(NULL);
    if (!srs) return NULL;
    if (OSRImportFromEPSG(srs, code) != OGRERR_NONE) {
        OSRDestroySpatialReference(srs);
        return NULL;
    }
    OSRSetAxisMappingStrategy(srs, OAMS_TRADITIONAL_GIS_ORDER);
    return srs;
}

/* Source pixels are copied into a MEM dataset, never borrowed by GDAL
 * after the call. A destination instead starts filled with nodata. */
static GDALDatasetH memory_grid(const double *g, const uint8_t *pixels, GDALDataType type) {
    GDALDriverH driver = GDALGetDriverByName("MEM");
    if (!driver) return NULL;
    int w = (int)g[6], h = (int)g[7];
    GDALDatasetH ds = GDALCreate(driver, "", w, h, 1, type, NULL);
    if (!ds) return NULL;
    GDALRasterBandH band = GDALGetRasterBand(ds, 1);
    OGRSpatialReferenceH srs = make_srs((int)g[8]);
    double gt[6];
    memcpy(gt, g, sizeof gt);
    int ok = band && srs && GDALSetSpatialRef(ds, srs) == CE_None &&
        GDALSetGeoTransform(ds, gt) == CE_None;
    if (srs) OSRDestroySpatialReference(srs);
    if (ok && g[9] >= 0) ok = GDALSetRasterNoDataValue(band, g[9]) == CE_None;
    if (ok && pixels)
        ok = GDALRasterIO(band, GF_Write, 0, 0, w, h, (void *)pixels, w, h, GDT_Byte, 0, 0) == CE_None;
    else if (ok)
        ok = GDALFillRaster(band, g[9] < 0 ? 0 : g[9], 0) == CE_None;
    if (ok) return ds;
    GDALClose(ds);
    return NULL;
}

int32_t briar_geotiff_encode(const double *grid, uint64_t ng,
        const uint8_t *pixels, uint64_t np, uint8_t *out, uint64_t cap) {
    if (!grid || ng != 10 || !pixels || !np || (uint64_t)cells(grid) != np ||
        !out || !cap || cap > TIFF_LIMIT) return -1;
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    char path[96];
    reserved_name(path);
    int32_t result = -1;
    GDALDatasetH src = memory_grid(grid, pixels, GDT_Byte);
    GDALDriverH tif = GDALGetDriverByName("GTiff");
    if (src && tif) {
        GDALDatasetH dst = GDALCreateCopy(tif, path, src, 1, NULL, NULL, NULL);
        if (dst) {
            GDALClose(dst);
            vsi_l_offset n = 0;
            GByte *bytes = VSIGetMemFileBuffer(path, &n, FALSE);
            if (bytes && n && n <= TIFF_LIMIT) {
                if (cap >= n) memcpy(out, bytes, n);
                result = (int32_t)n;
            }
        }
    }
    if (src) GDALClose(src);
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}

/* op=0 gives the GDALInfo report. op=1..4 copy single-line metadata
 * entries for DEFAULT and IMAGE_STRUCTURE. op=5 returns the GDAL band type. */
int32_t briar_geotiff_describe(const uint8_t *input, uint64_t n, int32_t op,
        uint8_t *out, uint64_t cap) {
    if (!input || n < 8 || n > TIFF_LIMIT || !out || !cap || cap > TEXT_LIMIT ||
        op < 0 || op > 5) return -1;
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    char path[96];
    reserved_name(path);
    int32_t result = -1;
    GDALDatasetH ds = NULL;
    VSILFILE *file = VSIFileFromMemBuffer(path, (GByte *)input, n, FALSE);
    if (!file) goto done;
    if (VSIFCloseL(file)) goto done;
    const char *allowed[] = { "GTiff", NULL };
    const char *options[] = { "GEOREF_SOURCES=INTERNAL", NULL };
    const char *siblings[] = { NULL };
    ds = GDALOpenEx(path, GDAL_OF_READONLY | GDAL_OF_RASTER, allowed, options, siblings);
    if (!ds || GDALGetRasterCount(ds) != 1 || GDALGetRasterXSize(ds) <= 0 ||
        GDALGetRasterYSize(ds) <= 0 || GDALGetRasterXSize(ds) > 16384 ||
        GDALGetRasterYSize(ds) > 16384 ||
        (int64_t)GDALGetRasterXSize(ds) * GDALGetRasterYSize(ds) > CELLS)
        goto done;
    GDALRasterBandH band = GDALGetRasterBand(ds, 1);
    if (!band) goto done;
    int type = GDALGetRasterDataType(band);
    if (type != GDT_Byte
#if GDAL_VERSION_NUM >= 3070000
        && type != GDT_Int8
#endif
    ) goto done;
    if (op == 5) { result = type; goto done; }
    if (!op) {
        char *info = GDALInfo(ds, NULL);
        if (info) {
            size_t length = strlen(info);
            if (length <= cap) {
                memcpy(out, info, length);
                result = (int32_t)length;
            }
            CPLFree(info);
        }
    } else {
        char **entries = GDALGetMetadata(op <= 2 ? ds : band, op % 2 ? "" : "IMAGE_STRUCTURE");
        size_t used = 0;
        for (; entries && *entries; entries++) {
            size_t length = strlen(*entries);
            if (length >= cap - used || strpbrk(*entries, "\r\n")) goto done;
            memcpy(out + used, *entries, length);
            used += length;
            out[used++] = '\n';
        }
        result = (int32_t)used;
    }
done:
    if (ds) GDALClose(ds);
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}

/* Geometry-only mode asks GDAL for the ideal affine transform and shape.
 * The caller allocates the exact destination buffer for a subsequent warp. */
int32_t briar_georaster_warp(const double *grid, uint64_t ng,
        const uint8_t *pixels, uint64_t np, double *target, uint64_t nt,
        int32_t type, double *out, uint64_t cap) {
    if (!grid || ng != 10 || !pixels || !np || (uint64_t)cells(grid) != np ||
        !target || nt != 10 || !whole(target[8], 1, 999999) || !out ||
        (type != 0 && type != GDT_Byte && type != GDT_Float32) ||
        (type && (!cap || cap != (uint64_t)cells(target)))) return -1;
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    int32_t result = -1;
    GDALDatasetH src = memory_grid(grid, pixels, GDT_Byte);
    GDALDatasetH dst = NULL;
    if (!src) goto done;
    if (!type) {
        OGRSpatialReferenceH srs = make_srs((int)target[8]);
        char *wkt = NULL;
        if (srs && OSRExportToWkt(srs, &wkt) == OGRERR_NONE && wkt)
            dst = GDALAutoCreateWarpedVRT(src, NULL, wkt, GRA_NearestNeighbour, 0.0, NULL);
        CPLFree(wkt);
        if (srs) OSRDestroySpatialReference(srs);
        if (!dst || GDALGetGeoTransform(dst, target) != CE_None) goto done;
        target[6] = GDALGetRasterXSize(dst);
        target[7] = GDALGetRasterYSize(dst);
        if (cells(target)) result = cells(target);
    } else {
        dst = memory_grid(target, NULL, (GDALDataType)type);
        if (!dst || GDALReprojectImage(src, NULL, dst, NULL, GRA_NearestNeighbour,
                                         0.0, 0.0, NULL, NULL, NULL) != CE_None) goto done;
        int w = (int)target[6], h = (int)target[7];
        GDALRasterBandH band = GDALGetRasterBand(dst, 1);
        if (band && GDALRasterIO(band, GF_Read, 0, 0, w, h, out, w, h, GDT_Float64, 0, 0) == CE_None)
            result = w*h;
    }
done:
    if (dst) GDALClose(dst);
    if (src) GDALClose(src);
    CPLPopErrorHandler();
    return result;
}

/* TIFF strips only. Allow two numeric block settings and a signedness bit.
 * No general-purpose GDAL creation options or filenames enter the bridge. */
int32_t briar_geotiff_pack(const double *grid, uint64_t ng,
        const uint8_t *pixels, uint64_t np, int32_t signed_byte,
        int32_t bx, int32_t by, uint8_t *out, uint64_t cap) {
    if (!grid || ng != 10 || !pixels || !np || (uint64_t)cells(grid) != np ||
        !out || !cap || cap > TIFF_LIMIT || (signed_byte != 0 && signed_byte != 1) ||
        bx < 0 || by < 0 || bx > grid[6] || by > grid[7]) return -1;
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    char path[96], blockx[48], blocky[48];
    reserved_name(path);
    snprintf(blockx, sizeof blockx, "BLOCKXSIZE=%d", bx);
    snprintf(blocky, sizeof blocky, "BLOCKYSIZE=%d", by);
    char *options[5] = { "COMPRESS=PACKBITS", NULL };
    int idx = 1;
    if (bx) options[idx++] = blockx;
    if (by) options[idx++] = blocky;
    GDALDataType type = GDT_Byte;
#if GDAL_VERSION_NUM >= 3070000
    if (signed_byte) type = GDT_Int8;
#else
    if (signed_byte) options[idx++] = "PIXELTYPE=SIGNEDBYTE";
#endif
    int32_t result = -1;
    int w = (int)grid[6], h = (int)grid[7];
    GDALDriverH tif = GDALGetDriverByName("GTiff");
    GDALDatasetH ds = tif ? GDALCreate(tif, path, w, h, 1, type, options) : NULL;
    if (!ds) goto done;
    GDALRasterBandH band = GDALGetRasterBand(ds, 1);
    OGRSpatialReferenceH srs = make_srs((int)grid[8]);
    double gt[6];
    memcpy(gt, grid, sizeof gt);
    int ok = band && srs && GDALSetSpatialRef(ds, srs) == CE_None &&
        GDALSetGeoTransform(ds, gt) == CE_None;
    if (srs) OSRDestroySpatialReference(srs);
    if (ok && grid[9] >= 0) ok = GDALSetRasterNoDataValue(band, grid[9]) == CE_None;
    if (ok) ok = GDALRasterIO(band, GF_Write, 0, 0, w, h, (void *)pixels, w, h, type, 0, 0) == CE_None;
#if GDAL_VERSION_NUM >= 3070000
    if (GDALClose(ds) != CE_None) ok = 0;
#else
    GDALClose(ds);
#endif
    if (ok) {
        vsi_l_offset n = 0;
        GByte *bytes = VSIGetMemFileBuffer(path, &n, FALSE);
        if (bytes && n && n <= TIFF_LIMIT) {
            if (cap >= n) memcpy(out, bytes, n);
            result = (int32_t)n;
        }
    }
done:
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}
