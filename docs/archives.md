# Date archives

[ArchiveView](../framework/archive.blood) renders an index or a single year, month, week, day or today. The view and its navigation links use the same filtered SQLite query. Apply the caller's access rules before passing the query. A publication date alone does not grant access.

For a route such as `/posts/<int:year>/<str:month>/`, configure a monthly archive as follows. Here `now` is a local `std.time.DateTime` provided by the caller.

```blood
let view = briar.ArchiveView {
    period: .Month,
    date_field: "published",
    month_format: "%m",
    list: briar.ListView {
        columns: ["title", "slug"],
        app_label: "news",
        model_name: "post",
        paginate_by: 20,
    },
}
return view.render(req,mut db,visible_posts,templates,briar.Context.new(),now)?
```

The example renders `news/post_archive_month.html`. The context includes `month`, `previous_month`, `next_month`, `date_list`, `object_list`, `post_list` and the [pagination fields](web.md#reusable-query-views). Templates can use the date filter on a date inside a loop.

```html
<h1>{{ month|date:"F Y" }}</h1>
{% for date in date_list %}{{ date|date:"Y-m-d" }}{% endfor %}
{% for post in post_list %}<article>{{ post.title }}</article>{% endfor %}
```

| Period | Default template suffix | Date list | Default object alias |
| --- | --- | --- | --- |
| Index | `_archive` | Years, descending | `latest` |
| Year | `_archive_year` | Months, ascending | Empty unless `make_object_list` is true |
| Month | `_archive_month` | Days, ascending | Model name plus `_list` |
| Week | `_archive_week` | None | Model name plus `_list` |
| Day and today | `_archive_day` | None | Model name plus `_list` |

Route parameters take precedence over query parameters. The year uses four digits. Months accept English abbreviations by default, full English names with `%B` or numbers with `%m`. Weeks start on Sunday with `%U`, on Monday with `%W` or follow ISO week dates with `week_format: "%V"` and `year_format: "%G"`. Bad dates return 404. The `start()` method preserves the diagnostic for applications with custom error pages.

By default, empty periods return 404 and the links skip them. Set `allow_empty` to navigate adjacent periods, or `allow_future` to include entries beyond the supplied clock. Use `ordering` for alternative sort fields, `date_list_period` for a different date grouping and `template_suffix` on the archive for alternate names. An explicit `list.template` wins. The year view omits the row query by default.

For detail pages, call `view.detail(detail,req,mut db,visible_posts,templates,ctx,now)?` with a day or today view and an ordinary `DetailView`. A valid primary key or slug outside the selected day or access scope returns 404.

## Storage contract

Use an unsliced query over a text column. Store either canonical `YYYY-MM-DD` dates, or UTC timestamps at whole-second precision such as `2008-04-02T12:00:00Z` with `datetime: true`. The view compares these strings against bound, inclusive lower and exclusive upper boundaries. Other representations, mixed offsets and fractional timestamps can sort incorrectly. Validate them before saving. For timestamps, set `offset_minutes` to the fixed offset of the display zone and supply a clock in that same zone. This API cannot represent a changing offset across a daylight-saving transition. Date-only columns require a zero offset.

See the [test cases](../framework/archive_tests.blood) for page navigation, filtered details, a leap year, UTC offsets and week boundaries.
