# Django test replacements

The [current replacement report](../compatibility/reports/replacement-status.csv)
matches each finding in three audits to its current Blood source location
and verification outcomes. The audit lists describe different reviews.
Use the [combined open list](../compatibility/reports/combined-outstanding.csv)
for the number of unresolved methods across the whole project.

The verified checkpoint with 13,841 core, 852 PostgreSQL and 356 GIS
methods has **15,049 named adaptations out of 16,802**. Of the 1,753
outstanding definitions, 838 passed in at least one original database run.
The other 915 still need an applicability decision or another reference
environment. The strict gate fails while any definition is unresolved.

| Review | Adapted | Open |
| --- | ---: | ---: |
| 1,929 original placeholders | 1,414 | 515 |
| 1,843 repeated checks | 1,394 | 449 |
| 176 literal-only checks | 43 | 133 |

The 1,097 distinct open audit findings already contribute to the combined
list. A replacement
means the framework has a named test and paired results. Review its source
and the linked Django assertions before inferring behavioral equivalence.

## Literal-only checks and restored gaps

Compared with [e977d0a](https://github.com/sadeh-cognition/bloody-django/commit/e977d0a),
1,783 of the 3,386 open methods acquired named adaptations. Another 150 lost
credit after review, leaving 1,753 open. The largest groups of newly linked
cases were GIS (356), authentication (132), admin commands (129), admin
views (116) and utilities (113).

The [third audit](../compatibility/audits/literals-3faacd3.csv)
identified 176 methods that worked only with constants, simple string and
collection operations or local aliases. Examples included checking a file
extension without creating an upload and testing a list of recipients
without issuing a mail command.

The [new guard](../scripts/repeated_bodies.py) rejects that narrow pattern
in credited tests. It cannot determine whether a helper performs the
required action. A test can call real code and still omit an important
assertion. The remaining 133 findings contribute to the 150 withdrawn
credits, alongside two content-type warning assertions, two file-field
checks, six query checks, six forms checks and one UUID migration case.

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
compares all named core, PostgreSQL and GIS tests. Each row gives the Blood
file and line, Django source link, number of uses and digest of the body
after trimming indentation and trailing whitespace on each line. Sort by
digest to compare the cases side by side.

There are 222 named methods in 96 groups at this checkpoint. They are
already in the named total and separate from the open list. Equal text
can be legitimate, especially if two names describe the same behavior.
Other groups reuse a check where Django expects distinct actions or state
changes. A different body can also be insufficient. Compare the upstream
inputs, assertions and observable effects before accepting a port. The
strict gate requires resolution of this queue as well as the open list.

The [source comparison](../scripts/review_matches.py) found 188 methods
in 80 groups with different Django functions. Another 28 in 14 groups had
matching functions after removing names and docstrings. The remaining six
in two groups use serializer registrations. Even matching functions can
inherit different setup, settings or input data. All 222 remain in the
review queue.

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
