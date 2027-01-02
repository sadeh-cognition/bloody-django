# MariaDB comparison

This experimental module exercises InnoDB on a local Unix socket. It is separate from the SQLite application runtime, and has no access to the Polls database. The suite uses Ubuntu 24.04 x86-64, a private MariaDB 10.11.14 server and libmysqlclient 8.0.46. No service is installed. Run from `compatibility` as an ordinary Linux user with Bash, Clang 18, binutils, dpkg-deb, uv and the framework toolchain.

~~~sh
uv run --locked python -B mariadb_ports.py --reports /tmp/briar-maria-results
~~~

Use a fresh destination. Add `--archive /path/to/django-5.2.20.tar.gz` for the locked Django source and `--packages /path/to/debs` for the [eight Ubuntu artifacts](../mariadb/reference/ubuntu-noble-amd64.lock). The runner checks each hash before extraction. It checks the unmodified [76 reference names](../mariadb/reference/labels), [58 expected passes](../mariadb/reference/passed) and all remaining skips with reasons. The Blood suite runs in a separate server process with the same version. Both builds must execute every declared case. Two time zone methods exercise the UTC and Bangkok mappings across two SQLite connections in Blood. Their Django references execute on MariaDB. Their original SQLite and PostgreSQL statuses remain unobserved.

## What the module covers

* [Typed inserts](../mariadb/maria_insert.blood) use `ON DUPLICATE KEY UPDATE` and `RETURNING`. Callers cannot select a specific unique constraint. [Ordered updates](../mariadb/maria_update.blood) cover unique keys, annotation order, joined expressions and parent tables.
* [Select plans](../mariadb/maria_select.blood) cover boolean and correlated filters, date projections, null handling, grouped ordering, window averages, row locks and MariaDB execution plans. Other SQL dialects need different plans. The row-lock helper issues the supplied trusted follow-up statements before committing in the same session.
* [Schema plans](../mariadb/maria_ddl.blood) cover constrained and unconstrained foreign key indexes, omitted unsupported expressions, binary column defaults and a transaction guard. They are a subset of schema editing. A caller must supply the actual transaction state. The raw client cannot roll back DDL. Adding an ordinary index ignores a condition on this backend. Never use such an index to enforce a conditional uniqueness requirement.
* Database creation and clone tests check typed cancellation and error outcomes, real database creation and the injected dump/load command dispatcher. Like the upstream mocked test, they do not prove that an external data transfer succeeds. The test runner creates disposable databases. Keep its credentials and sockets separate from any application data.

The collector test uses four operations and reports transaction control separately. It covers one nullable relationship. The signal is sent after commit. The deadlock test uses a real server error and verifies the other connection's result. The interrupt test changes and restores the Linux signal disposition around a mock client command. Use it only in an isolated foreground CLI process.

When constructing a foreign key, choose the actual parent column type. A MariaDB SERIAL needs an unsigned BIGINT. A direct bulk insert requesting zero as a primary key enables the corresponding session mode while preserving server defaults. The separate SQL renderer requires the caller to set that mode. Supply explicit zero only when that behavior is intended. Each trusted statement must return at most one result set. A later error after a successful result is reported as an error. Additional successful results are unsupported.

## Operating limits

[MariaConnection.batch](../mariadb/maria_session.blood) opens one connection per call. Only local socket login with no supplied password is supported. The [C bridge](../mariadb/session.c) sets utf8mb4 and disables local infile. It accepts a maximum of 256 statements and 1 MiB of input per call, with 4 MiB of result buffer, 65,536 rows and 1,024 fields per result. Project arbitrary bytes with `HEX`. Native text results require UTF-8. These bounds cover the bridge's buffers. Database and client-library allocations need separate resource controls.

Only submit trusted SQL to batch, DDL and callback APIs. Use the typed plans for input data and application-controlled names. Statements outside explicit transactions may have committed when a later operation fails. Never automatically retry a write on transport failure. There is no remote authentication, managed connection pool, general migration executor or independent production review for this module. The local comparison gives no evidence about Oracle MySQL server behavior.
