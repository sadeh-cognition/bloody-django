# Django test replacements

The [current replacement report](../compatibility/reports/replacement-status.csv)
matches each finding in five audits to its current Blood source location
and verification outcomes. The audit lists describe different reviews.
Use the [combined open list](../compatibility/reports/combined-outstanding.csv)
for the number of unresolved methods across the whole project. The [remaining work guide](remaining.md) explains the evidence and conditions for each group.

The verified checkpoint has **16,718 named adaptations out of 16,802**.
That includes 14,671 core, 859 PostgreSQL, 571 GIS, 88 GNU gettext,
49 admin documentation, 34 SMTP, eight command-line and 106 [optional extension](optional-ports.md) methods.
The local service workspaces add 58 [MariaDB](mariadb.md), 88 [browser](changelist.md),
eight [Redis](../redis/README.md), 11 [Memcached](../memcached/README.md) and
13 [Watchman](watchman.md) methods. The [decorated class runner](zone-rendering.md)
pairs 31 time zone and custom form input format cases. Additional profiles cover four [SQLite 3.34](sqlite-reference.md) methods, two [GDAL 3.10](../gdal39/README.md) methods and one [Windows path](windows-paths.md) method. [Version-specific database checks](database-versions.md) add two query methods and six MySQL spatial methods. The [PostGIS suite](postgis.md) adds 51 methods.
The [tracing suite](runtime-tracing.md) pairs three methods.
The [GIS runtime suite](gis-runtime.md) adds seven.
The [Oracle suite](oracle.md) adds 44, including four spatial methods.
The [third-party database suite](../thirdparty/README.md) adds three.
**84 definitions remain open.** The strict gate fails while any definition is unresolved or a repeated body awaits review.

| Review | Adapted | Open |
| --- | ---: | ---: |
| 1,929 original placeholders | 1,929 | 0 |
| 1,843 repeated checks | 1,835 | 8 |
| 176 literal-only checks | 176 | 0 |
| 129 fixture checks | 129 | 0 |
| 387 rechecked methods | 387 | 0 |

The eight open audit findings already contribute to the combined list.
A replacement means the framework has a named test and paired results.
Review the source and linked Django assertions before inferring behavioral
equivalence.

## Which cases have a reference result?

The 84 open definitions all carry pending markers.
The three previously outstanding placeholders now have [paired Linux tracing checks](runtime-tracing.md).
The [supplemental replay](reference-replay.md) now pairs all 88 browser methods, including both executions of the time zone shortcut test.
Five empty methods are unconditionally skipped on both databases.

The [discovery review](../compatibility/reports/discovery.csv) covers the other 79 definitions.
It separates seven expected failures from 72 entries with no ordinary result.
Of the latter, 30 are nested definitions, 31 belong to runner fixtures,
two belong to GIS, eight are other class members and one is a module-level function.
These categories describe the source. They do not determine applicability.

| Open findings | Passed on an original database | Passed only in a supplemental run | No passing run | Total |
| --- | ---: | ---: | ---: | ---: |
| Original placeholders | 0 | 0 | 0 | 0 |
| Repeated checks | 0 | 0 | 8 | 8 |
| Outside these five reviews | 0 | 0 | 76 | 76 |
| **Distinct open definitions** | **0** | **0** | **84** | **84** |

For a breakdown by Django test area, run
`python3 scripts/review_dashboard.py /tmp/briar-review` in a clean checkout
using a new output directory. In the **Open methods** tab, choose
**Original placeholders** under audit history. Combine this filter with an
area and a reference result to narrow the list. `open-placeholders.csv`
contains the remaining original findings, each with a link to the current
Blood marker and Django test. A method appears once even when several
reviews flagged it. In `area-summary.csv`, the columns `original`,
`supplement` and `unconfirmed` partition the open list by Django results.
The columns from `core` through `annotations` partition named adaptations by implementation.
Open audit findings include open placeholders. The `repeated_bodies` column counts credited methods under review.

## New coverage and withdrawn credit

