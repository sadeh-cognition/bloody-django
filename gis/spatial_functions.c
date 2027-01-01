/* Read-only adapter for the closed expression compiler in spatial_functions.blood.
 * All geometry and scalar arguments are supplied as parameters. Database ownership
 * and input table creation belong to the common SpatiaLite row adapter. */
#include <sqlite3.h>
#include <stdint.h>
#include <string.h>
#include <math.h>

int briar_spatial_with_rows(const unsigned char *, uint64_t, int (*)(sqlite3 *, void *), void *);

#define FUNC_MAX (32u * 1024 * 1024)
struct function_call {
    const unsigned char *query, *args;
    unsigned char *out;
    uint64_t query_len, args_len, capacity, used;
    int projection;
    uint64_t intermediate;
};

/* The SELECT uses a materialized CTE, so an output-only bound would apply too
 * late to repeated literal or geometry expressions. Count bytes as each value
 * enters the CTE, before the next row can be evaluated. */
static void bounded(sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    struct function_call *call = sqlite3_user_data(ctx);
    if (argc != 1) { sqlite3_result_error(ctx, "One result expected", -1); return; }
    int type = sqlite3_value_type(argv[0]);
    uint64_t size = type == SQLITE_BLOB || type == SQLITE_TEXT ?
        (uint64_t)sqlite3_value_bytes(argv[0]) : 8;
    if (size > FUNC_MAX - call->intermediate) { sqlite3_result_error_toobig(ctx); return; }
    call->intermediate += size;
    sqlite3_result_value(ctx, argv[0]);
}

/* Leave the control statements and internal SpatiaLite metadata queries to the
 * adapter. The compiled statement may select only geo columns and builtins. */
static int authorize(void *unused, int op, const char *table, const char *name,
                     const char *db, const char *context) {
    (void)unused; (void)context; (void)db;
    if (op == SQLITE_SELECT) return SQLITE_OK;
    if (op == SQLITE_READ && table && !strcmp(table, "geo")) return SQLITE_OK;
    static const char *const names[] = {
        "briar_bounded","AsGeoJSON","AsGML","AsKML","AsSVG","ST_AsBinary","AsWKT","Azimuth",
        "GEOSMinimumBoundingCircle","Centroid","Difference","Envelope","ST_ForceLHR",
        "ST_GeomFromWKB","ST_GeomFromText","GeoHash","Intersection","IsValid",
        "Area","SUM","ClosestPoint","ST_Line_Locate_Point","MakeValid",
        "NumGeometries","ST_NPoints","PointOnSurface","ST_Reverse","ScaleCoords",
        "SnapToGrid","SymDifference","Transform","ST_Translate","ST_Union","Srid"
    };
    if (op == SQLITE_FUNCTION && name) {
        for (size_t i = 0; i < sizeof(names)/sizeof(*names); ++i)
            if (sqlite3_stricmp(name, names[i]) == 0) return SQLITE_OK;
    }
    return SQLITE_DENY;
}

static uint64_t unpack(const unsigned char *src) {
    uint64_t n = 0;
    for (int i = 7; i >= 0; --i) n = (n << 8) | src[i];
    return n;
}

static int bind_values(sqlite3_stmt *stmt, const unsigned char *p, uint64_t left) {
    int count = sqlite3_bind_parameter_count(stmt);
    if (count > 128) return 0;
    for (int i = 1; i <= count; ++i) {
        if (left < 9) return 0;
        int kind = *p++;
        uint64_t n = unpack(p);
        p += 8;
        left -= 9;
        int rc;
        if (kind == SQLITE_INTEGER && n <= INT64_MAX) {
            rc = sqlite3_bind_int64(stmt, i, (int64_t)n);
        } else if (kind == SQLITE_FLOAT) {
            double value;
            memcpy(&value, &n, sizeof(value));
            if (!isfinite(value)) return 0;
            rc = sqlite3_bind_double(stmt, i, value);
        } else {
            if (n > left) return 0;
            if (kind == SQLITE_TEXT) rc = sqlite3_bind_text(stmt, i, (const char *)p, (int)n, SQLITE_STATIC);
            else if (kind == SQLITE_BLOB) rc = sqlite3_bind_blob(stmt, i, p, (int)n, SQLITE_STATIC);
            else return 0;
            p += n;
            left -= n;
        }
        if (rc != SQLITE_OK) return 0;
    }
    return left == 0;
}

