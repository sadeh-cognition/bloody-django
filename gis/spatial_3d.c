/*
 * A bounded, typed SpatiaLite multi-geometry store. Every call creates an
 * isolated database, declares checked XY/XYZ geometry columns, inserts the
 * requested batch in one transaction, then reads back owned EWKB values.
 * No SQL text, native handles, filesystem paths or arbitrary identifiers
 * cross the Blood interface. All column names below are numeric slots.
 */
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <sqlite3.h>

typedef unsigned char byte;
int briar_spatial_with_rows(const byte *,uint64_t,int (*)(sqlite3 *,void *),void *);

enum { STORE_DB=-1, STORE_LIMIT=-2, STORE_CRS=-3, STORE_DATA=-4, STORE_CONSTRAINT=-5 };
enum { MAX_COLS=8, MAX_IDS=32, MAX_ROWS=4096, MAX_BYTES=16777216 };
typedef struct {
    const byte *source;
    uint64_t remaining;
    byte *out;
    uint64_t used, capacity;
    uint32_t cols, rows, levels, known[MAX_IDS], known_count;
} Store;

static int take32(Store *t, uint32_t *value) {
    if(t->remaining<4) return 0;
    const byte *p=t->source;
    *value=p[0] | ((uint32_t)p[1]<<8) | ((uint32_t)p[2]<<16) | ((uint32_t)p[3]<<24);
    t->source+=4;
    t->remaining-=4;
    return 1;
}

static int put32(Store *t,uint32_t v) {
    if(t->capacity-t->used<4) return 0;
    for(int i=0;i<4;i++) t->out[t->used++]=(byte)(v>>(i*8));
    return 1;
}

static int put_text(Store *t,sqlite3_stmt *s,int col,int max_len) {
    int empty=sqlite3_column_type(s,col)==SQLITE_NULL;
    const byte *text=sqlite3_column_text(s,col);
    int len=sqlite3_column_bytes(s,col);
    if((!empty && !text) || len<0 || len>max_len || !put32(t,(uint32_t)len) ||
       (uint64_t)len>t->capacity-t->used) return 0;
    if(len) memcpy(t->out+t->used,text,(size_t)len);
    t->used+=(uint64_t)len;
    return 1;
}

/* Add only the coordinate systems declared by the batch. Cap distinct
 * codes to prevent an unbounded load of metadata in a single request. */
static int ensure_srid(sqlite3 *db,Store *t,uint32_t code) {
    if(!code || code>999999) return STORE_CRS;
    for(uint32_t i=0;i<t->known_count;i++) if(t->known[i]==code) return 0;
    if(t->known_count==MAX_IDS) return STORE_LIMIT;
    sqlite3_stmt *s=NULL;
    int ok=sqlite3_prepare_v2(db,"SELECT InsertEpsgSrid(?1)",-1,&s,NULL)==SQLITE_OK &&
        sqlite3_bind_int(s,1,(int)code)==SQLITE_OK &&
        sqlite3_step(s)==SQLITE_ROW && sqlite3_column_int(s,0)==1;
    sqlite3_finalize(s);
    if(!ok) return STORE_CRS;
    t->known[t->known_count++]=code;
    return 0;
}

static int add_column(sqlite3 *db,Store *t,uint32_t index,uint32_t *target,uint32_t *declared) {
    static const char *names[]={"GEOMETRY","POINT","LINESTRING","POLYGON","MULTIPOINT",
        "MULTILINESTRING","MULTIPOLYGON","GEOMETRYCOLLECTION"};
    uint32_t kind,dim,nullable;
    if(!take32(t,&kind) || !take32(t,&dim) || !take32(t,target) || !take32(t,&nullable) ||
       kind>7 || (dim!=2 && dim!=3) || nullable>1) return STORE_DATA;
    *declared=kind;
    int rc=ensure_srid(db,t,*target);
    if(rc) return rc;
    char column[16];
    snprintf(column,sizeof column,"g%u",index);
    sqlite3_stmt *s=NULL;
    int ok=sqlite3_prepare_v2(db,"SELECT AddGeometryColumn('feature',?1,?2,?3,?4,?5)",-1,&s,NULL)==SQLITE_OK &&
        sqlite3_bind_text(s,1,column,-1,SQLITE_TRANSIENT)==SQLITE_OK &&
        sqlite3_bind_int(s,2,(int)*target)==SQLITE_OK &&
        sqlite3_bind_text(s,3,names[kind],-1,SQLITE_STATIC)==SQLITE_OK &&
        sqlite3_bind_text(s,4,dim==3 ? "XYZ" : "XY",-1,SQLITE_STATIC)==SQLITE_OK &&
        sqlite3_bind_int(s,5,nullable ? 0 : 1)==SQLITE_OK &&
        sqlite3_step(s)==SQLITE_ROW && sqlite3_column_int(s,0)==1;
    sqlite3_finalize(s);
    return ok ? 0 : STORE_DB;
}

