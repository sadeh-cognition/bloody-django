# Admin form controls

Briar can choose and render widgets separately from the model's storage type. The built-in admin editor uses the raw-ID path for registered, viewable foreign keys listed in `raw_id_fields`. Other controls in this guide are available to custom admin forms.

## Choose a widget

```blood
let config = ModelAdmin {}
let spec = AdminFieldSpec { name: "homepage",kind: .Url,max_length: 200 }
let field = config.formfield_for_dbfield(spec)
let html = field.render(.Text("https://example.org/products/?page=1&lang=en"))
```

A valid URL gets a link and an editable input. The link encodes international characters for a URI and escapes attribute delimiters. Invalid URLs remain editable without a link. Use `AdminFieldSpec.from_column` for SQLite field types. Supply a more specific display type for dates, times, split datetimes, UUIDs, URLs, email or file fields. For an existing file, set `widget.file_label` and `widget.file_url` from trusted storage metadata. Use `widget.required` to suppress the clear checkbox.

Pass `AdminWidgetOptions` to configure radio buttons, horizontal or stacked multi-selects, language and per-type overrides. Each field receives a separate widget. An exact custom type takes precedence over a kind override. An image field uses the file override only if neither more specific override applies. Optional select and radio controls can display an empty option. Custom widgets render through the ordinary widget API. Split datetimes support English and German labels.

## Related objects

`AdminRawId` renders an integer key or a unique lookup field, including UUID text. Set `target` and `label` to a trusted model and column. The change link uses the record's integer primary key even when the lookup uses a different column. Supply `scope` to restrict the rows that can provide labels. Use `params` to populate popup filters. Filters on a link do not enforce permissions. For example, an unregistered widget can still render the label of an object that matches its scope.

Before using the standalone renderer, check access to the target model and choose a label safe for that user. The generated editor performs the model check before looking up labels. It links to a change page only when the actor can open it. For standalone widgets set `link_change: false` to keep the lookup without that link. Clearing a nullable integer or foreign key writes SQL NULL. When a registered target is visible, invalid or missing IDs produce a field validation error, and database constraints still apply during the write.

For multi-value keys, set `many` and use `value_from_data` to split the submitted value. Validate each key in the authorized queryset before saving. The helper does not write join records.

`AdminRelatedWidget.wrap` adds related links to a widget. Pass a trusted, slash-terminated local path in `base`. Set the add, view, change and delete flags from the actor's current permissions. Hidden widgets suppress all links. Multiple selection suppresses per-object links, and cascading deletion suppresses the delete link. Render callbacks return trusted HTML. The destination endpoint must check permissions again.

These helpers produce HTML. They do not install Django's JavaScript popup handlers, icon files or date picker. The stock editor still uses the framework's integer foreign keys and native form controls for ordinary columns.
