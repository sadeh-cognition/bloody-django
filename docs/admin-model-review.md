# Reviewing model admin declarations

`AdminSite.review_admin()` combines the ordinary registration checks with a richer model declaration. Use it when the storage model alone cannot identify a date, generated column, many-to-many relation, reverse accessor or custom display method.

```blood
priv fn review_articles() -> Vec<AdminCheck> {
    let site = AdminSite.new("news")
    let article = Model { table: "Article", fields: [
        Field { name: "title", kind: .Text },
        Field { name: "slug", kind: .Text },
        Field { name: "published", kind: .Text },
    ] }
    let review = AdminModelReview.new(article,ModelAdmin { name: "ArticleAdmin" })
    review.spec.fields[2].kind = .DateTime
    return site.review_admin_json(review,r#"{"date_hierarchy":"published","prepopulated_fields":{"slug":["title"]}}"#)
}
```

The check returns an empty list for valid declarations. Each diagnostic carries an ID, object name, message and optional hint. `review.configure(source, app)?` returns the configured copy for callers that need the resolved settings and form factories. A malformed configuration raises the first `AdminCheck`. Run `site.review_admin(configured)` for the model checks before using that copy.

## Supplying metadata

- Start with `AdminModelReview.new(model, options)`. Add declarations to `review.spec` and related `ModelSpec` entries to `review.catalog`. The catalog supplies reverse names and generated output types. Register autocomplete targets on the actual site. Attach explicit through tables to `review.through`.
- Configure `filter_vertical`, `filter_horizontal`, `radio_fields`, `prepopulated_fields`, `date_hierarchy`, `list_display_links` and `list_select_related` with trusted JSON. Radio orientation 1 means horizontal and 2 means vertical.
- Use `review.actions` and `review.permission_methods` for custom actions. Use `review.display_methods` for named renderers. `display_value()` accepts an already authorized record. An instance-only accessor must also have a field declaration.
- Register named `AdminReviewComponent` values before resolving custom `form`, `list_filter` and `inlines` options. Filter strings identify fields. A two-element array pairs a field and a field-filter component. An object such as `{"component":"ByStatus"}` selects a simple filter. See the [declaration fixtures](../framework/admin_model_review_tests.blood) for working examples.

The registry uses actual Blood types, including `ModelForm`, `AdminSimpleListFilter`, `ModelProxy` and `ModelFormSetFactory`. Inline checks resolve the parent key through `InlineAdmin.factory()`. An optional custom formset supplies its field selection and options when building the inline factory. Checks do not run callbacks or inspect Python classes.

This API validates configuration. It does not modify site registrations, grant permissions, create tables, install request handlers or implement a date hierarchy UI. Keep dynamic options restricted to application-controlled configuration. Runtime forms, filters and display callbacks still need the caller's authorization and data-access rules.
