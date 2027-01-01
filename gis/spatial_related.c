/*
 * Short-lived related-model snapshots. Only typed Blood query builders
 * construct the private SELECT. All user data is supplied separately and
 * bound, never substituted in SQL identifiers, clauses or expressions.
 */
#include <sqlite3.h>
#include <spatialite.h>
#include <stdint.h>
#include <string.h>

static const char schema[] =
    "PRAGMA temp_store=MEMORY;PRAGMA foreign_keys=ON;BEGIN;"
    "CREATE TABLE location(id INTEGER PRIMARY KEY,point BLOB NOT NULL "
        "CHECK(GeometryType(point)='POINT' AND Srid(point)=4326));"
    "CREATE TABLE city(id INTEGER PRIMARY KEY,name TEXT NOT NULL,state TEXT NOT NULL,"
        "location_id INTEGER NOT NULL REFERENCES location(id));"
    "CREATE TABLE augmented(id INTEGER PRIMARY KEY REFERENCES location(id),extra_text TEXT NOT NULL);"
    "CREATE TABLE directory(id INTEGER PRIMARY KEY,listing TEXT NOT NULL,"
        "location_id INTEGER NOT NULL REFERENCES augmented(id));"
    "CREATE TABLE parcel(id INTEGER PRIMARY KEY,name TEXT NOT NULL,city_id INTEGER NOT NULL REFERENCES city(id),"
        "center1 BLOB NOT NULL CHECK(GeometryType(center1)='POINT' AND Srid(center1)=4326),"
        "mycenter BLOB NOT NULL CHECK(GeometryType(mycenter)='POINT' AND Srid(mycenter)=2276),"
        "border1 BLOB NOT NULL CHECK(GeometryType(border1)='POLYGON' AND Srid(border1)=4326),"
        "border2 BLOB NOT NULL CHECK(GeometryType(border2)='POLYGON' AND Srid(border2)=2276));"
    "CREATE TABLE author(id INTEGER PRIMARY KEY,name TEXT NOT NULL,dob TEXT NOT NULL);"
    "CREATE TABLE article(id INTEGER PRIMARY KEY,title TEXT NOT NULL,author_id INTEGER NOT NULL UNIQUE REFERENCES author(id));"
    "CREATE TABLE book(id INTEGER PRIMARY KEY,title TEXT NOT NULL,author_id INTEGER REFERENCES author(id) ON DELETE SET NULL);"
    "CREATE TABLE event(id INTEGER PRIMARY KEY,name TEXT NOT NULL,at_time TEXT NOT NULL);";

#define VAL(key) "json_extract(value,'$." #key "')"
#define TABLE(key) " FROM json_each(?1,'$." #key "')"
#define SHAPE(key,code) "GeomFromText(" VAL(key) "," #code ")"
#define PROJECT(key,src,code) "CASE WHEN " VAL(src) "=" #code " THEN " SHAPE(key,code) \
    " ELSE ST_Transform(GeomFromText(" VAL(key) "," VAL(src) ")," #code ") END"

static const char *writes[] = {
    "INSERT INTO location SELECT " VAL(id) "," SHAPE(point,4326) TABLE(locations),
    "INSERT INTO city SELECT " VAL(id) "," VAL(name) "," VAL(state) "," VAL(location) TABLE(cities),
    "INSERT INTO augmented SELECT " VAL(id) "," VAL(extra) TABLE(augmented),
    "INSERT INTO directory SELECT " VAL(id) "," VAL(listing) "," VAL(location) TABLE(entries),
    "INSERT INTO parcel SELECT " VAL(id) "," VAL(name) "," VAL(city) ","
        SHAPE(center1,4326) "," PROJECT(center2,point_srid,2276) ","
        SHAPE(border1,4326) "," PROJECT(border2,area_srid,2276) TABLE(parcels),
    "INSERT INTO author SELECT " VAL(id) "," VAL(name) "," VAL(dob) TABLE(authors),
    "INSERT INTO article SELECT " VAL(id) "," VAL(title) "," VAL(author) TABLE(articles),
    "INSERT INTO book SELECT " VAL(id) "," VAL(title) "," VAL(author) TABLE(books),
    "INSERT INTO event SELECT " VAL(id) "," VAL(name) "," VAL(stamp) TABLE(events)
};

static int permit_read(void *context,int action,const char *a,const char *b,const char *db,const char *trigger) {
    (void)context; (void)db; (void)trigger;
    static const char *tables[]={"spatial_ref_sys","spatial_ref_sys_aux","json_each","city","location","augmented","directory","parcel","author","article","book","event",NULL};
    static const char *functions[]={"json_array","json_object","hex","asbinary","srid","count","lower","upper","casttotext","casttointeger",
        "instr","strftime","st_transform","st_within","st_contains","st_equals","geomfromtext",
        "st_union","extent","collect","st_collect","makeline","st_centroid","centroid","mbrminx",
        "mbrminy","mbrmaxx","mbrmaxy",NULL};
    if (action==SQLITE_SELECT) return SQLITE_OK;
    if (action==SQLITE_READ && a) {
        for (int i=0;tables[i];i++) if (!sqlite3_stricmp(tables[i],a)) return SQLITE_OK;
    }
    if (action==SQLITE_FUNCTION && b) {
        for (int i=0;functions[i];i++) if (!sqlite3_stricmp(functions[i],b)) return SQLITE_OK;
    }
    return SQLITE_DENY;
}