/* Multi-table inheritance uses the parent's primary key as the child's
 * key and FK. Heights are reconstructed by joins, not echoed from input. */
static int subtype_tables(sqlite3 *db,Store *t,sqlite3_stmt **insert) {
    for(uint32_t n=0;n<t->levels;n++) {
        char ddl[256],parent[32],statement[96];
        if(n) snprintf(parent,sizeof parent,"subtype%u",n);
        else strcpy(parent,"feature");
        snprintf(ddl,sizeof ddl,"CREATE TABLE subtype%u(id INTEGER PRIMARY KEY REFERENCES %s(id) ON DELETE CASCADE)",n+1,parent);
        snprintf(statement,sizeof statement,"INSERT INTO subtype%u VALUES(?1)",n+1);
        if(sqlite3_exec(db,ddl,NULL,NULL,NULL)!=SQLITE_OK ||
           sqlite3_prepare_v2(db,statement,-1,&insert[n],NULL)!=SQLITE_OK) return STORE_DB;
    }
    return 0;
}

static int insert_batch(sqlite3 *db,Store *t,sqlite3_stmt *insert,sqlite3_stmt **subtypes) {
    sqlite3_stmt *field=NULL;
    if(sqlite3_prepare_v2(db,"INSERT INTO required VALUES(?1,?2,?3)",-1,&field,NULL)!=SQLITE_OK) return STORE_DB;
    uint32_t size,low,high;
    for(uint32_t row=0;row<t->rows;row++) {
        if(!take32(t,&low) || !take32(t,&high) || high>INT_MAX || !take32(t,&size) ||
            size>4096 || size>t->remaining || memchr(t->source,0,size)) return STORE_DATA;
        sqlite3_int64 id=(sqlite3_int64)(low | ((uint64_t)high<<32));
        if((id ? sqlite3_bind_int64(insert,1,id) : sqlite3_bind_null(insert,1))!=SQLITE_OK ||
            sqlite3_bind_int(insert,2,(int)row)!=SQLITE_OK ||
            sqlite3_bind_text(insert,3,(const char*)t->source,(int)size,SQLITE_TRANSIENT)!=SQLITE_OK) return STORE_DB;
        t->source+=size;
        t->remaining-=size;
        if(!take32(t,&size) || size>65536 || size>t->remaining || memchr(t->source,0,size)) return STORE_DATA;
        if(sqlite3_bind_text(insert,4,(const char*)t->source,(int)size,SQLITE_TRANSIENT)!=SQLITE_OK) return STORE_DB;
        t->source+=size;
        t->remaining-=size;
        uint32_t level;
        if(!take32(t,&level) || level>t->levels) return STORE_DATA;
        int missing[MAX_COLS]={0};
        for(uint32_t i=0;i<t->cols;i++) {
            uint32_t srid;
            if(!take32(t,&srid) || !take32(t,&size) || size>t->remaining || (size&1)) return STORE_DATA;
            int param=5+(int)i;
            if(!size) {
                if(srid || sqlite3_bind_null(insert,param)!=SQLITE_OK) return STORE_DATA;
                missing[i]=1;
                continue;
            }
            if(size<26) return STORE_DATA;
            int rc=ensure_srid(db,t,srid);
            if(rc) return rc;
            for(uint32_t j=0;j<size;j++) {
                byte c=t->source[j];
                if((c<'0' || c>'9') && (c<'A' || c>'F')) return STORE_DATA;
            }
            if(sqlite3_bind_text(insert,param,(const char*)t->source,(int)size,SQLITE_TRANSIENT)!=SQLITE_OK)
                return STORE_DB;
            t->source+=size;
            t->remaining-=size;
        }
        int rc=sqlite3_step(insert);
        if(rc!=SQLITE_ROW) return rc==SQLITE_CONSTRAINT ? STORE_CONSTRAINT : STORE_DB;
        for(uint32_t i=0;i<t->cols;i++) {
            if(sqlite3_column_int(insert,(int)i)!=missing[i]) return STORE_DATA;
        }
        id=sqlite3_column_int64(insert,(int)t->cols);
        if(sqlite3_step(insert)!=SQLITE_DONE || sqlite3_reset(insert)!=SQLITE_OK) return STORE_DB;
        /* Persist declared required scalar values with actual SQL NOT NULL
         * constraints. A violation discards this whole transaction. */
        uint32_t required;
        if(!take32(t,&required) || required>64) return STORE_DATA;
        for(uint32_t n=0;n<required;n++) {
            if(!take32(t,&size) || size>t->remaining || size>65536) return STORE_DATA;
            if(sqlite3_bind_int64(field,1,id)!=SQLITE_OK ||
               sqlite3_bind_int(field,2,(int)n)!=SQLITE_OK ||
               (size ? sqlite3_bind_text(field,3,(const char*)t->source,(int)size,SQLITE_TRANSIENT)
                     : sqlite3_bind_null(field,3))!=SQLITE_OK) return STORE_DB;
            rc=sqlite3_step(field);
            if(rc!=SQLITE_DONE) return rc==SQLITE_CONSTRAINT ? STORE_CONSTRAINT : STORE_DB;
            if(sqlite3_reset(field)!=SQLITE_OK) return STORE_DB;
            t->source+=size;
            t->remaining-=size;
        }
        for(uint32_t n=0;n<level;n++) {
            sqlite3_stmt *child=subtypes[n];
            if(sqlite3_bind_int64(child,1,id)!=SQLITE_OK || sqlite3_step(child)!=SQLITE_DONE ||
               sqlite3_reset(child)!=SQLITE_OK) return STORE_DB;
        }
    }
    sqlite3_finalize(field);
    return t->remaining ? STORE_DATA : 0;
}

