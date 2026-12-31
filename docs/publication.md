# Publishing pages and feeds

## Routes and sites

Use `PublicationRoutes.load(mut db, config)?` after creating `publication_models()` and publishing pages. Install `provide { RoutedPages(move file, move routes) } { ... }` above the application's `Site` handler when published paths must be registered with the gateway. The snapshot includes mounted and fallback paths and redirects according to `FlatpageConfig`. Rebuild the snapshot after adding, renaming or removing paths. Content and visibility are read on request. Only literal paths are supported. The default capacity is 4,096 and the maximum is 50,000. Unknown POST paths can therefore return 404 while registered pages still receive gateway CSRF protection.

`publication_site_model()` adds an optional table with domain and display name. Select a trusted site with `PublicationSites { current_id: 1 }` and read its domain using `current_domain(mut db)`. For redirect-only middleware, construct `RedirectFallbackMiddleware.new(.Some(sites), config)?` and call `apply(mut db, req, move original)?`. It handles missing pages for the configured site and leaves other responses intact. Passing `.None` to the constructor is a configuration error.

## Sitemaps

```
let map = briar.GenericSitemap { queryset: .Some(model.objects()), priority: "0.5" }
let routes = [briar.route("book", "/book/<int:id>/", [.Get])]
let entries = map.get_urls(mut db, routes, "book", .None, "example.com")?
```

Each `SitemapURL` keeps the source record in `item` alongside the absolute `location` and the `page` metadata. To resolve the domain from the sites table, pass `.Some(sites)`. Configure a trusted domain, independent of user input. The limit is 50,000 items. Supply an ISO date or datetime column in `date_field` or a fixed ISO value for all entries.

`collection.cached_view(mut cache, req, true, "", policy)` uses a `PageCache` for a public sitemap index. Pass `false` and a section name for a section. Cookie and conditional requests bypass the cache. `PagePolicy.page_timeout` overrides `timeout` and zero disables storage. Invalidate the cache when content changes. Keep private or user-dependent data out of shared sitemaps.

## Query-backed feeds

`QueryFeed` takes a `FeedGenerator`, trusted `domain`, ordered `queryset` and an `item` function from a model record and optional parent to a `GeneratorItem`. Set `get_absolute_url` to provide a fallback item link. The default limit is 100. `view(req, mut db)?` supports GET and HEAD. When `parent` is configured, `FeedParent` selects the parent by a route argument (default `pk`), returns 404 if missing and filters the item query by `foreign_key`. Scope both queries to records the caller is allowed to see.

```
let feed = briar.FeedGenerator {
    format: .Atom, link: "/blog/", title: "News", description: "Updates",
    root_extension: briar.FeedExtension { attributes: [("edition", "local")] }
}
```

Set `item_extension` to a function from `GeneratorItem` to `FeedExtension` to add fields per entry. Extension attributes and elements use plain XML names and escaped values, limited to 64 of each. Raw XML and namespace overrides are unsupported.

## Buffered responses

Implement `ResponseSource.next_part(mut source: Self) -> Option<ResponsePart>` and pass the source to `HttpResponse.from_generator(mut source)?`. This consumes a one-shot producer and buffers the body, with defaults of 8 MiB and 100,000 parts. Use a separate streaming interface for larger transfers. `HttpResponse.text_writer(move reply, "utf-8")?` supports UTF-8 and Latin-1. `writer.write("hello")?` returns the number of characters. `ResponseTextWriter.close(move writer)` returns a closed response.

`LocMemCache.set_response(key, reply)?` stores a bounded public snapshot. `get_response(key)?` restores it when present. Responses with cookies, private or no-cache directives, or `Vary` are unsuitable. Use application-specific keys and never cache personalized content here.

The native tests cover publication behavior, including the rendered internationalized sitemap. Python log capture, dynamic stylesheet type errors, decorators and nonseekable named-pipe behavior are outside the direct ports in this batch.
