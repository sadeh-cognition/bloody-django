# Remaining Django comparisons

The [ordered parity plan](parity-plan.md) maps the 3,386 original gaps to 12 feature areas. It separates checks for the 3,245 named adaptations, the 141 open definitions and production readiness.

[Review every open definition](../compatibility/audits/remaining-review.csv). The table joins the pinned Django 5.2.20 source to the observed baseline results, the relevant condition or behavior, and any consuming test methods. [The combined report](../compatibility/reports/combined-outstanding.csv) also gives the current Blood marker. Run `python3 scripts/check_remaining.py` to verify the two lists agree and all named parents have verified core tests. A parent link grants no additional credit.

| Open group | Definitions | Evidence and missing work |
| --- | ---: | --- |
| Native runtime | 3 | Both original databases passed. Two assertions inspect the stack after the test runner filters frames. One hook examines live locals during lazy construction. See [runtime tracing](python-boundaries.md). |
| GIS | 13 | The spatial backends, Python runtime behavior and factory below remain outside paired verification. |
| Database and unconditional skips | 48 | Both original inventories skipped these. Each entry gives the SQLite skip reason and an interpretation of the backend or decorator requirement. |
| Discovery and expected failures | 77 | Seventy definitions participate in other tests. Seven are expected failures in Django. |
| **Total** | **141** | These groups are disjoint. |

## Spatial cases

The [main GIS suite](gis.md), [MySQL profile](database-versions.md), [PostGIS suite](postgis.md) and [GDAL 3.10 profile](../gdal39/README.md) cover different methods. Five remaining cases need a live Oracle Spatial backend. Verify their spatial functions using the corresponding server, extension and driver.

Seven more methods ran successfully in a diagnostic Python probe. They require such behavior as automatic attribution of deprecation warnings, preservation of a subclass or implicit cleanup on destruction. They lack a matching native run, and the dashboard keeps their original unobserved classification. One more entry is a decorator factory. The GIS evidence column records the outcome of that separate probe. The gate uses paired results only.

## Skipped methods

* Thirty-one methods select the Oracle vendor and nine more require features of its backend. Client argument tests provide no evidence for server behavior.
* Three methods need feature combinations absent from the bundled backend profiles examined. These are a lack of temporal subtraction, a lack of window functions, and row locking without NOWAIT.
* Five unconditional skips include four cookie session overrides and a sentinel. Preserve the skip until the upstream behavior or an agreed equivalent is specified.

The constraint column in the source review describes the condition inferred from the pinned test and backend code. The baseline PostgreSQL records preserve outcomes without reason text. Do not infer a live PostgreSQL error message from the recorded SQLite reason.

## Discovery

The [discovery report](../compatibility/reports/discovery.csv) classifies definitions by their location in the original source. Thirty-one runner fixtures, 30 nested definitions, eight other class members and one module function map to 49 distinct consuming tests. Some are deliberate failures used to test the runner. Counting the helpers as additional standalone successes would inflate the result. Three consuming tests were strengthened during this review. See [model callbacks, descriptors and template lookup](typed-lookups.md).

The seven remaining expected failures have no successful original result. A review of applicability must retain the distinction between an expected failure, an excluded helper and a passing comparison.

## Release decision

The [strict check](../scripts/postgres_report.py) also tracks [14 names sharing seven test bodies](../compatibility/reports/repeated-bodies.csv) outside the open list. Matching source syntax helps the reviewer assess those pairs. It cannot establish that their assertions cover every application behavior. The [verification guide](verification-scope.md) lists operational limits. Keep this development build off public services.
