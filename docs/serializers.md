# JSON and JSON Lines model fixtures

Use `FixtureCodec` to move a bounded set of model rows between applications that agree on their schema. A document contains objects with `model`, `pk` and `fields`. JSON wraps the objects in an array. JSON Lines writes one object per line and skips empty input lines. Both use UTF-8. These APIs are for trusted application data. A fixture carries values and links, without table definitions, indexes, migration history or files on disk.

## Export and import

Create the codec from trusted model declarations. Provide the destination tables and open the database through `open_database` so foreign keys are enabled. Here `db` is a mutable SQLite connection.

```blood
let author = Model { table: "author", fields: [Field { name: "name", kind: .Text }] }
let codec = FixtureCodec.new([FixtureModel.from_model(author,"books.author")])?
let rows = codec.rows(mut db,"books.author")?
let data = codec.serialize(rows,FixtureOptions { indent: 2 })?
let imported = codec.load(mut db,data)?
```

`FixtureModel.from_model` maps the framework's ordinary integer primary key and field names. Register referenced models too. For custom columns declare `FixtureModel` and `FixtureField` explicitly. The wire name is `name` and the optional SQL column is `column`. `primary` defaults to `id`. Set `text_pk` for text keys. Never derive SQL metadata from untrusted fixture input.

```json
[{"model":"books.author","pk":1,"fields":{"name":"Jane"}}]
```

`codec.rows` returns rows in primary-key order. The rows and their many-to-many links share a single read snapshot. For a consistent export across multiple models, call `rows` for every model in the same outer transaction. `serialize` follows the field declaration order. Use `FixtureOptions { format: .JsonLines }` for JSON Lines and pass `.JsonLines` to `deserialize` or `load`. In JSON, `indent` can be 0 through 16. `fields: .Some(["name"])` limits the output fields. An omitted field remains distinct from explicit `.Null`. The optional encoder transforms an individual value before emission. `serialize_to` appends to a string and `write_response` writes to a caller-provided `HttpResponse`. Set the response's content type and authorization policy yourself.

### Inspect before writing

```blood
let reader = codec.deserialize(data)?
while reader.next()? is .Some(row) {
    let name = row.text("name")
    // Apply application-specific checks here.
}
```

`deserialize_bytes` accepts UTF-8 bytes. `reader` accepts an in-memory list of JSON values. The reader parses the document first and converts rows on demand. `remaining()` consumes the rest. No database changes occur during decoding. `get` distinguishes missing fields from nulls. `text` returns a default for missing or non-text values. `model_resolver` can translate application labels into registered model names.

## Relationships and saves

`.Foreign("books.author")` represents an integer or text foreign key. Register a `natural_key` list on the target model to accept a JSON array of text components. One matching row is required. `codec.resolve(mut db,row)?` resolves those keys before saving. For a many-to-many field, supply a join table and its two columns.

```blood
let categories = FixtureField {
    name: "categories",
    kind: .Many(FixtureJoin {
        table: "article_category", source: "article_id",
        target: "category_id", related: "books.category",
    }),
}
```

A list of integer IDs replaces the object's join rows. An empty list clears the relation. Omission preserves it. A list of natural keys is also supported for integer-keyed targets. Avoid mixed integer and natural lists. Declare primary keys, foreign keys and uniqueness constraints in SQLite. Join tables with additional required payload columns are outside this adapter.

`codec.save(mut db,records)?` applies a batch, and `load` combines decoding and saving. Both return records in input order with assigned keys. Save validates known fields, runs in a transaction or nested savepoint and binds SQL values. A supplied existing primary key updates only included fields. A new key inserts. An omitted or null numeric key uses the actual primary key returned by SQLite. Supplying the same key explicitly in that table and batch aborts the transaction. Repeated explicit keys update in input order by default. A trigger that suppresses a required write also causes rollback. The optional final `force_insert` flag rejects conflicts. Collection writes follow scalar writes. A failed operation rolls back the batch.

Register parent models before children. Records can refer to parents appearing later in the input when the parent model comes first in the codec. The loader keeps order within a model and requires natural-key targets to exist when it resolves a record. It does not infer a dependency graph, handle arbitrary cycles or invoke model forms, permissions or save-time hooks.

## Limits

The defaults are 16 MiB per encoded document and 10,000 objects. `max_bytes` and `max_objects` are configurable. Buffers, parsed nodes and related rows may occupy more memory than the source. Keep imports small. `rows` fetches joins per record, so restrict large exports or construct the records separately.

Scalar types include signed 64-bit integers, finite floats, booleans, text, base64 binary and decimal strings backed by `DbDecimal`. Use TEXT storage to preserve exact decimals. `FixtureValue.datetime` formats naive civil times as ISO text at millisecond precision. Decode these strings as text. Validation errors may include model names, primary keys and invalid values. Keep them out of public responses and logs containing private data.

Run `blood test --frozen --engine native serializers_tests.blood serializers_model_tests.blood serializers_db_tests.blood` from `framework/`. The shared Django cases exercise JSON and JSON Lines. XML, YAML, arbitrary Python model fields, automatic discovery and unbounded streaming are outside this implementation.

