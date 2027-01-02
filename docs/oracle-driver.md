# Oracle native adapter

The optional Linux Blood package in `oracle/` uses Oracle Call Interface
(OCI) directly. Blood owns the session setup, procedure-call expansion,
row decoding, transaction API and error mapping. The small C bridge owns the
threaded OCI environment, handles, client calls and temporary bind buffers.
It loads `libclntsh.so` on first use. Neither an Oracle client nor a database
is included.

## Build and verification

Use Blood 0.0.26, Python 3.12, a C compiler and `ar`. For a local application
build, install an Oracle client and SDK using your organization's normal
process. Pass an SDK root containing `rdbms/public/oci.h`, `sdk/include/oci.h`
or `oci.h`. Make the matching client and its dependencies available to the
Linux dynamic loader when starting the program. Keep the loader search path
under the operator's control.

The target is the **assembled** Blood package directory with
`package.blood`, the Blood modules and any shared framework sources. The
helper creates `native/libbriar_oracle.a` below that directory. Run it before
invoking Blood in each build mode.

```sh
python3 oracle/build.py "$work" --home "$sdk"
# For Blood --asan, build an instrumented archive in that job's workspace.
python3 oracle/build.py "$asan_work" --home "$sdk" --asan
```

The test helper in `oracle/client.py` extracts client headers, libraries
and locale files into a private temporary directory from the disposable
service's pinned XE image. Keep extracted files out of the repository,
build artifacts, logs and caches. The tests require a **disposable** local
schema on `127.0.0.1:PORT/XEPDB1`. The harness supplies
`BRIAR_ORACLE_USER`, `BRIAR_ORACLE_PASSWORD` and `BRIAR_ORACLE_DSN`.
They create and drop database objects and intentionally exercise a failed
login. Do not direct them at a shared database.

## Session API

```blood
pub fn oracle_example(user: str, password: str, dsn: str, value: str)
    -> Vec<Vec<Option<str>>> needs { OracleApi } fails { OracleError } {
    let db = OracleConnection.open(user,password,dsn)?
    defer db.close()
    db.query("SELECT :1 FROM DUAL",[.Some(value.clone())])?
}
```

Provide `OracleApi` at the native application boundary. Use trusted SQL,
procedure names and DSNs. Use positional binds for data. `callproc` validates
plain identifier components and binds input values, including keyword
arguments. `execute` accepts DDL, DML and PL/SQL. `output_text` accepts one
trailing output bind, including a single-row `RETURNING INTO` clause.
`insert_key` additionally requires a non-null result. OCI database errors
carry their numeric code and message. Treat diagnostics and any value from
`oracle_client_login` as sensitive. The OCI connection itself passes
credentials separately.

Call `commit()` or `rollback()` explicitly when the result matters.
Closing attempts to roll back pending changes before releasing the session.
Cleanup cannot report failures. Oracle DDL may commit prior changes. A
failure while decoding returned data can occur after the statement ran.

## Ownership and limits

- Each linear connection or pool must be closed once. Register a `defer`
  immediately after acquiring it. A pool uses homogeneous credentials.
  Checkout fails when no connections are available at its limit. A checked-out
  session keeps its parent pool alive even after the pool handle closes.
- A session permits one active operation. A generation counter prevents
  stale handles from accessing a replacement slot. The registry mutex protects
  ownership changes. It is released before SQL execution and pool checkout.
  A separate mutex serializes checkout within each pool.
  The adapter uses one threaded OCI environment per process. Shut down all
  workers before process exit. Mixing other OCI environment owners in the
  same process and inheriting open handles across a fork are unverified.
- Login and checkout initialize the territory before the timestamp and date
  masks, then use UTC. Pooled checkout clears the client identifier. Other
  session-specific state, including package variables, roles and application
  contexts, can survive reuse. Keep pools within one trust boundary.
- The current interface handles scalar UTF-8 text and NULL. Oracle treats
  empty strings as NULL. Use explicit SQL conversions for numeric and temporal
  precision. Each value may occupy up to 32,767 bytes. A statement may use
  up to 128 bind positions including output, 128 result columns, 1 MiB of
  SQL and 4 MiB of encoded result data. There are 256 registry slots per
  process and at most 128 sessions per pool.
- The live tests cover individual backend behaviors. Streaming, binary and
  LOB bindings, arbitrary typed cursors, cancellation, failover, pool load
  testing, other Oracle versions, broader ORM integration and production
  deployment remain separate validation or implementation work.
