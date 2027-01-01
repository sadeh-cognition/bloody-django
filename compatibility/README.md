# Compatibility checks

Briar's runtime is Blood. Python lives in this directory to provide a Django reference, drive HTTP clients and inspect the resulting databases. All commands below run from `compatibility/` on Linux or WSL with [uv](https://docs.astral.sh/uv/). Build the project's `framework/polls` executable first, or pass `--blood /path/to/polls`.

## Run the checks

Use the uv-managed CPython version in [.python-version](.python-version) to reproduce the reference results. The Linux x86-64 build used here provides SQLite 3.53.1. On SQLite versions before 3.47, Django skips the JSON path test for keys containing double quotes. The named-port check treats a skipped method as a failed verification. To see the runtime versions, run `uv run --locked python -c 'import sqlite3, sys; print(sys.version, sqlite3.sqlite_version)'`.

```sh
# Optional on WSL. Keep the environment on Linux storage for faster imports.
export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference"

uv run --locked python check.py --report reports/comparison.json
```

The command runs four suites. A failure in any suite causes a nonzero exit status. The JSON report covers the HTTP comparison. The other suites write results alongside it as `comparison.querydict.json`, `comparison.admin.json` and `comparison.contracts.json`. Each database is temporary and independent. No personal credentials, existing server or database are needed.

For release verification, use `bash scripts/verify.sh` from the project root. It requests zero workers and eight simultaneous votes for the standard run, then four workers and sixteen simultaneous votes for the pooled run. Both HTTP reports record the configured worker count, vote concurrency and executable SHA-256. A successful `check.py` run also records the framework source digest and the SHA-256 of each sibling report in `comparison.json`. Running `compare.py` alone cannot assemble this full set. [The packaging checks](../scripts/package.py) reject mismatched profiles and stale files. Run `python3 ../scripts/check_comparisons.py` from this directory to test the checks against isolated modified copies. Digests catch accidental mismatches. They cannot establish how an executable was built or authenticate a report's author.

| Suite | Coverage |
| --- | --- |
| [QueryDict](querydict.py) | Compare [38 saved cases](fixtures/querydict.json) with Django and Blood. Check ordered pairs, keys, lists and final values. Includes duplicates, empty values, malformed percent escapes and invalid UTF-8. |
| [Polls](compare.py) | Compare both applications with explicit expectations and with each other over loopback HTTP. Check rendered links and controls, publication order, escaping, redirects, CSRF, headers, validation, atomic votes, persisted rows, restart, schema upgrade, rollback and reapplication. |
| [Admin](admin_checks.py) | Exercise the Blood admin independently. Verify anonymous and nonstaff denials, view-only and administrator permissions, login, session cookies, CSRF, generated forms, related choices, create/read/update/delete, migration, logout, expiration and cleanup. Test accounts and random passwords are discarded with the database. |
| [Generated tests](contracts.py) | Evaluate 71 form inputs, 36 formsets, 50 pagination cases, 39 templates and 40 route lookups or reversals in Django. Generate matching native Blood assertions and run them against a temporary copy of the framework source. |

The Polls client extracts each app's CSRF cookie and hidden token separately. It compares semantic results, allowing different styling and token values. Independent servers read distinct SQLite files. The harness stops each server before using Python's SQLite library to inspect every Polls row and run `PRAGMA integrity_check`. Eight simultaneous submissions vote for the same choice by default.

```sh
uv run --locked python compare.py --concurrency 16 --report reports/parallel.json
uv run --locked python admin_checks.py
uv run --locked python querydict.py
uv run --locked python contracts.py --report reports/contracts.json
```

The generated tests require the Blood compiler and the framework's locked dependencies on the local machine. They use `blood test --frozen` and verify that the runner selected every case. The report includes the generated assertions. For another checkout, pass both `--blood` for the executable and `--framework` for the source directory to `check.py`.

To test the harness before building Blood, run `uv run --locked python check.py --self-test`. This validates the fixtures against Django, then runs the Polls checks against two Django instances. It skips admin and generated tests and makes no claim about Blood.

