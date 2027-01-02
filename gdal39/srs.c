/* Private Linux ABI for the pinned GDAL shared object. The wheel doesn't
 * ship headers. Keep GDAL's opaque handles and borrowed diagnostics here. */
#include <stdint.h>
#include <string.h>

typedef void *OGRSpatialReferenceH;
typedef void (*ErrorHandler)(int, int, const char *);
extern const char *GDALVersionInfo(const char *);
extern int OSRGetPROJEnableNetwork(void);
extern OGRSpatialReferenceH OSRNewSpatialReference(const char *);
extern void OSRDestroySpatialReference(OGRSpatialReferenceH);
extern int OSRSetFromUserInputEx(OGRSpatialReferenceH, const char *, const char *const *);
extern int OSRExportToWkt(OGRSpatialReferenceH, char **);
extern void VSIFree(void *);
extern void CPLPushErrorHandlerEx(ErrorHandler, void *);
extern void CPLPopErrorHandler(void);
extern void *CPLGetErrorHandlerUserData(void);

struct diagnostic {
    unsigned char *out;
    size_t capacity;
    size_t written;
};

static void first_error(int severity, int number, const char *text) {
    (void)number;
    struct diagnostic *message = CPLGetErrorHandlerUserData();
    /* GDAL's CE_Failure and CE_Fatal are mapped to ERROR by GeoDjango. */
    if (!message || severity < 3 || !text || message->written) return;
    size_t size = strlen(text);
    if (size > message->capacity) size = message->capacity;
    memcpy(message->out, text, size);
    message->written = size;
}

/* Return bytes of WKT, or negative bytes of the first real error event.
 * Zero means no usable result. Never fall back to OSRSetFromUserInput(). */
int32_t briar_gdal39_import(const unsigned char *input, uint64_t size,
                            unsigned char *out, uint64_t capacity) {
    static const char *const options[] = {
        "ALLOW_FILE_ACCESS=NO", "ALLOW_NETWORK_ACCESS=NO", NULL
    };
    if (!input || size < 2 || size > 65537 || input[size-1] != 0 ||
        memchr(input, 0, size-1) || !out || !capacity || capacity > 65536) return 0;
    const char *version = GDALVersionInfo("RELEASE_NAME");
    if (!version || strcmp(version, "3.10.3") || OSRGetPROJEnableNetwork()) return 0;
    struct diagnostic message = {out, capacity, 0};
    CPLPushErrorHandlerEx(first_error, &message);
    OGRSpatialReferenceH ref = OSRNewSpatialReference(NULL);
    char *wkt = NULL;
    int32_t result = 0;
    if (ref && OSRSetFromUserInputEx(ref, (const char *)input, options) == 0 &&
        OSRExportToWkt(ref, &wkt) == 0 && wkt && !message.written) {
        size_t length = strlen(wkt);
        if (length <= capacity) {
            memcpy(out, wkt, length);
            result = (int32_t)length;
        }
    }
    if (wkt) VSIFree(wkt);
    if (ref) OSRDestroySpatialReference(ref);
    CPLPopErrorHandler();
    return message.written ? -(int32_t)message.written : result;
}
