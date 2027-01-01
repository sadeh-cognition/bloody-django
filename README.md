# Briar

Briar is an experimental web framework written in Blood. It comes with a local Polls application, a generator for a second app called Notebook and an executable comparison suite against Django 5.2.20 LTS. The application server runs independently of Python. The test tools use Python to run Django, drive both servers and inspect their databases.

**Briar 0.4.0 is for local test data only.** This is an early development release with selected Django behaviors. See [coverage and limitations](docs/coverage.md), [outstanding Django methods across core and adapters](compatibility/reports/combined-outstanding.csv) and [operating notes](docs/operations.md) · [Offline snapshots](docs/snapshots.md) before using it. Existing Python apps and extensions need to be rewritten or integrated separately.

## Inspect the Django comparison

The [open list](compatibility/reports/combined-outstanding.csv) and
[review of credited tests](compatibility/reports/repeated-bodies.csv)
cover separate sets of methods. The [verification guide](docs/verification-scope.md)
explains the evidence and deployment limits. The [replacement audit](docs/placeholder-audit.md)
tracks historical findings and how to inspect shared test bodies.

Run `python3 scripts/review_dashboard.py /tmp/briar-review` from a verified
Git checkout with a new output directory. Open `index.html` there to filter
by Django app, method, source file, adapter or review status. The report
checks the core, PostgreSQL and GIS evidence before exporting. A generated
report can show incomplete coverage. Use
`python3 scripts/postgres_report.py --require-complete` for the strict check.

## Try Polls on this computer

