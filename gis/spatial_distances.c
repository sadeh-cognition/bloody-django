/* Private SpatiaLite execution for spatial_distances.blood.
 * Row sets and attributes have statement-local lifetimes. Prepared parameter
 * values use the same tagged, length-bounded encoding as GeoStatement. */
#include <sqlite3.h>
#include <stdint.h>
#include <math.h>
#include <string.h>

int briar_spatial_with_rows(const unsigned char *, uint64_t, int (*)(sqlite3 *, void *), void *);
int briar_spatial_add_rows(sqlite3 *, const unsigned char *, uint64_t);

struct measurements {
    const unsigned char *related, *attributes, *query, *args;
    uint64_t related_len, attributes_len, query_len, args_len;
    unsigned char *out;
    uint64_t capacity;
    int projection;
};

static uint64_t word(const unsigned char *bytes) {
    uint64_t n = 0;
    for (unsigned i = 0; i < 8; ++i) n |= (uint64_t)bytes[i] << (8*i);
    return n;
}

static double real_number(uint64_t n) {
    double real;
    memcpy(&real, &n, sizeof(real));
    return real;
}

static int update_columns(sqlite3 *db, const unsigned char *src, uint64_t left) {
    static const char *sql = "UPDATE geo SET radius=?1, allowed_distance=?2,"
        "ref_point=GeomFromWKB(?3,?4) WHERE id=?5 RETURNING ref_point IS NULL";
    sqlite3_stmt *stmt = NULL;
    int ok = 0;
    if (!left) return 1;
    if (sqlite3_exec(db, "ALTER TABLE geo ADD COLUMN radius REAL;"
                         "ALTER TABLE geo ADD COLUMN allowed_distance REAL;"
                         "ALTER TABLE geo ADD COLUMN ref_point BLOB;BEGIN;",
                         NULL, NULL, NULL) != SQLITE_OK) goto done;
    if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) != SQLITE_OK) goto done;
    unsigned count = 0;
    while (left) {
        if (left < 40 || ++count > 4096) goto done;
        uint64_t id = word(src);
        double radius = real_number(word(src+8)), allowed = real_number(word(src+16));
        uint64_t srid = word(src+24), n = word(src+32);
        src += 40;
        left -= 40;
        if (id > INT64_MAX || !id || !isfinite(radius) || !isfinite(allowed)
            || srid > INT32_MAX || n > 8388608 || n > left) goto done;
        if (sqlite3_bind_double(stmt, 1, radius) != SQLITE_OK ||
            sqlite3_bind_double(stmt, 2, allowed) != SQLITE_OK ||
            (n ? sqlite3_bind_blob(stmt, 3, src, (int)n, SQLITE_STATIC) :
                 sqlite3_bind_null(stmt, 3)) != SQLITE_OK ||
            sqlite3_bind_int(stmt, 4, (int)srid) != SQLITE_OK ||
            sqlite3_bind_int64(stmt, 5, (sqlite3_int64)id) != SQLITE_OK ||
            sqlite3_step(stmt) != SQLITE_ROW || sqlite3_column_int(stmt, 0) != (n == 0) ||
            sqlite3_step(stmt) != SQLITE_DONE || sqlite3_reset(stmt) != SQLITE_OK) goto done;
        src += n;
        left -= n;
    }
    ok = sqlite3_exec(db, "COMMIT", NULL, NULL, NULL) == SQLITE_OK;
done:
    sqlite3_finalize(stmt);
    return ok;
}

static int distance_args(sqlite3_stmt *stmt, const unsigned char *src, uint64_t left) {
    int count = sqlite3_bind_parameter_count(stmt);
    if (count > 128) return 0;
    for (int i = 1; i <= count; ++i) {
        if (left < 9) return 0;
        int kind = *src++;
        uint64_t n = word(src);
        src += 8;
        left -= 9;
        int rc;
        if (kind == SQLITE_INTEGER && n <= INT64_MAX) {
            rc = sqlite3_bind_int64(stmt, i, (sqlite3_int64)n);
        } else if (kind == SQLITE_FLOAT) {
            double value = real_number(n);
            if (!isfinite(value)) return 0;
            rc = sqlite3_bind_double(stmt, i, value);
        } else {
            if (n > left) return 0;
            if (kind == SQLITE_TEXT) rc = sqlite3_bind_text(stmt, i, (const char *)src, (int)n, SQLITE_STATIC);
            else if (kind == SQLITE_BLOB) rc = sqlite3_bind_blob(stmt, i, src, (int)n, SQLITE_STATIC);
            else return 0;
            src += n;
            left -= n;
        }
        if (rc != SQLITE_OK) return 0;
    }
    return left == 0;
}

