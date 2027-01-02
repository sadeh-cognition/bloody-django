#ifdef NDEBUG
#error Assertions must be enabled for the concurrency test
#endif
#include <assert.h>
#include <stdio.h>
#include "connection.c"
#define NTHREADS 4
#define TESTS 12
static pthread_barrier_t check;
static uint64_t pool;
static const char query[]="SELECT 1 FROM DUAL";
static const unsigned char expected[]={1,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,'1'};
static int64_t select_one(uint64_t conn) {
    char error[4096]={0};
    unsigned char frame[128]={0};
    uint64_t count=0;
    int64_t rc=briar_ora_run(conn,1,(OraText *)query,strlen(query),NULL,0,frame,sizeof frame,&count,error,sizeof error);
    if (!rc) assert(count==sizeof expected && !memcmp(frame,expected,count));
    return rc;
}
static uint64_t acquire(void) {
    uint64_t id=0;
    char error[4096]={0};
    int64_t rc=briar_ora_open(2,pool,NULL,0,NULL,0,NULL,0,0,0,&id,error,sizeof error);
    if (rc) fprintf(stderr,"pool acquisition unexpectedly returned %ld\n",rc);
    assert(rc==0 && id);
    return id;
}
static void *worker(void *unused) {
    (void)unused;
    pthread_barrier_wait(&check);
    for (unsigned i=0;i<TESTS;i++) {
        uint64_t conn=acquire();
        assert(select_one(conn)==0);
        briar_ora_dispose(conn,0);
        assert(select_one(conn)==-2);
    }
    uint64_t conn=acquire();
    pthread_barrier_wait(&check);
    pthread_barrier_wait(&check);
    for (unsigned i=0;i<TESTS;i++) assert(select_one(conn)==0);
    briar_ora_dispose(conn,0);
    return NULL;
}
int main(void) {
    OraText *user=(OraText *)getenv("BRIAR_ORACLE_USER");
    OraText *password=(OraText *)getenv("BRIAR_ORACLE_PASSWORD");
    OraText *dsn=(OraText *)getenv("BRIAR_ORACLE_DSN");
    assert(user && password && dsn && !strncmp((char *)dsn,"127.0.0.1:",10));
    char error[4096]={0};
    assert(!briar_ora_open(1,0,user,strlen((char *)user),password,strlen((char *)password),dsn,strlen((char *)dsn),
                           1,NTHREADS,&pool,error,sizeof error));
    uint64_t token=acquire();
    Resource *held=take(token,0,0);
    assert(held && !take(token,0,0));
    briar_ora_dispose(token,0);
    assert(!take(token,0,0));
    uint64_t replacement=acquire();
    assert(replacement%CAPACITY==token%CAPACITY && replacement!=token);
    Resource *newer=take(replacement,0,0);
    assert(newer!=held);
    give(token,held);
    assert(!take(replacement,0,0));
    give(replacement,newer);
    assert(!select_one(replacement));
    briar_ora_dispose(replacement,0);
    pthread_t workers[NTHREADS];
    assert(!pthread_barrier_init(&check,NULL,NTHREADS+1));
    for (unsigned i=0;i<NTHREADS;i++) assert(!pthread_create(&workers[i],NULL,worker,NULL));
    pthread_barrier_wait(&check);
    pthread_barrier_wait(&check);
    briar_ora_dispose(pool,1);
    assert(!take(pool,1,0));
    pthread_barrier_wait(&check);
    for (unsigned i=0;i<NTHREADS;i++) assert(!pthread_join(workers[i],NULL));
    assert(!pthread_barrier_destroy(&check));
    for (unsigned i=0;i<CAPACITY;i++) assert(!slots[i].value);
    puts("Oracle bridge concurrent sessions passed.");
}