## Run the named Blood ports

Run these commands from `compatibility` using the pinned environment. The first checks that all upstream methods have exactly one test or marker and that the Python selection still matches the SQLite baseline. It requires no compiler. Put Blood on the path for the native verification.

```sh
python3 port_status.py --check-index
uv run --locked python upstream.py --ports
uv run --locked python port_status.py
python3 ../scripts/port_report.py --csv reports/port-areas.csv
```

[The upstream runner](upstream.py) verifies the Django source archive, license and version. Pass `--archive /path/to/django.tar.gz` for a local copy with the exact digest from `uv.lock`. It regenerates the source inventory and checked-in native assertions using generators for [templates](port_templates.py), [fields](port_forms.py), [widgets](port_widgets.py), [input formats](port_input_formats.py), [conditional requests](port_conditions.py), [HTTP utilities](port_http.py), [migration graphs](port_graph.py), [operation detection](port_autodetector.py) and [migration optimization](port_optimizer.py). The optimizer generator captures the operations and expected reductions supplied by the Django tests before any optimizer runs. The operation detector generator runs the selected Django assertions and records the model states and complete expected operation sequences for each app. Its native tests run independently of Python. It then runs each `django` method and each original tracked by a `// pending` marker using Django's own runner, mapping inherited methods to a concrete test class. A skip, unexpected count, failure or changed generator output fails the check. The [manifest](reports/django-ports.json) records the source fingerprint and any concrete test substitutions.

[The native runner](port_status.py) launches a fresh release build with 100 property trials and a separate AddressSanitizer run. It verifies individual verdicts and selection, rejects skipped, failed or refused tests, and joins the results to the source inventory. `django` labels identify translated behavior. A `related` label records a partial adaptation. Review markers never execute in Blood. A `// pending` marker records a Python rerun only. A `// pending-related` marker excludes the method from both runs. Both remain unreviewed with blank native verdicts. A source scan rejects several empty or self-fulfilling assertions under either executable label. Passing this check does not establish semantic equivalence. See [the port review](../docs/porting.md) for limitations.

The [area report](reports/port-areas.csv) summarizes the [method report](reports/port-status.csv). To check existing reports without another build, run `python3 ../scripts/port_report.py --require-complete`. It fails while any definition is unresolved. Use `--area pagination` to inspect one area. Run `uv run --locked python port_status.py --require-complete` to rebuild both native configurations and enforce the same rule for the core suite.

The [PostgreSQL adapter](../docs/postgres-ports.md) can cover a subset of the core review markers. Run `python3 ../scripts/postgres_report.py --require-complete` to check the [combined list](reports/combined-outstanding.csv) against the current source, core suite and both adapter reports. This stricter completion target remains open.

## Map the full SQLite run to source methods

From `compatibility`, run the pinned Python suite with Django's SQLite settings and four processes. The [result collector](runtime_sqlite.py) records the concrete test class and the first class in its inheritance chain that defines the method. It saves results only after a successful run. The ordinary `--full` command still uses the stock result class.

```sh
uv run --locked python upstream.py --runtime-inventory reports/django-runtime.csv
python3 ../scripts/runtime_report.py --csv reports/runtime-areas.csv
python3 ../scripts/runtime_report.py --check
python3 ../scripts/runtime_report.py --area queries --missing
python3 ../scripts/test_runtime_report.py
```

The [execution records](reports/django-runtime.csv) count concrete Python test cases. The [summary](reports/runtime-areas.csv) counts each matched definition once, even if several subclasses exercised it. A pass in any class takes precedence over an expected failure or a skip in another class. An expected failure takes precedence over a skip. Class setup skips, generated names and methods outside the static inventory can remain unmatched. A missing observation may also reflect backend or platform selection.

Use `--missing` to print the source method, current status, an example passing Python test label and a link to the original test. This view helps find reproducible cases to port. Every static source definition still participates in the strict audit.

