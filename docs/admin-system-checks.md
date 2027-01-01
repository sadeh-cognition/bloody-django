# Admin system checks

Use these checks for Django-style deployment settings and model declarations. They complement the stricter checks used when mounting a generated Briar admin. They never add an editable field to a running site.

## Startup

```blood
let admins = AdminCheckSite { site: AdminSite.new("music") }
let song_options = ModelAdmin.from_layout_json(
    r#"{"fields":["title",["album","artist"]],"readonly_fields":["artist"]}"#,
    "SongAdmin",
)?
admins.register(AdminSystemModel.new(song, song_options))?
let registry = CheckRegistry {}
registry.register_admin([admins], dependencies)?
let result = registry.command(CheckRequest { tags: ["admin"] })
```

Pass an `AdminDependencies` built from the deployment's installed apps, template engines, context processors, authentication backends and middleware. Its default values describe a complete Django setup. This is explicit configuration validation. It does not import Python modules or discover server configuration. Add trusted `(derived, base)` pairs in `subclasses` when translating project-specific classes. Unknown paths are ignored. Checks use the first Django template engine and warn about the missing request processor only if a site enables its sidebar.

Register all models before calling `AdminCheckSite.run()`. Callbacks in `AdminSystemModel.custom_check` see the populated site and replace the standard checks for their declaration. They can call `site.review_admin(review)` to include the ordinary checks. `CheckRegistry.register_admin` records a snapshot of all the supplied sites. Rebuild the registry after changing declarations.

## Model and inline declarations

* `site.check_declaration(decl)` checks an `AdminSystemModel` wrapping an `AdminModelReview`. Supply a real `ModelForm` in `review.form` or a trusted form factory in `get_form`. Django reserves unknown layout names for custom form fields. Pass a form to also check that those names are declared.
* `ModelAdmin.from_layout_json` accepts a single level of grouped field names and preserves the flattened field order. `AdminFieldGroup.parse`, `admin_flatten` and `admin_flatten_fieldsets` expose the same behavior separately. Only trusted application configuration should select fields.
* For explicit many-to-many models, provide a `FieldSpec`, a matching named `ThroughM2M` entry in `review.through`, and the target and intermediary models in `review.components`. `review.intermediate("authors")?` resolves the child and checks its two foreign keys. Reverse filters can resolve before admin registrations finish. An explicit `review.catalog` takes precedence over inferred reverse names.
* Ordinary `AdminSystemInline` declarations use the existing inline foreign-key resolver and `InlineAdmin.fk_name`. For generic relations, set the child's `generic_foreign_keys` to its actual content-type and object-ID column pairs, then call `inline.generic(GenericInlineAdminSpec {})`. This checks the declaration only. The generated editor still requires a regular foreign key.
* For read-only attributes, provide display methods on the review, model methods on the declaration, or a dynamic `get_attribute` resolver. A nonempty `readonly` list overrides string-only `readonly_fields` and can include direct callbacks. Use `readonly_value` on an authorized record to evaluate them. Escape the result before rendering it as HTML.

The tests cover all 48 newly selected methods in Django 5.2.20's `admin_checks.tests.SystemChecksTestCase`. Python classes, bound methods and properties are represented by explicit metadata and Blood callbacks.
