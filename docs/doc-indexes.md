# Optional documentation indexes

Include `docviews/docviews.blood` with the framework sources, keeping the existing package and native dependencies. For the overlay tests also include `docviews/docviews_tests.blood` and omit core `*_tests.blood` sources.

To expose the indexes, register a `Templates` instance in `index.docs.pages.engines`, where `index` is an `IndexedAdminDocs`. Configure `index.docs.base` as the local mount and expose `doc_routes(index.docs.base)`. After the usual gateway checks, dispatch via `index.serve(request,mut db)`. This reads the session on each request. The active staff gate applies to all three indexes. Other documentation pages and non-GET requests use the regular `AdminDocs.serve` path. This adds opt-in navigation without changing existing sites.

Built-in entries use the core documentation compiler probes. Registered libraries expose actual tag and filter names. For an admin list, install `engine.register("admin_list",IndexedAdminDocs.admin_list())` before registering the engine and call `IndexedAdminDocs.bind_actions(mut context,site,mut db,actor,model,total)` with the authenticated actor. This exposes the authorized form menu through `{% load admin_list %}{% admin_actions %}`. To enable the flatpage tag, set `index.flatpages = true` and use `index.render_flatpages(mut db,site_id,source,context)` for the database-backed template preamble.

This scope covers the index headings, linked sidebar and detail anchors. It does not implement Python package discovery, arbitrary reStructuredText directives, or full Django admin chrome. Library registration is explicit. Flatpage rendering uses the existing typed database template preamble. Admin action rendering uses the ordinary model action menu and permission checks. Docutils is required only for replaying the Django originals.

## Evidence

Django 5.2.20 ran all three methods in `admin_views.tests.AdminDocsTest` with SQLite and Docutils 0.23.2. The native tests create an isolated SQLite file, create the upstream superuser, force login through the database backend and GET reversed documentation routes. They compare both occurrences of each requested group heading and the indexed and detailed entries using semantic HTML assertions. The home page test checks all six exact fragments. Two other native tests exercise revoked staff access, disabling flatpages, database-backed flatpage rendering, the admin menu and ordinary untrusted strings.

The source and tests adapt the Django Software Foundation's admindocs application and `tests/admin_views/tests.py`. See `compatibility/LICENSE.Django` for copyright and licensing.
