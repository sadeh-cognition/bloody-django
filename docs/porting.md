# Django test port review

Briar 0.4.0 targets the behavior of Django 5.2.20 LTS. It remains a development build. The [coverage table](coverage.md) describes the implemented APIs. The [method report](../compatibility/reports/port-status.csv) lists every inventoried source definition with a direct link to Django, the matching Blood file and line if present, and separate Python, release and sanitizer outcomes. The [area summary](../compatibility/reports/port-areas.csv) groups the records by Django test directory.

## Reading the evidence

| Classification | Definitions | Evidence required |
| --- | ---: | --- |
| Ported | 6,284 | A named Blood adaptation, passing native tests in both configurations and a successful run of the original method under Python. |
| Partial | 123 | A related Blood test passes in both configurations, but some inputs, outputs, provider behavior or diagnostics differ. |
| Unreviewed | 10,395 | No accepted test port. This includes cases outside the current generators' capabilities, missing features and methods whose applicability still needs review. |
| Total | 16,802 | Indexed methods and generated cases across 818 source files in 208 areas. |

**10,518 entries remain unresolved.** There is no defensible count of all *applicable* methods yet. Methods can be inherited by multiple backends or depend on Python's runtime. The inventory includes them. None have been excluded wholesale. In 14 areas, `absolute_url_overrides`, `admin_ordering`, `conditional_processing`, `csrf_tests`, `datetimes`, `flatpages_tests`, `get_earliest_or_latest`, `humanize_tests`, `or_lookups`, `redirects_tests`, `responses`, `sites_tests`, `string_lookup` and `xor_lookups`, every inventoried method has a named case. This says nothing about untested behavior elsewhere.

The label on a native method is a reviewable assertion about its scope. The audit verifies the source mapping and execution. It cannot prove that a translation captures every implication of a Python test. A test of equivalent behavior through a Blood API does not imply compatibility with Python imports, subclassing, third-party packages, exceptions or on-disk formats.

Django on SQLite skips five `queries.test_qs_combinators` methods that order and slice compound branches, plus one `DecimalFieldTests` round trip at 30 decimal places. They remain partial here. The optional PostgreSQL job runs 123 original Django methods including those six. The native adapter exercises the original query scenarios and checks fixed-scale text values, comparisons and nullable results. The additional 62 Django aggregation methods have SQLite-only Blood adaptations. A PostgreSQL reference pass does not increase the SQLite-based count.

## What ran in Django

The [complete SQLite run](../compatibility/reports/django-runtime.csv) found **14,674 distinct methods with at least one passing Python execution**. Of these, 6,284 have passing named Blood adaptations and **8,390 still need a full port**. This subset provides reproducible starting cases. The other 2,128 entries include expected failures, skips, and definitions that did not have a matched execution. Their applicability remains open.

