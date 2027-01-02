/* Native boundary for Briar's optional Oracle adapter.
 * Use one threaded AL32UTF8 environment per process. OCI 21.3 can leak
 * process state when several environments coexist. All exposed handles
 * are generation tokens, never untrusted pointers. Each service context
 * has an exclusive borrow and a separate error descriptor. */
#include <oci.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { CAPACITY=256, MAX_TEXT=32767, MAX_BINDS=128, MAX_FIELDS=128, AL32UTF8=873 };
typedef struct { char *ptr; size_t len; } Error;
typedef struct { unsigned char *ptr; size_t cap, used; } Frame;
typedef struct Resource Resource;
struct Resource {
    OCIError *err;
    OCISvcCtx *svc;
    OCISPool *pool;
    Resource *owner;
    OraText *name;
    ub4 name_len;
    unsigned refs;
    pthread_mutex_t checkout;
    int has_checkout;
};
typedef struct { Resource *value; uint64_t generation; int busy; } Slot;
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static Slot slots[CAPACITY];
static OCIEnv *env;

#define SYMBOLS(F) \
    F(OCIEnvNlsCreate) F(OCIHandleAlloc) F(OCIHandleFree) F(OCITerminate) \
    F(OCILogon2) F(OCILogoff) F(OCIErrorGet) F(OCIAttrSet) F(OCIAttrGet) \
    F(OCISessionPoolCreate) F(OCISessionPoolDestroy) F(OCISessionGet) F(OCISessionRelease) \
    F(OCIStmtPrepare2) F(OCIStmtExecute) F(OCIStmtRelease) F(OCIStmtFetch2) \
    F(OCIBindByPos) F(OCIBindDynamic) F(OCIDefineByPos) F(OCITransCommit) F(OCITransRollback)
#define DECLARE(name) __typeof__(&name) name;
static struct { SYMBOLS(DECLARE) } api;

static int64_t problem(Error e,const char *reason) {
    if (e.len) {
        size_t n=strnlen(reason,e.len-1);
        memcpy(e.ptr,reason,n);
        e.ptr[n]=0;
    }
    return -2;
}

static int64_t failure(Error e,OCIError *err) {
    sb4 code=0;
    if (!err || e.len<2 || api.OCIErrorGet(err,1,NULL,&code,(OraText *)e.ptr,
                                           e.len,OCI_HTYPE_ERROR)!=OCI_SUCCESS)
        return problem(e,"Oracle operation failed without diagnostic.");
    e.ptr[e.len-1]=0;
    return code?code:-1;
}

static void finish(void) {
    api.OCIHandleFree(env,OCI_HTYPE_ENV);
    api.OCITerminate(OCI_DEFAULT);
}

static int64_t initialize(Error e) {
    static void *library;
    if (env) return 0;
    if (!library) library=dlopen("libclntsh.so",RTLD_NOW|RTLD_LOCAL);
    if (!library) return problem(e,"Cannot load Oracle Client libclntsh.so.");
#define LOAD(name) if (!(api.name=dlsym(library,#name))) return problem(e,"Missing " #name);
    SYMBOLS(LOAD)
#undef LOAD
    OCIEnv *candidate=NULL;
    if (api.OCIEnvNlsCreate(&candidate,OCI_THREADED,NULL,NULL,NULL,NULL,0,NULL,
                            AL32UTF8,AL32UTF8)!=OCI_SUCCESS)
        return problem(e,"Oracle client environment creation failed.");
    env=candidate;
    atexit(finish);
    return 0;
}

static uint64_t save(Resource *r) {
    uint64_t token=0;
    pthread_mutex_lock(&lock);
    for (size_t i=0;i<CAPACITY;i++) {
        Slot *s=&slots[i];
        if (s->value || s->generation>=UINT64_MAX/CAPACITY) continue;
        s->generation++;
        s->value=r;
        s->busy=0;
        token=s->generation*CAPACITY+i;
        break;
    }
    pthread_mutex_unlock(&lock);
    return token;
}

// Every checked-out session retains its parent pool. Borrowed slots retain
// their resource even if a concurrent close lets a later handle reuse the slot.
static Resource *take(uint64_t token,int pool,int closing) {
    Slot *s=&slots[token%CAPACITY];
    Resource *p=NULL;
    pthread_mutex_lock(&lock);
    if (s->value && s->generation==token/CAPACITY &&
            (s->value->pool!=NULL)==pool && (closing || !s->busy)) {
        p=s->value;
        if (closing) s->value=NULL;
        else {
            p->refs++;
            if (!pool) s->busy=1;
        }
    }
    pthread_mutex_unlock(&lock);
    return p;
}

