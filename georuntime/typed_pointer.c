/* A type-tagged C allocation owned by a linear Blood slot.
 * Handles never come from the application's integer input variant. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

struct geo_cell {
    uint32_t type;
    union {
        uintptr_t token;
        float scalar;
    } value;
    char string[];
};

uint64_t briar_geo_cell_new(uint32_t type, uint64_t token, double number,
                            const unsigned char *p, size_t n) {
    if (type > 2 || n > SIZE_MAX - 1 - sizeof(struct geo_cell)) return 0;
    struct geo_cell *cell = calloc(1, sizeof(*cell) + n + 1);
    if (!cell) return 0;
    cell->type = type;
    if (type == 0) cell->value.token = (uintptr_t)token;
    if (type == 1) cell->value.scalar = (float)number;
    if (type == 2 && n) memcpy(cell->string, p, n);
    return (uint64_t)(uintptr_t)cell;
}

static struct geo_cell *geo_cell(uint64_t owner) {
    return (struct geo_cell *)(uintptr_t)owner;
}

uint32_t briar_geo_cell_kind(uint64_t owner) {
    return owner ? geo_cell(owner)->type : UINT32_MAX;
}

uint64_t briar_geo_cell_identity(uint64_t owner) {
    if (!owner) return 0;
    struct geo_cell *cell = geo_cell(owner);
    switch (cell->type) {
        case 0: return (uint64_t)cell->value.token;
        case 1: return (uint64_t)(uintptr_t)&cell->value.scalar;
        case 2: return (uint64_t)(uintptr_t)cell->string;
        default: return 0;
    }
}

double briar_geo_cell_float(uint64_t owner) {
    if (!owner || geo_cell(owner)->type != 1) return 0.0;
    const float *p = &geo_cell(owner)->value.scalar;
    return (double)*p;
}

void briar_geo_cell_drop(uint64_t owner) {
    free(geo_cell(owner));
}
