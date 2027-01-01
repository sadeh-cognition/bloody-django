# Models, queries and migrations

The SQLite API lives in `framework/db*.blood` under `namespace briar`. The [typed record test](../framework/db_derive_tests.blood) is a complete example. A Blood application needs a filesystem provider for database operations, plus a clock and random source when opening a connection. Local programs can use `provide { std.sys.Host } { ... }`.

See also [SQLite window expressions](window.md), [ordering and calendar queries](calendar_queries.md), [conditional object writes](object_writes.md), [SQLite functions](db_functions.md), [batched writes and upserts](bulk.md) and [named migration dependencies](migrations.md).

## Define a model

```blood
@derive(DBRecord)
@DBRecord(table: "categories")
pub struct Category {
    @DBRecord(unique: true, max_length: 60)
    pub name: str,
}

@derive(DBRecord)
@DBRecord(table: "books")
pub struct Book {
    @DBRecord(references: "categories")
    pub category_id: i64,
    pub title: str,
    @DBRecord(default_value: "0")
    pub votes: i64,
    pub published: bool,
}
```

`Book.model()` generates a `Model` with an automatic integer primary key named `id`. Keep that key outside the struct. A reference targets the parent's `id` and cascades deletion. A reference plus `unique: true` describes a one-to-one relationship. For nullable fields, build the model with `Field { name: "notes", kind: .Text, nullable: true }` directly. The derive currently accepts `str`, `i64` and `bool`.

## Use SQLite

```blood
let db = open_database(":memory:")?
defer bsqlite.Database.close(move db)
let history: Vec<Migration> = [
    Migration { version: 1, models: [Book.model(), Category.model()] },
]
db_migrate(mut db, history, 1)?
let parent = insert_record(mut db, Category { name: "Novels" })?
let id = insert_record(mut db, Book {
    category_id: parent, title: "Beloved", votes: 0, published: true,
})?

let q = Book.model().objects()
q.filter("id", .Eq, "$id")
assert q.increment(mut db, "votes", 1)? == 1
let saved = find_record<Book>(mut db, id)?
assert saved is .Some
```

Pass a file path to retain data across runs. `open_database` enables foreign keys and full synchronous commits. It sets the SQL clock when opening the connection. For a long-lived connection, refresh it with `db.set_clock_wall_ns(std.sys.Clock.wall().ns)` before using SQL time functions.

| Need | API |
| --- | --- |
| Change a typed record | `update_record(mut db, id, item)?` |
| Write named values | `model.insert(mut db, [("title", "New")])?`, `model.update(mut db, id, values)?`, `model.delete(mut db, id)?` |
| Filter and page | Call `q.filter` repeatedly for AND, then `q.order_by("votes", true)` for descending order, `q.offset(5)`, `q.limit(10)` |
| Read rows | `q.first(mut db)?`, `q.all(mut db)?`, `q.values(mut db, ["title"])?` |
| Count and aggregate | `q.exists(mut db)?`, `q.count(mut db)?`, `q.aggregate(mut db, .Sum, "votes")?` |
| Follow a relationship | `q.select_related(mut db, "category_id", Category.model())?` returns the child columns followed by the parent columns |
| Query children | `Book.model().children(Category.model(), "category_id", parent)?` returns a filtered query |
| Write multiple rows | `model.bulk_insert(mut db, rows)?`, `q.update(mut db, [("notes", .None)])?`, `q.delete(mut db)?` |

Query builders are mutable. A write on an unfiltered query applies to every row. The text view puts `id` first, represents booleans as `"0"` or `"1"`, and renders SQL NULL as an empty string. Use `q.select(mut db, columns)?` for typed cells that preserve NULL. For handwritten statements, pass data separately with `db_rows(mut db, "SELECT title FROM books WHERE id = ?", ["1"])?`. Raw helpers bind text. Model methods bind according to field type.

`db_atomic(mut db, |mut tx: bsqlite.Database| { ... })?` starts an immediate transaction. Nested calls use savepoints. A failure propagated from the callback rolls back the block. The [transaction tests](../framework/db_operations_tests.blood) demonstrate handling a failed batch inside a larger transaction.

## Compound filters, subqueries and database expressions

