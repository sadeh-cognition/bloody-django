# Admin list filters

Register local field names with `ModelAdmin.list_filter`. The built-in admin
renders choices in the changelist. Its bulk actions and the ordinary list
view use the same local-field lookup compiler.

| Input | Meaning |
| --- | --- |
| `year=2002` or `year__exact=2002` | Exact field value |
| `year__gte=1990&year__lt=2000` | Lower and upper bounds |
| `author__id__exact=7` | Foreign key by primary key |
| `category__exact=red&category__exact=blue` | Either category |
| `category__in=red,blue` | Delimited alternatives |
| `category__isnull=True` | SQL null |
| `category__isempty=1` | Null or empty text where allowed |

The legacy `filter_year=2002` input continues to work. A repeated parameter
matches any supplied value. Different parameters all have to match.
The search term, ordering and other filters survive a click on a choice.
Changing filters resets pagination.

## Selecting a filter class

An application building a custom list can pass overrides to
`AdminSite.filtered_change_list`. In this example the registered fields are
`published`, `category`, `author` and `title`. Store date-only values as ISO
dates in a text column. Resolve the current date using a request's
`ZoneContext` so the calendar matches the active time zone.

```blood
let filters = [
    AdminListFilter.for_date("published",scope)?,
    AdminListFilter {
        field: "category", kind: .Choices,
        labels: [(.Some("fiction"),"Fiction"),(.Some(""),"Other"),(.None,"Unset")],
    },
    AdminListFilter { field: "author",kind: .RelatedOnly,title: "Writer" },
    AdminListFilter { field: "title",kind: .Empty },
]
let result = site.filtered_change_list(mut db,user,books.objects(),params,filters)?
```

The optional result is absent if the user lacks access or the site is
unavailable. Each `AdminChangeList.filters` menu provides a title,
lookup values and choices. A choice has `display`, `selected` and a raw
`query_string`. Use `menu.render()` to produce escaped HTML. A malformed
lookup raises `AdminFilterError.IncorrectLookupParameters` and invalid
configuration raises `AdminFilterError.ImproperlyConfigured`.

Automatic booleans use Yes, No and, on nullable columns, Unknown. Override
those labels by providing `"1"`, `"0"` and `.None` choices. Empty strings
and SQL nulls remain distinct. All-values menus use the authorized base
queryset. Related menus use the target admin's ordering and object label,
and require view access to that registered model. Related-only menus
include just the targets referenced by the base queryset.

## Application-specific filters

```blood
let period = AdminSimpleListFilter {
    name: "DecadeFilter",title: "Publication decade",parameter_name: "period",
    lookups: [
        AdminSimpleChoice {
            value: .Text("nineties"),display: "1990s",
            predicate: Q.between("year","1990","1999"),
        },
        AdminSimpleChoice {
            value: .Text("noughties"),display: "2000s",
            predicate: Q.between("year","2000","2009"),
        },
    ],
    available_only: true,
}
let page = site.filtered_change_list(mut db,user,books.objects(),params,[],[period])?
```

A simple filter owns a distinct parameter and can use integer or text
lookup values. The last occurrence of its parameter supplies the selected
value. Each lookup can narrow the base queryset with a `Q` expression.
`available_only` runs an existence check per lookup. A `dynamic` callback
can choose options from the current value or return `.None` to suppress the
filter. A `predicate` callback can apply a default restriction, including
when no value is selected. The unfiltered count still refers to the original
authorized queryset.

## Limits

Database-derived menus expose at most 200 values per field and set
`truncated` if more are available. This affects the displayed options only.
Each key accepts at most 100 repeated values and each delimited list accepts
at most 100 parts. Use `AdminListFilter.separator` to change the default
comma. Special filter overrides and application-defined callbacks are
available through the programmatic API. A generated admin page uses the
automatic local field classes from its registered model.
