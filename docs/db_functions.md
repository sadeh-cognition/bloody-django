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
| Comparison | `Coalesce`, `Greatest`, `Least`, `NullIf`, `Binary`, `NoCase`, `RTrimCollation` |
| Casts | `AsText`, `AsChar`, `AsInteger`, `AsReal`, `AsDate`, `AsTime`, `AsDateTime` |
| Text | `Chr`, `Ord`, `Length`, `Reverse`, `Lower`, `Upper`, `Trim`, `LTrim`, `RTrim`, `Concat`, `Replace`, `StrIndex`, `Substr`, `Left`, `Right`, `Repeat`, `LPad`, `RPad` |
| Math | `Abs`, `ACos`, `ASin`, `ATan`, `ATan2`, `Ceil`, `Cos`, `Cot`, `Degrees`, `Exp`, `Floor`, `Ln`, `Log`, `Mod`, `Pi`, `Power`, `Radians`, `Random`, `Round`, `Sign`, `Sin`, `Sqrt`, `Tan` |
| Arithmetic | `Add`, `Subtract`, `Multiply`, `Divide` |

`Greatest` and `Least` propagate NULL on SQLite. Wrap nullable inputs in `Coalesce` to choose a fallback. `Concat` treats NULL as empty. `StrIndex` returns a one-based position or zero when absent. `Substr` uses one-based positions. `Replace` defaults to deletion. Padding defaults to spaces. Dynamic repeat and pad widths outside 0 through 1,048,576 return NULL. Generated text also has expansion limits of 1 MiB for repetition and 4 MiB for padding material. SQLite case folding and `NoCase` handle ASCII.

`AsDate` returns ISO dates. `AsTime` and `AsDateTime` use SQLite millisecond precision and the latter returns UTC RFC 3339 text. `Log` takes the base first. `Divide` uses real arithmetic. Literal negative rounding precision is rejected. `Random` returns a float in [0, 1) for sampling.

## Scoped transforms, casts and text

Register a unary operation on one query with `register_transform`. The optional third argument applies the transformation to the right-hand side too. This includes each member of an `in` lookup. A cloned query gets its own copy of the registrations.

```blood
let q = authors.objects().functions()
q.register_transform("upper", .Upper, true)?
q.lookup_in("name__upper__in", [DbExpr.text("john smith"), DbExpr.text("rhonda")])?
q.register_transform("length", .Length)?
q.lookup("name__length__gt", DbExpr.number(5))?
let names = q.values(mut db, [("name", DbExpr.field("name"))])?
```

`lookup` accepts a field or named expression, a chain of registered transforms and an optional final comparison (`exact`, `ne`, `lt`, `lte`, `gt` or `gte`). Equality is the default. `lookup_in` requires a final `in`. Pass `true` as the last argument to either lookup to exclude matches. Membership drops literal NULL entries, and an empty set matches nothing. Define an expression alias with `q.expression(name, expr)?` before using it as a lookup source. Model references inside the expression resolve to the original row.

`Reverse` inverts Unicode code points and requires SQLite JSON functions. It preserves empty strings and SQL NULL. The SQL iterator supports text up to 16,384 characters and returns NULL beyond that bound. Use ordinary text without embedded NUL. The [examples](../framework/db_function_reverse_tests.blood) cover reversed projections and predicates. `collate` accepts the built-in SQLite collations `binary`, `nocase` and `rtrim`. `same_as` compares expression structure, including typed literals and cast targets.

`DbExpr.cast` accepts `DbCast` targets including the integer families and foreign keys. These use SQLite INTEGER semantics without checking the target's storage range. The duration target expects integer microseconds. `DbExpr.duration` rejects sub-microsecond precision. `db_duration` converts a row cell to an optional `std.time.Duration` and checks for nanosecond overflow.

## Exact decimal storage and numeric expressions

`DecimalField.new(max_digits, decimal_places)` is an explicit codec over a normal text column. It stores a padded magnitude with a sign for negative values. Use the same dimensions for every read, lookup and write to that column. Changing dimensions requires re-encoding existing data. The ordinary model API sees a text field and cannot enforce this codec on direct writes.

```blood
let price = DecimalField.new(12, 2)
let product = Model { table: "product", fields: [
    Field { name: "name", kind: .Text }, price.column("price")?,
] }
product.create(mut db)?
let id = price.insert(mut db, product, "price", .Text("12.90"), [("name", "Notebook")])?
let q = product.objects()
price.filter(mut q, "price", .Gte, "12.89")?
let rows = q.select(mut db, ["price"])?
let amount = DbDecimal.read(rows, 0, 0)?
```

Use `encode` or `encode_text` for other insert and update APIs. `clean` validates total digits, decimal places and whole digits. `DbDecimal.parse` accepts finite decimal strings and exponent notation. The codec bounds coefficient length and scale at 4,096 and input length at 8,192 bytes. `DbDecimal.text()` retains fractional zeros. `equal_value` ignores trailing fractional zeros, while `==` compares representation. Use `quantize(places)` for explicit round-half-even rounding. `DecimalField.filter` implements exact numeric comparisons including negative values and thresholds outside the column domain. Plain text ordering does not order negative amounts numerically.

```blood
let numeric = product.objects().functions()
numeric.expression("price", DbExpr.decimal_field("price"))?
numeric.register_transform("abs", .Abs)?
numeric.lookup("price__abs__gt", DbExpr.decimal(DbDecimal.parse("5.00")?))?
let values = numeric.annotate(mut db, [("root", DbExpr.decimal_field("price").apply(.Sqrt))])?
let root = DbDecimal.read(values, 0, 0)?
```

`DbExpr.decimal` and `decimal_field` explicitly request SQLite REAL arithmetic. Numeric functions use binary64 precision. `DbDecimal.read` converts REAL results to 15 significant decimal digits with half-even rounding, matching Django's SQLite expression conversion. Use exact storage and `DecimalField.filter` for comparisons requiring all digits. `DbDecimalError.Invalid` carries validation messages and `.Configuration` signals inconsistent field dimensions.

See [decimal functions](../framework/db_function_decimal_tests.blood), [field tests](../framework/db_function_decimal_field_tests.blood), [exact comparisons](../framework/db_function_decimal_edges_tests.blood) and [casts and related expressions](../framework/db_function_cast_tests.blood). The existing [comparison](../framework/db_function_comparison_tests.blood), [math](../framework/db_function_math_tests.blood), [text](../framework/db_function_text_tests.blood) and [string](../framework/db_function_strings_tests.blood) examples use explicit expressions. For related fields use [explicit joins](aggregates.md). Custom collations, text hash functions and PostgreSQL function compilation remain outside this SQLite API.

## PostgreSQL decimal adapter

The optional adapter can reuse `DecimalField.column`, `encode` and `filter` for explicitly encoded text columns. Call `field.pg_values(query,"amount")?` inside a PostgreSQL connection scope to return nullable decimal values. Values are parsed from text and validated for the declared scale. Ordered predicates separate negative values before comparing their padded magnitudes so that a database locale cannot place negative values after positive ones by sorting the minus sign differently. Use the same field widths and scale for every write. This text codec does not provide automatic NUMERIC schema creation or arithmetic.
