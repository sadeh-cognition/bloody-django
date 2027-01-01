// Fixed in-memory projections. No SQL, identifiers, connection or file path is
// supplied by a caller. The borrowed arguments live only through this call.
#include <sqlite3.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <gdal/cpl_minixml.h>

extern int briar_spatial_with_rows(const unsigned char *, uint64_t,
                                  int (*)(sqlite3 *, void *), void *);

typedef struct {
    const unsigned char *extra;
    uint64_t length;
    int mode, by_name;
    unsigned char *out;
    uint64_t capacity, used;
} ExportRequest;

static int attach_details(sqlite3 *db, const ExportRequest *req) {
    // The per-row additional fields are encoded by Blood. Geometry text
    // originates exclusively from validated Topology objects.
    const char *ddl =
        "PRAGMA foreign_keys=ON;"
        "CREATE TABLE detail (id INTEGER PRIMARY KEY, parent INTEGER NOT NULL REFERENCES geo(id),"
        "attrs TEXT NOT NULL, point BLOB, poly BLOB);";
    const char *insert =
        "INSERT INTO detail SELECT json_extract(value,'$.id'),json_extract(value,'$.parent'),"
        "json_extract(value,'$.attrs'),GeomFromText(json_extract(value,'$.point'),4326),"
        "GeomFromText(json_extract(value,'$.poly'),4326) FROM json_each(?1)";
    if (sqlite3_exec(db,ddl,NULL,NULL,NULL) != SQLITE_OK) return 0;
    sqlite3_stmt *stmt = NULL;
    int ok = sqlite3_prepare_v2(db,insert,-1,&stmt,NULL) == SQLITE_OK &&
             sqlite3_bind_text(stmt,1,(const char *)req->extra,(int)req->length,SQLITE_STATIC) == SQLITE_OK &&
             sqlite3_step(stmt) == SQLITE_DONE;
    sqlite3_finalize(stmt);
    return ok;
}

static int read_export(sqlite3 *db, void *ctx) {
    ExportRequest *req = ctx;
    const char *queries[] = {
        "SELECT id,name,geom AS point,NULL AS poly,'{}' AS attrs,NULL AS parent FROM geo",
        "SELECT d.id,g.name,g.geom AS point,NULL AS poly,d.attrs,NULL AS parent "
        "FROM detail d JOIN geo g ON d.parent=g.id",
        "SELECT d.id,json_extract(d.attrs,'$.name') AS name,d.point,d.poly,d.attrs,g.id AS parent "
        "FROM detail d JOIN geo g ON d.parent=g.id"
    };
    if (req->mode && !attach_details(db, req)) return -1;
    char *sql = sqlite3_mprintf(
        "SELECT json_object('id',id,'name',name,'parent',parent,'attrs',json(attrs),"
        "'point',hex(AsBinary(point)),'poly',hex(AsBinary(poly)),"
        "'srid',coalesce(Srid(point),0),'total',count(*) OVER()) "
        "FROM (%s) ORDER BY %s",queries[req->mode],req->by_name ? "name,id" : "id");
    if (!sql) return -1;
    sqlite3_stmt *stmt = NULL;
    int rc = sqlite3_prepare_v2(db,sql,-1,&stmt,NULL);
    sqlite3_free(sql);
    if (rc != SQLITE_OK) return -1;
    while ((rc=sqlite3_step(stmt)) == SQLITE_ROW) {
        const unsigned char *row = sqlite3_column_text(stmt,0);
        int n = sqlite3_column_bytes(stmt,0);
        if (!row || n<1 || req->used+(uint64_t)n+1>33554432) {
            rc=SQLITE_TOOBIG;
            break;
        }
        if (req->used+(uint64_t)n+1<=req->capacity) {
            memcpy(req->out+req->used,row,(size_t)n);
            req->out[req->used+n]='\n';
        }
        req->used+=n+1;
    }
    sqlite3_finalize(stmt);
    return rc == SQLITE_DONE ? (int)req->used : -1;
}

int32_t briar_spatial_export_query(const unsigned char *src,uint64_t len,
    const unsigned char *extra,uint64_t n,int32_t mode,int32_t by_name,
    unsigned char *out,uint64_t capacity) {
    if (!src || !extra || n>8388608 || n<2 || !out || capacity>33554432 ||
        mode<0 || mode>2 || by_name<0 || by_name>1) return -1;
    ExportRequest req = {extra,n,mode,by_name,out,capacity,0};
    return briar_spatial_with_rows(src,len,read_export,&req);
}

// Tests only. Traverse GDAL's parsed XML tree, retaining element names with
// their depths and root namespace attributes. All comparisons are in Blood.
static int outline(const CPLXMLNode *node,int depth,unsigned char *out,uint64_t size,int *used) {
    if (depth>16) return 0;
    for (; node; node=node->psNext) {
        if (node->eType != CXT_Element || !node->pszValue || node->pszValue[0]=='?') continue;
        int n=snprintf((char *)out+*used,size-*used,"%d:%s\n",depth,node->pszValue);
        if (n<0 || (uint64_t)n>=size-*used) return 0;
        *used+=n;
        if (!depth) {
            for (const CPLXMLNode *a=node->psChild; a; a=a->psNext) {
                if (a->eType!=CXT_Attribute || !a->pszValue || !a->psChild ||
                    !a->psChild->pszValue || (strncmp(a->pszValue,"xmlns:",6) && strcmp(a->pszValue,"xmlns"))) continue;
                n=snprintf((char *)out+*used,size-*used,"@%s=%s\n",a->pszValue,a->psChild->pszValue);
                if (n<0 || (uint64_t)n>=size-*used) return 0;
                *used+=n;
            }
        }
        if (!strcmp(node->pszValue,"loc")) {
            const CPLXMLNode *text=node->psChild;
            if (!text || text->eType!=CXT_Text || text->psNext || !text->pszValue ||
                strpbrk(text->pszValue,"\r\n")) return 0;
            n=snprintf((char *)out+*used,size-*used,"@loc=%s\n",text->pszValue);
            if (n<0 || (uint64_t)n>=size-*used) return 0;
            *used+=n;
        }
        if (!outline(node->psChild,depth+1,out,size,used)) return 0;
    }
    return 1;
}

int32_t briar_spatial_export_xml(const unsigned char *data,uint64_t len,unsigned char *out,uint64_t size) {
    if (!data || len<2 || len>65536 || !out || size>65536 || !size ||
        data[len-1] || memchr(data,0,len-1) || strstr((const char *)data,"<!")) return -1;
    unsigned int nodes=0;
    for (uint64_t i=0;i<len;i++) if (data[i]=='<' && ++nodes>512) return -1;
    CPLXMLNode *root=CPLParseXMLString((const char *)data);
    if (!root) return -1;
    int used=0,ok=outline(root,0,out,size,&used);
    CPLDestroyXMLNode(root);
    return ok ? used : -1;
}