Use `Q` to group predicates with `and_q`, `or_q`, `xor_q` and `negate`. Calling `where_q` or `exclude` adds a condition to a mutable query. This example continues with the books and categories above.

```blood
let eligible = Q.compare("published", .Eq, "1").and_q(
    Q.one_of("title", ["Beloved", "Jazz"]).or_q(Q.between("votes", "10", "50")),
)
let novels = Category.model().objects()
novels.filter("name", .IExact, "novels")
let picks = Book.model().objects()
picks.where_q(eligible)
picks.filter_query("category_id", .In, novels, "id")?
let raised = F.field("votes").calc(.Add, F.number(2))
assert picks.update_f(mut db, [("votes", raised)])? == 1
let short = F.field("title").slice(0, .Some(3))?.upper()
assert picks.values_f(mut db, [("prefix", short), ("score", F.field("votes"))])? == [["BEL", "3"]]
```

* `Q.empty()` is a placeholder for incremental construction. An empty `Q.one_of` matches no rows. `Q.equals` accepts exact field/value pairs. `Q.deconstruct()` and `Q.reconstruct(encoded)?` round-trip the typed expression as JSON. Keep filters under application control. A valid predicate can still permit every row.
* `left.combine(.Or, right)?` combines unsliced querysets with the same model and distinct flag. It rejects branches containing subqueries. `filter_query` snapshots an independent, single-column query and joins it with AND at execution. For scalar `.Exact`, ensure that at most one row can match, for example by ordering and applying `limit(1)`.
* `q.one(mut db)?` distinguishes `MatchError.NotFound` and `MatchError.Multiple`. `q.in_bulk(mut db, ids)?` returns the matching rows keyed by integer ID. Keep the requested IDs within the database parameter limit.
* `Q.expression("votes", .Gt, F.field("id"))` compares fields. Expressions support integer arithmetic, shifts, bitwise AND and OR, text case conversion, length and zero-based slicing with an exclusive stop. `update_f` applies assignments in one statement. `annotate` returns typed cells for named expressions and `values_f` returns text. These projections are terminal operations. Use a separate expression when filtering.

See the [predicate](../framework/db_or_tests.blood), [XOR](../framework/db_xor_tests.blood) and [expression](../framework/db_expression_tests.blood) tests for native adaptations of Django 5.2.20 cases. SQL dialects still differ in text folding, overflow and division by zero. Correlated subqueries and arbitrary expression aliases in filters are unsupported.

## Combine, slice and group results

`QuerySet.project(columns)?` captures a read-only selection without querying the database. Use `project_f` for computed columns and aliases. For example, `q.project_f([("title", F.field("title")), ("kind", F.text("book"))])?` binds a constant text label alongside the title. The projection preserves SQL NULL and column types through `select`. Use `values` for the text view. A selection keeps the query as it was at projection time.

```blood
let published = Book.model().objects()
published.filter("published", .Eq, "1")
let popular = Book.model().objects()
popular.filter("votes", .Gte, "10")
let left = published.project(["id", "title"])?
let right = popular.project(["id", "title"])?
let combined = left.combine(.Union, [right])?
combined.order_by("title", false, .Last)?
combined.order_by("id", false)?
let first_page = combined.slice(0, .Some(20))?
let results = first_page.values(mut db)?
```

`.Union` removes duplicate projected rows, `.UnionAll` retains them, `.Intersection` keeps common rows and `.Difference` subtracts later branches. Combine different models when projected column kinds match position by position. Names come from the first input. Branches may contain earlier combinations, filters, ordering and slices. Use `q.filter_selection("id", ids)?` to filter by a single-column selection. Passing `true` as a third argument uses SQL `NOT IN`, so a NULL in the subquery can exclude otherwise unmatched rows.

Order by projected names before slicing. `.First` and `.Last` control NULL placement. The default depends on the database. Add a unique final key when deterministic pagination matters. The stop position is exclusive, `.None` means no upper bound, and nested slices cannot widen a previous slice. `count` and `exists` honor the current bounds. On SQLite, use `first` to retrieve an optional row in the selection's order and `one` to require exactly one row. The [set operation tests](../framework/db_set_tests.blood) exercise ordered subqueries, cross-model aliases and empty operands.

### Aggregate by key

