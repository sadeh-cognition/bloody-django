# What the Django comparison establishes

This is a development build. Keep the release decision separate from the number of named test ports. The [coverage table](coverage.md) describes the product surface and the [combined list](../compatibility/reports/combined-outstanding.csv) identifies every outstanding reference method.

## How to read the counts

* The denominator is 16,802 distinct test method definitions in Django 5.2.20. A method inherited by several classes counts once. A named port maps one of these definitions to Blood source.
* The [supplemental Django replay](reference-replay.md) identifies methods that require extra tools. The SQLite reference suite includes successful Python executions even where the Blood method is pending. A passing Python test alone gives no Blood credit.
* The PostgreSQL runner verifies additional methods on both supported major versions. Only the PostgreSQL-only names that pass the two native modes and their Python comparisons are deducted from the core backlog. The two database versions do not multiply the count. The [legacy profile](postgres-lifecycle.md) adds two cases executed with psycopg2 in a separate environment. Their original psycopg 3 inventories retain the skips.
* The [GIS runner](gis.md) loads the pinned original modules with GDAL and GEOS present. Adapter credit requires the complete native workspace in both modes. Inherited methods exercise both storage strategies but contribute only one definition.
* The [GNU gettext runner](gettext.md) replays the original command and catalog tests with the missing tools installed. These 88 methods were skipped in the two original inventories. Only a paired run with both native modes can close them.
* The [admin documentation replay](admin-docs.md) checks all 64 executions including inherited tests for 49 method definitions. A documentation method needs its original execution, a reviewed test location and both core native modes. The core status stays partial because the database inventories skipped those cases. The combined report counts each paired method once.
* The [SMTP runner](smtp.md) compares the unmodified Django tests with an isolated Blood build containing the production framework sources and the optional transport. A second comparison sends the same messages from each client to a local receiver. It contributes no extra method credit.
* The [command-line replay](python-boundaries.md) pairs four color tests and three Oracle client argument tests on Python 3.14.2 and a durations parser test on Python 3.11.14. It requires both core native modes. The separate [Oracle comparison](oracle.md) exercises the OCI driver, SQL, metadata and spatial operations on a disposable XE server.
* Additional profiles verify four [older SQLite](sqlite-reference.md) cases and two [GDAL input restrictions](../gdal39/README.md). The [Windows paths](windows-paths.md) comparison validates a separate Windows CPython run and tests lexical path handling on Linux.
* The [additional MySQL and MariaDB runs](database-versions.md) use private server packages and sockets. They verify two unsupported-query paths and six spatial methods.
* The [PostGIS suite](postgis.md) runs 51 methods with the PostGIS and raster extensions in an isolated PostgreSQL 17 image. Neither the base PostgreSQL matrix nor the SQLite GIS suite receives duplicate credit for them.
* The [browser comparisons](changelist.md), [Redis cases](../redis/README.md), [Memcached cases](../memcached/README.md) and [MariaDB cases](mariadb.md) run in separate workspaces with real local services. The MariaDB baseline includes two time zone methods absent from both earlier database runs. Tests that Django skips on MariaDB receive no credit from that runner.
* The [decorated class replay](zone-rendering.md) directly constructs 31 Django cases missed by ordinary discovery. It preserves those original inventory statuses. For 12 form methods the same Blood source must succeed in both the core and the optional package. The [file change monitor](watchman.md) runs its tests against a private process.
* The [optional comparisons](optional-ports.md) replay inherited and direct tests under pinned dependencies. Each extension uses its own native workspace and checks the exact set of declared tests in both modes. The [discovery review](../compatibility/reports/discovery.csv) shows nested definitions, test runner fixtures, class decorators and expected failures that need separate inspection.
* The [replacement audit](../compatibility/reports/replacement-status.csv) starts from five historical lists of tests flagged for review. Those findings overlap the combined backlog. The audit cannot detect every weak assertion in other files. Review each new port against its upstream fixture, action, result and side effects.
* The [current repeated-body audit](../compatibility/reports/repeated-bodies.csv) identifies identical checks among credited methods. The strict gate also checks this review queue.
* The raw native count also includes internal regressions. Use the paired evidence to evaluate a port. A passing suite is insufficient evidence of total compatibility.

## Key rotation

