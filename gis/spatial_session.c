/* A short-lived, private SQLite connection for each transaction. The
 * command list contains operation names and bound parameters, never SQL. */
#include <sqlite3.h>
#include <spatialite.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int briar_spatial_ddl(sqlite3 *db,const char *op,char *args);

static const struct { const char *name, *sql; } commands[] = {
    {"ensure", "SELECT InsertEpsgSrid(CAST(?1 AS INTEGER)) WHERE NOT EXISTS (SELECT 1 FROM spatial_ref_sys WHERE srid=?1)"},
    {"tables", "SELECT name FROM sqlite_master WHERE type='table' AND name=?1"},
    {"registry", "SELECT name FROM pragma_table_info('geometry_columns') ORDER BY cid"},
    {"metadata", "SELECT f_geometry_column,geometry_type,coord_dimension,srid,spatial_index_enabled "
                 "FROM geometry_columns WHERE f_table_name=?1 ORDER BY f_geometry_column"},
    {"columns", "SELECT name FROM pragma_table_info(?1) ORDER BY cid"},
    {"spindex", "SELECT CheckSpatialIndex(?1,?2)"},
    {"definition", "SELECT sql FROM sqlite_master WHERE type='table' AND name=?1"},
    {"catalog", "SELECT srid,auth_name,auth_srid,srtext,proj4text FROM spatial_ref_sys WHERE srid=?1"},
    {"insert", "INSERT INTO places(id,name,point,registered,active) VALUES(?1,?2,GeomFromText(?3,4326),NULLIF(?4,''),?5)"},
    {"attach", "INSERT INTO related(place,point,shape) VALUES(?1,GeomFromText(?2,4326),GeomFromText(?3,4326))"},
    {"read", "SELECT X(point),Y(point),Srid(point) FROM places WHERE id=?1"},
    {"value", "SELECT X(v),Y(v),Srid(v) FROM (SELECT Transform(MakePoint(CAST(?1 AS REAL),CAST(?2 AS REAL),"
              " CAST(?3 AS INTEGER)),CAST(?4 AS INTEGER)) v FROM places ORDER BY id LIMIT 1)"},
    {"copy", "UPDATE places SET secondary=point WHERE id=?1"},
    {"project", "UPDATE places SET projected=Transform(point,3857) WHERE id=?1"},
    {"secondary", "SELECT X(secondary),Y(secondary),Srid(secondary) FROM places WHERE id=?1"},
    {"projected", "SELECT X(projected),Y(projected),Srid(projected) FROM places WHERE id=?1"},
    {"points", "UPDATE places SET secondary=GeomFromText(?2,4326),projected=Transform(GeomFromText(?2,4326),3857) WHERE id=?1"},
    {"translate", "UPDATE places SET point=ST_Translate(point,CAST(?2 AS REAL),CAST(?3 AS REAL),0) WHERE id=?1"},
    {"update", "UPDATE places SET point=MakePoint(CAST(?2 AS REAL),CAST(?3 AS REAL),4326) WHERE name=?1"},
    {"extent", "SELECT MbrMinX(e),MbrMinY(e),MbrMaxX(e),MbrMaxY(e) FROM (SELECT Extent(point) e FROM places WHERE name=?1)"},
    {"group", "SELECT p.name,Min(Distance(r.point,c.point)),Count(r.place) FROM places p JOIN places c ON c.id=?1 "
              "LEFT JOIN related r ON r.place=p.id GROUP BY p.name ORDER BY p.name"},
    {"only", "SELECT name,Count(point) FROM places GROUP BY id,name ORDER BY id"},
    {"defer", "SELECT id,AsText(point),Count(point) FROM places GROUP BY id,point ORDER BY id"},
    {"region", "INSERT INTO regions(id,shape) VALUES(?1,GeomFromText(?2,4326))"},
    {"subcount", "SELECT Count(*) FROM places WHERE id IN (SELECT r.id FROM regions r JOIN places p ON p.name=?1 WHERE Contains(r.shape,p.point))"},
    {"day", "SELECT DISTINCT datetime(date(registered)) FROM places WHERE registered IS NOT NULL ORDER BY 1"},
    {"min", "SELECT min(registered) FROM places"},
    {"boolean", "SELECT active FROM places WHERE id=?1"},
    {"indexes", "SELECT l.name,i.name FROM pragma_index_list('places') l JOIN pragma_index_info(l.name) i ORDER BY l.name,i.seqno"},
};