static void release(Resource *r) {
    pthread_mutex_lock(&lock);
    unsigned refs=--r->refs;
    pthread_mutex_unlock(&lock);
    if (refs) return;
    if (r->pool) {
        if (r->name) api.OCISessionPoolDestroy(r->pool,r->err,OCI_DEFAULT);
        api.OCIHandleFree(r->pool,OCI_HTYPE_SPOOL);
    }
    if (r->svc) {
        sword rc=api.OCITransRollback(r->svc,r->err,OCI_DEFAULT);
        if (r->owner)
            api.OCISessionRelease(r->svc,r->err,NULL,0,rc?OCI_SESSRLS_DROPSESS:OCI_DEFAULT);
        else api.OCILogoff(r->svc,r->err);
    }
    if (r->owner) release(r->owner);
    if (r->has_checkout) pthread_mutex_destroy(&r->checkout);
    if (r->err) api.OCIHandleFree(r->err,OCI_HTYPE_ERROR);
    free(r);
}

static void give(uint64_t token,Resource *r) {
    Slot *s=&slots[token%CAPACITY];
    pthread_mutex_lock(&lock);
    if (s->value==r) s->busy=0;
    pthread_mutex_unlock(&lock);
    release(r);
}

void briar_ora_dispose(uint64_t token,int32_t is_pool) {
    Resource *r=take(token,is_pool,1);
    if (r) release(r);
}

int64_t briar_ora_open(uint32_t op,uint64_t parent,const OraText *user,size_t ulen,
        const OraText *password,size_t plen,const OraText *dsn,size_t dlen,
        uint32_t minimum,uint32_t maximum,uint64_t *token,char *error,size_t errlen) {
    Error e={error,errlen};
    if (op>2 || ulen>512 || plen>1024 || dlen>4096 ||
        (op==1 && (!maximum || maximum>128 || minimum>maximum)))
        return problem(e,"Invalid Oracle connection arguments.");
    pthread_mutex_lock(&lock);
    int64_t code=initialize(e);
    pthread_mutex_unlock(&lock);
    if (code) return code;
    Resource *r=calloc(1,sizeof *r);
    if (!r) return problem(e,"Allocation failed.");
    r->refs=1;
    if (api.OCIHandleAlloc(env,(void **)&r->err,OCI_HTYPE_ERROR,0,NULL)) {
        code=problem(e,"Cannot allocate Oracle error handle.");
        goto done;
    }
    sword rc;
    if (op==0) {
        rc=api.OCILogon2(env,r->err,&r->svc,user,ulen,password,plen,dsn,dlen,OCI_DEFAULT);
        if (rc!=OCI_SUCCESS && rc!=OCI_SUCCESS_WITH_INFO) r->svc=NULL;
    } else if (op==1) {
        if (pthread_mutex_init(&r->checkout,NULL)) {
            code=problem(e,"Cannot allocate Oracle checkout mutex.");
            goto done;
        }
        r->has_checkout=1;
        if (api.OCIHandleAlloc(env,(void **)&r->pool,OCI_HTYPE_SPOOL,0,NULL)) {
            code=problem(e,"Cannot allocate Oracle pool handle.");
            goto done;
        }
        rc=api.OCISessionPoolCreate(env,r->err,r->pool,&r->name,&r->name_len,dsn,dlen,
                              minimum,maximum,1,(OraText *)user,ulen,(OraText *)password,plen,
                              OCI_SPC_HOMOGENEOUS|OCI_SPC_NO_RLB);
        if (rc==OCI_SUCCESS || rc==OCI_SUCCESS_WITH_INFO) {
            ub1 mode=OCI_SPOOL_ATTRVAL_NOWAIT;
            rc=api.OCIAttrSet(r->pool,OCI_HTYPE_SPOOL,&mode,0,OCI_ATTR_SPOOL_GETMODE,r->err);
        }
    } else {
        r->owner=take(parent,1,0);
        if (!r->owner) {
            code=problem(e,"Invalid Oracle pool.");
            goto done;
        }
        // Concurrent OCISessionGet on an expanding pool can fail with
        // ORA-24459 even with spare capacity. Serialize checkout per pool.
        pthread_mutex_lock(&r->owner->checkout);
        rc=api.OCISessionGet(env,r->err,&r->svc,NULL,r->owner->name,r->owner->name_len,
                             NULL,0,NULL,NULL,NULL,OCI_SESSGET_SPOOL);
        pthread_mutex_unlock(&r->owner->checkout);
        if (rc!=OCI_SUCCESS && rc!=OCI_SUCCESS_WITH_INFO) r->svc=NULL;
    }
    if (rc!=OCI_SUCCESS && rc!=OCI_SUCCESS_WITH_INFO) {
        code=failure(e,r->err);
        goto done;
    }
    *token=save(r);
    if (*token) return 0;
    code=problem(e,"Oracle handle limit reached.");
done:
    release(r);
    return code;
}