The previous [secret key helper](../framework/web_http_services_ext.blood) used a fixed seed. If an external application used it, replace those keys, invalidate dependent tokens and sessions, and remove the old value from any accepted fallback list. The current function draws fresh bytes from `std.sys.Random`, discards bytes outside a multiple of the alphabet size and propagates `std.os.Errno`. Callers must provide the host service and handle failure. This repository cannot identify or update external deployments.

## Scope of the adaptations

The [Python runtime guide](python-boundaries.md) describes the outstanding frame-inspection methods, diagnostic registration, archive handling and serialization limits. See [database session lifetimes](postgres-lifecycle.md) for explicit PostgreSQL resource ownership and warning attribution.

| Area | Behavior checked | Limit that still matters |
| --- | --- | --- |
| [Mail](mail.md) | Scoped local sessions, iterator delivery, MIME encodings, visible headers and envelope validation | Standard MIME defaults are checked through a shared Blood encoder. This does not reproduce Python global state. The [optional SMTP build](smtp.md) supports a local IPv4 relay and experimental implicit TLS. External delivery requires a separate application transport. |
| [File storage](../framework/files_posix.blood) | POSIX permissions, overwrite behavior, [upload cleanup](../framework/files_request.blood), interruption and request closure | Opt-in Linux implementation for application-owned paths. The per-store mask is explicit. Multipart POST buffers are bounded. |
| [Generic relations](../framework/generic_content_forms.blood) | Concrete and proxy targets, [tags](../framework/generic_content_tags.blood), asynchronous removal and initial counts | The inline formsets create new rows. Single-owner prefetch and typed proxy hooks are covered. Use the typed target APIs when proxy types share a model. |
| [Command output](../framework/management_stream.blood) | Explicit flush, failed sinks and check output ordering | Application handlers use typed sinks. Automatic Python destructor behavior and host terminal buffering are unverified. |
| [Test server](../framework/management_testserver.blood) | Database construction, loading and server options through a test host | The host supplies the database and development server. Test-server dispatch never demonstrates production network behavior. |
| [Fixture commands](../framework/fixture_loader.blood) | SQLite rollback, exclusion, natural keys, search paths, [exports](../framework/fixture_export.blood), progress and corrupt archives | Use trusted fixture roots. [Archive input](fixture-formats.md) supports bounded gzip, single-member ZIP, bzip2, XZ and legacy LZMA data. Command and application fixtures have explicit model metadata. |
| [Serializers](../framework/serializer_graph.blood) | Deferred natural keys, dependencies, forward references, round trips and missing format diagnostics | Deferred resolution is opt-in. The [XML reader](../framework/serializer_xml.blood) covers a canonical subset. Arbitrary XML, external libraries and Python object reconstruction are outside this comparison. |
| [Queries](../framework/orm_query_recipe.blood) | Ordering, unique text keys, persisted files and query reconstruction | The application provides trusted typed recipes. A JSON round trip cannot read Python pickle data. |
| [Identity sessions](../framework/auth_policy_sessions.blood) | Backend selection, credential-bound session rotation, UUIDs and fallback credentials | The extended backend is opt-in. Keep inactive user access disabled unless the application explicitly supports it. |
| [Admin selections](../framework/admin_to_field.blood) | Validating foreign-key result fields and [resolving primary keys](../framework/admin_primary_suggestions.blood) | Register trusted SQLite tables and model metadata. Query counts and general model introspection remain separate. |
| [ASGI file delivery](../framework/view_dispatch_asgi.blood) | File frames, offsets and response data | The pull interface and [concurrent transport](../framework/asgi_connection.blood) cover disconnects, backpressure and handler thread identity. The application supplies the transport. Python ASGI compatibility remains unverified. |
| [Model values](../framework/model_promises.blood) | Deferred field evaluation, typed conversion, [choices](../framework/model_declared_choices.blood) and [time-zone lookups](../framework/model_temporal_path_tests.blood) | Providers are explicit typed callbacks. Python string proxies and user-defined coercion methods need application-level adaptations. |
| [File fields](../framework/stored_file_fields.blood) | Owned files, row binding, form edits, storage cleanup and [temporary uploads](../framework/temporary_upload.blood) | The caller closes each temporary upload explicitly. Transfers copy the content, persist the row and then remove the source. A failed unlink may leave a file for cleanup. Keep upload directories private. |
| [File timestamps](../framework/file_timestamps.blood) | Access, modification and change times on disk and independent [in-memory clocks](../framework/memory_file_store.blood) | Disk access time needs GNU `/usr/bin/stat` on Linux. On Unix the creation API reports metadata change time. Memory storage uses explicit saves, an 8 MiB default byte budget and at most 16,384 entries. |
| [Callable file storage](../framework/file_storage_factories.blood) | Field binding and factory replay after a change of default storage | Factories are registered by trusted code. The callable-class check uses a named constructor. Arbitrary Python classes and captured closures cannot be loaded from migration text. |
| [Model validation](../framework/model_validation_plan.blood) | Non-field errors, nullable scalar fields, foreign keys and limits on choices | Requires an explicit validation plan. SQLite relational validation supports positive integer IDs and unique text fields. |
| [Static dispatch](../framework/static_publish_debug.blood) | An HTTP scope can request a static file. Other scopes retain their path when handed to the application. | Development handler only. The callback represents an application response. Streaming WebSocket frames are outside this adapter. |
| [Test mail](../framework/test_email_command.blood) | Individual and group recipients, subjects, MIME preparation and empty command arguments | The caller supplies host and time. The command delivers to a local outbox. |
| [Database routing](../framework/routing_session.blood) | Two live SQLite connections, per-alias reads, writes and relationship handling | Only default and other are supported by this interface. It cannot provide a distributed transaction. |
| [Formsets](../framework/forms_review_inline.blood) | UUID draft handling, changed rows, stale deletes and file persistence | UUID drafts are for validation. Opt-in stale deletion checks the whole table. Six renderer, warning or Python initialization cases are pending. |
| [Migration operations](../framework/migration_review_computed.blood) | Generated columns, join tables, state tracking, conflict handling and [command previews](../framework/migration_review_commands.blood) | The SQLite implementation covers sums, concatenation and integer joins. A UUID primary-key replacement is pending. Updating migrations requires an unpublished linear tip. |
| [Admin](admin-inline-panels.md) | SQLite-backed staff permissions, typed form selection, read-only rendering, [choice lists and deletion previews](admin-inline-choices.md) | The panel API requires explicit registration. It does not install arbitrary change handlers, inherited model writes or protected inline POST validation. |
| [Keyed inlines](admin-keyed-inlines.md) | Creating, updating and resaving SQLite child rows, inherited keys, shared parents, uploaded files and rollback | Active staff superusers only. Use private storage. Reconcile orphaned files after failures. Deletion and row-level callbacks remain separate. |
| [List queries](admin-query-views.md) | Search results, custom keys, query counts, autocomplete and projected rows | The query view requires a staff superuser. Register the SQLite schema and supply the Select2 assets in the host app. |
| [GNU gettext](gettext.md) | Extraction and compilation, template conversion, missing settings, catalog updates, charset errors and language selection | The separate command package requires trusted project roots, GNU programs and explicit settings. The command does not evaluate Python code. |
| [Admin documentation](admin-docs.md) | URL resolution, access control, model, template and view metadata, warnings and selected reStructuredText constructs | Application-supplied metadata and snapshots replace Python object discovery. The renderer supports a subset of Docutils. |
| [Admin handlers](admin-handlers.md) | Public shortcuts, staff routes, form assets, user and group edits, deletion and related saves | Opt-in SQLite handlers. The account editor requires a staff superuser. Membership and permission choices are read-only. Serve the assets and use the CSRF gateway. |
| [Admin display](../framework/admin_display_dispatch.blood) | Named templates, redirects, prepopulated fields, readonly relationships and visible labels | Opt in at the portal. The application supplies host and CSRF middleware. This renderer has a GET-only account password page. The separate user editor handles password submission. The display layer does not store messages across requests. |
| [Admin listing](../framework/admin_listing_portal.blood) | Edits, date hierarchy, retained query parameters and external text keys | Separate from the read-only browser. String identifiers map to unique keys backed by numeric audit IDs. Inherited read fixtures use SQL views. |
| [Credentials and recovery](../framework/auth_review_credentials.blood) | Backend selection, failure data filtering, validation, account administration and mail rendering | The administrator endpoint requires a superuser and CSRF protection. The local example.com mail preview is a test fixture. Delivery needs a configured application transport. |
| [Common passwords](../framework/auth_review_validators.blood) | Django's unmodified [5.2.20 validation list](../framework/fixtures/common-passwords.txt.gz) under the [Django license](../compatibility/LICENSE.Django) | Configure the explicit path when enabling this validator. Both the Blood test and package check validate the fixture bytes. The sample does not select policies for production applications. |
| [Admin change list](admin-browse.md) | Authenticated SQLite browsing, ordering, filters, computed columns and date hierarchies | Read-only. Date navigation uses bounded UTC epoch data. Row actions need handlers. |
| [GIS](gis.md) | GEOS, OGR, form controls, byte rasters, real SpatiaLite queries, temporary schemas and model snapshots | GIS runs in a separate package. Persistent ORM integration, PostGIS and live browser map controls remain outside this check. |
| [Admin save events](../framework/admin_inline_history.blood) | Inline changes, audit insert failure, callbacks, in-place session rotation and sibling revocation | Events carry typed value snapshots. Python object identity and arbitrary receiver discovery remain separate. |
| [Recovery mail](../framework/auth_recovery_mail.blood) | Rechecks registered contacts and routes delivery failures to typed diagnostics | The preview path is restricted to example domains. International local parts are opt-in and limited to the local outbox. Real delivery policy and provider configuration require application testing. |
| [Model forms](../framework/model_form_dynamic.blood) | Lazy callback evaluation, model choice binding and canonical comparison of array and JSON fields in inline forms | Callbacks use explicit registrations. The native types limit the supported field shapes. |
| [Manager methods](../framework/model_method_dispatch.blood) | The manager proxy selector uses 104 source descriptors and checks 62 selected names. Application-provided methods dispatch through a typed callback. | Checking method selection does not verify each queryset operation. Signature and documentation introspection remain open. |
| [Storage](../framework/files_persistence.blood) | File races, write-through cursors, collision handling and cache restoration | The adapter restores typed JSON snapshots. Python pickle interchange is outside scope. |
| [Migrations](../framework/migration_cycle.blood) | Detecting cyclic changes, deferred field ordering, historical models and SQL preview through the command parser | Supplied typed operations are required. The generated consumer verifies public catalog construction and a rollback preview. |
| [File responses](../framework/http_wsgi_files.blood) | Delegation to a supplied file wrapper, fallback streaming and cleanup on failure | Host services supply the wrapper and resource lifecycle. Python server interoperability needs separate checks. |
| [Migration transitions](../framework/migration_schema_transitions.blood) | SQLite schema changes, dependency order, ledger timestamps and updates from typed migration history | UUID rekeying requires empty tables. CHECK changes require plain historical tables. Pre-migrate hooks require registration. Source discovery does not import Python modules or execute bytecode. |
| [Admin history](../framework/admin_local_history.blood) | Localized date inputs, translated log details, proxy model links and inline add, change and delete details | Aliases share the base model's permissions. Enable `include_inline_history` only if all readers of the parent's history can see those inline labels. Use application translations for other languages. |
| [Deletion trees](../framework/admin_nested.blood) | Sibling batching, unrelated roots, cycles, inherited accessors and ignored relations | The collector needs explicit relationships and preloaded roots. Each collection is bounded to 500 objects and 64 levels. The separate deletion planner rechecks permissions on write. |
| [Migration export](migration-source.md) | Generated, optimized and squashed migration modules | The input is a typed history for one application. Data callbacks require a manual port. |
| [Superuser command](auth-superuser-command.md) | Field validation, environment options and controlled prompts | A registered user model and typed input/output provider are required. |
| [Application startup](../framework/app_startup.blood) | Initialization warnings and reads or writes on two aliases, including PostgreSQL procedures | The host invokes typed callbacks. Arbitrary Python module imports are outside the loader. |
| [Management commands](../framework/management_launch.blood) | File-based settings, argument precedence, app lookup, stream selection, system checks | Applications must be registered. The [local template generator](../framework/project_templates.blood) writes Blood sources. It accepts a bounded local tree and ASCII identifiers. It does not fetch or unpack remote project archives. |
| [Live HTTP test support](../framework/live_test_server.blood) | Bounded loopback requests, repeated requests on a connection, HEAD and streaming response headers | The test client scripts both ends of a connection. The callback runs in the caller's transaction. Nested requests on independent server threads need separate coverage. |
| [PostgreSQL](postgres-columns.md) | Column changes, constraints, transaction rollback, locking from independent connections and query results | Column edits use explicit typed plans. They cannot infer migration graphs. Custom tablespace syntax was checked separately from live DDL using the default tablespace. |
| [Connection adapter](../postgres/pg_backend_review_cursor.blood) | Physical session state, role and timezone selection, procedure calls and cursor use | The text cursor binds up to four text arguments. Connection cleanup is deterministic. Python garbage collection and implicit caller-frame discovery remain distinct. |
| [Test runner](../framework/runner_discovery.blood) | Registered suites, tags, process allocation, result reporting, ordering, query counts and rollback | Test discovery uses explicit registrations. Remote event transport uses typed data. Python pickle and interpreter-specific stack visibility remain separate cases. |

