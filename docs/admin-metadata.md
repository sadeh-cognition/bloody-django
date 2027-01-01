# Admin URL and metadata helpers

`admin_simplify_regex(pattern)` formats a regex for display in admin
documentation. It removes non-capturing groups, presents named captures
as placeholders, and preserves escaped punctuation according to Django
5.2.20. Use it for display only. It does not validate or execute a route.

```blood
let caption = admin_simplify_regex(r"^books/(?P<id>\d+)/$")
assert caption == "/books/<id>/"
```

Use `admin_quote_pk` for text identifiers that become admin URL segments
and `admin_unquote_pk` when reading the corresponding route value.
The decoder consumes one level of uppercase admin escapes. Ordinary
percent-encoding and these admin-specific escapes are separate operations.

```blood
let segment = admin_quote_pk("A/B #1")
assert segment == "A_2FB _231"
assert admin_unquote_pk(segment) == "A/B #1"
```

## Model and action display

`ModelAdmin.description(app_label)` combines the application label with the
configured admin class name. `ModelAdmin.repr(meta,site)` uses the model
name from `AdminModelMeta` and the identity of a `NamedAdminSite`.
For a default registration of a model named `Band`, the result is
`<ModelAdmin: model=Band site=AdminSite(name='admin')>`.

`AdminLogEntry.repr()` renders the stored action time as a UTC datetime.
The existing admin table stores whole Unix seconds, so there is no
subsecond component to recover. Values outside years 1 through 9999
raise `ZoneError.OutOfRange`. For the action description or the affected
object use `entry.description()` or `entry.object_repr`.

These methods replace the old free-standing `admin_format_modeladmin_str`,
`admin_format_modeladmin_repr` and `admin_format_logentry_repr` helpers.