int64_t briar_ora_end(uint64_t token,int32_t commit,char *error,size_t errlen) {
    Error e={error,errlen};
    Resource *r=take(token,0,0);
    if (!r) return problem(e,"Invalid or busy Oracle connection.");
    sword rc=commit?api.OCITransCommit(r->svc,r->err,OCI_DEFAULT)
                   :api.OCITransRollback(r->svc,r->err,OCI_DEFAULT);
    int64_t code=rc?failure(e,r->err):0;
    give(token,r);
    return code;
}

static int word(Frame *f,uint64_t n) {
    if (f->cap-f->used<8) return 0;
    for (unsigned i=0;i<8;i++) f->ptr[f->used++]=(unsigned char)(n>>(8*i));
    return 1;
}

typedef struct {
    unsigned char data[MAX_TEXT];
    sb2 indicator;
    ub2 length, status;
    ub4 returned;
} Cell;

static int put(Frame *f,const Cell *v) {
    // OCI may report ORA-01405 alongside a NULL indicator.
    if (v->indicator==-1 && (!v->status || v->status==1405)) return word(f,UINT64_MAX);
    if (v->status) return 0;
    if (v->indicator || v->length>MAX_TEXT || !word(f,v->length) ||
            v->length>f->cap-f->used) return 0;
    memcpy(f->ptr+f->used,v->data,v->length);
    f->used+=v->length;
    return 1;
}

static int64_t rows(OCIStmt *stmt,OCIError *err,Frame *out,Error e) {
    ub4 cols=0;
    if (api.OCIAttrGet(stmt,OCI_HTYPE_STMT,&cols,NULL,OCI_ATTR_PARAM_COUNT,err))
        return failure(e,err);
    if (!cols || cols>MAX_FIELDS || !word(out,cols))
        return problem(e,"Invalid Oracle result width.");
    Cell *cells=calloc(cols,sizeof *cells);
    if (!cells) return problem(e,"Allocation failed.");
    int64_t code=0;
    for (ub4 i=0;i<cols;i++) {
        OCIDefine *def=NULL;
        Cell *v=cells+i;
        if (api.OCIDefineByPos(stmt,&def,err,i+1,v->data,MAX_TEXT,SQLT_CHR,
                               &v->indicator,&v->length,&v->status,OCI_DEFAULT)) {
            code=failure(e,err);
            goto done;
        }
    }
    for (;;) {
        sword rc=api.OCIStmtFetch2(stmt,err,1,OCI_FETCH_NEXT,0,OCI_DEFAULT);
        if (rc==OCI_NO_DATA) break;
        if (rc!=OCI_SUCCESS) { code=failure(e,err); break; }
        for (ub4 i=0;i<cols;i++) {
            if (!put(out,cells+i)) {
                code=problem(e,"Truncated or oversized Oracle response.");
                goto done;
            }
        }
    }
done:
    free(cells);
    return code;
}

static sb4 in_value(void *ctx,OCIBind *bind,ub4 iter,ub4 idx,void **buf,
        ub4 *len,ub1 *piece,void **ind) {
    (void)bind; (void)iter; (void)idx;
    Cell *v=ctx;
    *buf=NULL; *len=0; *piece=OCI_ONE_PIECE;
    v->indicator=-1;
    *ind=&v->indicator;
    return OCI_CONTINUE;
}

static sb4 out_value(void *ctx,OCIBind *bind,ub4 iter,ub4 idx,void **buf,
        ub4 **len,ub1 *piece,void **ind,ub2 **status) {
    (void)bind;
    if (iter || idx) return OCI_ERROR;
    Cell *v=ctx;
    *buf=v->data; *piece=OCI_ONE_PIECE; *ind=&v->indicator;
    v->returned=MAX_TEXT;
    *len=&v->returned; *status=&v->status;
    return OCI_CONTINUE;
}

