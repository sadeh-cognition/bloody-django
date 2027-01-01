/* Schema creation uses only typed descriptors. Inspection consumes a trusted,
 * self-contained SQLite image on a separate read-only connection. No extension
 * loading, file paths, SQL input, persistent handles or caller-owned pointers. */
#include <sqlite3.h>
#include <spatialite.h>
#include <stdint.h>
#include <string.h>

#define MAX_IMAGE (32u * 1024 * 1024)
struct schema_reader { const unsigned char *p; uint64_t remaining; };

static int identifier(struct schema_reader *input, char *out) {
    if (!input->remaining) return 0;
    unsigned n = *input->p++;
    if (!n || n > 128 || n > --input->remaining) return 0;
    for (unsigned i = 0; i < n; ++i) {
        unsigned char c = input->p[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
            (i && c >= '0' && c <= '9') || c == '_')) return 0;
        out[i] = (char)c;
    }
    out[n] = 0;
    input->p += n;
    input->remaining -= n;
    return 1;
}

static int exec_ddl(sqlite3 *db, char *sql) {
    if (!sql) return 0;
    int success = sqlite3_exec(db, sql, NULL, NULL, NULL) == SQLITE_OK;
    sqlite3_free(sql);
    return success;
}

static int add_column(sqlite3 *db, const char *table, const char *name,
                      unsigned kind, unsigned param, unsigned dim) {
    static const char *const types[] = { "GEOMETRY","POINT","LINESTRING","POLYGON","MULTIPOINT",
        "MULTILINESTRING","MULTIPOLYGON","GEOMETRYCOLLECTION" };
    static const char *const scalar[] = {"INTEGER","BIGINT","REAL","DATE","DATETIME","TIME"};
    if (kind >= 11 && kind <= 16) {
        return exec_ddl(db,sqlite3_mprintf("ALTER TABLE \"%w\" ADD COLUMN \"%w\" %s NOT NULL",
                                          table, name, scalar[kind-11]));
    }
    if (kind == 10 && param && param <= 1048576) {
        return exec_ddl(db,sqlite3_mprintf("ALTER TABLE \"%w\" ADD COLUMN \"%w\" VARCHAR(%u) NOT NULL",
                                          table, name, param));
    }
    if (kind >= sizeof(types)/sizeof(*types) || !param || param > INT32_MAX ||
        (dim != 2 && dim != 3)) return 0;
    sqlite3_stmt *stmt = NULL;
    int ok = 0;
    const char *srid = "SELECT InsertEpsgSrid(?1) WHERE NOT EXISTS "
                       "(SELECT 1 FROM spatial_ref_sys WHERE srid=?1)";
    if (sqlite3_prepare_v2(db, srid, -1, &stmt, NULL) != SQLITE_OK ||
        sqlite3_bind_int(stmt, 1, (int)param) != SQLITE_OK) goto done;
    int rc = sqlite3_step(stmt);
    if (rc != SQLITE_DONE && (rc != SQLITE_ROW || sqlite3_column_int(stmt,0) != 1)) goto done;
    sqlite3_finalize(stmt);
    stmt = NULL;
    if (sqlite3_prepare_v2(db,"SELECT AddGeometryColumn(?1,?2,?3,?4,?5,1)",-1,&stmt,NULL) != SQLITE_OK ||
        sqlite3_bind_text(stmt,1,table,-1,SQLITE_STATIC) != SQLITE_OK ||
        sqlite3_bind_text(stmt,2,name,-1,SQLITE_STATIC) != SQLITE_OK ||
        sqlite3_bind_int(stmt,3,(int)param) != SQLITE_OK ||
        sqlite3_bind_text(stmt,4,types[kind],-1,SQLITE_STATIC) != SQLITE_OK ||
        sqlite3_bind_text(stmt,5,dim == 3 ? "XYZ" : "XY",-1,SQLITE_STATIC) != SQLITE_OK) goto done;
    ok = sqlite3_step(stmt) == SQLITE_ROW && sqlite3_column_int(stmt,0) == 1;
done:
    sqlite3_finalize(stmt);
    return ok;
}

static int create_image(sqlite3 *db, struct schema_reader input, unsigned char *out, uint64_t capacity) {
    if (!exec_ddl(db, sqlite3_mprintf("SELECT InitSpatialMetadata(1,'NONE')"))) return -1;
    unsigned tables = 0, columns = 0;
    while (input.remaining) {
        char table[129];
        if (!identifier(&input,table) || ++tables > 16 || !input.remaining) return -1;
        if (!exec_ddl(db,sqlite3_mprintf("CREATE TABLE \"%w\" (id INTEGER PRIMARY KEY)",table))) return -1;
        unsigned count = *input.p++;
        input.remaining--;
        if (!count || count > 127 || (columns += count) > 256) return -1;
        for (unsigned i = 0; i < count; ++i) {
            char name[129];
            if (!identifier(&input,name) || input.remaining < 6) return -1;
            const unsigned char *p = input.p;
            unsigned param = p[1] | ((unsigned)p[2]<<8) | ((unsigned)p[3]<<16) | ((unsigned)p[4]<<24);
            if (!add_column(db, table, name, p[0], param, p[5])) return -1;
            input.p += 6;
            input.remaining -= 6;
        }
    }
    sqlite3_int64 bytes = 0;
    unsigned char *snapshot = sqlite3_serialize(db,"main",&bytes,0);
    int ok = snapshot && bytes > 0 && bytes <= MAX_IMAGE;
    if (ok && (uint64_t)bytes <= capacity) memcpy(out,snapshot,(size_t)bytes);
    sqlite3_free(snapshot);
    return ok ? (int)bytes : -1;
}

