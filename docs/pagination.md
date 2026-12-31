# Pagination

`Paginator` records a count, page size and optional orphan threshold. Page numbers start at one. Slice offsets start at zero and the end is exclusive. A final page with at most `orphans` rows joins the previous page.

```blood
let values = ["one", "two", "three", "four", "five"]
let p = Paginator.for_items(values, 2, 1)?
let last = p.page(.Integer(2))?
assert last.items(values)? == ["three", "four", "five"]
assert last.start_index() == 3 && last.end_index() == 5
assert last.previous_page_number()? == 1
assert !last.has_next()
```

Use `Paginator.new(count, size, orphans, allow_empty)` when the count is already known. `Paginator.counted(size, callback)` runs a count or length callback once and propagates its errors. `Paginator.from_text` accepts text page sizes and orphan counts.

* `page(.Text(input))` validates strictly and returns a `PageFailure` carrying the error kind and message. `p.messages = PageMessages { min_page: "Choose page 1 or higher" }` overrides one message.
* `get_page` selects the first page for invalid numbers or missing input and the last page for out-of-range numbers. An empty source with `allow_empty` disabled has no valid page.
* `page_range()` yields page numbers and `iter()` yields page bounds. Call `next()` until it returns `.None`. `page_with(number, factory)` builds a custom result from the validated bounds.

## Elided navigation

```blood
let pager = Paginator.new(5000, 100)?
let links = pager.get_elided_page_range(.Natural(43), 3, 2)?
let labels: Vec<str> = []
loop {
    let link = links.next() ?? break
    labels.push(link.label())
}
assert std.text.join(labels, " ") == "1 2 … 40 41 42 43 44 45 46 … 49 50"
```

The iterator skips entire gaps. Its default window keeps three neighbors on each side and two pages at each end. Render `PageLink.Number(n)` as a link and `PageLink.Ellipsis` as plain text.

## SQLite results

Order queries explicitly, including a unique tie breaker such as `id`. `q.get_page(mut db, 20, input)?` returns the count, bounds and rows immediately. `q.lazy_page(mut db, 20, .Text(input))?` validates strictly, runs the count and waits to fetch rows until the first valid `all` or `getitem` call. Both preserve prior slicing. Use the same connection for the count and row reads. Wrap both in a transaction when concurrent changes must remain invisible.

```blood
let q = Book.model().objects()
q.order_by("id", false)
let page = q.lazy_page(mut db, 20, .Natural(1))?
assert !page.is_evaluated()
let preview = page.getitem(mut db, .Slice(0, 3))?
assert preview.len() <= 3
assert page.is_evaluated()
```

The example uses the [book model](database.md). An unordered, nonempty query exposes a diagnostic on `page.warning`. Blood callers read it explicitly. Python warning filters and source-location metadata are unavailable. A cached page represents its first read. Request another page object to refresh it.

The [range fixtures](../framework/pagination_range_tests.blood), [object tests](../framework/pagination_object_tests.blood) and [database tests](../framework/pagination_model_tests.blood) adapt Django 5.2.20 pagination behavior. Run `blood test --frozen --engine native pagination*.blood` from the framework directory.
