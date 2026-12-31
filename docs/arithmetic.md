# SQLite arithmetic expressions

Use `QuerySet.arithmetic()` to calculate values from other columns, compare two expressions, or update multiple fields from the same original row. An `ArithmeticQuery` is immutable. Its `DbMath` expressions contain validated field references and bound values.

## Track elapsed time in microseconds

This example uses an open SQLite connection named `db`. The sample start and end are 2.5 seconds apart.

```blood
let run = Model { table: "Run", fields: [
    Field { name: "started", kind: .Integer },
    Field { name: "finished", kind: .Integer },
    Field { name: "budget", kind: .Integer },
] }
run.create(mut db)?
let _ = run.insert(mut db, [
    ("started", "1735689600000000"),
    ("finished", "1735689602500000"),
    ("budget", "2000000"),
])?
let runs = run.objects().arithmetic([
    ("started", .DateTime), ("finished", .DateTime), ("budget", .Duration),
])?
let elapsed = DbMath.field("finished").combine(.Subtract, DbMath.field("started"))
let measured = runs.annotate("elapsed", elapsed)?
let over_budget = measured.compare(DbMath.field("elapsed"), .Gt, DbMath.field("budget"))?
let rows = over_budget.select(mut db, ["id", "elapsed"])?
let actual = db_duration(rows, 0, 1)?
```

`elapsed` has the inferred type `.Duration`. Use `measured.kind("elapsed")` for a named column or `runs.infer(elapsed)` for an expression. `math_result` resolves a pair of operand types independently. A date plus a duration yields a timestamp. Subtracting timestamps yields a duration. Multiplying two timestamps fails.

## Adjust both endpoints together

```blood
let minute = DbMath.interval(60000000)
let changed = runs.update(mut db, [
    ("started", DbMath.field("started").combine(.Add, minute)),
    ("finished", DbMath.field("finished").combine(.Add, minute)),
])?
```

The query evaluates every replacement in a single SELECT and writes one bound update per matched row inside `db_atomic`. An incompatible storage value, missing row or constraint failure rolls back the batch. Memory use grows with the number of matched rows. Only unsliced, non-distinct plans rooted in a direct queryset are writable. Primary keys, text, foreign keys and Boolean destinations are excluded.

## Storage and precision

| Hint | Physical representation |
| --- | --- |
| `.Integer`, `.Positive` | Signed SQLite integers. A positive field permits zero. |
| `.Date` | Microseconds from the Unix epoch, aligned to midnight UTC. |
| `.DateTime` | Signed microseconds from the Unix epoch. |
| `.Time` | Microseconds since midnight, wrapping every 86,400 seconds. |
| `.Duration` | Signed microseconds. |
| `.Real`, `.Decimal` | SQLite numeric storage with binary64 evaluation. |

The temporal hints apply to integer-backed columns. Use the existing [calendar API](calendar_queries.md) for ISO text dates. `DbMath.timestamp` and `DbMath.duration` convert Blood nanoseconds and reject sub-microsecond precision. `DbMath.moment`, `interval`, `date` and `time` accept microseconds directly. Values may exceed Blood’s nanosecond range. Read those as integer cells instead of converting them with `db_duration`.

Integer addition, subtraction and multiplication use SQLite’s signed arithmetic. Integer division truncates toward zero. Duration division by an integer rounds to the nearest microsecond with ties to even. Arithmetic overflow may produce a REAL in SELECT results. Updates reject REAL values for integer destinations. Power uses SQLite POWER and the renderer converts integral powers back to integer storage only within the exact range of binary64. Division by zero follows SQLite NULL semantics.

Real and decimal hints use `.Integer` model metadata with explicitly provisioned numeric columns. The hints do not change DDL. For exact fixed-scale storage use [decimal fields](db_functions.md). Decimal arithmetic and duration scaling by non-integers use SQLite floating-point precision.

## Composing queries

- `combine` supports addition, subtraction, multiplication, division, modulo, power, bitwise AND, OR, XOR and shifts. Reversing the operands changes the calculation. `negate` multiplies by minus one.
- `compare` accepts a lookup and two expressions. The optional fourth argument excludes matches. Use `filter` for a [Q condition](database.md).
- `when` returns a value for matching rows and NULL otherwise. `lookup` creates a correlated scalar subquery and makes the outer query read-only. Add deterministic ordering when several inner rows could match.
- `result()` returns the underlying [SummaryQuery](aggregates.md) for projections, joins and reductions. `SummaryQuery.arithmetic()` starts a read-only arithmetic stage over those results.

## Verification

Run `blood test --frozen --engine native db_arithmetic_*_tests.blood` from the framework directory. The native tests port Django 5.2.20 cases in `expressions/tests.py` and `expressions/test_queryset_values.py`. Additional tests cover signed rounding, overflow rollback, simultaneous assignments and midnight wrapping.

