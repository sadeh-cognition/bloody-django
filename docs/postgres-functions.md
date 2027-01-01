# PostgreSQL comparison and math functions

Use `PgFunctionQuery` under the [PostgreSQL adapter](../postgres/)'s `sql.Db` service. Supply the table name and the types of its referenced columns. This example expects a table called `prices` with integer `id` and numeric `amount` columns.

```blood
priv fn rounded_prices() -> PgFunctionResult needs { sql.Db } fails { sql.Error } {
    let prices = PgFunctionQuery {
        table: "prices", columns: [("id", .Integer), ("amount", .Decimal)],
    }
    let amount = prices.field("amount")?
    let nearest_ten = amount.round(-1)?
    return prices.select([
        ("id", prices.field("id")?),
        ("amount", amount.cast(.Decimal(12,2))?),
        ("nearest_ten", nearest_ten),
    ], [(prices.field("id")?, false)])?
}
```

`select()` returns the statement sent to the database and rows in projection order. Each cell has type `PgFunctionValue`. Match its variants to distinguish SQL NULL, integer, decimal, floating-point, text and timestamp results. Numeric results are decoded with `DbDecimal`. Timestamp values require an offset and must fit the Blood clock.

## Expressions

- `cast(.Char(5))` uses PostgreSQL's explicit varchar cast, which truncates overlong text. `cast(.Decimal(8,2))` uses numeric precision and scale. The other targets are integer, floating-point, text and timestamp.
- `average()` computes an aggregate. For example, `query.field("age")?.average()?.cast(.Float)?` casts the whole aggregate expression.
- `round(-1)` rounds to the nearest ten. PostgreSQL uses numeric rounding for ties, then the adapter returns the declared numeric type. A null input stays null.
- `collate("sv-x-icu")` applies Swedish collation to a text expression when the PostgreSQL installation includes ICU. Each ordering pair contains an expression and a descending flag.
- `query.expression(DbExpr.field("written").pair(.Greatest, DbExpr.field("published")))?` compiles the shared ORM expression. PostgreSQL ignores NULL operands in `Greatest` and `Least`. The supported expression subset also includes `Coalesce`, `NullIf`, `Round`, scalar text/integer/float literals and selected casts.

Use single identifiers for tables, columns and result aliases. The adapter binds data separately from the statement. Unsupported function trees, invalid identifiers and invalid precision or scale return `sql.Error.Usage`. This projection API currently selects from one table. Mixed aggregate and ungrouped columns remain subject to PostgreSQL's normal grouping rules.

Run the [native tests](../postgres/pg_functions_tests.blood) and pinned Django originals with `python3 postgres/test_pg.py --version 16 --upstream` or `--version 17`. The fixtures use only session-local temporary tables.
