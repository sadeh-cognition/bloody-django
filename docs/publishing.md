# Sitemaps and feeds

The [sitemap writer](../framework/syndication.blood) and [feed writer](../framework/syndication_feeds.blood) generate UTF-8 XML in Blood. They follow the approach of Django's [sitemaps](https://docs.djangoproject.com/en/5.2/ref/contrib/sitemaps/) and [syndication feeds](https://docs.djangoproject.com/en/5.2/ref/contrib/syndication/). Start with your public routes and a query that selects only published records. A single set of records can populate all three documents.

## Wire a publishing view

Add these routes to the patterns returned by your site's `Site.patterns()`. If the detail route already exists, use its existing name and parameter names. The example uses a single article to make the output reproducible.

```blood
priv fn publication_routes() -> Vec<Route> {
    [
        route("news:list", "/news/", [.Get]),
        route("news:detail", "/news/<int:id>/", [.Get]),
        route("news:map", "/sitemap.xml", [.Get]),
        route("news:rss", "/news/rss.xml", [.Get]),
        route("news:atom", "/news/atom.xml", [.Get]),
    ]
}

priv fn publication_view(name: str, if_none_match: str) -> http.Response fails { PublishError } {
    let routes = publication_routes()
    let article = reverse(routes, "news:detail", [("id", "7")]) ?? fail PublishError.Path
    let stamp = "2026-03-02T18:00:00+02:00"
    if name == "news:map" {
        let map = Sitemap { origin: "https://example.test" }
        map.pages.push(SitemapPage { path: article, lastmod: stamp, changefreq: "weekly" })
        return map.response(if_none_match)?
    }
    let home = reverse(routes, "news:list", []) ?? fail PublishError.Path
    let feed = Feed {
        origin: "https://example.test", path: home,
        title: "Field notes", description: "Updates from the garden", author: "Garden team",
    }
    feed.items.push(FeedItem {
        path: article, title: "Winter planting", summary: "Peas & beans", updated: stamp,
    })
    let path = reverse(routes, name, []) ?? fail PublishError.Path
    let format = if name == "news:atom" { FeedFormat.Atom } else { FeedFormat.Rss }
    feed.response(format, path, if_none_match)?
}
```

In `Site.respond`, dispatch the three XML routes to `publication_view`. Keep your regular HTML handlers for the list and detail pages. Pass the request's `If-None-Match` header or an empty string. Handle a missing page as 404. Treat configuration errors as server errors and avoid sending their details to the client.

Choose a trusted, canonical HTTP or HTTPS origin in application configuration. Keep it independent of incoming `Host` and proxy headers. Paths must begin with a single slash. Render links with `reverse` to encode spaces and Unicode. Already encoded query strings are allowed. The writers reject fragments, malformed percent escapes, path normalization changes, other origins and control characters that would invalidate XML.

## Publish a larger sitemap

The [sitemap protocol](https://www.sitemaps.org/protocol.html) sets limits on URL length and total document size. Use `map.xml(page, per_page)?` for raw XML or `map.response(if_none_match, page, per_page)?` for an HTTP response. Pages start at 1. The default page size and maximum are 50,000. Each output is limited to 50 MiB and each complete URL to fewer than 2,048 characters. Choose a smaller page size if necessary.

For multiple maps, register one index route and the individual page routes. Build another `Sitemap` with the paths of those page routes. Use `index.index_xml()?` or `index.index_response(if_none_match)?`. Index entries only accept `path` and optional `lastmod`. Regular page entries also allow `changefreq` and a decimal string `priority` from `"0.0"` to `"1.0"`. Supply the content's actual modification date in ISO date or RFC 3339 format.

## Publish both feed formats

Use `feed.xml(.Atom, "/news/atom.xml")?` or `feed.xml(.Rss, "/news/rss.xml")?` when saving output instead of serving HTTP. The item order is preserved. Choose stable, unique article paths because links also identify entries. Supply an RFC 3339 `updated` timestamp on each item. Optional `published` dates must be no later than their modification times. An empty feed needs an explicit `feed.updated` timestamp.

The [Atom](https://www.rfc-editor.org/rfc/rfc4287) writer includes an author name, alternate and self links, UTC timestamps and text summaries. It supports per-item author overrides. The [RSS 2.0](https://www.rssboard.org/rss-specification) writer includes permalink GUIDs, GMT publication dates and a channel build date. Both support item categories. The writers escape XML content and attributes. Supply trusted summaries for RSS since some readers interpret descriptions as HTML after XML decoding.

The response helpers set a content-based ETag and honor matching `If-None-Match` values with an empty 304 response. Documents are assembled in memory and rendered before comparison. The API does not automatically schedule publication, discover models, paginate feed items, attach media enclosures or cache generated output.

Run `blood test --frozen syndication_tests.blood` from the framework directory. The [tests](../framework/syndication_tests.blood) cover routing, timestamps, escaping, conditional requests, page limits and invalid input.