Compared with [e977d0a](https://github.com/sadeh-cognition/bloody-django/commit/e977d0a),
3,302 of the original 3,386 open methods acquired named adaptations. Every method credited at that checkpoint
has a named adaptation again after the intervening withdrawals and replacements.
The largest groups of newly linked cases were GIS (641), admin views (358), authentication (264),
utilities (188) and admin commands (149).

The [third audit](../compatibility/audits/literals-3faacd3.csv)
identified 176 methods using only constants, simple string and collection
operations or local aliases. Examples included checking a file extension
without creating an upload and testing a list of recipients without issuing
a mail command.

The [fourth audit](../compatibility/audits/fixtures-09cfa47.csv) records
129 cases where a test assembled values and asserted properties of that
same setup. Review of the broader search exempted genuine constructor,
equality and GIS conversion cases. All four previously withdrawn entries now have paired tests. The [guard](../scripts/repeated_bodies.py)
checks credited bodies for literal-only assertions and the recorded
fixture patterns. It cannot determine whether a helper performs the
required action. A test can call real code and still omit an important
assertion.

The [fifth audit](../compatibility/audits/rechecks-ecff000.csv) follows
387 methods including the previous 190 repeated bodies and a review of
fixture and serializer checks. All 190 now have a named adaptation. The guard checks for a return to a retired
assertion under the original label. Rewriting the code can change its
digest without exercising the correct behavior. Compare these methods
to the source when reviewing changes.

The [translation controls](gettext.md#check-that-the-tests-detect-missing-behavior)
demonstrate a separate check for weak assertions. Each removes one
behavior from a temporary copy of the implementation, then requires a
specific named test to fail. All five controls passed. They cover only
the selected behaviors.

The [user editor controls](admin-handlers.md#check-the-user-editor-tests)
perform five additional checks on session messages, error propagation,
grant queries, data preservation on user deletion and case-only renames.
The [SMTP comparison](smtp.md#evidence) also inspects what a separate
receiver obtains from each client in plaintext and over TLS. These checks
add no extra method credit.

## Earlier review

At [d1a88c3](https://github.com/sadeh-cognition/bloody-django/commit/d1a88c3),
**481 of the original 1,929 findings** had executable adaptations and
**1,448 remained pending**. The second group of replacements added 78
model-admin checks, 29 routing cases, 23 remote-user cases, 22 admin
actions and 10 anonymous-user cases from the original audit. Another
three methods in these batches were outside the original flagged set.

Run `python3 scripts/postgres_report.py` to verify the evidence in a
checkout. After fresh core and adapter runs, `--write` regenerates the
replacement report and combined list. A missing method, a changed historical
input, an unresolved case with port credit or a pending marker with a
native verdict fails the audit.

## Review of current executable tests

The [repeated-body report](../compatibility/reports/repeated-bodies.csv)
compares all named core, PostgreSQL, GIS and gettext tests. Each row gives the Blood
file and line, Django source link, number of uses and digest of the body
after trimming indentation and trailing whitespace on each line. Sort by
digest to compare the cases side by side.

There are 14 named methods in seven groups at this checkpoint. They are
already in the named total and separate from the open list. Equal text
can be legitimate, especially if two names describe the same behavior.
Other groups reuse a check where Django expects distinct actions or state
changes. A different body can also be insufficient. Compare the upstream
inputs, assertions and observable effects before accepting a port. The
strict gate requires resolution of this queue as well as the open list.

The [source comparison](../scripts/review_matches.py) found matching
functions in all seven remaining pairs after removing names and docstrings.
The following source details explain why they match. They remain visible
in the review queue for independent inspection.

| Django cases | What the original methods do |
| --- | --- |
| [Simple input formats](https://github.com/django/django/blob/5.2.20/tests/forms_tests/tests/test_input_formats.py) | Three pairs cover time, date and date-time. In each simple format class, both methods construct a field without enabling localization. The Blood generator preserves the inputs. |
| [Renderer keyword](https://github.com/django/django/blob/5.2.20/tests/forms_tests/tests/test_forms.py#L4938) | Both methods pass an instance of the same renderer, including the method whose name ends in `class`. Blood compares the configured template names and renders the selected template. |
| [Robust dispatch](https://github.com/django/django/blob/5.2.20/tests/dispatch/tests.py#L136) | Both methods connect the same receiver, send the same value with the same sender, and check successful delivery and cleanup. |
| [Duplicate manual keys](https://github.com/django/django/blob/5.2.20/tests/get_or_create/tests.py#L348) | Two classes create the same original row, require an integrity error during update-or-create and reload the unchanged value. |
| [Language list](https://github.com/django/django/tree/5.2.20/tests/template_tests/syntax_tests/i18n) | Two template modules exercise the same `i18n38_2` template with the same language data. |

An earlier checkpoint also flagged repeated flatpage, model setting,
query-count and lazy default tests. The new cases check tokenless POSTs,
distinguish null overrides from omitted settings, invoke a callback with an
argument, and check a newly created person's primary key.

To repeat the comparison, use the Django source archive pinned in
`compatibility/uv.lock` and a new output file.

~~~sh
python3 scripts/review_matches.py --archive /path/to/django-5.2.20.tar.gz --output comparison.csv
~~~

## First review checkpoint

The [initial audit](../compatibility/audits/placeholders-d2b0845.csv) links
each flagged Django method to the Blood source at
[`d2b0845`](https://github.com/sadeh-cognition/bloody-django/commit/d2b0845)
and [`5f8f27b`](https://github.com/sadeh-cognition/bloody-django/commit/5f8f27b).
The disposition column describes that second snapshot. The
[current inventory](porting.md) changes as more ports land.

| Original test body | Replaced | Pending | Total |
| --- | ---: | ---: | ---: |
| Asserted a literal true value | 206 | 672 | 878 |
| Assigned true and asserted the local variable | 25 | 133 | 158 |
| Created an HTTP 200 response and checked its status | 63 | 589 | 652 |
| Created another HTTP response and checked its status | 0 | 97 | 97 |
| Checked only a valid settings configuration | 25 | 119 | 144 |
| **Total** | **319** | **1,610** | **1,929** |

A replacement has a named Blood test exercising the feature. A pending
record has a source location and no native verdict. Passing a named test
does not by itself establish equivalence to every assertion in Django.

## Repeated helper calls

A [second review](../compatibility/audits/repetitions-060d3ae.csv) records
the 1,843 labels removed in the change from `060d3ae` to `5f8f27b`.
It includes a before and after link, Django method link, original label,
normalized test body digest and the standalone test retaining the check.
Reviewers compared examples from each family with their upstream behavior.
The review did not examine every assertion manually.

| Area | Labels removed | Standalone tests |
| --- | ---: | ---: |
| GIS | 643 | 9 |
| PostgreSQL and backend helpers | 936 | 10 |
| Logging, settings and views | 85 | 6 |
| Shell | 24 | 2 |
| Application cache | 37 | 5 |
| Storage, translation and static files | 79 | 3 |
| Test runner and utilities | 39 | 2 |
| **Total** | **1,843** | **37** |

The 37 tests retain 176 distinct helper bodies. Of the removed labels, 264
previously received direct credit and 1,579 received partial credit. For
example, checking `ST_Area` SQL cannot demonstrate driver loading. Validating
a filename cannot show that an interrupted upload is cleaned up. The full
upstream behaviors remain open until covered by genuine ports.

## Three discrepancies from the first review

- A no-op migration plan now records the squashed migration when all of its
  constituent migrations are present. The original probe checks all three
  ledger entries.
- Admin URL simplification is exercised against all 94 pairs from Django.
- The password-change form accepts Django's nine-character fixture under
  an explicit eight-character minimum. The default application minimum is
  still 12. The test verifies both the old and new credentials.

Remaining work includes the open methods and semantic review of other
short adaptations, particularly static assets, migration serialization,
model-field checks and test-runner parallelism.
