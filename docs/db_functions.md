# SQLite database functions

`QuerySet.functions()` takes a snapshot of a [query](database.md). Use `DbExpr` to build expressions for projection, comparisons, ordering and updates. SQLite executes the expressions in one statement. Field names are checked against model metadata, operation names come from `DbFn` and literal values are bound parameters.

For example, given an `authors` model with text fields `name` and nullable `alias`, this query returns the first ten matching authors in order of display name.

```blood
let base = authors.objects()
base.limit(10)
let q = base.functions()
let name = DbExpr.field("name")
let display = DbExpr.field("alias").pair(.Coalesce, name)
q.filter(display.apply(.Length), .Gt, DbExpr.number(3))
q.order_by(display.apply(.Lower))
q.order_by(DbExpr.field("id"))
let rows = q.values(mut db, [("id", DbExpr.field("id")), ("display", display)])?
```

Pass `DbExpr.text`, `number`, `real` or `null` for literal values. Use `apply` for a unary function, `pair` for two operands and `DbExpr.call` for arbitrary arity, including `DbExpr.call(.Pi, [])`. Operations compose without changing their operands.

```blood
let missing = authors.objects().functions()
missing.filter(DbExpr.field("alias"), .Eq, DbExpr.null())
let prefix = DbExpr.call(.Substr, [DbExpr.field("name"), DbExpr.number(1), DbExpr.number(5)])
let changed = missing.update(mut db, [("alias", prefix.apply(.Lower))])?
```

* `annotate` returns a `bsqlite.RowSet` with typed values and SQL NULL. `values` returns text rows and represents NULL as an empty string. Both project the named expressions only. Include specific source fields explicitly.
* `filter` and `exclude` accept `.Eq`, `.Ne`, `.Gt`, `.Gte`, `.Lt` and `.Lte`. Compare to `DbExpr.null()` on the right with `.Eq` or `.Ne` for a null test. Conditions combine with AND. Reuse an expression to filter on a computed value. An alias only labels the output column.
* Expression ordering replaces ordinary ordering. Repeat `order_by` for secondary keys. The optional second argument selects descending order. Reads respect distinct, limit and offset. `update` rejects primary key assignments, distinct and sliced querysets. An unfiltered update changes every row.
* `statement(fields)?` exposes the SELECT and its bindings for inspection. Recompiling the same query leaves it unchanged. Handle `DbFunctionError.Invalid` for bad counts and literal ranges, and `bsqlite.Error` for invalid identifiers, type mismatches, SQL constraints and database errors.

## Supported operations

| Family | `DbFn` variants |
| --- | --- |
| Comparison | `Coalesce`, `Greatest`, `Least`, `NullIf`, `Binary`, `NoCase` |
| Casts | `AsText`, `AsInteger`, `AsReal`, `AsDate`, `AsTime`, `AsDateTime` |
| Text | `Chr`, `Ord`, `Length`, `Lower`, `Upper`, `Trim`, `LTrim`, `RTrim`, `Concat`, `Replace`, `StrIndex`, `Substr`, `Left`, `Right`, `Repeat`, `LPad`, `RPad` |
| Math | `Abs`, `ACos`, `ASin`, `ATan`, `ATan2`, `Ceil`, `Cos`, `Cot`, `Degrees`, `Exp`, `Floor`, `Ln`, `Log`, `Mod`, `Pi`, `Power`, `Radians`, `Random`, `Round`, `Sign`, `Sin`, `Sqrt`, `Tan` |
| Arithmetic | `Add`, `Subtract`, `Multiply`, `Divide` |

`Greatest` and `Least` propagate NULL on SQLite. Wrap nullable inputs in `Coalesce` to choose a fallback. `Concat` treats NULL as empty. `StrIndex` returns a one-based position or zero when absent. `Substr` uses one-based positions. `Replace` defaults to deletion. Padding defaults to spaces. Dynamic repeat and pad widths outside 0 through 1,048,576 return NULL. Generated text also has expansion limits of 1 MiB for repetition and 4 MiB for padding material. SQLite case folding and `NoCase` handle ASCII.

`AsDate` returns ISO dates. `AsTime` and `AsDateTime` use SQLite millisecond precision and the latter returns UTC RFC 3339 text. `Log` takes the base first. `Divide` uses real arithmetic. Literal negative rounding precision is rejected. `Random` returns a float in [0, 1) for sampling.

This API targets SQLite. Existing model metadata supports integers, booleans, text and foreign keys. `AsReal` provides floating-point operations on existing columns. Native decimal model fields, implicit related joins, custom collations, text reversal, hashing and PostgreSQL function compilation remain outside this API. The [comparison](../framework/db_function_comparison_tests.blood), [math](../framework/db_function_math_tests.blood), [text](../framework/db_function_text_tests.blood) and [string](../framework/db_function_strings_tests.blood) tests show native examples. Transform cases use explicit expressions in place of Python lookup registration.

