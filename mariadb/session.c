/* libmysqlclient 8, Linux x86-64. Only a local Unix socket and the current
 * OS account are supported. Each call owns one connection and one batch. */
#include <mysql.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

static pthread_once_t library_once = PTHREAD_ONCE_INIT;
static int library_error = 1;

static void initialize(void) {
    library_error = mysql_library_init(0, NULL, NULL);
}

struct buffer {
    unsigned char *data;
    size_t size;
    size_t used;
};

static int number(struct buffer *buf, uint64_t value) {
    if (buf->size - buf->used < sizeof value) return 0;
    memcpy(buf->data + buf->used, &value, sizeof value);
    buf->used += sizeof value;
    return 1;
}

static int read_result(MYSQL *db, struct buffer *buf) {
    if (!mysql_field_count(db)) {
        return number(buf, mysql_affected_rows(db)) && number(buf, mysql_insert_id(db))
            && number(buf, 0) && number(buf, 0) ? 0 : -2;
    }
    MYSQL_RES *set = mysql_use_result(db);
    if (!set) return mysql_errno(db) ? (int)mysql_errno(db) : -1;
    unsigned width = mysql_num_fields(set);
    size_t offset = buf->used;
    int status = -2;
    if (width > 1024 || !number(buf, 0) || !number(buf, 0)
            || !number(buf, width) || !number(buf, 0)) goto done;
    uint64_t count = 0;
    MYSQL_ROW row;
    while ((row = mysql_fetch_row(set))) {
        unsigned long *sizes = mysql_fetch_lengths(set);
        if (!sizes || ++count > 65536) goto done;
        for (unsigned i = 0; i < width; ++i) {
            if (!row[i]) {
                if (!number(buf, UINT64_MAX)) goto done;
                continue;
            }
            if (!number(buf, sizes[i]) || sizes[i] > buf->size - buf->used) goto done;
            memcpy(buf->data + buf->used, row[i], sizes[i]);
            buf->used += sizes[i];
        }
    }
    if (mysql_errno(db)) {
        status = (int)mysql_errno(db);
        goto done;
    }
    memcpy(buf->data + offset + 24, &count, sizeof count);
    status = 0;
done:
    mysql_free_result(set);
    return status;
}

int briar_mysql_batch(const unsigned char *path, uint64_t path_len,
                      const unsigned char *user, uint64_t user_len,
                      const unsigned char *schema, uint64_t schema_len,
                      const unsigned char *input, uint64_t size,
                      unsigned char *result, uint64_t capacity, uint64_t *used) {
    if (!path || !user || !schema || !input || !result || !used ||
        path_len < 2 || path_len > 107 || path[0] != '/' || user_len < 1 ||
        user_len > 64 || schema_len < 1 || schema_len > 64 || size < 2 ||
        size > 1048576 || capacity > 4194304 || input[size-1] ||
        memchr(path, 0, path_len) || memchr(user, 0, user_len) || memchr(schema, 0, schema_len))
        return -1;
    char socket_name[108] = {0}, login[65] = {0}, database[65] = {0};
    memcpy(socket_name, path, path_len);
    memcpy(login, user, user_len);
    memcpy(database, schema, schema_len);
    if (pthread_once(&library_once, initialize) || library_error || mysql_thread_init()) return -1;
    MYSQL *db = mysql_init(NULL);
    int status = -1;
    if (!db) goto cleanup;
    unsigned local = 0, protocol = MYSQL_PROTOCOL_SOCKET, timeout = 10;
    if (mysql_options(db, MYSQL_OPT_PROTOCOL, &protocol)
        || mysql_options(db, MYSQL_OPT_LOCAL_INFILE, &local)
        || mysql_options(db, MYSQL_SET_CHARSET_NAME, "utf8mb4")
        || mysql_options(db, MYSQL_OPT_CONNECT_TIMEOUT, &timeout)
        || mysql_options(db, MYSQL_OPT_READ_TIMEOUT, &timeout)
        || mysql_options(db, MYSQL_OPT_WRITE_TIMEOUT, &timeout)) goto cleanup;
    if (!mysql_real_connect(db, "localhost", login, "", database, 0, socket_name, CLIENT_FOUND_ROWS)) goto cleanup;

    /* MySQL 8 and MariaDB can disagree about the default collation id
     * during the handshake. Set the session and result charset explicitly. */
    if (mysql_set_character_set(db, "utf8mb4") ||
        mysql_query(db, "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci")) goto cleanup;
    struct buffer buf = { result, capacity, 0 };
    unsigned statements = 0;
    for (size_t i = 0; i < size; ) {
        const unsigned char *end = memchr(input+i, 0, size-i);
        if (!end || end == input+i || ++statements > 256) { status = -1; goto cleanup; }
        size_t length = (size_t)(end - (input+i));
        if (mysql_real_query(db, (const char *)input+i, length)) {
            status = (int)mysql_errno(db);
            if (!status) status = -1;
            goto cleanup;
        }
        status = read_result(db, &buf);
        if (status) goto cleanup;
        /* One result per input statement. A deferred server error must
         * survive a preceding successful result from the same command. */
        if (mysql_more_results(db)) {
            int more = mysql_next_result(db);
            status = more > 0 && mysql_errno(db) ? (int)mysql_errno(db) : -3;
            goto cleanup;
        }
        i += length + 1;
    }
    *used = buf.used;
cleanup:
    if (db) mysql_close(db);
    mysql_thread_end();
    return status;
}
