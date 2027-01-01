#include <stdint.h>

// Compare the identities of two borrowed WKB buffers without exposing
// native addresses to user code. No pointer outlives this call.
int32_t briar_geo_same_buffer(const uint8_t *a, uint64_t n, const uint8_t *b, uint64_t m) {
    if (!a || !b || !n || !m) return -1;
    return a == b;
}
