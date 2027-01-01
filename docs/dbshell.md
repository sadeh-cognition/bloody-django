# Database client commands

The optional `dbshell` management adapter prepares client arguments and child environment overrides for SQLite, MySQL and PostgreSQL. It runs the selected command-line program on the operator's terminal. Installing a client does not add a database driver to the Blood ORM.

## Register and run

Install the command with `dbshell_command_app()` and invoke the dedicated application runner. It requires the host environment and process services. This example starts a read-only SQLite session against an operator-selected path.

```blood
priv fn open_client(path: str) -> CommandResult
    needs { std.sys.Env, std.sys.Process } fails { CommandError, Batch15Error } {
    let registry = CommandRegistry.new("5.2.20")
    registry.install(dbshell_command_app())?
    let connection = DbShellConnection.sqlite(std.path.OsPath.from_str(path))?
    run_dbshell(registry,[connection.clone()],["--","-readonly"])?
}
```

The runner accepts management arguments such as `--database=archive` before `--` and client arguments after it. The default alias is `default`. An unknown or ambiguous alias fails before launching a program. `prepare_dbshell()` returns the plan without launching a client. Use `run_dbshell()` to execute the command because the registry's generic handler lacks process capabilities. The demo CLI does not register it automatically.

## Configuration

```blood
let config = DbShellConfig { engine: "postgresql", user: "reader", service: "reports" }
let archive = config.connection([
    ("sslmode",.Text("verify-full")),
    ("passfile",.Text("/private/reports.pgpass")),
],"archive")
let plan = archive.settings_to_cmd_args_env(["--version"])?
```

`DbShellConnection` also accepts Django-style uppercase settings and a nested `OPTIONS` mapping expressed as `DataValue`. Use a unique entry for each key. The engine can be a short name or the matching `django.db.backends.*` value.

| Engine | Argument order and settings |
| --- | --- |
| `sqlite3` | `sqlite3`, UTF-8 database path, client parameters |
| `mysql` | Defaults file, user, socket or host, port, TLS options, charset, database, parameters. The direct mapping requires `NAME`, `USER`, `PASSWORD`, `HOST`, `PORT` and `OPTIONS`. Use null for unused scalar settings. |
| `postgresql` | `psql`, user, host, port, parameters, database. With no database or service it selects `postgres`. A named service can supply the database. |

MySQL honors `OPTIONS.database` and `OPTIONS.password` before the legacy `db` and `passwd` keys. It accepts overrides for `user`, `host`, `port`, `charset`, `read_default_file` and `ssl` entries `ca`, `cert` and `key`. PostgreSQL supports `service`, `passfile`, `sslmode`, `sslrootcert`, `sslcert` and `sslkey`. Path values are passed verbatim. The legacy `build_dbshell_args()` function exposes only argv and cannot apply environment overrides.

## Operator boundary

Only trusted operators should supply configuration, program locations and client arguments. These clients can execute SQL and local commands. Keep the runner outside HTTP request paths. `DbShellPrograms` selects trusted executable paths and defaults to `sqlite3`, `mysql` and `psql` on PATH. The adapter passes an argument vector directly without invoking a command interpreter.

Configured passwords use `MYSQL_PWD` or `PGPASSWORD` in the child's environment. `plan.environment()` exposes those overrides to the caller, so never print or log its result. The child inherits unrelated environment entries. Prefer protected client option files or a passfile where possible. Do not put credentials in arbitrary client parameters. Client output goes directly to the terminal. The framework cannot redact text emitted by a client.

The runner rejects option-shaped database names, NULs, explicit MySQL password switches and PostgreSQL connection strings used as database names. Its errors omit arbitrary parameters, environment values and private paths. A missing executable and a nonzero exit become `CommandError.Command` with a diagnostic and an exit code.

Oracle, vendor-specific SIGINT handling and non-UTF-8 SQLite paths are outside this adapter. The tests use Linux `true` and `false` as real child processes. They exercise planning for MySQL and PostgreSQL without connecting to those servers.