```blood
let rows = Book.model().objects().project(["category_id", "title", "votes"])?
let stats = rows.group_by(["category_id"], [
    DbMeasure { name: "books", op: .Count, column: "*" },
    DbMeasure { name: "titles", op: .Count, column: "title", distinct: true },
    DbMeasure { name: "score", op: .Sum, column: "votes" },
])?
let ranked = stats.having("books", .Gte, "2")?
ranked.order_by("score", true)?
let leaders = ranked.values(mut db)?
let peak = stats.group_by([], [
    DbMeasure { name: "highest", op: .Maximum, column: "score" },
])?
```

Grouping applies after the input selection's filters and slice. Each row contains the grouping keys followed by the named measures in declaration order. Empty keys produce one summary row even for empty input. Only `.Count` accepts `"*"`. Distinct counts require a column. `.Average` produces a floating-point result. Integer sums use signed 64-bit results. `having` applies a comparison against a named output column through a derived table. Floating-point columns cannot be used with `having` or `filter_selection`. Aggregate results can be grouped again. See the [grouping tests](../framework/db_group_tests.blood).

## Many-to-many relationships

The [many-to-many manager](../framework/db_many.blood) uses an intermediary table with two cascading foreign keys. A book from the example above can have a primary category and also appear under several topics. Continuing in the same SQLite database, add the intermediary model to the next migration.

```blood
let topics = ManyToMany.new(Book.model(), Category.model(), "book_topics")?
let second = Migration {
    version: 2,
    models: [Book.model(), Category.model(), topics.through()],
}
db_migrate(mut db, [history[0].clone(), second], 2)?
topics.ensure_indexes(mut db)?

let classics = insert_record(mut db, Category { name: "Classics" })?
assert topics.add(mut db, id, [classics, parent, classics])? == 2
assert topics.reverse().contains(mut db, classics, id)?
let categories = related_records<Category>(mut db, topics, id)?
assert categories.len() == 2
```

Call `ensure_indexes` after applying the schema. It adds a unique index on the pair of IDs and an index for the reverse direction. Calling it again is safe. The indexes are separate from the model snapshots. Existing duplicate pairs must be resolved before the unique index can be created.

| Need | Method |
| --- | --- |
| Attach or detach targets | `topics.add(mut db, id, ids)?`, `topics.remove(mut db, id, ids)?` return counts of changed links |
| Replace the complete set | `topics.set(mut db, id, ids)?` returns `added` and `removed` counts. Unchanged links retain their IDs and any extra data. |
| Empty the set | `topics.clear(mut db, id)?` deletes the links and leaves the categories intact |
| Traverse from the other side | `topics.reverse().ids(mut db, classics)?` returns the linked book IDs |
| Filter and page | Build a query with `Category.model().objects()`, then call `topics.values(mut db, id, query, ["name"])?`. Filters and limits apply within the linked categories. |
| Avoid one query per book | `topics.prefetch(mut db, book_ids)?` runs one join and returns a map from each requested book ID to its related rows in target ID order. An empty set yields an empty list. |

Use `ManyToMany.via(owner, target, link, "story", "outlet")?` for an existing intermediary model. The two columns must be distinct required foreign keys that point to the named models. For instance, an article can appear in several magazines with an issue number stored on each link. Pass `[("issue", "11")]` as the last argument to `add_with` or `set_with` to populate new links. Change existing metadata through the intermediary model.

Writes are transactional and can nest inside `db_atomic`. A missing target rolls back the entire batch when foreign keys are enabled, as they are with `open_database`. Self-relations are directed. The manager currently runs on SQLite, loads the owner's existing IDs when computing a change, and accepts at most 32,766 input IDs per prefetch. The [integration tests](../framework/db_many_tests.blood) include custom links, cascade deletion, duplicate attempts, failed replacements and self-relations.

## Evolve a schema

Keep a frozen copy of every historical model definition. The short example above uses the current structs for a new database. Before editing those structs, preserve the original schema separately. Each `Migration` describes **all** models at that version. Start with 1 and increment by one. Parent tables are created first.

