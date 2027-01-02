# Using Django fixtures

## Typed fixture keys and relationship targets

`FixtureModel.primary_kind` defaults to `.Integer`. Choose `.Text`, `.Boolean`, `.Float`, `.Decimal`, `.Date`, `.DateTime`, `.Time` or `.Uuid` when an application supplies that type of primary key. Existing `text_pk: true` declarations still work. Store decimals in text columns to preserve their scale. Date, time and UUID values use validated text. Only integer keys are generated automatically by `FixtureCodec.save`. For UUID defaults, call `FixtureCodec.insert_uuid_default`.

```blood
let products = FixtureModel {
    label: "store.product", table: "product",
    fields: [FixtureField { name: "code", column: "sku" }],
}
let orders = FixtureModel {
    label: "store.order", table: "orders",
    fields: [FixtureField {
        name: "product", column: "product_code",
        kind: .Foreign("store.product"), to_field: "code",
    }],
}
let codec = FixtureCodec.new([products, orders])?
```

Declare the unique constraint on `product.sku` and the foreign key on `orders.product_code` in the database. `to_field` identifies the target's logical field name. For a many-to-many relation with additional columns, set `FixtureJoin.implicit` to `false` and register the through table as a model. The serializer preserves the through records and rejects attempts to overwrite them using an ID list.

`FixtureCodec.document` and `read_document` handle JSON, JSON Lines, in-memory Python-format records and canonical XML. For Django's annotated XML, use `django_xml` and `read_xml`. Python-format records are native Blood object trees with typed primitives. The codec uses text representations for UUIDs, dates and decimals and base64 for binary data.

The four serializer data tests cover the original 129 inputs and a second run with the two optional image paths. They include concrete parent records, generic tags, foreign keys with forward and cyclic references, multitable inheritance, one-to-one keys and many-to-many tables. The setup and verification use raw SQL. Each format must preserve all original values and row counts on update and restore the same dataset to an empty database. The fixture tests exercise raw persistence. They make no claim about Python model method dispatch or file contents.

## Comparing exported data

Run `python3 scripts/check_serializer_data.py` from the repository root. Supply `--archive PATH` to reuse the locked Django source distribution locally. The script runs the four upstream tests with and without Pillow, captures the actual exports and builds a Blood probe under AddressSanitizer. Only the generated UUID and content type ID are taken from the reference when creating the native dataset. Each native export must match the corresponding Django records in order, preserving scalar types. XML indentation and attribute order are ignored. The probe also restores all eight Django exports into empty databases. The Python format crosses the process boundary as JSON.

## Compressed fixtures

Use trusted fixtures in a private working environment. Compressed fixture commands need the host's filesystem, environment and process services. For bzip2, XZ and legacy LZMA input install Ubuntu's `bzip2` and `xz-utils` packages. The adapter runs fixed binaries under `/usr/bin` with a private copy, a clean environment and a 30-second timeout. XZ uses one thread and a 96 MiB memory limit. Both `.lzma` and `.xz` use the XZ container on write. Set the codec's byte limit to fit the application's maximum acceptable decoded input. See [archive extraction limits](python-boundaries.md) for directory trees.