static int distance_authorize(void *ptr, int action, const char *table, const char *name,
                              const char *db, const char *origin) {
    (void)ptr; (void)db; (void)origin;
    if (action == SQLITE_SELECT) return SQLITE_OK;
    if (action == SQLITE_READ && table && (!strcmp(table, "geo") || !strcmp(table, "outer_geo")))
        return SQLITE_OK;
    if (action == SQLITE_FUNCTION && name) {
        static const char *const functions[] = {
            "ST_GeomFromWKB","ST_Union","Transform","Distance","PtDistWithin","Area",
            "ST_Length","GeodesicLength","GreatCircleLength","Perimeter","Coalesce","Count"
        };
        for (size_t i = 0; i < sizeof(functions)/sizeof(*functions); ++i)
            if (sqlite3_stricmp(name, functions[i]) == 0) return SQLITE_OK;
    }
    return SQLITE_DENY;
}

/* Return only integers, finite doubles and NULL. IDs are used to recover the
 * source names without round-tripping arbitrary strings through the adapter. */
static int distance_select(sqlite3 *db, void *ptr) {
    struct measurements *m = ptr;
    sqlite3_stmt *stmt = NULL;
    const char *tail = NULL;
    const char *query = (const char *)m->query;
    int result = -1, rc;
    uint64_t used = 0;
    if (m->related_len) {
        if (sqlite3_exec(db,"ALTER TABLE geo RENAME TO outer_geo",NULL,NULL,NULL) != SQLITE_OK ||
            briar_spatial_add_rows(db, m->related, m->related_len) != 0) goto done;
    }
    if (!update_columns(db, m->attributes, m->attributes_len)) goto done;
    if (m->projection) {
        if (sqlite3_prepare_v2(db, "SELECT InitSpatialMetadata(1)", -1, &stmt, NULL) != SQLITE_OK) goto done;
        if (sqlite3_step(stmt) != SQLITE_ROW || sqlite3_column_int(stmt,0) != 1) goto done;
        sqlite3_finalize(stmt);
        stmt = NULL;
    }
    if (sqlite3_exec(db, "PRAGMA query_only=ON", NULL, NULL, NULL) != SQLITE_OK) goto done;
    if (sqlite3_set_authorizer(db, distance_authorize, NULL) != SQLITE_OK) goto done;
    rc = sqlite3_prepare_v2(db, query, (int)m->query_len, &stmt, &tail);
    if (sqlite3_set_authorizer(db, NULL, NULL) != SQLITE_OK) goto done;
    if (rc != SQLITE_OK || !stmt || tail != query + m->query_len ||
        !sqlite3_stmt_readonly(stmt) || !distance_args(stmt, m->args, m->args_len)) goto done;
    int cols = sqlite3_column_count(stmt);
    if (cols < 1 || cols > 17) goto done;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        for (int i = 0; i < cols; ++i) {
            if (m->capacity-used < 9) goto done;
            int type = sqlite3_column_type(stmt, i);
            uint64_t value = 0;
            if (type == SQLITE_INTEGER) value = (uint64_t)sqlite3_column_int64(stmt, i);
            else if (type == SQLITE_FLOAT) {
                double d = sqlite3_column_double(stmt, i);
                if (!isfinite(d)) goto done;
                memcpy(&value, &d, sizeof(value));
            } else if (type != SQLITE_NULL) goto done;
            m->out[used++] = (unsigned char)type;
            for (unsigned j = 0; j < 8; ++j) m->out[used++] = (unsigned char)(value >> (j*8));
        }
    }
    if (rc == SQLITE_DONE) result = (int)used;
done:
    sqlite3_finalize(stmt);
    return result;
}

int32_t briar_spatial_distances(const unsigned char *source, uint64_t source_len,
                      const unsigned char *related, uint64_t related_len,
                      const unsigned char *attrs, uint64_t attrs_len,
                      const unsigned char *query, uint64_t query_len,
                      const unsigned char *args, uint64_t args_len,
                      int32_t projection, unsigned char *out, uint64_t capacity) {
    if (!query || !query_len || query_len > 16384 || memchr(query, 0, query_len)
        || (related_len && !related) || related_len > 16777216
        || (attrs_len && !attrs) || attrs_len > 16777216
        || (args_len && !args) || args_len > 33554432
        || !out || capacity > 1048576) return -1;
    struct measurements request = { related, attrs, query, args, related_len, attrs_len,
                                    query_len, args_len, out, capacity, projection };
    return briar_spatial_with_rows(source, source_len, distance_select, &request);
}
