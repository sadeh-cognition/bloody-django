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