static void write_int(unsigned char **out,uint64_t n) {
    for (unsigned i = 0; i < 8; ++i) *(*out)++ = (unsigned char)(n >> (8*i));
}

static int progress(void *limit) {
    unsigned *budget = limit;
    return !--*budget;
}

static int inspect_image(sqlite3 *db, struct schema_reader table, const unsigned char *input,
                         uint64_t bytes, unsigned char *out, uint64_t capacity) {
    char name[129];
    if (!identifier(&table,name) || table.remaining || !input || bytes < 100 || bytes > MAX_IMAGE ||
        memcmp(input,"SQLite format 3\0",16) || input[18] != 1 || input[19] != 1) return -1;
    /* SQLite can alter a deserialized buffer. Give it its own allocation. */
    unsigned char *copy = sqlite3_malloc64(bytes);
    if (!copy) return -1;
    memcpy(copy,input,(size_t)bytes);
    if (sqlite3_deserialize(db,"main",copy,(sqlite3_int64)bytes,(sqlite3_int64)bytes,
        SQLITE_DESERIALIZE_FREEONCLOSE | SQLITE_DESERIALIZE_READONLY) != SQLITE_OK) return -1;
    sqlite3_stmt *s = NULL;
    unsigned char *dst = out;
    unsigned budget = 10000;
    sqlite3_progress_handler(db,1000,progress,&budget);
    sqlite3_limit(db,SQLITE_LIMIT_ATTACHED,0);
    sqlite3_limit(db,SQLITE_LIMIT_LENGTH,1048576);
    int result = -1;
    if (sqlite3_db_config(db,SQLITE_DBCONFIG_DEFENSIVE,1,NULL) != SQLITE_OK ||
        sqlite3_db_config(db,SQLITE_DBCONFIG_TRUSTED_SCHEMA,0,NULL) != SQLITE_OK ||
        sqlite3_exec(db,"PRAGMA query_only=ON;PRAGMA temp_store=MEMORY",NULL,NULL,NULL) != SQLITE_OK) goto done;
    const char *sql =
        "SELECT p.name,p.type,p.\"notnull\",p.pk,g.srid,g.geometry_type,"
        "CASE WHEN typeof(g.coord_dimension)='text' THEN "
        "CASE WHEN instr(g.coord_dimension,'Z')>0 THEN 3 ELSE 2 END ELSE g.coord_dimension END "
        "FROM pragma_table_info(?1) p LEFT JOIN geometry_columns g "
        "ON g.f_table_name=lower(?1) AND g.f_geometry_column=lower(p.name) ORDER BY p.cid";
    if (sqlite3_prepare_v2(db,sql,-1,&s,NULL) != SQLITE_OK ||
        sqlite3_bind_text(s,1,name,-1,SQLITE_STATIC) != SQLITE_OK) goto done;
    int rc, columns = 0;
    while ((rc = sqlite3_step(s)) == SQLITE_ROW) {
        if (++columns > 128 || (uint64_t)(dst-out)+312 > capacity) goto done;
        for (int i = 0; i < 2; ++i) {
            const unsigned char *text = sqlite3_column_text(s,i);
            int n = sqlite3_column_bytes(s,i);
            if (!text || n < 0 || n > 128 || memchr(text,0,(size_t)n)) goto done;
            write_int(&dst,(uint64_t)n);
            memcpy(dst,text,(size_t)n);
            dst += n;
        }
        for (int i = 2; i < 7; ++i) {
            int type = sqlite3_column_type(s,i);
            if (type != SQLITE_INTEGER && type != SQLITE_NULL) goto done;
            write_int(&dst,type == SQLITE_INTEGER ? (uint64_t)sqlite3_column_int64(s,i) : UINT64_MAX);
        }
    }
    if (rc == SQLITE_DONE && columns) result = (int)(dst-out);
done:
    sqlite3_progress_handler(db,0,NULL,NULL);
    sqlite3_finalize(s);
    return result;
}

int32_t briar_spatial_inspect(int32_t create,const unsigned char *input,uint64_t input_len,
                              const unsigned char *request,uint64_t request_len,
                              unsigned char *out,uint64_t capacity) {
    if (!request || !request_len || request_len > 65536 || !out || capacity > MAX_IMAGE) return -1;
    struct schema_reader descriptor = {request,request_len};
    int result = -1;
    sqlite3 *db = NULL;
    void *cache = NULL;
    if (sqlite3_open_v2(":memory:",&db,SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE |
        SQLITE_OPEN_NOMUTEX | SQLITE_OPEN_MEMORY,NULL) != SQLITE_OK) goto done;
    if (create == 1) {
        cache = spatialite_alloc_connection();
        if (!cache) goto done;
        spatialite_init_ex(db,cache,0);
        result = create_image(db,descriptor,out,capacity);
    } else if (create == 0) {
        result = inspect_image(db,descriptor,input,input_len,out,capacity);
    }
done:
    if (db) {
        sqlite3_stmt *left;
        while ((left = sqlite3_next_stmt(db,NULL)) != NULL) sqlite3_finalize(left);
        sqlite3_close(db);
    }
    if (cache) spatialite_cleanup_ex(cache);
    return result;
}