## Async cache investigation

An earlier AddressSanitizer run at [1fab34e](https://github.com/sadeh-cognition/bloody-django/commit/1fab34e) reported a 112-byte leak during `cache.tests_async.AsyncDummyCacheTests.test_aget_many`. The next 21 uncached replays of the 22-test async suite passed, as did later full sanitizer runs. At [bbcf7bf](https://github.com/sadeh-cognition/bloody-django/commit/bbcf7bf) all 22 focused tests passed separately under AddressSanitizer, UndefinedBehaviorSanitizer and ThreadSanitizer. The framework tests passed again, but the leak recurred in a standalone Blood program. Treat this as an unresolved runtime issue.

The [worker pool diagnostic](../scripts/check_blood_pool.py) builds two dependency-free executables in separate packages. Each process forks and joins three integer calculations, checks the answers and exits. The only source difference is the selected task scheduler. Run this from the repository root on Linux with Clang's sanitizer support and GNU binutils, using a fresh output directory.

~~~sh
python3 scripts/check_blood_pool.py /tmp/briar-pool-check --jobs 10 --attempts 12000
~~~

| Compiler | Threaded pool | Deterministic scheduler |
| --- | ---: | ---: |
| 0.0.26, 9278c48e | 4 reports in 12,000 runs | 0 in 12,000 |
| [0.0.30](https://github.com/anomalyco/blood/releases/tag/v0.0.30), b47e811c | 6 reports in 12,000 runs | 0 in 12,000 |

A [standalone follow-up](worker-pool.md) on 0.0.26 produced eight reports in 12,000 threaded runs and zero in 12,000 deterministic controls. The process-exit issue remains open.

Every failure reported one 112-byte allocation. The resolved stacks point to `std.rt.pool_rescue_loop` at `std/rt/sync.blood` line 3931 on 0.0.26 and line 4446 on 0.0.30. The rescue thread allocates a `TelemetrySnapshot` there. In the generated `pool` directory, run `blood show std.rt.pool_rescue_loop std.rt.pool_rescue_main std.rt.pool_rescue_free_snap` with the corresponding compiler to inspect allocation and cleanup. The failed cache test had no source symbols. These results isolate a matching failure outside the application. They leave the exact shutdown sequence and the original allocation identity uncertain.

The command exits unsuccessfully if any process fails. Preserve `summary.json`, `attempts.csv`, the two binaries, logs and symbolized stacks. A clean rerun alone cannot rule out the intermittent failure. The experiment measures fresh process exits. It cannot determine memory growth per request in a long-lived service. The deterministic scheduler is an experimental control and does not replace threaded execution in Briar.

From `framework` in a clean checkout, repeat the three focused checks on Linux.

~~~sh
for mode in asan ubsan tsan
do
    BLOOD_NO_VERDICT_CACHE=1 BLOOD_JOBS=3 ASAN_OPTIONS=allow_addr2line=1 \
        blood test --frozen --engine native --"$mode" cache_wave_async_tests.blood --json > "async-$mode.json" || exit 1
done
~~~

## Release decision

Run the [ordinary verification workflow](../scripts/verify.sh) and the [strict combined gate](../scripts/postgres_report.py) against the same checkout.

~~~sh
python3 scripts/postgres_report.py
python3 scripts/postgres_report.py --require-complete
~~~

An incomplete-coverage exit keeps the parity claim open. The deployment checks exercise a specific Linux configuration and sample workload. The remaining production work also includes independent security review, target-environment load and recovery testing, and operational procedures for the selected database and deployment platform.
