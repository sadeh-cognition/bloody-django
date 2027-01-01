/* Closed SpatiaLite query plan, with parameters and bounded owned results.
 * Table names, components of expressions, filters, and supported mutations
 * come exclusively from internal selectors. Never accepts SQL or callbacks
 * over the Blood FFI. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sqlite3.h>

typedef unsigned char byte;
int briar_spatial_with_rows(const byte *,uint64_t,int (*)(sqlite3 *,void *),void *);
int briar_spatial_add_rows(sqlite3 *,const byte *,uint64_t);

static void put32(byte *p,uint32_t value) {
    for(int i=0;i<4;i++) p[i]=(byte)(value>>(8*i));
}
struct plan {
    int op,mode,projection,flags,limit,write,srid;
    const byte *other,*arg,*first,*last;
    uint64_t other_len,alen,flen,llen;
    byte *out;
    uint64_t capacity;
};

static int prepare_srid(sqlite3 *db,int source,int target) {
    if(source<=0 || target<=0 || source==target) return 0;
    sqlite3_stmt *s=NULL;
    if(sqlite3_exec(db,"SELECT InitSpatialMetadata(1,'NONE')",NULL,NULL,NULL)!=SQLITE_OK ||
       sqlite3_prepare_v2(db,"SELECT InsertEpsgSrid(?1),InsertEpsgSrid(?2)",-1,&s,NULL)!=SQLITE_OK) return -1;
    int ok=sqlite3_bind_int(s,1,source)==SQLITE_OK && sqlite3_bind_int(s,2,target)==SQLITE_OK &&
        sqlite3_step(s)==SQLITE_ROW && sqlite3_column_int(s,0)==1 && sqlite3_column_int(s,1)==1;
    sqlite3_finalize(s);
    return ok ? 0 : -1;
}

static int emit(sqlite3_stmt *s,struct plan *p) {
    const char *sql=sqlite3_sql(s);
    size_t size=strlen(sql);
    if(size+8>p->capacity) return -2;
    put32(p->out,(uint32_t)size);
    memcpy(p->out+4,sql,size);
    byte *counter=p->out+4+size;
    int rc;
    uint32_t count=0;
    size+=8;
    while((rc=sqlite3_step(s))==SQLITE_ROW) {
        sqlite3_int64 id=sqlite3_column_int64(s,0);
        const byte *name=sqlite3_column_text(s,1);
        int n=sqlite3_column_bytes(s,1);
        int srid=sqlite3_column_int(s,2);
        const void *blob=sqlite3_column_blob(s,3);
        int length=sqlite3_column_bytes(s,3);
        if(id<=0 || !name || n<0 || n>4096 || length<0 || length>8388608 ||
            (length && !blob) || ++count>4096) return -1;
        if(size+20+n+length>p->capacity) return -2;
        byte *q=p->out+size;
        put32(q,(uint32_t)id);
        put32(q+4,(uint32_t)((uint64_t)id>>32));
        put32(q+8,(uint32_t)srid);
        put32(q+12,(uint32_t)n);
        put32(q+16,(uint32_t)length);
        memcpy(q+20,name,(size_t)n);
        if(length) memcpy(q+20+n,blob,(size_t)length);
        size+=20+n+length;
    }
    put32(counter,count);
    return rc==SQLITE_DONE ? (int)size : -1;
}

static int bind_text(sqlite3_stmt *s,int i,const byte *str,uint64_t len) {
    return sqlite3_bind_text(s,i,len ? (const char *)str : "",(int)len,SQLITE_STATIC);
}

static int add_links(sqlite3 *db,const byte *links,uint64_t size) {
    sqlite3_stmt *s=NULL;
    if(size%16 || size>65536 ||
       sqlite3_exec(db,"CREATE TABLE refs(child INTEGER PRIMARY KEY,parent INTEGER NOT NULL)",NULL,NULL,NULL)!=SQLITE_OK ||
       sqlite3_prepare_v2(db,"INSERT INTO refs VALUES(?1,?2)",-1,&s,NULL)!=SQLITE_OK) return -1;
    for(uint64_t at=0;at<size;at+=16) {
        uint64_t ids[2]={0,0};
        for(int i=0;i<16;i++) ids[i/8] |= (uint64_t)links[at+i] << (8*(i%8));
        if(!ids[0] || !ids[1] || ids[0]>INT64_MAX || ids[1]>INT64_MAX ||
           sqlite3_bind_int64(s,1,(sqlite3_int64)ids[0])!=SQLITE_OK ||
           sqlite3_bind_int64(s,2,(sqlite3_int64)ids[1])!=SQLITE_OK ||
           sqlite3_step(s)!=SQLITE_DONE || sqlite3_reset(s)!=SQLITE_OK) return -1;
    }
    sqlite3_finalize(s);
    return 0;
}

static int execute(sqlite3 *db,void *arg) {
    struct plan *p=arg;
    sqlite3_stmt *s=NULL;
    if(p->mode==5) {
        const char *sql="SELECT id,name,Srid(geom),AsBinary(geom) AS geom FROM geo ORDER BY id";
        if(sqlite3_prepare_v2(db,sql,-1,&s,NULL)!=SQLITE_OK) return -1;
        int result=emit(s,p);
        sqlite3_finalize(s);
        return result;
    }
    if(p->other_len) {
        if(sqlite3_exec(db,"ALTER TABLE geo RENAME TO related",NULL,NULL,NULL)!=SQLITE_OK ||
           briar_spatial_add_rows(db,p->other,p->other_len)) return -1;
        /* 'related' is the left side. Keep the staging name 'geo' for it. */
        if(sqlite3_exec(db,"ALTER TABLE geo RENAME TO rhs; ALTER TABLE related RENAME TO geo",NULL,NULL,NULL)!=SQLITE_OK) return -1;
    }
    if (p->mode==3 || p->mode==4) {
        if(!p->other_len || add_links(db,p->first,p->flen)) return -1;
        if(p->mode==3 && (sqlite3_exec(db,"ALTER TABLE geo RENAME TO child",NULL,NULL,NULL)!=SQLITE_OK ||
           briar_spatial_add_rows(db,p->arg,p->alen))) return -1;
    }
    const char *geometry="geom";
    int same_srid=0;
    if(p->srid && p->other_len) {
        if(sqlite3_prepare_v2(db,"SELECT DISTINCT Srid(geom) FROM rhs WHERE geom IS NOT NULL",-1,&s,NULL)!=SQLITE_OK) return -1;
        int rc=sqlite3_step(s);
        int source=rc==SQLITE_ROW ? sqlite3_column_int(s,0) : 0;
        if(rc==SQLITE_ROW) rc=sqlite3_step(s);
        sqlite3_finalize(s);
        s=NULL;
        if(rc!=SQLITE_DONE || prepare_srid(db,source,p->srid)) return -1;
        same_srid=source==p->srid;
        if(source && source!=p->srid) geometry=(p->srid==-1 || source==-1) ? "SetSRID(geom,?5)" : "Transform(geom,?5)";
    }
    char query[1536];
    int written;
    if(p->mode==3 || p->mode==4) {
        if(p->mode==3) {
            written=snprintf(query,sizeof query,
                "SELECT c.id,c.name,Srid(c.geom),AsBinary(c.geom) FROM child c JOIN refs ON refs.child=c.id "
                "JOIN geo bounds ON c.id=bounds.id WHERE Within((SELECT geom FROM rhs WHERE id=refs.parent),bounds.geom)=1");
        } else if(same_srid) {
            written=snprintf(query,sizeof query,
                "SELECT c.id,parent.name,Srid(parent.geom),AsBinary(parent.geom) "
                "FROM geo c JOIN refs ON refs.child=c.id JOIN rhs parent ON parent.id=refs.parent");
        } else {
            written=snprintf(query,sizeof query,
                "SELECT id,name,Srid(g),AsBinary(g) FROM (SELECT c.id,parent.name,Transform(parent.geom,?1) AS g "
                "FROM geo c JOIN refs ON refs.child=c.id JOIN rhs parent ON parent.id=refs.parent)");
        }
        if(written<0 || (size_t)written>=sizeof query ||
            sqlite3_prepare_v2(db,query,-1,&s,NULL)!=SQLITE_OK ||
            (p->mode==4 && !same_srid && sqlite3_bind_int(s,1,p->srid)!=SQLITE_OK)) return -1;
        int result=emit(s,p);
        sqlite3_finalize(s);
        return result;
    }
    if(p->write) {
        if(!p->other_len) return -1;
        if(p->write==1)
            written=snprintf(query,sizeof query,"INSERT INTO geo SELECT id,name,%s FROM rhs RETURNING geom IS NULL",geometry);
        else if(p->write==2)
            written=snprintf(query,sizeof query,"UPDATE geo SET name=rhs.name,geom=rhs.newgeom FROM (SELECT id,name,%s AS newgeom FROM rhs) AS rhs WHERE rhs.id=geo.id RETURNING geom IS NULL",geometry);
        else
            written=snprintf(query,sizeof query,"DELETE FROM geo WHERE id IN (SELECT id FROM rhs) RETURNING 1");
        if(written<0 || (size_t)written>=sizeof query ||
           sqlite3_prepare_v2(db,query,-1,&s,NULL)!=SQLITE_OK ||
           (sqlite3_bind_parameter_count(s)>=5 && sqlite3_bind_int(s,5,p->srid)!=SQLITE_OK)) return -1;
        int rc,missing=0;
        while((rc=sqlite3_step(s))==SQLITE_ROW) missing+=sqlite3_column_int(s,0);
        sqlite3_finalize(s);
        s=NULL;
        if(rc!=SQLITE_DONE || sqlite3_prepare_v2(db,"SELECT count(*),sum(geom IS NULL) FROM rhs",-1,&s,NULL)!=SQLITE_OK ||
           sqlite3_step(s)!=SQLITE_ROW || sqlite3_changes(db)!=sqlite3_column_int(s,0) ||
           (p->write!=3 && missing!=sqlite3_column_int(s,1))) return -1;
        sqlite3_finalize(s);
        s=NULL;
    }
    static const char *functions[]={"","Equals","Disjoint","Touches","Crosses","Within","Overlaps",
        "Contains","Intersects","Relate","CoveredBy","Covers","MbrWithin","MbrContains","MbrOverlaps","Equals","Equals"};
    static const char *aggregates[]={"","Extent","GUnion","MakeLine"};
    char where[512]="1";
    if(p->op==17) strcpy(where,"geom IS NULL");
    else if(p->op==18) strcpy(where,"IsValid(geom)=1");
    else if(p->op) {
        char right[192];
        if(p->mode==1) strcpy(right,"ST_Union(geom,geom)");
        else {
            if(!p->other_len) return -1;
            snprintf(right,sizeof right,"(SELECT %s FROM rhs %s LIMIT 1)",geometry,p->mode==2 ? "WHERE name=?2" : "");
        }
        snprintf(where,sizeof where,"geom IS NOT NULL AND %s(geom,%s%s)=1",
                 functions[p->op],right,p->op==9 ? ",?1" : "");
    }
    char inner[1024];
    written=snprintf(inner,sizeof inner,"SELECT %sid,name,geom FROM \"geo\" WHERE %s(%s)%s ORDER BY %s LIMIT ?6",
        p->flags&1 ? "DISTINCT " : "",p->flags&2 ? "NOT " : "",where,
        p->flags&4 ? (p->flags&8 ? " AND name IN (?3,?4)" : " AND name=?3") : "",p->flags&16 ? "name,id" : "id");
    if(written<0 || (size_t)written>=sizeof inner) return -1;
    if(p->projection==0)
        written=snprintf(query,sizeof query,"SELECT id,name,Srid(geom),AsBinary(geom) FROM (%s) AS selected",inner);
    else
        written=snprintf(query,sizeof query,"SELECT 1,'',Srid(g),AsBinary(g) FROM (SELECT %s(geom) AS g FROM (%s) AS subquery)",aggregates[p->projection],inner);
    if(written<0 || (size_t)written>=sizeof query || sqlite3_prepare_v2(db,query,-1,&s,NULL)!=SQLITE_OK ||
        bind_text(s,1,p->arg,p->alen)!=SQLITE_OK || bind_text(s,2,p->arg,p->alen)!=SQLITE_OK ||
        bind_text(s,3,p->first,p->flen)!=SQLITE_OK || bind_text(s,4,p->last,p->llen)!=SQLITE_OK ||
        sqlite3_bind_int(s,5,p->srid)!=SQLITE_OK || sqlite3_bind_int(s,6,p->limit)!=SQLITE_OK) return -1;
    int result=emit(s,p);
    sqlite3_finalize(s);
    return result;
}