- Use `step.plan(previous_models, false, .SQLite)?` to preview a step. Pass `true` for its reverse.
- Add tables or columns. For a new required column on existing data, supply a compatible default or a one-time fill on SQLite.
- For a rename, change the name in the next snapshot and include `renames: [RenameField { table: "books", old: "title", new: "caption" }]` in that migration. The planner refuses to guess.
- To rename a table, supply `table_renames: [RenameTable { old: "books", new: "volumes" }]` and update all foreign keys that refer to it in the new models. Column renames in the same step use the new table name.
- Use `db_migrate(mut db, history, target)?` with the full history. The ledger records schema definitions and renames. Changing a recorded definition causes a mismatch. This check compares the ledger to the supplied history and cannot detect every manual edit to the database.

**Reversing an addition removes the added columns or tables and their contents.** Target zero removes the entire managed schema. Reversing a rename preserves the existing values. Forward removal of columns or tables, general type conversions, cyclic dependencies between tables and arbitrary data transformations remain unsupported. See the [migration tests](../framework/db_migrations_tests.blood).

### Change SQLite field constraints

Change `nullable`, `default_value`, `unique` or `max_length` in the next model snapshot. You can also add a unique field, convert an integer ID to or from a foreign key, change its target or switch between one-to-one and many-to-one relationships by changing the foreign key's `unique` flag.

When a nullable column becomes required, a supplied default replaces existing NULLs. Reversing restores the old schema and retains those replacement values. To supply an initial value only for rows already present when adding a column, include `fills: [FieldFill { table: "books", column: "edition", value: "1" }]` in the new migration. Future inserts follow the column definition. Fills are stored in migration history, so use public constants.

Briar copies changed tables inside one transaction, preserves primary keys and their allocation counters and rebuilds managed indexes. The process needs space for a second copy of each affected table in turn. Use `db_migrate` outside any transaction on a dedicated connection. SQL previews omit transaction and connection setup. For histories with table rebuilds, Briar temporarily disables foreign key enforcement on that connection to preserve dependent rows, checks references after each step and restores enforcement afterward. Duplicate values, orphaned rows or incompatible values abort the migration, including changes to the ledger. A rollback can also fail if new rows violate the old constraints.

Use only tables fully described by the snapshots. Rebuilds reject unmanaged indexes and triggers on the affected table. External views, manual column edits and extra constraints are outside the planner's scope. Reserve the table name `__briar_rebuild` for the migration engine. See the [rebuild tests](../framework/db_rebuild_tests.blood) and [failure cases](../framework/db_rebuild_guard_tests.blood).

## Generate versioned JSON migrations

Use one dedicated directory per project. Commit the generated files with the application so every deployment will replay the same history. The [snapshot API](../framework/db_snapshot.blood) compares current model definitions with the latest saved version. It reads no application data and opens no database connection.

For the Polls example, start with a fresh database. Its `makemigrations` command takes the latest compiled schema as the first version. This produces a different history from the built-in two-step `migrate` and `upgrade` commands. Keep the two histories on separate databases.

```bash
./polls makemigrations migrations --dry-run
./polls makemigrations migrations
./polls applymigrations local-polls.db migrations
```

After changing the models and rebuilding, run the same commands to preview, save and apply the next revision. To target a specific saved revision, append its number, for example `./polls applymigrations local-polls.db migrations 1`. Targeting an older revision may drop data.

Other Blood projects can provide their own models directly.

```blood
let models = [Book.model(), Category.model()]
let preview = make_migration("migrations", models, true)?
for statement in preview.statements { std.sys.Stdio.eprintln(statement) }
```

Passing `true` previews SQLite SQL without creating a directory or writing any file. Passing `false` saves the next snapshot, starting at `0001.json`. Both calls return `MigrationDraft` with `version`, `changed`, `path` and `statements`. An unchanged schema returns `changed == false`, the current version and an empty path. A second writer cannot overwrite an existing version. Publication requires a filesystem supporting hard links within the directory.

```blood
let _ = make_migration("migrations", models, false)?
let steps = load_migrations("migrations")?
if !steps.is_empty() { db_migrate(mut db, steps, steps.len())? }
```

The loader checks file numbering, format, each version's contents and the transition from its predecessor. It rejects missing versions, unsafe schema changes, nonregular JSON files and files over 16 MiB. A missing directory returns an empty history. Keep unrelated JSON files elsewhere.

