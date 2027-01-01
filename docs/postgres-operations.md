# PostgreSQL schema operations

These [Blood operations](../postgres/pg_schema_steps.blood) use the
`sql.Db` capability. The migration caller supplies `PgStepOptions`.
A false `allow_migrate` skips all SQL. The default runs the forward
operation. Use `PgStepOptions { reverse: true }` to run its inverse.
The returned `PgStepResult.statements` lists the statements executed
by the operation. Migration history and routing decisions remain the
caller's responsibility.

## Staging a check constraint

Suppose `model` represents a table of accounts with an integer `credit`
column. Install a check that rejects future negative balances. Existing
rows can be repaired before scanning the whole table.

```blood
let rule = DbConstraint.check("credit_floor",Q.compare("credit",.Gte,"0"))
let step = PgCheckStep.add("Account",rule)?
let proposed = step.state_forwards(model.constraints())?
let installation = step.apply(model)?
```

After correcting negative rows, run
`PgCheckStep.validate("Account","credit_floor")?.apply(model)?`.
A failed validation leaves the constraint unvalidated. If the operation
ran inside a transaction, roll back to a savepoint or the start of the
transaction before issuing more statements. Reversing validation does
nothing. Reversing the add step drops the check. Staged checks accept
integer parameters. Unique constraints are rejected at construction.

## Collations and extensions

`PgLocaleStep` supports libc and ICU locales, with optional nondeterminism
for ICU. It validates identifiers and locale spelling. `deconstruct`
returns the operation name and arguments. `django_fragment` renders a
Django migration fragment for review. `conflict` checks visibility in the
catalog after a failed statement has been rolled back. It infers existence
conflicts because the database driver omits the original server message.

`PgExtensionStep` checks the database catalog and conditionally creates
a server-installed extension. It then reads the hstore and citext type and
array identifiers. Callers must configure any driver-specific codecs.
**Reversing this step drops an existing extension even if a different
migration installed it.** Use only with extensions owned by the application
and controlled by a trusted administrator. Run schema changes with a known
search path and operator-approved privileges. The [tests](../postgres/pg_schema_steps_tests.blood)
use a disposable database, private schemas and rollback.