## Compare SQLite and PostgreSQL test discovery

The default report uses SQLite. To include the PostgreSQL 16 and 17 reference runs, use these commands from the repository root.

```sh
python3 scripts/runtime_report.py --with-postgres
python3 scripts/runtime_report.py --with-postgres --additional-only --missing
```

The two PostgreSQL files were byte-identical. Their sorted runtime labels and defining methods matched SQLite. The repository stores just the [1,033 changed outcomes](reports/postgres-changes.csv) alongside the full SQLite inventory. The report reconstructs the original PostgreSQL CSV and checks the SHA-256 recorded after both runs. The `--check` option verifies both full-file digests and the SQLite area summary. For a new Django version, rerun all three inventories and review labels, changed outcomes and digests before updating the recorded files.

Run the following from the repository root with a local Docker image for PostgreSQL 17. The optional [PostgreSQL runner](../postgres/test_pg.py) starts a separate container on loopback with a temporary database volume capped at 1,536 MiB. It runs the full Django reference suite in four processes and the native adapter tests. For the shorter, targeted comparison, omit `--runtime-inventory` and use `--upstream` instead.

```sh
mkdir -p dist
python3 postgres/test_pg.py --version 17 --runtime-inventory dist/django-5.2.20-postgres17.csv
python3 scripts/runtime_report.py --runtime dist/django-5.2.20-postgres17.csv
python3 scripts/runtime_report.py --additional-runtime dist/django-5.2.20-postgres17.csv --missing > dist/outstanding-both.tsv
```

The first report uses only the supplied file. The second includes the pinned SQLite results, with one entry per source definition that passed on at least one backend and still needs a port. Add `--additional-only` to the last command to see definitions with a passing example only in the extra files. Use the same command with two `--additional-runtime` arguments to include PostgreSQL 16 as well as 17. Backend results never promote a partial adaptation to a full port. A Python test passing on PostgreSQL provides no evidence that the Blood PostgreSQL adapter implements that behavior.

## Optional browser check

[The browser test](browser_smoke.py) runs Chromium headlessly using the optional Playwright dependency. It creates a temporary database and editor account with a random password, then opens a disposable browser profile. It follows page links, submits the voting form, creates and edits a question through the generated admin, signs out and verifies that the protected list requires login again. It checks the public page for the edited text.

Use the following commands for a dedicated browser cache. Installing Chromium is a one-time step per browser version. On a host with Chromium already installed, omit the install step and pass `--chromium /path/to/chromium` to the Python script.

```sh
export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/browser"
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/briar/playwright"
uv run --locked --extra browser playwright install --only-shell chromium
uv run --locked --extra browser python browser_smoke.py
```

## Source and upgrades