To rename a column, pass the updated models and the explicit change to `make_renamed_migration("migrations", models, [RenameField { table: "books", old: "title", new: "caption" }], false)?`. Use `make_table_migration(directory, models, tables, renames, dry_run)?` with a list of `RenameTable` changes and optional column renames (pass `[]` for none). Both rename helpers update existing named indexes. Use `make_filled_migration(directory, models, fills, dry_run)?` for a one-time fill when adding columns. Existing format 1 snapshots remain readable.

To switch from inline migrations, reproduce each historical version in order before generating new versions. Saving only the latest models as version one would conflict with an existing database's ledger. The [snapshot tests](../framework/db_snapshot_tests.blood) show a complete dry run, rename, upgrade and rollback.

## Named indexes and composite uniqueness

Supply the complete set of indexes for each version of a `Migration`. For example, an index on category followed by descending vote count uses `DbIndex { name: "books_leaders", table: "books", fields: ["category_id", "-votes"] }`. A unique index can enforce a business rule across several columns.

```blood
let key = DbIndex {
    name: "book_titles_in_category", table: "books",
    fields: ["category_id", "title"], unique: true,
}
let revision = Migration {
    version: 2, models: [Book.model(), Category.model()], indexes: [key.clone()],
}
let preview = revision.plan_after(history[0], false, .SQLite)?
assert preview[0].starts_with("CREATE UNIQUE INDEX ")
```

For file-backed migrations, use `make_indexed_migration(directory, models, renames, indexes, dry_run)?`. Omitting an existing index from that list drops it. The simpler `make_migration` keeps existing indexes. When using the indexed generator, supply the updated indexes alongside any column renames. The planner drops affected indexes before table changes, then recreates them in the same transaction. Existing snapshots without an index list remain readable. See the [schema tests](../framework/db_index_tests.blood). Expression, partial and covering indexes are unsupported.

## Commit hooks and transaction boundaries

In SQLite, use `db_atomic` for nestable transactions and `db_durable` for a block that must own the outer commit. `db_with_hooks` also owns the outer transaction. Its first callback registers typed events, and the second handles them in registration order after commit.

```blood
db_with_hooks(mut db, |mut tx: bsqlite.Database, mut events: CommitQueue<i64>| {
    let saved = insert_record(mut tx, Category { name: "Poetry" })?
    events.on_commit(saved)
}, |mut committed: bsqlite.Database, category: i64| {
    assert find_record<Category>(mut committed, category)?.is_some()
})?
```

Use `events.savepoint(mut tx, body)?` for a nested block. Failed savepoints discard their writes and pending events. `events.merged(mut tx, body)?` skips the savepoint and marks its parent for rollback on error, even when the caller catches that error. `events.set_rollback()` requests rollback without throwing. Use each queue only with its own connection and delegate all transaction control to these helpers.

Delivery runs synchronously. A handler failure stops later handlers and propagates after the database commit. Queued events live in memory. For guaranteed retries across process failures, store an outbox row in the same database transaction. See the [commit hooks](../framework/db_hook_tests.blood) and [nested transaction tests](../framework/db_transaction_tests.blood).

## Optional PostgreSQL adapter

See the [PostgreSQL feature guides and verification instructions](postgres-ports.md) for DISTINCT ON, aggregates, full-text search, specialized column types and row locks.

The [PostgreSQL extension](../postgres/postgres.blood) uses Blood's `sql.pg` pool and the same model, query and migration definitions. Inside `provide { sql.pg.Pooled(pool) }`, use `pg_migrate(history, target)?`, `pg_insert_record(item)?`, `pg_find<Book>(id)?`, `pg_update_record(id, item)?`, `model.pg_delete(id)?`, `q.pg_values(columns)?` and `q.pg_increment("votes", 1)?`. The [integration test](../postgres/postgres_tests.blood) shows the full setup.

| Need | PostgreSQL API |
| --- | --- |
| Read filtered rows | `q.pg_count()?`, `q.pg_exists()?`, `q.pg_first()?`, `q.pg_one()?`, `pg_records<Book>(q)?` |
| Compute an aggregate after slicing | `q.pg_aggregate(.Average, "votes")?` returns decimal text or `.None` for SQL NULL |
| Follow a foreign key | `q.pg_select_related("category_id", Category.model())?` returns each child row followed by its parent fields |
| Insert a batch | `model.pg_bulk_insert(rows)?` or `pg_bulk_insert_records<Book>(books)?` returns the new IDs in input order |
| Modify a filtered set | `q.pg_update([("published", .Some("1"))])?`, `q.pg_update_f(assignments)?`, `q.pg_delete()?` |

