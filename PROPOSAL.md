# A Django-style web framework in Blood

This proposal records the initial feasibility study. See the [implementation status](docs/coverage.md) and [test results](docs/reference.md) for what has since been built, including the fix for invalid UTF-8.

**Recommendation — build Django’s Polls app twice before committing to the full framework.** Run the same tests against the Python and Blood versions. A successful prototype should demonstrate that one model definition can drive queries, forms and a schema change, and that both apps handle a vote the same way.

## What compatibility means

Target the features Django gives an application developer and the behavior a user sees. Applications would be written in Blood and run without Python. Existing Python apps, middleware and third-party packages would need to be ported or integrated separately.

Use [Django 5.2.20 LTS](https://www.djangoproject.com/download/#supported-versions) as the first reproducible reference. The 5.2 series receives extended support through April 2028. Review patch updates as they ship. Track additions from [6.0](https://docs.djangoproject.com/en/6.0/releases/6.0/) and [6.1](https://docs.djangoproject.com/en/6.1/releases/6.1/) separately, including template partials, background tasks and model field fetch modes. Start with the installed Blood 0.0.26 toolchain under Linux/WSL and pin its package versions.

## First milestone — a working vote

Implement the [Polls voting flow](https://docs.djangoproject.com/en/5.2/intro/tutorial04/) and [publication rules](https://docs.djangoproject.com/en/5.2/intro/tutorial05/) with two related models, Question and Choice. Seed each app's own database with identical records and fix the clock. Drive both through real HTTP.

| Scenario | What both apps must do |
| --- | --- |
| List polls | Show the latest five published questions, newest first. Escape user-supplied text. |
| Open an unpublished or missing question | Return 404. |
| Submit without a valid CSRF token | Return 403 and leave all counts unchanged. |
| Submit a valid token but no choice | Redisplay the form with an error and leave counts unchanged. |
| Vote successfully | Increment the selected choice atomically, redirect to its results page and preserve the count across a restart. |
| Change the model | Apply a migration to populated tables and verify that the existing votes survive. |

Use each app's own cookies and tokens. Compare status codes, redirect targets, cookie attributes, rendered content and stored rows. Follow an invalid request with a valid one to check that the server remains available.

## How to reuse Django’s tests

[Django ships its own suite](https://docs.djangoproject.com/en/5.2/internals/contributing/writing-code/unit-tests/). Its [runner](https://github.com/django/django/blob/5.2.20/tests/runtests.py#L14-L35) imports Django’s Python app registry, database connections and test classes. Keep it running against Django and reuse the cases at three levels.

1. **Shared examples.** Turn [ordered URL matches](https://github.com/django/django/blob/5.2.20/tests/urlpatterns/tests.py#L35-L59), repeated query parameters, [escaping](https://github.com/django/django/blob/5.2.20/tests/template_tests/filter_tests/test_escape.py#L8-L38) and validation into data files. Record inputs and expected results from the pinned Python release. Run those examples with `blood test`. Review changes to expected results on upgrades.
2. **Application comparisons.** Exercise both Polls servers with one HTTP client. Django’s [test client](https://docs.djangoproject.com/en/5.2/topics/testing/tools/#the-test-client) runs in-process and disables CSRF checks by default. Add browser tests when the admin exists.
3. **Native tests.** Write Blood tests for transactions, migration ordering and failure recovery. Use property tests for invariants such as generating a URL and resolving it back to the same route and arguments.

Track each behavior by upstream test, version, database and result. Distinguish matches, gaps, untested cases and Python-only details such as pickling. Keep [Django's BSD notices](https://github.com/django/django/blob/5.2.20/LICENSE) with any copied or adapted tests.

## What to build and in what order

| Stage | Work | Evidence to move on |
| --- | --- | --- |
| 1. Polls | Build only the routing, middleware, form handling, templates and database support the example needs. | Both apps pass the scenarios above. |
| 2. Data model | Generalize typed queries, relationships, constraints and transactions. Generate and order migrations from versioned schemas. Add PostgreSQL coverage. | A second application can upgrade, roll back reversible changes and restore data consistently. |
| 3. Forms and admin | Expand template inheritance and filters. Add model forms, sessions, authentication, permissions, static assets and generated admin pages. | Staff can manage questions and choices. Unauthorized users cannot read or change protected data. |
| 4. Wider coverage | Add project generation, management commands, testing helpers, uploads, storage, email, caching, localization, async views, other backends and remaining contributed apps. | Publish a versioned feature matrix and run the relevant upstream comparisons in CI. |

The central design choice is a shared description of fields, relations and constraints, like [Django’s model metadata](https://docs.djangoproject.com/en/5.2/ref/models/meta/). Use [Blood’s compile-time derives](https://blood-lang.org/) to generate it from typed structs. Reuse it for queries, validation and admin screens. Save [historical schemas](https://docs.djangoproject.com/en/5.2/topics/migrations/#historical-models) so a future model edit cannot change an old migration.

Blood already has [HTTP](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/README.md), [HTML](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/html/README.md) and [SQL](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/sql/README.md#limits) packages. Its migration runner only goes forward. Its SQLite adapter uses [a separate engine](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/bsqlite/README.md), so compare logical results in independent databases. Test rollback and simultaneous votes early.

**Production readiness is a separate decision.** [Blood warns against production use of its unaudited crypto and TLS](https://blood-lang.org/). A [runtime trap can also stop the HTTP server](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/README.md#traps-and-recoverable-failures). Keep the prototype local. Require reviewed security dependencies and failure-recovery tests before handling real credentials or public traffic.

## Feasibility checks performed

I counted 16,660 Python `test_*` definitions in 812 files in the [5.2.20 source distribution](https://pypi.org/project/Django/5.2.20/#files), excluding a deliberately invalid syntax fixture. The [updated inventory](docs/porting.md#what-ran-in-django) adds 77 differently named methods and 65 generated serializer cases. The runner discovers and skips cases dynamically.

With Python 3.12.10, Django 5.2.20 and its SQLite test settings, **476 passed, 7 skipped and 0 failed** in this sample. The skips depended on database capabilities. The following command runs from the matching Django source root with Django installed.

```text
python tests/runtests.py --parallel 1 urlpatterns template_tests.filter_tests.test_escape httpwrappers forms_tests.field_tests.test_integerfield basic transactions migrations.test_operations
```

Separately, I ran a temporary Blood experiment based on [Django’s repeated-key test](https://github.com/django/django/blob/5.2.20/tests/httpwrappers/tests.py#L186-L199) and [Blood’s form parser](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/form.blood#L37-L84).

| Input | Django single lookup | Blood default | Blood after selecting the last value |
| --- | --- | --- | --- |
| `vote=yes&vote=no` | `no` | `yes` | `no` |
| `vote=%FF` | Unicode replacement character | Literal `%FF` | Literal `%FF` |

The adapter preserved all values in order and matched Django’s single and list lookups for 12 ordinary cases. The additional invalid UTF-8 case still differed. This is the kind of small discrepancy the shared suite should expose before multiple features depend on it.
