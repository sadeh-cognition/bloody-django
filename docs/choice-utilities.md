# Field choices and HTTP utilities

These helpers belong to the `briar` namespace. The examples use `?` to propagate typed errors.

## Use the same choices for validation and rendering

```blood
let options = normalize_choices(.Rows([
    .Group("Media",.Pairs([("book","Book"),("album","Album")])),
    .Text("other","Other"),
])).with_blank("Choose")
let snapshot = options.list()?
let field = FormField { name: "kind", kind: .Select }
let control = Widget { kind: .Select }
install_choices(snapshot,mut field,mut control)
assert field.validate("book").is_ok()
assert field.validate("Media").is_err()
let html = control.render("kind",.Text("book"))
```

`install_choices` updates the options on an existing field and widget. Selects keep their groups and escape labels when rendered. Validation uses the string form of each selectable key. `with_blank` adds a prompt only if the choices contain no empty key, including inside groups. Field requiredness still controls whether an empty selection is valid.

`normalize_choices` accepts typed rows, value and label pairs, an ordered `ChoiceMapping.new()`, an indexed generator, or a provider function. Mapping updates with `set` and `group` preserve the position of an existing key. Use `enum_choices` with an explicit list of variants and a conversion function. A generator receives indexes starting at zero and ends by returning `.None`. A provider receives a mutable `Record` and returns data or an iterator.

Providers run on traversal. Use `options.resolve(mut state,limit)` for request-specific data or `list()` for fresh empty state. Resolve once per request if choices could change. The default limit of 10,000 counts group headings, choices, and an inserted prompt. Malformed rows, nested groups, and providers that return another provider fail with `ChoicesError`. The convenience methods `at` and `equals` traverse the source again. Negative indexes start from the end. `flatten_choices(snapshot)` creates a cursor whose `next` preserves typed keys and whose `collect` returns the remaining string pairs.

## Build a query string

```blood
let params = UrlParameters.new()
params.set("tag",.List([.Text("a b"),.Text("c")]))
assert params.encode(true)? == "tag=a+b&tag=c"
```

Use `UrlParameters.from_lists(data)` with a `MultiValueDict<str>`, or call `urlencode(pairs,doseq,limit)` on ordered pairs to preserve repeated keys. With `doseq` enabled, a list, tuple, range, byte array, or indexed generator emits one pair per item. Byte arrays expand to decimal integers. Use `.Scalar(.Bytes(bytes))` to quote raw bytes as one value. A null scalar or null item in an expanded sequence raises `UrlEncodeError.Null`. The default limit counts 10,000 emitted pairs. Bound input sizes separately.

By default, sequences encode as a single string. A generator takes an explicit display label for this case. This typed API does not reproduce arbitrary Python object representations.

## Quote paths and internationalized references

- `iri_to_uri` quotes a complete reference and preserves existing percent escapes. `iri_to_uri_lazy` accepts an `HtmlValue`.
- `uri_to_iri` decodes selected escapes, retaining reserved separators. `repercent_broken_unicode` restores percent escapes around invalid UTF-8 bytes.
- `escape_uri_path` quotes a whole URL path. `filepath_to_uri` also converts backslashes to slashes. The optional variants `filepath_to_uri_optional` and `uri_to_iri_optional` preserve `.None`.

Validate redirect destinations and restrict filesystem access separately. These transformations preserve separators and do not enforce a host or root directory.

## HTTP dates and IPv6

`http_date(epoch_seconds)` formats a Unix timestamp in GMT. `parse_http_date` accepts IMF-fixdate, RFC 850, and asctime forms and returns whole Unix seconds. Invalid dates raise `HttpDateError`, while `parse_http_date_safe` returns `.None`. Both parsers need `std.sys.Clock` for the two-digit year cutoff. Use `parse_http_date_at(value,current_year)` to supply a fixed UTC year in tests.

`clean_ipv6_address(raw)` returns a compressed address, displaying IPv4-mapped addresses with dotted decimal suffixes. Pass `true` for the second argument to unpack a mapped IPv4 address. The default maximum input length is 39 bytes. A zone identifier counts toward that limit and is dropped during cleanup. Use `is_valid_ipv6_address` for text and `is_valid_ipv6_instance` for a native `std.sys.Ipv6Addr`.
