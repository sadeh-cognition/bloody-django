# Inspect and apply named SQLite migrations

The migration command API accepts explicit [named migrations](database.md) and complete application snapshots. It uses the same graph, schema validation and transactional executor as `migrate_named`. A command returns a [CommandResult](management.md) with separate output, diagnostic and exit-code fields. Graph and database failures remain typed errors. No command scans for Python modules or runs generated application code.

```blood
let catalog = MigrationCommands {
    apps: [MigrationApp { label: "library" }],
    history: [NamedMigration {
        key: migration_key("library","0001_initial"),
        schema: Migration { version: 1,models: [Book.model()] }
    }]
}
let check = catalog.run(mut db,MigrationRequest { check: true,plan: true })?
let sql = catalog.run(mut db,MigrationRequest { command: .Sql,apps: ["library"],prefix: "0001" })?
```

Include all referenced models in the snapshots and declare their dependencies. Both calls above are read-only. A nonzero check means work remains or validation failed. Inspect `stderr` before proceeding.

| Request | Behavior |
| --- | --- |
| `.Show` | List migrations and applied flags. Set `plan` to include cross-app dependencies, and verbosity 2 to display immediate parents. |
| `.Sql` | Preview a single migration as a transaction. Set `backwards` to inspect the reverse. SQLite table rebuilds require the executor’s foreign key and trigger checks, so SQL export refuses them. Review a rebuild with `migrate --plan`. Previewing a historical step uses its declared dependencies and does not check the live schema. |
| `.Make` | Compare each selected app's `current` snapshot to its latest historical state. With `check`, a difference produces exit code 1. |
| `.Optimize`, `.Squash` | Preview reductions of one step or its same-app history. `catalog.draft(key,true)?` returns the typed operations for review. No files are rewritten. |
| `.Migrate` | Apply pending steps to the selected targets by default. A unique prefix selects one step. The prefix `zero` reverses the app and its dependent migrations. `plan` and `check` disable writes. |

Before applying or reversing a migration, review the plan and back up the data. A rollback can drop tables. Conflicting heads need an explicit merge. Each app must have a unique snapshot at each successive version. Extra direct references to earlier ancestors are allowed.

For a command-line wrapper, call `catalog.run_from_argv(mut db,["manage","migrate","library","--plan","--check"])?`. Supported names are `migrate`, `showmigrations`, `sqlmigrate`, `makemigrations`, `optimizemigration` and `squashmigrations`. Use `--help` for the supported options. The program supplies the connection and catalog. Pass a private connection appropriate to the selected environment.

Use `migrate --fake-initial` for pre-existing tables, or set `mode: .FakeInitial` on a migration request. The executor checks the combined initial schema. **`migrate --fake` changes the ledger without executing schema operations.** It also skips the starting schema check. Never use `--fake` to silence an unexplained error. Both flags work with read-only previews and cannot be combined with each other, pruning or synchronization. Applied steps with no SQL due to either flag report `FAKED`. See [adoption and rollback](migrations.md) for the boundaries.

## Routing tables to a database

Build one catalog per connection with `catalog.routed(alias,allow)?`. The callback receives the database alias, app label and physical table name. For example, to keep a standalone audit table on a separate connection, select the catalog for that alias with the following code.

```blood
let audit = catalog.routed("audit",|alias: str,_app: str,table: str| -> bool {
    if table == "audit_log" { return alias == "audit" }
    alias == "default"
})?
let result = audit.run_from_argv(mut audit_db,["manage","migrate","--plan"])?
```

The catalog filters each historical snapshot, including index definitions, fills, retirements and initial detection. It retains dependencies and records a step even when that step owns no tables on the selected database. A rename or foreign key cannot cross a routing boundary. Keep the routing policy stable across deployments. Changing how an existing step is routed changes its stored definition. Supply each connection explicitly. Transactions are independent and the framework does not coordinate commits across databases.

## Swapping a model

Bind a replacement before creating or inspecting a database. `catalog.swapped(swap)?` returns a new catalog and leaves the source available for other deployments.

```blood
let swap = briar.MigrationSwap {
    source_app: "auth",
    source: "auth_user",
    replacement: "accounts_member",
    provider: briar.migration_key("accounts","0001_initial"),
    intermediaries: ["auth_user_groups","auth_user_user_permissions"]
}
let configured = catalog.swapped(swap)?
```

Use physical table names. The provider must create the replacement in its first snapshot. List only the default model's owned join tables. The returned history omits those tables and the default model, updates foreign keys and adds dependencies for external consumers. It also updates current snapshots and initial detection. The loader rejects cycles and ignores a self-reference to the provider's own first migration. This operation configures a fresh deployment. It cannot transfer rows from an installed user table. Use a dedicated catalog for migrations with data hooks.

## Maintenance requests

Only use `prune: true` with a complete catalog for the named app, after retiring superseded definitions and checking every database. **Pruning deletes ledger records** whose source keys are absent. It does not undo their SQL or translate a ledger to a squashed history. The caller must retain all still-required definitions. Prune rejects unmigrated apps, empty histories and conflicting heads. If a surviving migration still lists a candidate in `NamedMigration.replaces`, the command prints a notice and preserves every record. Review the output even on exit code 0. `syncdb: true` creates missing tables and indexes for one app marked `migrated: false`, verifies its schema, and rolls back on mismatch. The sync operation reserves internal migration names and verifies that external foreign keys point to an existing table with an `id` primary key. Maintenance modes reject plan, check and prefix arguments.

## Squashed histories

`MigrationLoader` accepts explicit `MigrationSource` entries with dependencies, run-before edges and replacement keys. `MigrationLoader.from_history(catalog.history)` copies this information from named migrations. `showmigrations` displays the active path and includes the count of replaced migrations in a verbose list. Each replacement group must have unambiguous ownership. A partially applied squash needs all the sources for its active path. The loader resolves `__first__` and `__latest__` after linking concrete nodes. `loader.load(mut db)?` reads the ledger, and `loader.build(keys)?` works from an in-memory list. A fully applied replacement is counted as applied. Partly applied histories keep the original nodes. Use `loaded.check_consistent_history()?` and `loaded.generate_plan(targets,MigrationPlanOptions { outstanding: true })?` for inspection. The executor uses the same replacement graph for planning and execution. An explicit prefix can still select a hidden original for rollback. A prefix matching both the replacement and an original is ambiguous. See [publishing a replacement](migrations.md) for the ledger behavior.

## Prompting before a schema change

`MigrationQuestioner` consumes a list of responses, captures a transcript, and cancels on exhausted input. The caller supplies the interface. An interactive not-null alteration can request a one-off value, defer existing rows to a separate operation or cancel. The literal parser accepts quoted text, integers, booleans, null and integer keyword arguments to `datetime.timedelta`. Durations use checked microsecond arithmetic. Arbitrary expressions and function calls are unavailable. A caller must validate the type and explicitly attach any approved value to the migration's fill list. Avoid secrets in prompts and transcripts.