`pg_one` raises `MatchError.NotFound` or `MatchError.Multiple` if the selection does not contain exactly one row. Queryset updates and deletes reject slices and distinct queries. Use `.None` in an update to clear a nullable field. Writes on an unfiltered queryset affect every row.

For projected, grouped and combined selections, use `selection.pg_select()?`, `selection.pg_values()?`, `selection.pg_count()?` or `selection.pg_exists()?`. These use the same selection definitions as SQLite.

Each batch executes one parameterized insert per row on one connection. A failed insert rolls back the batch. To include a batch in a larger transaction, call a helper that needs `sql.Db` inside `sql.tx` under `provide { sql.InTx(tx.id()) }`. This binds operations to the transaction's connection. A nested batch uses a savepoint. The [transaction scenarios](../postgres/postgres_tests.blood) show recovery after a duplicate key and rollback after a successful nested batch. PostgreSQL sequences can retain gaps after rollback.

Run these commands from the repository root in Linux or WSL with Blood 0.0.26. The PostgreSQL runner requires Python 3 and local Docker images for the requested versions. It stages the core ORM with the extension and its lockfile in a temporary directory, launches a disposable loopback-only server, then stops the container.

```sh
(cd framework && blood test --frozen db*.blood)
python3 postgres/test_pg.py --version 16
python3 postgres/test_pg.py --version 17
```

PostgreSQL supports explicit table and column renames in either direction. One-time fills and changes requiring a SQLite table rebuild return `Unsupported` on PostgreSQL. The standalone tests also cover compound filters, subqueries, expression projections, constraints, migration history, indexes and reversals. The Polls server still uses SQLite. PostgreSQL lacks the many-to-many manager and commit hooks. [Blood's PostgreSQL driver](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/sql/pg/README.md) warns that its cryptography and TLS are unaudited. Keep this adapter in development environments.

## Inspecting a live SQLite schema

`table_names(mut db)?` returns the sorted list of non-internal tables. Pass `true` for the optional second argument to include views. For a managed snapshot, `step.table_names(mut db)?` restricts the result to the models in that migration. Set the optional second argument to `false` to include uncreated tables. `step.installed_models(tables)` selects matching model definitions and `step.sequence_list()` identifies the implicit integer key of each managed table.

`describe_table(mut db, "article")?` reads SQLite catalog metadata. The [returned value](../framework/db_introspection.blood) exposes columns in storage order, the declared SQL type, defaults, nullability, primary key positions, foreign keys, deletion and update actions, and index terms with their order and collation. A composite primary key has no single `primary_key_column()`. A missing table returns a usage error. The name must satisfy the framework's identifier rules.

Readiness probes and migrations that change the database compare the live schema to the recorded snapshot using `step.matches_schema(mut db)?`. They check the integer primary key, column names, declared types, default SQL, nullability, inline uniqueness, foreign keys and declared indexes. A missing, partial or reordered replacement for a declared full index fails the check. Adding columns during a migration can change their physical order, so the comparison uses column names. Both the [linear](../framework/db_migrations.blood) and [named](../framework/migration_executor.blood) executors run this check before the first change.

This is a structural check. It cannot certify row integrity, storage health, CHECK clauses or trigger behavior. Additional tables and independent indexes can exist outside the snapshot. The table rebuild guard separately rejects unmanaged indexes and triggers before replacing a table. See the [catalog tests](../framework/db_introspection_tests.blood).

## Inspecting a query plan

`query.explain(mut db)?` returns the actual access plan recorded by Blood's SQLite engine. `async_query.aexplain()?` uses a task-owned connection to the same database. This engine records the plan while executing a SELECT, which reads and materializes its results. Budget for the cost of the query. Only text output is available. The lower-level `run_explain_query` accepts a single trusted SELECT and rejects other statements and scripts. Prefer the query set API so filter values remain bound parameters.