static int bind_parameters(sqlite3 *db,sqlite3_stmt *stmt,const uint8_t *params,int n) {
    sqlite3_stmt *args=NULL;
    if (sqlite3_prepare_v2(db,"SELECT value FROM json_each(?1)",-1,&args,NULL)!=SQLITE_OK) return 0;
    int i=0,rc=sqlite3_bind_text(args,1,(const char*)params,n,SQLITE_STATIC);
    while (rc==SQLITE_OK && (rc=sqlite3_step(args))==SQLITE_ROW) {
        if (sqlite3_column_type(args,0)!=SQLITE_TEXT) break;
        rc=sqlite3_bind_value(stmt,++i,sqlite3_column_value(args,0));
    }
    sqlite3_finalize(args);
    return rc==SQLITE_DONE && i==sqlite3_bind_parameter_count(stmt);
}

static int limit_work(void *data) { return --*(int *)data <= 0; }

int32_t briar_spatial_related(const uint8_t *source,uint64_t length,
    const uint8_t *query,uint64_t size,const uint8_t *params,uint64_t bytes,
    int32_t transforms,uint8_t *output,uint64_t limit) {
    if (!source || !length || length>8388608 || !query || size<8 || size>65536 ||
        memchr(query,0,size) || memcmp(query,"SELECT ",7) || !params || bytes<2 ||
        bytes>8388608 || !output || !limit || limit>16777216) return -1;
    sqlite3 *db=NULL;
    sqlite3_stmt *stmt=NULL;
    void *state=spatialite_alloc_connection();
    int result=-1,rc=0,ticks=20000;
    uint64_t written=0;
    if (!state || sqlite3_open_v2(":memory:",&db,SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE|
        SQLITE_OPEN_MEMORY|SQLITE_OPEN_NOMUTEX,NULL)!=SQLITE_OK) goto done;
    spatialite_init_ex(db,state,0);
    sqlite3_limit(db,SQLITE_LIMIT_LENGTH,16777216);
    sqlite3_limit(db,SQLITE_LIMIT_SQL_LENGTH,65536);
    if (transforms && sqlite3_exec(db,"SELECT InitSpatialMetadata(1,'NONE');"
            "SELECT InsertEpsgSrid(4326);SELECT InsertEpsgSrid(2276);",NULL,NULL,NULL)!=SQLITE_OK) goto done;
    if (sqlite3_exec(db,schema,NULL,NULL,NULL)!=SQLITE_OK) goto done;
    sqlite3_progress_handler(db,1000,limit_work,&ticks);
    for (size_t i=0;i<sizeof writes/sizeof *writes;i++) {
        if (sqlite3_prepare_v2(db,writes[i],-1,&stmt,NULL)!=SQLITE_OK ||
            sqlite3_bind_text(stmt,1,(const char*)source,(int)length,SQLITE_STATIC)!=SQLITE_OK ||
            sqlite3_step(stmt)!=SQLITE_DONE) goto done;
        sqlite3_finalize(stmt);
        stmt=NULL;
    }
    if (sqlite3_exec(db,"COMMIT;PRAGMA query_only=ON;",NULL,NULL,NULL)!=SQLITE_OK) goto done;
    if (sqlite3_set_authorizer(db,permit_read,NULL)!=SQLITE_OK) goto done;
    const char *tail=NULL;
    if (sqlite3_prepare_v2(db,(const char *)query,(int)size,&stmt,&tail)!=SQLITE_OK ||
        tail!=(const char *)query+size || !stmt || !sqlite3_stmt_readonly(stmt) ||
        sqlite3_column_count(stmt)!=1) goto done;
    // SQLite expires a prepared query when the authorizer changes.
    // Keep it installed for the statement's lifetime.
    if (!bind_parameters(db,stmt,params,(int)bytes)) goto done;
    while ((rc=sqlite3_step(stmt))==SQLITE_ROW) {
        const unsigned char *text=sqlite3_column_text(stmt,0);
        int n=sqlite3_column_bytes(stmt,0);
        if (!text || n<=0 || written+(uint64_t)n+1>16777216) goto done;
        if (written+(uint64_t)n+1<=limit) {
            memcpy(output+written,text,(size_t)n);
            output[written+n]='\n';
        }
        written+=n+1;
    }
    if (rc==SQLITE_DONE) result=(int)written;
done:
    sqlite3_finalize(stmt);
    if (db) {
        sqlite3_progress_handler(db,0,NULL,NULL);
        sqlite3_close_v2(db);
    }
    if (state) spatialite_cleanup_ex(state);
    return result;
}
