/* Copy GDAL-owned strings into bounded Blood buffers. No native handle escapes.
 * The driver manager is global. Serialize initialization with lookups here.
 */
#include <gdal/gdal.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>

static pthread_mutex_t registry = PTHREAD_MUTEX_INITIALIZER;

int32_t briar_driver_count(void) {
    pthread_mutex_lock(&registry);
    int count = GDALGetDriverCount();
    pthread_mutex_unlock(&registry);
    return count;
}

void briar_driver_register(void) {
    pthread_mutex_lock(&registry);
    if (!GDALGetDriverCount()) GDALAllRegister();
    pthread_mutex_unlock(&registry);
}

int32_t briar_driver_name(const unsigned char *name, uint64_t size,
                          int32_t index, unsigned char *out, uint64_t capacity) {
    if (!size || name[size-1] != 0 || memchr(name, 0, size-1)) return -1;
    pthread_mutex_lock(&registry);
    GDALDriverH driver = index < 0 ? GDALGetDriverByName((const char *)name)
        : index < GDALGetDriverCount() ? GDALGetDriver(index) : NULL;
    const char *value = driver ? GDALGetDriverShortName(driver) : NULL;
    int32_t wrote = -1;
    if (value) {
        size_t length = strlen(value);
        if (length <= capacity && length <= INT32_MAX) {
            memcpy(out, value, length);
            wrote = (int32_t)length;
        }
    }
    pthread_mutex_unlock(&registry);
    return wrote;
}