[Adding the PostgreSQL runs](../compatibility/README.md#compare-sqlite-and-postgresql-test-discovery) identifies **857 more passing definitions**, including 580 in `postgres_tests`. Across SQLite and PostgreSQL, 15,531 definitions passed at least once. **9,247** of these still need a full port. The other 1,271 unresolved definitions include 518 observed only as skips, seven expected failures without a pass, and 746 without a matched execution. All remain part of the 10,518 unresolved definitions. Changing backends does not establish whether an individual test applies to Blood.

The original scan found 16,660 definitions beginning with `test_`. The wider unittest prefix added 77 class methods, including names such as `test` and numbered GIS cases. A further 65 generated serializer tests map to the registration calls for JSON, JSONL, Python objects, XML and YAML. These changes increased the inventory by 142. They removed no prior entries.

The [area breakdown](../compatibility/reports/runtime-areas.csv) counts inherited methods once per source. Examples of passing Python cases awaiting a full port include 616 in migrations, 419 in authentication, 54 in forms and 97 in templates. To list exact labels and source links, run `python3 scripts/runtime_report.py --area migrations --missing`.

### Examples

| Area | Named ports | Partial | Source definitions |
| --- | ---: | ---: | ---: |
| Templates | 1,328 | 7 | 1,441 |
| Forms | 740 | 21 | 822 |
| Migrations | 166 | 0 | 784 |
| Bulk create | 33 | 2 | 52 |
| Field defaults | 3 | 1 | 17 |
| Generic views | 192 | 2 | 217 |
| Database functions | 280 | 1 | 317 |
| Get or create | 40 | 0 | 49 |
| Update | 10 | 0 | 30 |
| Dates | 6 | 0 | 7 |
| Datetimes | 7 | 0 | 7 |
| Ordering | 6 | 0 | 34 |
| Earliest and latest | 9 | 0 | 9 |
| Introspection | 19 | 0 | 21 |
| Window expressions | 57 | 2 | 75 |
| Mail | 67 | 1 | 137 |
| Prefetch related | 53 | 2 | 121 |
| Conditional expressions | 86 | 0 | 89 |
| HTTP wrappers | 72 | 1 | 84 |
| HTTP responses | 55 | 0 | 55 |
| Model fields | 82 | 1 | 402 |
| URL reversing | 60 | 0 | 116 |
| Constraints | 51 | 1 | 103 |
| Invalid models | 14 | 0 | 307 |
| Static files | 61 | 3 | 133 |
| Internationalization | 72 | 0 | 239 |
| Admin ordering | 10 | 0 | 10 |
| Admin change lists | 24 | 2 | 92 |
| Model forms | 96 | 1 | 185 |
| Aggregation | 84 | 0 | 140 |
| Test client | 79 | 3 | 118 |
| Test client | 79 | 3 | 118 |
| Test utilities | 94 | 0 | 209 |
| Test client | 79 | 3 | 118 |
| CSRF | 79 | 0 | 79 |
| Test client | 79 | 3 | 118 |
| Humanize | 15 | 0 | 15 |
| Inline formsets | 12 | 1 | 13 |
| Transaction hooks | 19 | 0 | 21 |
| OR lookups | 11 | 0 | 11 |
| String lookups | 4 | 0 | 4 |
| Test client | 79 | 3 | 118 |
| Lookups | 70 | 1 | 101 |
| Sites | 27 | 0 | 27 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Lookups | 70 | 1 | 101 |
| Sites | 27 | 0 | 27 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Humanize | 15 | 0 | 15 |
| Inline formsets | 12 | 1 | 13 |
| Transaction hooks | 19 | 0 | 21 |
| OR lookups | 11 | 0 | 11 |
| String lookups | 4 | 0 | 4 |
| Test client | 79 | 3 | 118 |
| Lookups | 70 | 1 | 101 |
| Sites | 27 | 0 | 27 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Lookups | 70 | 1 | 101 |
| Sites | 27 | 0 | 27 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Expressions | 84 | 0 | 209 |
| Absolute URLs | 3 | 0 | 3 |
| Middleware | 97 | 0 | 106 |
| Request handlers | 5 | 0 | 38 |
| Deferred fields | 25 | 0 | 36 |
| Partial updates | 6 | 0 | 20 |
| Basic model operations | 36 | 0 | 82 |
| Deferred field regressions | 7 | 0 | 18 |
| Annotations | 73 | 0 | 91 |
| Admin inlines | 9 | 0 | 88 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client | 79 | 3 | 118 |
| Middleware | 97 | 0 | 106 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Test client regressions | 84 | 0 | 97 |
| Model formsets | 45 | 0 | 81 |
| Queries | 70 | 7 | 493 |
| Requests | 97 | 1 | 120 |
| Utilities | 340 | 4 | 597 |
| Files | 20 | 0 | 45 |
| File uploads | 18 | 0 | 40 |
| Sitemaps | 50 | 1 | 51 |
| Syndication | 32 | 0 | 35 |
| Admin views | 41 | 9 | 471 |
| Admin utilities | 6 | 0 | 52 |
| File storage | 41 | 0 | 111 |
| Model admin | 70 | 0 | 187 |
| Admin checks | 10 | 0 | 58 |
| Admin registration | 11 | 0 | 19 |
| Flat pages | 54 | 0 | 54 |
| Redirects | 10 | 0 | 10 |
| Middleware | 97 | 0 | 106 |
| Validators | 13 | 2 | 15 |
| Cache | 102 | 1 | 200 |
| System checks | 63 | 3 | 205 |
| Sessions | 51 | 5 | 126 |
| Authentication | 253 | 21 | 687 |
| Messages | 26 | 6 | 62 |
| URL patterns | 25 | 0 | 40 |
| Conditional responses | 24 | 0 | 24 |
| Pagination | 21 | 2 | 23 |
| Schema | 91 | 0 | 220 |
| Signing | 14 | 3 | 19 |
| Signed cookies | 9 | 1 | 12 |

Of the 6,284 methods, 1,731 come from nine generators for templates, form fields, input formats, widgets, conditional requests, HTTP utilities, migration graphs, operation detection and optimization. The generator-specific [template audit](../compatibility/reports/template-audit.csv) identifies 31 further methods with unsupported fixtures or assertions and 182 outside the selected groups. The audit covers the generator alone. Handwritten tests also cover some of those methods. The [upstream manifest](../compatibility/reports/django-ports.json) identifies 161 source methods run via a concrete subclass. Running one backend does not verify every backend. Separate application comparisons, browser checks, property trials and a second run under AddressSanitizer do not increase the method count.

## Reproduce the review

Follow the [compatibility instructions](../compatibility/README.md#run-the-named-blood-ports) to rebuild the evidence. Run these commands from the project root to inspect the existing reports.

```sh
python3 scripts/port_report.py
python3 scripts/port_report.py --area conditional_processing --require-complete
python3 scripts/port_report.py --area forms_tests
python3 scripts/port_report.py --require-complete
```

The last command intentionally exits unsuccessfully while any definition is unresolved. The report checker compares source fingerprints, inventory lengths and hashes, individual labels, file locations, statuses and summary counts. It cannot substitute for executing the native binaries. The release packaging script checks this consistency but allows incomplete development archives.

## Remaining work in priority order

1. **Database and migrations.** The migrations area has 618 unresolved definitions. The queries area has 423. Extend schema evolution, historical state, relation loading, inheritance, expression support, multi-database routing and backend-specific behavior. Test rollback, data preservation and failure modes on each supported database.
2. **Forms, templates and admin.** The forms area has 82 unresolved methods. The admin views area has 430. Extend model formset persistence to many-to-many relations and additional backends. Expand widgets, loaders, translation and timezone behavior, action handling, inlines and admin history retention. Reuse browser and database comparisons where output crosses several APIs.
3. **Authentication and web behavior.** The authentication area has 434 unresolved methods. Expand authentication backends, recovery for custom user models, session storage, streaming, async behavior, validators and authorization tests. Include failure cases and review security boundaries independently.
4. **Remaining packages and test applicability.** Review each unassigned source method, including the PostgreSQL, GIS, localization, utility and backend suites. For Python-specific mechanics, state which public invariant can be exercised in Blood. Preserve distinct records for genuinely inapplicable tests, unsupported features and incomplete ports. The current strict checker gives no automatic exemptions.
5. **Operational evidence.** Qualify the target platform, storage and failover arrangements with its operators. The [operating guide](operations.md) separates reproducible local checks from deployment-dependent work. Passing the test inventory alone cannot establish production readiness.