int64_t briar_ora_run(uint64_t token,uint32_t mode,const OraText *sql,size_t sql_len,
        const unsigned char *args,size_t arg_len,unsigned char *data,size_t cap,
        uint64_t *count,char *error,size_t errlen) {
    Error e={error,errlen};
    Frame out={data,cap,0};
    if (mode>2 || !sql_len || sql_len>1048576)
        return problem(e,"Invalid statement.");
    Resource *r=take(token,0,0);
    if (!r) return problem(e,"Invalid or busy Oracle connection.");
    int64_t code=0;
    OCIStmt *stmt=NULL;
    OCIError *err=r->err;
    ub4 position=0,required=0;
    ub2 kind=0;
    ub1 returning=0;
    sb2 indicators[MAX_BINDS]={0};
    ub2 lengths[MAX_BINDS]={0};
    unsigned char *bindings[MAX_BINDS]={0};
    Cell *output=NULL;
#define CALL(expr) do { if ((expr)!=OCI_SUCCESS) { code=failure(e,err); goto done; } } while (0)
    CALL(api.OCIStmtPrepare2(r->svc,&stmt,err,sql,sql_len,NULL,0,OCI_NTV_SYNTAX,OCI_DEFAULT));
    CALL(api.OCIAttrGet(stmt,OCI_HTYPE_STMT,&kind,NULL,OCI_ATTR_STMT_TYPE,err));
    CALL(api.OCIAttrGet(stmt,OCI_HTYPE_STMT,&returning,NULL,OCI_ATTR_STMT_IS_RETURNING,err));
    if ((kind==OCI_STMT_SELECT)!=(mode==1) || (returning && mode!=2) ||
            (mode==2 && !returning && kind!=OCI_STMT_BEGIN && kind!=OCI_STMT_DECLARE)) {
        code=problem(e,"Statement type does not match requested operation.");
        goto done;
    }
    CALL(api.OCIAttrGet(stmt,OCI_HTYPE_STMT,&required,NULL,OCI_ATTR_BIND_COUNT,err));
    while (arg_len) {
        if (arg_len<8 || position>=MAX_BINDS) { code=problem(e,"Invalid bind buffer."); goto done; }
        uint64_t n=0;
        for (int i=7;i>=0;i--) n=(n<<8)|args[i];
        args+=8;
        arg_len-=8;
        if (n==UINT64_MAX) n=0;
        if (n>arg_len || n>MAX_TEXT) { code=problem(e,"Invalid bind length."); goto done; }
        // PL/SQL can write to any parameter. Keep borrowed Blood memory immutable.
        bindings[position]=malloc(n?n:1);
        if (!bindings[position]) { code=problem(e,"Allocation failed."); goto done; }
        if (n) memcpy(bindings[position],args,n);
        lengths[position]=n;
        indicators[position]=n?0:-1;
        OCIBind *b=NULL;
        CALL(api.OCIBindByPos(stmt,&b,err,position+1,bindings[position],n?n:1,SQLT_CHR,
                             &indicators[position],&lengths[position],NULL,0,NULL,OCI_DEFAULT));
        position++;
        args+=n;
        arg_len-=n;
    }
    if (mode==2) {
        if (position==MAX_BINDS) { code=problem(e,"Too many bind parameters."); goto done; }
        output=calloc(1,sizeof *output);
        if (!output) { code=problem(e,"Allocation failed."); goto done; }
        OCIBind *b=NULL;
        output->indicator=-1;
        CALL(api.OCIBindByPos(stmt,&b,err,++position,returning?NULL:output->data,
                             MAX_TEXT,SQLT_CHR,&output->indicator,&output->length,
                             &output->status,0,NULL,returning?OCI_DATA_AT_EXEC:OCI_DEFAULT));
        if (returning) CALL(api.OCIBindDynamic(b,err,output,in_value,output,out_value));
    }
    if (position!=required) { code=problem(e,"Unexpected Oracle parameter count."); goto done; }
    CALL(api.OCIStmtExecute(r->svc,stmt,err,mode==1?0:1,0,NULL,NULL,OCI_DEFAULT));
    if (mode==0) {
        ub8 affected=0;
        if (kind==OCI_STMT_INSERT || kind==OCI_STMT_DELETE || kind==OCI_STMT_UPDATE ||
            kind==OCI_STMT_MERGE)
            CALL(api.OCIAttrGet(stmt,OCI_HTYPE_STMT,&affected,NULL,OCI_ATTR_UB8_ROW_COUNT,err));
        *count=affected;
    } else if (mode==1) {
        code=rows(stmt,err,&out,e);
        *count=out.used;
    } else {
        if (returning && output->returned<=MAX_TEXT) output->length=output->returned;
        if (output->returned>MAX_TEXT || !put(&out,output))
            code=problem(e,"Truncated or oversized Oracle output bind.");
        *count=out.used;
    }
done:
    if (stmt && api.OCIStmtRelease(stmt,err,NULL,0,OCI_DEFAULT) && !code)
        code=failure(e,err);
    for (size_t i=0;i<MAX_BINDS;i++) free(bindings[i]);
    free(output);
    give(token,r);
    return code;
#undef CALL
}
