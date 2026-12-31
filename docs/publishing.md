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

The response helpers set a content-based ETag and honor matching `If-None-Match` values with an empty 304 response. Documents are assembled in memory and rendered before comparison. The strict writer does not automatically schedule publication, discover models, paginate feed items, attach media enclosures or cache generated output.

Run `blood test --frozen syndication_tests.blood` from the framework directory. The [tests](../framework/syndication_tests.blood) cover routing, timestamps, escaping, conditional requests, page limits and invalid input.

## Named sitemap sections

Use the [section API](../framework/syndication_sections.blood) to serve an index plus one or more named sitemaps. Configure the domain in the application. By default `view` uses the gateway's HTTP or HTTPS setting. Set `protocol: "https"` to force a scheme, including when a proxy terminates TLS.

~~~blood
let news = SitemapSection { name: "news", path: "/maps/news.xml", limit: 5000 }
let article = SitemapPage { path: "/news/7/", lastmod: "2026-03-02T18:00:00+02:00", priority: "0.5" }
news.localized(article, ["en", "pt"], true, "en")?
let maps = SitemapCollection { domain: "example.com", sections: [move news] }
if req.match_info.name == "maps:index" { return maps.view(req, true)? }
maps.view(req, false, "news")?
~~~

Register the index and the exact section paths in your site. The index appends `?p=2` and subsequent page numbers automatically. An unknown section or invalid page returns 404. Pass an empty section name to combine sections. For pre-rendering, use `maps.response(SitemapQuery { section: "news", page: "2" })?`. A request without an explicit scheme defaults to HTTPS outside a web view.

Each localized item expands into one entry per available language. Alternate links are optional. An unprefixed x-default link appears only when the default language is available for that item. For other URL layouts, build the entries yourself with explicit pairs of language code and path in `alternates`.

The section writer renders calendar dates for individual entries and preserves offsets for index timestamps. It sets Last-Modified only if every contributing section has a complete date, comparing instants in UTC. Naive datetimes are treated as UTC. Both views set X-Robots-Tag and support conditional requests via ETag. To override an index date set `latest_override` to the timestamp or an empty string to suppress it. Trusted custom templates receive a list named `urlset` or `sitemaps` with string fields for location and metadata.

For model records, pass a filtered queryset to `GenericSitemap`. Its `collection` method selects the primary key and optional ISO date column, reverses your registered detail route, and returns a single-section collection. Results are materialized before pagination. Use a bounded query when publishing large tables.

## Low-level feed generation

Choose [FeedGenerator](../framework/syndication_generator.blood) when you need optional publication dates, explicit GUIDs, RSS 0.91, feed stylesheets, media enclosures, or control over local timestamps. Use the higher-level `Feed` API above for strict same-origin links and chronologically ordered timestamps.

~~~blood
let feed = FeedGenerator {
    format: .Rss, title: "Field notes", description: "Updates", link: "/notes/",
    language: "en", stylesheets: [FeedStylesheet { url: "/static/notes.xsl" }],
}
feed.items.push(GeneratorItem {
    title: "Garden tour", link: "/notes/7/", description: "A short recording",
    published: "2026-03-02T18:00:00+02:00",
    enclosures: [FeedEnclosure { url: "https://example.com/audio/7.mp3", length: 24000, mime: "audio/mpeg" }],
})
feed.view(req, "example.com")?
~~~

The low-level generator uses the clock for undated channels. It omits the HTTP Last-Modified header when no item has a known timestamp. The latest instant considers both publication and update times. Use explicit numeric offsets for daylight saving transitions. The configurable default offset is fixed and defaults to UTC. The RSS 2.0 writer allows one enclosure per item. Atom permits several. RSS 0.91 emits only the item title, link and description.

The web view resolves relative links against the configured domain and derives the default self link from the request path. Standalone `feed.xml()?` preserves supplied links and emits a self link only when `feed_url` is present. Use trusted links, stylesheet URLs and HTML descriptions. The generator escapes XML and does not sanitize the HTML interpreted by downstream feed readers. Only application code should supply template source to `GeneratorItem.render`.

Run `blood test --frozen --engine native syndication*.blood` to include the adapted upstream sitemap, syndication and feed generator tests.
