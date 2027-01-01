/* A restricted GDAL file bridge. Physical filesystem paths stay in Blood.
 * Native filenames are unique and never taken from the input. */
#include <gdal/gdal.h>
#include <gdal/cpl_error.h>
#include <gdal/cpl_conv.h>
#include <gdal/cpl_vsi.h>
#include <stdatomic.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>

extern void briar_driver_register(void);

enum { ARCHIVE_LIMIT = 16777216, AUX_LIMIT = 65536, GRID_LIMIT = 1048576 };

/* Never expose a process address as an application-visible identifier. */
uint64_t briar_geotiff_identity(void) {
    static _Atomic uint64_t serial = 1;
    return atomic_fetch_add(&serial, 1);
}

static int32_t read_vsi(const char *path, uint8_t *out, uint64_t cap) {
    vsi_l_offset n = 0;
    GByte *bytes = VSIGetMemFileBuffer(path, &n, FALSE);
    if (!bytes || !n || n > ARCHIVE_LIMIT) return -1;
    if (cap >= n) memcpy(out, bytes, n);
    return (int32_t)n;
}

int32_t briar_geotiff_has_int8(void) {
#if GDAL_VERSION_NUM >= 3070000
    return 1;
#else
    return 0;
#endif
}

/* Each live slot owns its own copy, not a pointer into Blood memory.
 * A callback can retain a copy of the shelf, so protect the lifetime of
 * VSIGetMemFileBuffer through the last memcpy against concurrent release. */
static pthread_mutex_t slot_lock = PTHREAD_MUTEX_INITIALIZER;
int32_t briar_geotiff_slot(uint64_t id, int32_t op,
        const uint8_t *input, uint64_t n, uint8_t *out, uint64_t cap) {
    if (!id || !input || !n || n > ARCHIVE_LIMIT || !out || !cap ||
            cap > ARCHIVE_LIMIT || op < 0 || op > 2) return -1;
    char path[96];
    snprintf(path, sizeof path, "/vsimem/briar-slot-%llu.tif", (unsigned long long)id);
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    int32_t result = -1;
    pthread_mutex_lock(&slot_lock);
    if (op == 0) {
        VSILFILE *f = VSIFOpenL(path, "wb");
        if (f) {
            size_t count = VSIFWriteL(input, 1, n, f);
            if (!VSIFCloseL(f) && count == n) result = (int32_t)n;
            else VSIUnlink(path);
        }
    } else if (op == 1) result = read_vsi(path, out, cap);
    else if (!VSIUnlink(path)) result = 0;
    pthread_mutex_unlock(&slot_lock);
    CPLPopErrorHandler();
    return result;
}

/* A single bounded archive member with a fixed, non-traversing path.
 * Only receives our own archived bytes from a verified Blood receipt. */
int32_t briar_geotiff_archive(int32_t op, const uint8_t *input, uint64_t n,
        uint8_t *out, uint64_t cap) {
    if (!input || !n || n > ARCHIVE_LIMIT || !out || !cap || cap > ARCHIVE_LIMIT ||
            (op != 0 && op != 1)) return -1;
    char path[96], member[160];
    snprintf(path, sizeof path, "/vsimem/briar-zip-%llu.zip",
             (unsigned long long)briar_geotiff_identity());
    snprintf(member, sizeof member, "/vsizip/%s/raster.tif", path);
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    int32_t result = -1;
    if (op == 0) {
        void *zip = CPLCreateZip(path, NULL);
        if (!zip) goto done;
        int ok = CPLCreateFileInZip(zip, "raster.tif", NULL) == CE_None;
        if (ok) {
            ok = CPLWriteFileInZip(zip, input, (int)n) == CE_None;
            if (CPLCloseFileInZip(zip) != CE_None) ok = 0;
        }
        if (CPLCloseZip(zip) != CE_None) ok = 0;
        if (ok) result = read_vsi(path, out, cap);
    } else {
        VSILFILE *f = VSIFileFromMemBuffer(path, (GByte *)input, n, FALSE);
        if (!f || VSIFCloseL(f)) goto done;
        f = VSIFOpenL(member, "rb");
        if (!f) goto done;
        size_t count = VSIFReadL(out, 1, cap, f);
        uint8_t extra;
        if (count == cap && !VSIFReadL(&extra, 1, 1, f)) result = (int32_t)cap;
        if (VSIFCloseL(f)) result = -1;
    }
done:
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}

/* Compute and close the read-only dataset before collecting its native
 * GDAL persistent auxiliary metadata. No external PAM file is loaded. */
int32_t briar_geotiff_stats(const uint8_t *input, uint64_t n, int32_t approximate,
        double *stats, uint64_t count, uint8_t *xml, uint64_t cap) {
    if (!input || n < 8 || n > ARCHIVE_LIMIT || !stats || count != 4 ||
        !xml || !cap || cap > AUX_LIMIT || (approximate != 0 && approximate != 1)) return -1;
    char path[96], aux[112];
    snprintf(path, sizeof path, "/vsimem/briar-stats-%llu.tif",
             (unsigned long long)briar_geotiff_identity());
    snprintf(aux, sizeof aux, "%s.aux.xml", path);
    briar_driver_register();
    CPLPushErrorHandler(CPLQuietErrorHandler);
    int32_t result = -1;
    VSILFILE *file = VSIFileFromMemBuffer(path, (GByte *)input, n, FALSE);
    if (!file || VSIFCloseL(file)) goto done;
    const char *allowed[] = { "GTiff", NULL };
    const char *options[] = { "GEOREF_SOURCES=INTERNAL", NULL };
    GDALDatasetH ds = GDALOpenEx(path, GDAL_OF_READONLY | GDAL_OF_RASTER, allowed, options, NULL);
    if (!ds) goto done;
    GDALRasterBandH band = GDALGetRasterBand(ds, 1);
    int valid = band && GDALGetRasterCount(ds) == 1 &&
        GDALGetRasterDataType(band) == GDT_Byte &&
        GDALGetRasterXSize(ds) > 0 && GDALGetRasterXSize(ds) <= 16384 &&
        GDALGetRasterYSize(ds) > 0 && GDALGetRasterYSize(ds) <= 16384 &&
        (int64_t)GDALGetRasterXSize(ds)*GDALGetRasterYSize(ds) <= GRID_LIMIT;
    if (valid) valid = GDALComputeRasterStatistics(band, approximate, stats, stats+1,
                                                   stats+2, stats+3, NULL, NULL) == CE_None;
    GDALClose(ds);
    if (valid) result = read_vsi(aux, xml, cap);
done:
    VSIUnlink(aux);
    VSIUnlink(path);
    CPLPopErrorHandler();
    return result;
}