int32_t briar_spatial_lookup(const byte *rows,uint64_t n,const byte *rhs,uint64_t r,
        int32_t op,int32_t mode,int32_t projection,int32_t flags,int32_t limit,int32_t srid,
        const byte *arg,uint64_t a,const byte *first,uint64_t f,const byte *last,uint64_t l,
        byte *out,uint64_t cap) {
    if(!out || cap>16777216 || a>(mode==3 ? 16777216u : 4096u) || f>65536 || l>4096 || (a&&!arg) || (f&&!first) ||
       (l&&!last) || op<0 || op>18 || mode<0 || mode>5 || projection<0 || projection>3 ||
       limit < -1 || flags<0 || flags>31 || srid < -1) return -1;
    struct plan p={op,mode,projection,flags,limit,0,srid,rhs,arg,first,last,r,a,f,l,out,cap};
    return briar_spatial_with_rows(rows,n,execute,&p);
}
int32_t briar_spatial_reduce(const byte *rows,uint64_t n,const byte *rhs,uint64_t r,
        int32_t op,int32_t srid,byte *out,uint64_t cap) {
    if(!out || cap>16777216 || op<1 || op>3 || srid < -1) return -1;
    struct plan p={0,0,0,0,-1,op,srid,rhs,NULL,NULL,NULL,r,0,0,0,out,cap};
    return briar_spatial_with_rows(rows,n,execute,&p);
}