static int apply_command(sqlite3 *db, char *line, char *out, size_t cap, size_t *written)
{
    char *tag = strsep(&line, "\t");
    if (!strncmp(tag,"ddl.",4)) return briar_spatial_ddl(db,tag+4,line);
    const char *sql = NULL;
    char *generated = NULL;
    sqlite3_stmt *stmt = NULL;
    int success = 0;
    for (size_t i = 0; i < sizeof commands / sizeof *commands; ++i) {
        if (!strcmp(tag, commands[i].name)) { sql = commands[i].sql; break; }
    }
    if (!strcmp(tag, "index") || !strcmp(tag, "drop")) {
        const char *key = strsep(&line, "\t");
        if (!key || !*key || strlen(key) > 128 || line) return 0;
        generated = sqlite3_mprintf(!strcmp(tag, "index") ?
            "CREATE INDEX \"%w\" ON places(point)" : "DROP INDEX \"%w\"", key);
        sql = generated;
    }
    if (!sql || sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) != SQLITE_OK) goto done;
    for (int i = 1; i <= sqlite3_bind_parameter_count(stmt); ++i) {
        char *data = strsep(&line, "\t");
        if (!data || sqlite3_bind_text(stmt, i, data, -1, SQLITE_STATIC) != SQLITE_OK) goto done;
    }
    if (line) goto done;
    int rc;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        if (!strcmp(tag, "ensure")) {
            if (sqlite3_column_int(stmt, 0) != 1) goto done;
            continue;
        }
        for (int i = 0; i < sqlite3_column_count(stmt); ++i) {
            const char *value = (const char *)sqlite3_column_text(stmt, i);
            if (!value) {
                if (sqlite3_column_type(stmt, i) != SQLITE_NULL) goto done;
                value = "\\N";
            }
            size_t n = strlen(value);
            if (strpbrk(value, "\t\r\n") || n + 2 > cap - *written) goto done;
            if (i) out[(*written)++] = '\t';
            memcpy(out + *written, value, n);
            *written += n;
        }
        out[(*written)++] = '\n';
    }
    success = rc == SQLITE_DONE;
done:
    sqlite3_finalize(stmt);
    sqlite3_free(generated);
    return success;
}

int32_t briar_spatial_session(const uint8_t *input, uint64_t len, uint8_t *out, uint64_t cap)
{
    if (!input || !out || !len || len > 8388608 || cap > 8388608 || memchr(input, 0, len)) return -1;
    sqlite3 *db = NULL;
    int32_t result = -1;
    size_t written = 0;
    char *text = strndup((const char *)input, len);
    void *state = spatialite_alloc_connection();
    if (!state || !text || sqlite3_open(":memory:", &db) != SQLITE_OK) goto done;
    spatialite_init_ex(db, state, 0);
    if (sqlite3_exec(db, "SELECT InitSpatialMetadata(1,'NONE');BEGIN;"
                         "CREATE TABLE places(id INTEGER PRIMARY KEY,name TEXT,point BLOB NOT NULL,"
                         " secondary BLOB,projected BLOB,registered TEXT,active INTEGER CHECK(active IN(0,1)));"
                         "CREATE TABLE related(place INTEGER,point BLOB NOT NULL,shape BLOB NOT NULL);"
                         "CREATE TABLE regions(id INTEGER PRIMARY KEY,shape BLOB NOT NULL);",
                     NULL, NULL, NULL) != SQLITE_OK) goto done;
    char *tail = text, *line;
    unsigned count = 0;
    while ((line = strsep(&tail, "\n"))) {
        if (++count > 2048 || !apply_command(db, line, (char *)out, cap, &written)) goto done;
    }
    if (sqlite3_exec(db, "COMMIT", NULL, NULL, NULL) == SQLITE_OK) result = (int32_t)written;
done:
    if (db) sqlite3_close(db);
    if (state) spatialite_cleanup_ex(state);
    free(text);
    return result;
}
