/* Typed schema changes in an isolated SpatialSession. The only statements
 * reconstructed here come from tables created by this same command stream. */
#include <sqlite3.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

static int identifier(const char *v) {
    return v && *v && strlen(v) <= 80 && *v >= 'a' && *v <= 'z' &&
           strspn(v,"abcdefghijklmnopqrstuvwxyz_0123456789") == strlen(v);
}

static int scalar(void *ok, int n, char **values, char **labels) {
    (void)labels;
    *(int *)ok = n == 1 && values[0] && !strcmp(values[0],"1");
    return 0;
}

static int apply(sqlite3 *db,const char *format,...) {
    va_list ap;
    va_start(ap,format);
    char *sql = sqlite3_vmprintf(format,ap);
    va_end(ap);
    if (!sql) return 0;
    int success = strncmp(sql,"SELECT",6) != 0;
    int ok = sqlite3_exec(db,sql,scalar,&success,NULL) == SQLITE_OK && success;
    sqlite3_free(sql);
    return ok;
}

static int detach(sqlite3 *db,const char *table,const char *column,int indexed) {
    if (indexed && (!apply(db,"SELECT DisableSpatialIndex(%Q,%Q)",table,column) ||
                    !apply(db,"DROP TABLE \"idx_%w_%w\"",table,column))) return 0;
    return apply(db,"SELECT DiscardGeometryColumn(%Q,%Q)",table,column);
}

static int geometry_type(const char *name) {
    const char *names[] = {"POINT","LINESTRING","POLYGON","MULTIPOINT","MULTILINESTRING",
                           "MULTIPOLYGON","GEOMETRYCOLLECTION","GEOMETRY"};
    for (size_t i=0;i<sizeof names/sizeof *names;i++) if (!strcmp(name,names[i])) return 1;
    return 0;
}

/* Recreate one registered geometry column to add a named CHECK under
 * SQLite. Refuse a rebuild which could silently lose other user indexes,
 * triggers or registered columns. All DDL is part of the caller's transaction. */
static int add_constraint(sqlite3 *db,char *table,char *field,char *key,char *wkt) {
    sqlite3_stmt *stmt = NULL;
    if (!identifier(key) || !wkt || strlen(wkt)>65536 ||
        sqlite3_prepare_v2(db,"SELECT sql FROM sqlite_master WHERE type='table' AND name=?1 "
            "AND (SELECT count(*) FROM geometry_columns WHERE f_table_name=?1)=1 "
            "AND NOT EXISTS(SELECT 1 FROM sqlite_master WHERE tbl_name=?1 AND type='index' AND sql IS NOT NULL)",
            -1,&stmt,NULL)!=SQLITE_OK) return 0;
    char *columns = NULL;
    if (sqlite3_bind_text(stmt,1,table,-1,SQLITE_STATIC)==SQLITE_OK && sqlite3_step(stmt)==SQLITE_ROW) {
        const char *decl = (const char *)sqlite3_column_text(stmt,0);
        const char *body = decl ? strchr(decl,'(') : NULL;
        if (body && body[strlen(body)-1]==')') columns = sqlite3_mprintf("%.*s",(int)strlen(body)-1,body);
    }
    sqlite3_finalize(stmt);
    if (!columns) return 0;
    int ok = apply(db,"SELECT count(*) FROM geometry_columns WHERE f_table_name=%Q AND "
                      "f_geometry_column=%Q AND srid=4326 AND spatial_index_enabled=1 AND "
                      "geometry_type=6 AND coord_dimension=2",table,field) &&
        apply(db,"SELECT ST_IsValid(GeomFromText(%Q,4326))",wkt) &&
        apply(db,"CREATE TABLE __new_geo %s, CONSTRAINT \"%w\" CHECK "
                 "(ST_Equals(\"%w\",GeomFromText(%Q,4326))=1))",columns,key,field,wkt) &&
        apply(db,"INSERT INTO __new_geo SELECT * FROM \"%w\"",table) &&
        detach(db,table,field,1) && apply(db,"DROP TABLE \"%w\"",table) &&
        apply(db,"ALTER TABLE __new_geo RENAME TO \"%w\"",table) &&
        apply(db,"SELECT RecoverGeometryColumn(%Q,%Q,4326,'MULTIPOLYGON',2)",table,field) &&
        apply(db,"SELECT CreateSpatialIndex(%Q,%Q)",table,field);
    sqlite3_free(columns);
    return ok;
}

int briar_spatial_ddl(sqlite3 *db,const char *op,char *args) {
    if (!args) return 0;
    char *table=strsep(&args,"\t");
    if (!identifier(table)) return 0;
    if (!strcmp(op,"create")) {
        if (!args) return 0;
        const char *extra = !strcmp(args,"unique") ? ",name VARCHAR(100) NOT NULL UNIQUE" :
                            !strcmp(args,"empty") ? "" : NULL;
        return extra && apply(db,"CREATE TABLE \"%w\"(id INTEGER PRIMARY KEY%s)",table,extra);
    }
    if (!strcmp(op,"drop")) return !args && apply(db,"DROP TABLE \"%w\"",table);
    if (!args) return 0;
    char *field=strsep(&args,"\t");
    if (!identifier(field) || !args) return 0;
    char *kind=strsep(&args,"\t");
    if (!strcmp(op,"reference")) {
        return !args && identifier(kind) && apply(db,"ALTER TABLE \"%w\" ADD COLUMN \"%w\" INTEGER "
                      "REFERENCES \"%w\"(id) ON DELETE SET NULL",table,field,kind);
    }
    if (!strcmp(op,"attribute")) {
        const char *type = !strcmp(kind,"text") ? "VARCHAR(100) NOT NULL" :
                           !strcmp(kind,"integer") ? "INTEGER" : NULL;
        return !args && type && apply(db,"ALTER TABLE \"%w\" ADD COLUMN \"%w\" %s",table,field,type);
    }
    if (!strcmp(op,"check")) return add_constraint(db,table,field,kind,args);
    if (!strcmp(op,"sample")) {
        return !args && strlen(kind)<=65536 &&
               apply(db,"INSERT INTO \"%w\"(name,\"%w\") VALUES('sample',GeomFromText(%Q,4326))",
                     table,field,kind);
    }
    if (strcmp(kind,"0") && strcmp(kind,"1")) return 0;
    int indexed = kind[0]=='1';
    if (!strcmp(op,"remove")) {
        return !args && detach(db,table,field,indexed) &&
               apply(db,"ALTER TABLE \"%w\" DROP COLUMN \"%w\"",table,field);
    }
    if (!strcmp(op,"add") && args) {
        char *type=strsep(&args,"\t");
        if (!geometry_type(type) || !args) return 0;
        char *code=strsep(&args,"\t");
        if (!*code || strlen(code)>6 || strspn(code,"0123456789")!=strlen(code) ||
            !args || (strcmp(args,"2") && strcmp(args,"3"))) return 0;
        return apply(db,"SELECT AddGeometryColumn(%Q,%Q,%d,%Q,%d,1)",table,field,atoi(code),type,atoi(args))
            && (!indexed || apply(db,"SELECT CreateSpatialIndex(%Q,%Q)",table,field));
    }
    return 0;
}
