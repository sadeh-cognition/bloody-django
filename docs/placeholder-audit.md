# Django test replacements

The [current replacement report](../compatibility/reports/replacement-status.csv)
matches each finding in both audits to its current Blood source location
and verification outcomes. The two audit lists describe different reviews.
Use the [combined open list](../compatibility/reports/combined-outstanding.csv)
for the number of unresolved methods across the whole project.

The verified checkpoint with 13,941 core, 852 PostgreSQL and 283 GIS
methods has **15,076 named adaptations out of 16,802**. Of the 1,726
outstanding definitions, 738 passed in at least one original database run.
The other 988 still need an applicability decision or another reference
environment. The strict gate fails while any definition is unresolved.

| Review | Adapted | Open |
| --- | ---: | ---: |
| 1,929 original placeholders | 1,378 | 551 |
| 1,843 repeated checks | 1,313 | 530 |

The open counts already contribute to the combined list. A replacement
means the framework has a named test and paired results. Review its source
and the linked Django assertions before inferring behavioral equivalence.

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

There are 471 named methods in 193 groups at this checkpoint. They are
already in the named total and separate from the open list. Equal text
can be legitimate, especially if two names describe the same behavior.
Other groups reuse a check where Django expects distinct actions or state
changes. A different body can also be insufficient. Compare the upstream
inputs, assertions and observable effects before accepting a port. The
strict gate requires resolution of this queue as well as the open list.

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
