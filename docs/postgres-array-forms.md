# PostgreSQL array forms, fixtures and schema changes

The optional [PostgreSQL array adapter](postgres-arrays.md) includes field declarations, list and split inputs, fixture conversion and schema helpers. They share typed values through `PgArrayItem`. Integer, string, boolean and null elements are distinct.

## Validate a list before storing it

```blood
priv fn save_scores(text: str) -> i64 needs { sql.Db } fails { PgArrayIssue, sql.Error } {
    let field = PgArrayDefinition {
        name: "scores", size: .Some(5),
        base: PgArrayBase { kind: .Integer, min_value: .Some(0), max_value: .Some(100) },
    }
    let input = field.formfield().clean(.Delimited(text))
    if !input.is_valid() { fail input.errors[0].clone() }
    let seq = PgArraySequence { items: input.items.clone() }
    let table = PgArrayQuery { table: "results" }
    return table.insert([("scores",seq.expression(.Integer))])?
}
```

This example expects a table called `results` with integer `id` and `integer[]` scores. An invalid item gets a one-based position and an error code. Length and numeric bound errors include the offending value, observed value and configured limit. Check `is_valid()` before reading cleaned items. A failed result can contain partially converted items for display.

- `PgArrayDefinition.check()` checks the declaration, including invalid character lengths, related base fields and shared defaults. Use a `Factory` when each instance needs a fresh list.
- `clean()` on a declaration checks typed model values. Use `validate_nested()` for a rectangular matrix. A nullable item and a nullable array are separate choices.
- `formfield()` produces a `PgSimpleArrayField`. Its `clean()` accepts `.Delimited(text)`, `.Values(items)` or `.Missing`. Set `delimiter` for alternative separators. `clean_nested()` takes an outer separator and uses the field's own delimiter inside each row. Separators have no escape syntax.
- `clean_pattern()` checks each nonempty value against a PostgreSQL regular expression. It needs a live `sql.Db` and issues one bound query per nonempty item. Supply a trusted application pattern. The optional `base.validator` callback runs locally.
- `display()` resolves grouped choices by their contents and retains the list or tuple form for an unmatched value. `admin_display()` uses the caller's empty marker for an unknown choice.

## Split inputs

```blood
let scores = PgSplitArrayField {
    size: 3, base: PgArrayBase { kind: .Integer, required: false },
    remove_trailing_nulls: true,
}
let form = scores.bind("scores", [("scores_0","7"), ("scores_1","0"), ("scores_2","")])
assert form.result.is_valid()
assert form.result.items == [.Integer(7), .Integer(0)]
```

`bind()` accepts name/value pairs and an optional initial list. `changed` reports a change after conversion, including invalid input. `omitted` distinguishes absent controls from submitted empty strings. `draft(definition)` validates a matching field without writing it. This is a single-column draft, independent of the SQLite model form pipeline.

Use `render(name, label)` to emit a label and indexed inputs, or `widget().context()` to inspect the controls before rendering. HTML text and quoted attributes are escaped. The split widget provides text, number, checkbox and hidden controls. Its size must come from trusted application configuration.

## Fixtures and migrations

`PgArrayFixture.dump()` and `load()` use Django's outer JSON list with model, primary key and field map. Each non-null array field is itself a JSON string containing strings and nulls. `set()` writes that inner representation. `values()` restores the declared scalar values. The supported fixture format has one-dimensional arrays and optional integer primary keys.

`PgArrayMigration.plan()` previews table creation and indexes. Standard indexes work on array columns. Only a separate scalar varchar column receives a pattern-operator index. `apply()` executes this plan in a transaction. `add_empty()` adds a column with an empty-array default for existing rows and removes that default unless instructed to retain it. `reverse()` drops the named table and its data. Review identifiers and use `temporary: true` for test schemas.

The declaration's `deconstruct()` captures an independent copy without runtime model ownership. Implement `PgCustomArrayField` to preserve an application's original Django class path. These helpers do not run Django migration modules or provide general multi-model migration history.

The [native tests](../postgres/pg_array_extra_tests.blood) cover the corresponding Django 5.2.20 declarations, forms, widgets, fixture data and schema changes. Run `python3 postgres/test_pg.py --version 16 --upstream` or repeat with `17` for the other supported server.