static int write_column(struct function_call *call, sqlite3_stmt *stmt, int col) {
    int kind = sqlite3_column_type(stmt, col);
    uint64_t value = 0, len = 0;
    const void *ptr = NULL;
    if (kind == SQLITE_INTEGER) {
        value = (uint64_t)sqlite3_column_int64(stmt, col);
    } else if (kind == SQLITE_FLOAT) {
        double real = sqlite3_column_double(stmt, col);
        if (!isfinite(real)) return 0;
        memcpy(&value, &real, sizeof(value));
    } else if (kind == SQLITE_BLOB || kind == SQLITE_TEXT) {
        ptr = sqlite3_column_blob(stmt, col);
        value = len = (uint64_t)sqlite3_column_bytes(stmt, col);
        if (len && !ptr) return 0;
    } else if (kind != SQLITE_NULL) return 0;
    if (len > FUNC_MAX - 9 || call->used > FUNC_MAX - 9 - len) return 0;
    if (call->used + 9 + len <= call->capacity) {
        unsigned char *dst = call->out + call->used;
        *dst++ = (unsigned char)kind;
        for (int i = 0; i < 8; ++i) *dst++ = (unsigned char)(value >> (i*8));
        if (len) memcpy(dst, ptr, len);
    }
    call->used += 9 + len;
    return 1;
}

static int select_rows(sqlite3 *db, void *ctx) {
    struct function_call *call = ctx;
    sqlite3_stmt *stmt = NULL;
    int rc, result = -1;
    const char *tail = NULL;
    const char *query = (const char *)call->query;
    if (call->projection) {
        if (sqlite3_prepare_v2(db, "SELECT InitSpatialMetadata(1)", -1, &stmt, NULL) != SQLITE_OK) goto done;
        if (sqlite3_step(stmt) != SQLITE_ROW || sqlite3_column_int(stmt, 0) != 1) goto done;
        sqlite3_finalize(stmt);
        stmt = NULL;
    }
    sqlite3_limit(db, SQLITE_LIMIT_LENGTH, FUNC_MAX);
    if (sqlite3_exec(db, "PRAGMA query_only=ON", NULL, NULL, NULL) != SQLITE_OK) goto done;
    if (sqlite3_create_function_v2(db, "briar_bounded", 1, SQLITE_UTF8 | SQLITE_DIRECTONLY,
                                    call, bounded, NULL, NULL, NULL) != SQLITE_OK) goto done;
    if (sqlite3_set_authorizer(db, authorize, NULL) != SQLITE_OK) goto done;
    rc = sqlite3_prepare_v2(db, query, (int)call->query_len, &stmt, &tail);
    if (sqlite3_set_authorizer(db, NULL, NULL) != SQLITE_OK) goto done;
    if (rc != SQLITE_OK || !stmt || tail != query + call->query_len || !sqlite3_stmt_readonly(stmt)) goto done;
    if (!bind_values(stmt, call->args, call->args_len)) goto done;
    int columns = sqlite3_column_count(stmt);
    if (columns < 2 || columns > 33) goto done;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        for (int col = 0; col < columns; ++col)
            if (!write_column(call, stmt, col)) goto done;
    }
    if (rc == SQLITE_DONE) result = (int)call->used;
done:
    sqlite3_finalize(stmt);
    return result;
}

int32_t briar_spatial_functions(const unsigned char *src, uint64_t len,
                 const unsigned char *query, uint64_t query_len,
                 const unsigned char *args, uint64_t args_len, int32_t projection,
                 unsigned char *out, uint64_t capacity) {
    if (!query || !query_len || query_len > 16384 || memchr(query, 0, query_len)
        || (args_len && !args) || args_len > FUNC_MAX || !out || capacity > FUNC_MAX) return -1;
    struct function_call call = {query, args, out, query_len, args_len, capacity, 0, projection, 0};
    return briar_spatial_with_rows(src, len, select_rows, &call);
}
