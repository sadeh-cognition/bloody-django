/* Private, call-local SQLite + SpatiaLite execution for the GIS package.
 * Only C translation units in this package receive initialized handles.
 * The Blood ABI uses owned values, bounded slices and typed operations. */
#include <stdint.h>
#include <limits.h>
#include <string.h>
#include <sqlite3.h>
#include <spatialite.h>

static uint32_t spatial_read32(const unsigned char *p) {
    return p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

int briar_spatial_add_rows(sqlite3 *db,const unsigned char *src,uint64_t len) {
    sqlite3_stmt *insert = NULL;
    int result = -1;
    if (!db || !src || len < 4 || len > 16777216) return -1;
    uint32_t count = spatial_read32(src);
    if (count > 4096) return -1;
    src += 4;
    len -= 4;
    if (sqlite3_exec(db, "PRAGMA temp_store=MEMORY;CREATE TABLE geo(id INTEGER PRIMARY KEY,"
                         "name TEXT NOT NULL,geom BLOB);BEGIN;", NULL, NULL, NULL) != SQLITE_OK) goto done;
    if (sqlite3_prepare_v2(db, "INSERT INTO geo VALUES(?1,?2,CASE WHEN typeof(?3)='text' "
                           "THEN GeomFromText(?3,?4) ELSE GeomFromWKB(?3,?4) END) RETURNING geom IS NULL",
                           -1, &insert, NULL) != SQLITE_OK) goto done;
    for (uint32_t i=0; i<count; ++i) {
        if (len < 20) goto done;
        uint64_t id = spatial_read32(src) | ((uint64_t)spatial_read32(src+4) << 32);
        uint32_t srid = spatial_read32(src+8);
        uint32_t name = spatial_read32(src+12), size = spatial_read32(src+16);
        src += 20;
        len -= 20;
        if (!id || id > INT64_MAX || (srid > INT_MAX && srid != UINT32_MAX) ||
            name > 4096 || size > 8388608 || name+size > len || memchr(src,0,name)) goto done;
        if (sqlite3_bind_int64(insert,1,(sqlite3_int64)id) != SQLITE_OK ||
            sqlite3_bind_text(insert,2,(const char*)src,(int)name,SQLITE_STATIC) != SQLITE_OK ||
            (!size ? sqlite3_bind_null(insert,3) : src[name] == 'G' ?
                    sqlite3_bind_text(insert,3,(const char*)src+name,(int)size,SQLITE_STATIC) :
                    sqlite3_bind_blob(insert,3,src+name,(int)size,SQLITE_STATIC)) != SQLITE_OK ||
            sqlite3_bind_int(insert,4,srid == UINT32_MAX ? -1 : (int)srid) != SQLITE_OK ||
            sqlite3_step(insert) != SQLITE_ROW || sqlite3_column_int(insert,0) != (size == 0) ||
            sqlite3_step(insert) != SQLITE_DONE || sqlite3_reset(insert) != SQLITE_OK) goto done;
        src += name+size;
        len -= name+size;
    }
    if (len != 0 || sqlite3_exec(db,"COMMIT",NULL,NULL,NULL) != SQLITE_OK) goto done;
    result = 0;
done:
    sqlite3_finalize(insert);
    return result;
}

int briar_spatial_with_rows(const unsigned char *src, uint64_t len,
                            int (*run)(sqlite3 *, void *), void *context) {
    sqlite3 *db = NULL;
    void *cache = NULL;
    int result = -1;
    if (!src || len < 4 || len > 16777216 || !run) return -1;
    int mode = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_MEMORY | SQLITE_OPEN_NOMUTEX;
    if (sqlite3_open_v2(":memory:", &db, mode, NULL) != SQLITE_OK) goto done;
    cache = spatialite_alloc_connection();
    if (!cache) goto done;
    spatialite_init_ex(db, cache, 0);
    sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 33554432);
    sqlite3_limit(db, SQLITE_LIMIT_SQL_LENGTH, 1048576);
    if (briar_spatial_add_rows(db,src,len)) goto done;
    result = run(db, context);
done:
    if (db) {
        sqlite3_stmt *left;
        while ((left = sqlite3_next_stmt(db,NULL)) != NULL) sqlite3_finalize(left);
        sqlite3_close(db);
    }
    if (cache) spatialite_cleanup_ex(cache);
    return result;
}
