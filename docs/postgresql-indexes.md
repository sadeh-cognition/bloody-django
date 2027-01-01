# PostgreSQL indexes

The optional PostgreSQL adapter extends the framework's `DbIndex` and `Model` types with non-concurrent index creation, catalog inspection and removal. Use these APIs inside an active `sql.Db` provider. They execute DDL on the database selected by that provider. They do not alter Briar's SQLite snapshots or PostgreSQL migration history.

## Create and inspect an index

Given an article model with `headline`, `pub_date` and `published` columns, a covering B-tree can include the date and publication status while excluding rows without a date.

```blood
let key = DbIndex {
    name: "article_headline_recent",
    table: article.table.clone(),
    fields: ["-headline"],
}
let spec = PgIndexSpec.new(key,.BTree,PgIndexOptions { fillfactor: .Some(80) })?
spec.include = ["pub_date","published"]
spec.condition = .Some(.NotNull("pub_date"))
let ddl = spec.create_sql(article)?
assert ddl.references_column(article.table,"pub_date")
let _ = spec.create(article)?
let info = article.pg_index_info(key.name)? ?? fail sql.Error.Decode
assert info.valid && info.orders == ["DESC"]
assert info.include == ["pub_date","published"]
```

`create_sql()` validates the model, fields and options and returns SQL with its column references. `create()` executes that statement. `pg_index_info()` resolves the table on the active search path and identifies its indexes by table OID and index name. It returns the actual schema, access method, columns, key orders, operator classes, included columns, uniqueness, validity, predicate, definition and PostgreSQL storage options.

Use `spec.remove(article)?` to drop an ordinary named index. In a transaction the adapter locks the table, checks the index belongs to it and verifies its method and uniqueness before a schema-qualified drop. Removal addresses the index by name and table. It does not compare the entire definition. The lock is exclusive. Use the separate `PgOnlineIndex` operations for their supported concurrent use cases.

## Choose a method and keys

| Method | Storage parameters |
| --- | --- |
| `.BTree` | `fillfactor`, `deduplicate_items` |
| `.Bloom` | `length`, per-key `columns` |
| `.Brin` | `pages_per_range`, `autosummarize` |
| `.Gin` | `gin_pending_list_limit`, `fastupdate` |
| `.Gist` | `buffering`, `fillfactor` |
| `.Hash`, `.SpGist` | `fillfactor` |

For field indexes, set the ordered `opclasses` list alongside `index.fields`. An empty list selects the server defaults. For expression indexes, keep `index.fields` empty and supply `expressions` instead.

```blood
let search = PgIndexSpec {
    index: DbIndex { name: "article_search",table: article.table.clone(),fields: [] },
    access: .Gin,
    expressions: [PgIndexKey { expression: .SearchVector(["headline"],"english") }],
}
let _ = search.create(article)?
```

Keys support plain columns, lowercase text, casts to `tsvector` and immutable search vectors with an explicit dictionary. Each expression can specify an operator class or collation. B-tree ordering accepts descending keys and nulls last. Supported partial conditions are `.NotNull`, `.LengthEq` and literal substring `.Contains`. The latter treats wildcard characters as ordinary text. PostgreSQL utility statements require literals, so the compiler quotes text as a PostgreSQL escape string. It accepts no raw SQL fragments.

The server checks whether operator classes, collations, tablespaces and extensions exist and support the target column types. Install any needed extensions separately. For instance, Bloom requires `bloom`, trigram operator classes require `pg_trgm`, and scalar text GIN and GiST may need `btree_gin` and `btree_gist`. Identifiers use Briar's ASCII naming rules with a 63-byte limit. Collation names can also contain hyphens.

## Names, declarations and deferred indexes

* `spec.set_name_with_model(article)?` assigns a deterministic Django-style name to a field index. Its digest incorporates the table, ordered signed field names and access suffix. A custom `name_suffix` affects naming only.
* `spec.deconstruct()?` returns a typed description with a class path, expression arguments and ordered keyword pairs. Persist the full specification with `std.json.encode(spec)` and restore with `std.json.decode<PgIndexSpec>(data)?`. Call `create_sql()` before applying restored data.
* `model.pg_index_plan(indexed,declared,relations)?` plans field indexes plus explicit `DbIndex` declarations. Pass names with an explicit database index in `indexed`. Foreign keys are indexed automatically. Unique constraints supply their own ordinary B-tree. Indexed and unique text fields get a pattern operator class. The planner uses `varchar_pattern_ops` for positive `max_length` and `text_pattern_ops` otherwise. Virtual `DbRelation` names do not create physical indexes.
* `PgTextIndexEditor.new(model)` plans new text columns, optional uniqueness and deferred pattern indexes. Use `add_field(field)?`, then `alter_unique(field.name,false)?` to remove uniqueness from a newly planned column. `deferred_sql()?` returns just the indexes required for the final field states. `apply()?` applies DDL and deferred indexes atomically. Use `editor.model()` for the resulting metadata. This editor supports additions without defaults, with any required data preparation left to the application. It cannot change existing columns.

## Verification scope

The named tests adapt 50 methods from Django 5.2.20's `postgres_tests.test_indexes` and 16 PostgreSQL-applicable methods from `indexes.tests`. The three shared mixin methods exercise all seven concrete classes. The 66 source definitions therefore cover 84 Django executions. The schema tests use temporary tables, transactional extension setup and direct PostgreSQL catalog queries. Separate native regressions check partial uniqueness, failed deferred DDL rollback, scoped removal, JSON round-tripping and invalid inputs. Test fixtures map existing native array and timestamp columns to text metadata for name resolution only. These tests do not establish native array or timestamp field serialization support.
