# What the Django comparison establishes

This is a development build. Keep the release decision separate from the number of named test ports. The [coverage table](coverage.md) describes the product surface and the [combined list](../compatibility/reports/combined-outstanding.csv) identifies every outstanding reference method.

## How to read the counts

* The denominator is 16,802 distinct test method definitions in Django 5.2.20. A method inherited by several classes counts once. A named port maps one of these definitions to Blood source.
* The SQLite reference suite includes successful Python executions even where the Blood method is pending. A passing Python test alone gives no Blood credit.
* The PostgreSQL runner verifies additional methods on both supported major versions. Only the PostgreSQL-only names that pass the two native modes and their Python comparisons are deducted from the core backlog. The two database versions do not multiply the count.
* The [GIS runner](gis.md) loads the pinned original modules with GDAL and GEOS present. Adapter credit requires the complete native workspace in both modes. Inherited methods exercise both storage strategies but contribute only one definition.
* The [replacement audit](../compatibility/reports/replacement-status.csv) starts from three historical lists of weak tests. Those findings overlap the combined backlog. The audit cannot detect every weak assertion in other files. Review each new port against its upstream fixture, action, result and side effects.
* The [current repeated-body audit](../compatibility/reports/repeated-bodies.csv) identifies identical checks among credited methods. The strict gate also checks this review queue.
* The raw native count also includes internal regressions. Use the paired evidence to evaluate a port. A passing suite is insufficient evidence of total compatibility.

## Scope of the adaptations

| Area | Behavior checked | Limit that still matters |
| --- | --- | --- |
| [Model values](../framework/model_promises.blood) | Deferred field evaluation, typed conversion, [choices](../framework/model_declared_choices.blood) and [time-zone lookups](../framework/model_temporal_path_tests.blood) | Providers are explicit typed callbacks. Python string proxies and user-defined coercion methods need application-level adaptations. |
| [File fields](../framework/stored_file_fields.blood) | Owned files, row binding, form edits, storage cleanup and [temporary uploads](../framework/temporary_upload.blood) | The caller closes each temporary upload explicitly. Transfers copy the content, persist the row and then remove the source. A failed unlink may leave a file for cleanup. Keep upload directories private. |
| [Test mail](../framework/test_email_command.blood) | Individual and group recipients, subjects, MIME preparation and empty command arguments | The caller supplies host and time. The command delivers to a local outbox. |
| [Database routing](../framework/routing_session.blood) | Two live SQLite connections, per-alias reads, writes and relationship handling | Only default and other are supported by this interface. It cannot provide a distributed transaction. |
| [Formsets](../framework/forms_review_inline.blood) | UUID draft handling, changed rows, stale deletes and file persistence | UUID drafts are for validation. Opt-in stale deletion checks the whole table. Six renderer, warning or Python initialization cases are pending. |
| [Migration operations](../framework/migration_review_computed.blood) | Generated columns, join tables, state tracking, conflict handling and [command previews](../framework/migration_review_commands.blood) | The SQLite implementation covers sums, concatenation and integer joins. A UUID primary-key replacement is pending. Updating migrations requires an unpublished linear tip. |
| [Admin](admin-inline-panels.md) | SQLite-backed staff permissions, typed form selection, read-only rendering, [choice lists and deletion previews](admin-inline-choices.md) | The panel API requires explicit registration. It does not install arbitrary change handlers, inherited model writes or protected inline POST validation. |
| [Admin change list](admin-browse.md) | Authenticated SQLite browsing, ordering, filters, computed columns and date hierarchies | Read-only. Date navigation uses bounded UTC epoch data. Row actions need handlers. |
| [GIS](gis.md) | GEOS, OGR, form controls and byte rasters | The adapter runs independently of the web service. Database-backed spatial models, migrations and browser map behavior still need verification. |
| [Migration export](migration-source.md) | Generated, optimized and squashed migration modules | The input is a typed history for one application. Data callbacks require a manual port. |
| [Superuser command](auth-superuser-command.md) | Field validation, environment options and controlled prompts | A registered user model and typed input/output provider are required. |
| [Application startup](../framework/app_startup.blood) | Initialization warnings and reads or writes on two aliases, including PostgreSQL procedures | The host invokes typed callbacks. Arbitrary Python module imports are outside the loader. |
| [Management commands](../framework/management_launch.blood) | File-based settings, argument precedence, app lookup, stream selection, system checks | Applications must be registered. The [local template generator](../framework/project_templates.blood) writes Blood sources. It accepts a bounded local tree and ASCII identifiers. It does not fetch or unpack remote project archives. |
| [Live HTTP test support](../framework/live_test_server.blood) | Bounded loopback requests, repeated requests on a connection, HEAD and streaming response headers | The test client scripts both ends of a connection. The callback runs in the caller's transaction. Nested requests on independent server threads need separate coverage. |
| [PostgreSQL](postgres-columns.md) | Column changes, constraints, transaction rollback, locking from independent connections and query results | Column edits use explicit typed plans. They cannot infer migration graphs. Custom tablespace syntax was checked separately from live DDL using the default tablespace. |
| [Connection adapter](../postgres/pg_backend_review_cursor.blood) | Physical session state, role and timezone selection, procedure calls and cursor use | The text cursor binds up to four text arguments. Connection cleanup is deterministic. Python garbage collection and implicit caller-frame discovery remain distinct. |
| [Test runner](../framework/runner_discovery.blood) | Registered suites, labels, result reporting, ordering, query counts and rollback | Test discovery uses explicit registrations. Remote event transport uses typed data. Python pickle and interpreter-specific stack visibility remain separate cases. |

## Release decision

Run the [ordinary verification workflow](../scripts/verify.sh) and the [strict combined gate](../scripts/postgres_report.py) against the same checkout.

~~~sh
python3 scripts/postgres_report.py
python3 scripts/postgres_report.py --require-complete
~~~

An incomplete-coverage exit keeps the parity claim open. The deployment checks exercise a specific Linux configuration and sample workload. The remaining production work also includes independent security review, target-environment load and recovery testing, and operational procedures for the selected database and deployment platform.
