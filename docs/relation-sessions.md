# SQLite relation and query adapters

`RelationSession` associates a fetched record with a request-local handle. Two independent reads of the same primary key may return different handles. Reverse lookups and combined related queries reuse a supplied handle when its foreign key matches. Keep a session local to one connection. Discard it after rollback or any change made outside the session. Its counters measure ORM operations within that session.

`ParentKey` accepts primary keys and unique natural keys. Enforce uniqueness in the database. `InheritedThrough` supports one parent and one child table sharing a primary key. Its membership query returns a distinct set of endpoints even when multiple intermediary rows refer to the same endpoint.

`PrefetchQuery.with_default_managers` batches ordinary relations. Explicit custom querysets take precedence. The adapter rejects conflicting catalogs, excessive nesting and manager-side joined fields. `InstancePlan.first_with_children` supports a parent, a reverse foreign-key collection and an optional nested projection back to the same parent.

`ReverseLookupName` resolves an explicit relation name, the model's default or the conventional manager suffix. `DbInstance.adjacent` uses the current field value and breaks ties by primary key. It reports an error for an unsaved instance before trying to fetch a deferred field.

The positional save adapters select the default connection only. They and the older single-queryset prefetch API emit warnings through `OrmWarnings`. The host supplies the source filename. The URL converter registry also accepts an explicit location for deprecation messages.

`EvaluatedQuery.pickle` exports a data-only snapshot of cached rows. Reducers can reject serialization. `QuerySet.filter_evaluated` compiles SQL without visiting those cached records. The API does not pickle live Python query objects.

## Checking the tests

From the repository root, run `python3 scripts/relation_controls.py framework /tmp/relation-receipt` with a fresh output directory. The script runs a baseline, changes six production expressions in disposable copies, checks the exact failed assertions, then restores the originals and reruns the tests. See `status.csv` and `failures.csv` in the receipt. Each control covers a specific error in collection limits, identity reuse, relationship caching, prefetch selection, manager dispatch or alias projection. They do not prove general equivalence to Django.
