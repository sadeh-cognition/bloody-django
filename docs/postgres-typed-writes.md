# PostgreSQL typed column writes

Use [PgTypedWrite](../postgres/pg_typed_write.blood) for a single physical column. The model describes a provisioned table with an integer `id` and a registered field. For multi-column model inserts see [UNNEST](postgres-unnest.md).

~~~blood
let plan = PgTypedWrite { model: booking, column: "days",kind: .IntRange }
let ids = plan.create_many([.Some("[1,10)"),.None])?
let changed = plan.update_many([(ids[0],.Some("[2,9)"))])?
assert changed == 1
~~~

Pass PostgreSQL text values in `.Some` and SQL NULL as `.None`. Input values are bound separately from the statement. The adapter applies a cast selected from integer, integer array, integer matrix, hstore, integer range, date range, address array or JSONB array. Callers must encode array elements, ranges and keys in the corresponding PostgreSQL input format. The column and type must agree. Hstore requires the extension in a trusted search path.

- `create_many` runs one INSERT with RETURNING. It returns IDs in server result order.
- `update_many` uses one UPDATE FROM VALUES. The first occurrence of a repeated ID wins and absent rows do not count toward the updated total.
- `matching_ids` compares the stored value, including NULL, and returns matching primary keys in ascending order.
- `add: .Some(offset)` adds an integer offset in SQL when writing an integer column. It does not affect reads.

Each batch accepts at most 16,000 input rows. Split larger batches and use an explicit transaction for all-or-nothing behavior across batches.

## Generated values

`model.pg_set_generated("changed",.TransactionNow,.Some(id))?` writes the transaction timestamp to one row. `.RandomUUID` generates a UUID for each updated row. Omitting the last parameter or passing `.None` updates **every row in the table**. Both operations return the affected count.

The [tests](../postgres/pg_typed_write_tests.blood) cover eight bulk update scenarios, custom placeholder arithmetic, repeated IDs and generation of timestamps and UUIDs on live tables.
