# Related managers in Blood tasks

A migrated SQLite file can be used from a scoped task without handing a
connection to the worker. Use `ManyToMany.manager(owner_id)` or
`Model.child_manager(parent, column, parent_id)`, then call
`manager.task_related(path)`. Provide the task pool, filesystem, clock and
random services. A file path is required because each call opens a separate
connection.

- `aget` requires exactly one related row. `acount` counts the related rows.
- `acreate` always inserts a new row. It writes the foreign key or creates the
  through row in the same transaction.
- `aget_or_create` and `aupdate_or_create` take lookup pairs and defaults.
  Creation can use different values from updates.
- `aadd`, `aremove`, `aset` and `aclear` change the relationship. Clearing a
  many-to-many relation leaves the target records in place. The reverse
  foreign-key mutation API requires a nullable field.

Calls join before returning. Transactions on another connection do not
include these jobs. A failed replacement rolls back its clear step. Error
results use the Blood database error type. Python exception classes, database
routers, custom save hooks and Django signals are outside this adapter.