Use a Linux x86-64 shell or WSL from the project directory. A Git checkout requires the [build tools](#build-and-create-an-application) below. The launcher checks the build on every start in Git. The [Linux archive](#package-the-checked-build) includes the tested executable and requires the system libsodium runtime.

On Linux run `bash scripts/demo.sh`. With a Linux distribution configured as your WSL default, use PowerShell.

```powershell
wsl.exe --exec bash scripts/demo.sh
```

Open [the latest polls](http://127.0.0.1:8000/polls/). Choose a question, submit the form without a choice to see validation, then vote. Stop the server with Ctrl+C. Restarting keeps the votes in `~/.local/state/briar/polls.db` unless `XDG_STATE_HOME` overrides that location.

To create an administrator, run the launcher with `--admin` once. It prompts for a new username and a local password. Open [the administration site](http://127.0.0.1:8000/admin/) to manage questions and choices. Subsequent starts can omit the flag.

```powershell
wsl.exe --exec bash scripts/demo.sh --admin
```

The example uses Unix seconds for publication times. Newer published questions appear first. It also exposes [RSS](http://127.0.0.1:8000/polls/rss.xml), [Atom](http://127.0.0.1:8000/polls/atom.xml) and a [sitemap](http://127.0.0.1:8000/sitemap.xml).

## Build and create an application

Run these commands in Linux or WSL from the project root. Use [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26), Clang 18 and Ubuntu's `libsodium23` and `tzdata` packages. The first-party Blood packages are pinned in [package.lock](framework/package.lock). The tiny [libsodium.so](framework/native/libsodium.so) file is a text linker script that locates the system library. Keep it with the source. The system supplies libsodium separately.

```sh
cd framework
blood pkg fetch
blood check --frozen
blood test --frozen
blood build --frozen -o polls
./polls startproject ../journal
cd ../journal
blood test --frozen
blood build --frozen site.main -o site
./site migrate
./site serve
```

Visit [Notebook](http://127.0.0.1:8000/). The generator requires a new directory and creates a standalone workspace. It copies a snapshot of the library into `vendor/briar`. Future changes to the original framework have to be incorporated explicitly. Edit `app/main.blood` to change the model, view or template. The generated app includes a paginated archive and detail views for saved notes. The generated tests exercise a reversible schema change and post through the native test client.

## How to explore the code

| Area | Start here |
| --- | --- |
| Requests, ordered URL patterns, middleware and worker threads | [Web guide](docs/web.md) · [View decorators](docs/decorators.md) · [Language and error views](docs/core-views.md) · [Middleware chain](docs/middleware-chain.md) · [Editing and list views](docs/generic-edit.md) · [Object views](docs/object-views.md) · [Request bodies](docs/web.md#reading-the-request-body) · [CSRF](docs/csrf.md) · [URL reversing](docs/url-reversing.md) · [Responses](docs/responses.md) · [Cookies](docs/http-cookies.md) · [Query encodings](docs/querydict-encoding.md) · [Date archives](docs/archives.md) · [Polls source](framework/polls.blood) |
| Typed model definitions, query building, transactions, SQLite and PostgreSQL | [Database and migrations](docs/database.md) · [Instances and deferred fields](docs/instances.md) · [Schema editor](docs/schema_editor.md) · [Query tools](docs/database_queries.md) · [Lookups](docs/lookups.md) · [Related rows](docs/prefetch.md) · [Conditional SQL](docs/case.md) · [SQLite JSON](docs/db_json.md) · [Constraints](docs/constraints.md) · [Aggregates](docs/aggregates.md) · [Computed columns](docs/annotations.md) · [Query arithmetic](docs/arithmetic.md) · [Date functions](docs/temporal.md) · [Window expressions](docs/window.md) · [Named migrations](docs/migrations.md) · [Bulk writes](docs/bulk.md) |
| Escaping, templates, forms, uploads, static assets, localization and messages | [Rendering guide](docs/templates.md) · [Template backends](docs/template-backends.md) · [Custom tags](docs/custom-tags.md) · [Deferred responses](docs/template-responses.md) · [Static files](docs/staticfiles.md) · [Translation catalogs](docs/catalogs.md) · [Locale formats](docs/locale-formats.md) · [File storage](docs/files.md) · [Private uploads](docs/uploads.md) · [Text and HTML](docs/utilities.md) · [Collections and encoding](docs/utility-collections.md) · [Dates, time zones and numbers](docs/utils.md) |
| Widget validation, pagination and translated formatting | [Form fields](docs/formfields.md) · [Validators](docs/validators.md) · [Typed choices](docs/form-choices.md) · [Model forms](docs/model-forms.md) · [Inline formsets](docs/model-formsets.md) · [Widgets](docs/widgets.md) · [Choices and URLs](docs/choice-utilities.md) · [Form presentation](docs/form-presentation.md) · [Binding](docs/form-binding.md) · [Formsets](docs/formsets.md) · [Rendering formsets](docs/formset-presentation.md) · [Paginator](docs/pagination.md) · [Humanize](docs/humanize.md) |
| Anonymous sessions and notifications after redirects | [Sessions](docs/sessions.md) · [Session tasks](docs/session-tasks.md) · [Messages](docs/messages.md) · [Signing and cookies](docs/signing.md) |
| Management commands and model checks | [Command registry](docs/management.md) · [System checks](docs/system-checks.md) · [Model checks](docs/model_checks.md) · [Historical migrations](docs/migration-state.md) · [Migration commands](docs/migration-commands.md) |
| Related objects, time zones and data exchange | [Joined queries](docs/select_related.md) · [Filtered relations](docs/filtered-relations.md) · [Deletion policies](docs/deletion.md) · [SQLite dates and forms](docs/sqlite-timezones.md) · [JSON fixtures](docs/serializers.md) |
| Application signals and subscriptions | [Signal guide](docs/signals.md) |
| Flat pages and local redirects | [Optional content apps](docs/flatpages.md) |
| Authentication, sessions, groups and generated administration | [Admin widgets](docs/admin-widgets.md) · [Permissions and content types](docs/auth-catalog.md) · [Account forms](docs/auth-forms.md) · [Login and logout](docs/auth-views.md) · [Password recovery](docs/auth-recovery.md) · [View access](docs/auth-access.md) · [Login middleware](docs/auth-middleware.md) · [Permissions](docs/permissions.md) · [Backends](docs/backends.md) · [Generated admin](docs/admin.md) · [Inline editing](docs/admin.md#edit-child-records) · [Bulk actions](docs/admin-actions.md) |
| Admin and authentication extensions | [Mounted read routes](docs/admin-mount.md) · [Configuration checks](docs/admin-model-review.md) · [Bulk actions and popups](docs/admin-action-review.md) · [Trusted remote user](docs/remote-user.md) |
| Caching, email and persistent tasks | [Services](docs/services.md) · [MIME mail](docs/mail.md) · [Local memory cache](docs/cache.md) · [Page and database caches](docs/page-cache.md) |
| Sitemaps, RSS and Atom | [Publishing](docs/publishing.md) · [Sites and feeds](docs/publication.md) · [Site directory](docs/sites.md) |
| In-process requests and redirects | [Native test client](docs/testing.md) · [Client sessions and uploads](docs/client-services.md) |
| Optional GIS utilities | [Measurements, envelopes, coordinate lists, geometry validation and GDAL driver lookup](docs/gis.md) |
| PostgreSQL adapter and verification | [Feature guides, known limits and replay instructions](docs/postgres-ports.md) |
| Native Django test ports | [Test mapping and remaining work](docs/porting.md) · [Source-by-source results](compatibility/reports/port-status.csv) · [SQLite executions by area](compatibility/reports/runtime-areas.csv) · [Replacement audit](docs/placeholder-audit.md) |
| Python reference app and HTTP comparisons | [Test harness](compatibility/README.md) · [Recorded results](docs/reference.md) |

## Run the checks

Use Python 3.12 and [uv](https://docs.astral.sh/uv/) in addition to the build tools. The verification script matches native tests against Django’s pinned test source, runs those originals under Python, tests Blood in release mode and with AddressSanitizer, rebuilds the executable and creates isolated temporary databases.

```sh
bash scripts/verify.sh
```

The combined verification with `--postgres` also runs the [GIS suite](docs/gis.md), which requires `libgdal-dev`, `libgeos-dev` and `binutils` on Ubuntu 24.04. For the additional browser and PostgreSQL checks, install the Playwright browser shown in the [compatibility guide](compatibility/README.md) and have local Docker images for `postgres:16` and `postgres:17`. For the loopback proxy test, make Nginx and OpenSSL available on the command path or set `NGINX` to the Nginx binary. Run `bash scripts/verify.sh --browser --postgres --edge --load` for the complete local checks, including a two-minute read/write test and the [operating checks](docs/operations.md). The [CI workflow](.github/workflows/verify.yml) defines the same checks for a Linux runner.

## Package the checked build

After a successful verification including `--postgres --edge --load`, measure the executable and bundle it with the source, guides, licenses and selected test reports. These commands require Linux or WSL with Python 3.12. Run them from the project root.

```sh
(cd compatibility && UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference" uv run --locked python benchmark.py --requests 150 --report ../docs/benchmark.json)
python3 scripts/package.py
python3 scripts/check_package.py dist/briar-0.4.0-linux-x86_64.tar.gz
```

Extract the archive into a fresh directory and run `bash scripts/demo.sh` from its `briar-0.4.0` folder. Data from a running application is excluded.

The [original proposal](PROPOSAL.md) records the starting assumptions. The coverage document tracks what shipped. [Django's license](compatibility/LICENSE.Django) accompanies the adapted tests and tutorial. [Blood's notices](notices/blood/THIRD-PARTY-NOTICES.md) accompany the compiler runtime.
