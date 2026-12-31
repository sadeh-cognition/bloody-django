# Explicit query-string encodings

Ordinary `QueryDict.parse` retains its existing tolerant UTF-8 request behavior. Use `EncodedQueryDict` when an application knows it is exchanging a legacy form encoding. The adapter carries its encoding alongside an ordinary `QueryDict` in the `data` field.

```blood
let rates = EncodedQueryDict.parse("currency=%A4", .Latin9)?
let euro = rates.data.get("currency")
let updated = rates.mutable_copy()
updated.data.set_integer("count",3)?
let wire = updated.urlencode()?
```

The example decodes the euro sign and emits `currency=%A4&count=3`. Both mutable and independent copies retain the selected codec. `QueryDict.set_integer` is a convenience for inserting an integer as decimal text into any writable query dictionary.

| Codec | Character set |
| --- | --- |
| `.Utf8` | UTF-8 |
| `.Latin1` | ISO-8859-1 |
| `.Latin9` | ISO-8859-15 |
| `.Utf16` | UTF-16, either input byte order with a BOM. Defaults to little endian without a BOM and emits little endian with a BOM per component. |

`EncodedQueryDict.fromkeys(keys,value,codec)` accepts raw byte arrays. `parse` processes the ASCII form wire format with percent-encoded components and plus signs for spaces. Enforce input size and field-count limits before calling it on untrusted data. Use the standard request parser for normal web traffic. The adapter rejects malformed character sequences and unrepresentable characters instead of silently substituting them. Handle `QueryEncodingError` on conversion and `QueryError` for operations on immutable dictionaries.

The tests cover Django's explicit encoding and integer examples, repeated keys, supplementary Unicode, byte order and malformed data. Python pickle and dynamically typed non-iterable arguments are outside this API. Run `blood test --frozen --engine native querydict_tests.blood querydict_encoding_tests.blood` from `framework/`.