[The upstream test runner](https://docs.djangoproject.com/en/5.2/internals/contributing/writing-code/unit-tests/) exercises Django's own Python implementation. Run it independently or add `--upstream` to `check.py` for the sample. The upstream script downloads the exact source archive listed in [uv.lock](uv.lock), verifies its SHA-256 digest and license, and extracts it into a temporary directory. To work offline, pass `--archive /path/to/django-5.2.20.tar.gz` with dependencies already installed.

```sh
uv run --locked python upstream.py
uv run --locked python upstream.py httpwrappers.tests.QueryDictTests.test_multiple_keys
uv run --locked python upstream.py --full
```

The default sample covers URL patterns, template escaping, HTTP wrappers, integer form fields, basic model operations, transactions and migration operations. The full command runs the available Python tests with SQLite. Optional packages, browser tests and additional backends require their own configurations. Upstream JavaScript tests are separate.

See the archived [reference results](../docs/reference.md) for the distinction between upstream counts and the checks run against Blood.

When updating Django, change [pyproject.toml](pyproject.toml), run `uv lock`, review the upstream release notes and license, then run `querydict.py --self-test`. Regenerate expected data with `uv run --locked python querydict.py --update` only after reviewing changes. Commit the reviewed lockfile and fixture together.

The [reference app](polls/) adapts Django's [Polls tutorial](https://docs.djangoproject.com/en/5.2/intro/tutorial04/) and [publication checks](https://docs.djangoproject.com/en/5.2/intro/tutorial05/). Query cases include [Django's repeated-key regression](https://github.com/django/django/blob/5.2.20/tests/httpwrappers/tests.py#L186-L199). For adapted code and tests see [Django's BSD license](LICENSE.Django).

## Local performance check

```sh
uv run --locked python benchmark.py --requests 100 --workers 4 --rounds 2 --report reports/timing.json
```

Each round measures a published list, an individual question with a form, and a CSRF-protected vote. The script reverses app order between rounds, opens one HTTP connection per request and excludes warm-up traffic from timing. It checks status codes, key content, redirect destinations and the final number of votes including warm-ups. Reports include throughput, median latency, p95 and p99 latency. Timing covers the local client, HTTP server and database together. Django uses a threaded Python WSGI server for this test. Use the results for local regression tracking only, since the two server stacks differ and machine load varies.

## Find more Django cases

```sh
uv run --locked python upstream.py --inventory reports/django-tests.csv
```

The [source inventory](reports/django-tests.csv) lists 16,802 Python test methods and generated cases in 818 files across 208 top-level areas in the pinned Django 5.2.20 archive. Each record links to the definition or serializer registration. The index retains the broad `test_*` scan, includes other `test`-prefixed methods on module-level classes and expands 13 serializer registration calls for five built-in formats. The script skips the deliberately invalid syntax fixture at `tests/test_runner_apps/tagged/tests_syntax_error.py` and reports any additional parse failures. Source names can help select upstream test labels. Inheritance, abstract bases, decorators, generated cases and runtime skips affect discovery. The CSV records the candidate inventory. The execution report records Python outcomes.

Use the following table to find relevant upstream examples and the local tests for the same topic. The examples identify related behavior. A link does not mean that every assertion in that Python method was ported.

| Django 5.2.20 example | Briar test or comparison |
| --- | --- |
| [Repeated query keys](https://github.com/django/django/blob/5.2.20/tests/httpwrappers/tests.py#L186) | [QueryDict fixtures](fixtures/querydict.json) and [runner](querydict.py) |
| [Typed URL captures](https://github.com/django/django/blob/5.2.20/tests/urlpatterns/tests.py#L50) | [Generated routing cases](contracts.py) and [native round trips](../framework/urls_tests.blood) |
| [Escaping](https://github.com/django/django/blob/5.2.20/tests/template_tests/filter_tests/test_escape.py#L16) | [Generated templates](contracts.py) and [renderer tests](../framework/template_tests.blood) |
| [Integer fields](https://github.com/django/django/blob/5.2.20/tests/forms_tests/field_tests/test_integerfield.py#L9) and [formsets](https://github.com/django/django/blob/5.2.20/tests/forms_tests/tests/test_formsets.py#L120) | [Form and formset generators](contracts.py) and [management data tests](../framework/formset_tests.blood) |
| [Invalid page numbers](https://github.com/django/django/blob/5.2.20/tests/pagination/tests.py#L117) | [Pagination generator](contracts.py) and [view tests](../framework/views_tests.blood) |
| [Rollback](https://github.com/django/django/blob/5.2.20/tests/transactions/tests.py#L80) and [adding a field](https://github.com/django/django/blob/5.2.20/tests/migrations/test_operations.py#L1431) | [Database operations](../framework/db_operations_tests.blood) and [migration tests](../framework/db_migrations_tests.blood) |
| [Many-to-many additions](https://github.com/django/django/blob/5.2.20/tests/many_to_many/tests.py#L41) | [Relationship tests](../framework/db_many_tests.blood) |
| [Redirect handling](https://github.com/django/django/blob/5.2.20/tests/redirects_tests/tests.py#L27) | [Page and redirect tests](../framework/flatpages_tests.blood) |