static int store_data(sqlite3 *db,void *context) {
    Store *t=context;
    if(!take32(t,&t->cols) || !t->cols || t->cols>MAX_COLS || !take32(t,&t->rows) ||
       t->rows>MAX_ROWS || !take32(t,&t->levels) || t->levels>8) return STORE_DATA;
    if(sqlite3_exec(db,"SELECT InitSpatialMetadata(1,'NONE');PRAGMA foreign_keys=ON;"
        "CREATE TABLE feature(id INTEGER PRIMARY KEY,sequence INTEGER UNIQUE,name TEXT NOT NULL,attrs TEXT NOT NULL CHECK(json_valid(attrs)));"
        "CREATE TABLE required(parent INTEGER REFERENCES feature(id),slot INTEGER,value TEXT NOT NULL,PRIMARY KEY(parent,slot));",
        NULL,NULL,NULL)!=SQLITE_OK) return STORE_DB;
    uint32_t targets[MAX_COLS],declared[MAX_COLS];
    for(uint32_t i=0;i<t->cols;i++) {
        int rc=add_column(db,t,i,&targets[i],&declared[i]);
        if(rc) return rc;
    }
    sqlite3_str *writer=sqlite3_str_new(db);
    sqlite3_str_appendall(writer,"INSERT INTO feature VALUES (?1,?2,?3,?4");
    for(uint32_t i=0;i<t->cols;i++) {
        int p=(int)i+5;
        /* SpatiaLite reduces singleton MULTI values on EWKB import. Reapply
         * the declared collection type before checking column constraints. */
        const char *cast=declared[i]==7 ? "CastToGeometryCollection(" :
                         declared[i]>=4 ? "CastToMulti(" : "";
        sqlite3_str_appendf(writer,",%sCASE WHEN ?%d IS NULL THEN NULL "
            "WHEN Srid(GeomFromEWKB(?%d))=%d THEN GeomFromEWKB(?%d) "
            "ELSE Transform(GeomFromEWKB(?%d),%d) END%s",cast,p,p,(int)targets[i],p,p,(int)targets[i],*cast ? ")" : "");
    }
    sqlite3_str_appendall(writer,") RETURNING ");
    for(uint32_t i=0;i<t->cols;i++) sqlite3_str_appendf(writer,"%sg%d IS NULL",i ? "," : "",(int)i);
    sqlite3_str_appendall(writer,",id");
    char *sql=sqlite3_str_finish(writer);
    if(!sql) return STORE_DB;
    sqlite3_stmt *insert=NULL;
    int status=sqlite3_prepare_v2(db,sql,-1,&insert,NULL);
    sqlite3_free(sql);
    if(status!=SQLITE_OK || sqlite3_exec(db,"BEGIN",NULL,NULL,NULL)!=SQLITE_OK) return STORE_DB;
    sqlite3_stmt *subtypes[8]={0};
    int rc=subtype_tables(db,t,subtypes);
    if(rc==0) rc=insert_batch(db,t,insert,subtypes);
    for(uint32_t n=0;n<t->levels;n++) sqlite3_finalize(subtypes[n]);
    sqlite3_finalize(insert);
    if(rc) return rc;
    if(sqlite3_exec(db,"COMMIT",NULL,NULL,NULL)!=SQLITE_OK) return STORE_DB;

    sqlite3_str *reader=sqlite3_str_new(db);
    sqlite3_str_appendall(reader,"SELECT feature.id,name,attrs,0");
    for(uint32_t i=1;i<=t->levels;i++) sqlite3_str_appendf(reader,"+(subtype%d.id IS NOT NULL)",(int)i);
    for(uint32_t i=0;i<t->cols;i++) sqlite3_str_appendf(reader,",AsEWKB(g%d)",(int)i);
    sqlite3_str_appendall(reader," FROM feature");
    for(uint32_t i=1;i<=t->levels;i++) sqlite3_str_appendf(reader," LEFT JOIN subtype%d ON subtype%d.id=feature.id",(int)i,(int)i);
    sqlite3_str_appendall(reader," ORDER BY sequence");
    sql=sqlite3_str_finish(reader);
    if(!sql) return STORE_DB;
    sqlite3_stmt *read=NULL;
    status=sqlite3_prepare_v2(db,sql,-1,&read,NULL);
    sqlite3_free(sql);
    if(status!=SQLITE_OK || !put32(t,t->rows)) return STORE_DB;
    uint32_t count=0;
    while((status=sqlite3_step(read))==SQLITE_ROW) {
        uint64_t id=(uint64_t)sqlite3_column_int64(read,0);
        if(++count>t->rows || !put32(t,(uint32_t)id) || !put32(t,(uint32_t)(id>>32)) ||
           !put_text(t,read,1,4096) || !put_text(t,read,2,65536) || !put32(t,(uint32_t)sqlite3_column_int(read,3))) return STORE_LIMIT;
        for(uint32_t i=0;i<t->cols;i++) {
            if(!put_text(t,read,4+(int)i,MAX_BYTES)) return STORE_LIMIT;
        }
    }
    sqlite3_finalize(read);
    return status==SQLITE_DONE && count==t->rows ? (int)t->used : STORE_DB;
}

int32_t briar_spatial_store(const byte *source,uint64_t size,byte *target,uint64_t capacity) {
    if(!source || !target || size<8 || size>MAX_BYTES || capacity>MAX_BYTES) return STORE_LIMIT;
    Store t={.source=source,.remaining=size,.out=target,.capacity=capacity};
    static const byte empty[4]={0};
    return briar_spatial_with_rows(empty,sizeof empty,store_data,&t);
}
