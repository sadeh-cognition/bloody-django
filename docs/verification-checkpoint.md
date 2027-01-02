# Django 5.2.20 verification checkpoint

This checkpoint covers [fbf0b09](https://github.com/sadeh-cognition/bloody-django/tree/fbf0b09). The [ORM changes](sql-review.md) need fresh full-workspace and deployment evidence.

**Keep this build in development.** The strict parity check fails.
The local qualification target is Linux x86-64 with SQLite. External
deployment approval is pending.

## What was measured

[The plan](parity-plan.md) started with 3,386 definitions. Of that set,
3,302 have named adaptations and 84 remain open. Across all 16,802
definitions, the register has 16,718 named comparisons. A passing pair
records successful test executions. It cannot prove the two tests
exercise equivalent behavior.

| Evidence | Result |
| --- | --- |
| [84 definitions](../compatibility/audits/definition-verdicts.csv) | [71 helpers](consumers.md) have 104 links to 55 parents and 76 negative controls. [Five unconditional skips](unconditional-skips.md) and [seven expected failures](expected-failures.md) have separate diagnostics. None adds a standalone pass. |
| [Oracle Spatial](oracle.md#unresolved-union-tolerance) | Both Django and Blood retained Houston and Dallas on the observed systems. The test requires Houston and Forney. The diagnostic remains a failure. The [paired Oracle profiles](oracle.md) cover 44 other methods. |
| [Fourteen historical flags](control-pairs.md) | All 14 original names now have distinct checks. In each complementary round seven altered cases failed at their expected assertions and the other seven passed. The [current duplicate list](../compatibility/reports/repeated-bodies.csv) has no data rows. |
| [Further review](test-depth.md) | 41 more weak checks were replaced. A lexical scan identifies 905 named cases for review. These candidates have no automatic failure or approval status. |

The [reference replay](../compatibility/reports/django-ports.json) passed
14,674 selected Django originals. The [native replay](../compatibility/reports/native.json)
used Blood 0.0.26 and executed the same 16,059 tests in release,
AddressSanitizer, UndefinedBehaviorSanitizer and ThreadSanitizer modes.
The verifier rejects skips, omissions, refusals, cached verdicts and
differences in the selected names. The tested framework digest is
`a2475ba4c5b639eab898161a8311904b4b25d1169eb901978d0da3e4219fc521`.

Both PostgreSQL 16 and 17 passed 1,074 Django executions and 927
native checks per build mode. [The ORM checks](parent-keys.md)
and [static asset tests](static-postprocessing.md) are separate from
the historical seven pairs. See the [application review](application-surface.md)
for public API limits.

[Additional checks](../depthchecks/README.md) cover query results, SQLite schema
changes and 24 migration probes. The separate [typed writer](../migrationwriter/README.md)
matched the source and imports for nine custom operations and a complete
headerless migration. Its input requires explicit constructor signatures.
These checks do not increase the count of named adaptations.

## Local operational results

The [serial](../compatibility/reports/comparison.json) and
[four-worker](../compatibility/reports/workercomparison.json) stock
runs each matched 65 reference observations. Each build below ran a
six-client mixed workload against its own SQLite database on the shared
host. Timings reflect concurrent local activity and provide no service
guarantee.

| Polls executable | Requests | Seconds | 95th percentile |
| --- | ---: | ---: | ---: |
| [Stock](../compatibility/reports/load.json) | 14,896 | 120.04 | 115.02 ms |
| [Isolated worker change](worker-pool-experiment.md) | 13,911 | 120.03 | 129.98 ms |

* The stock executable has SHA-256 `8537b7db075847b28aabf235922b995b38dabc66841d93659f4f21ce53728717`. The [load check](../scripts/check_load.py) confirmed persistence of 1,862 acknowledged writes and database integrity after restart.
* The isolated build has SHA-256 `c4d0431503e7fbb9846f4184a63625bfd3e790af767b97912687c4733959c8fa`. The [worker experiment](worker-pool-experiment.md) previously observed 15 leaks in 12,000 stock process exits and none with the patch. The stock package still uses the upstream runtime.
* Both builds passed [five interruption timings](../scripts/check_recovery.py), [health transitions](../scripts/check_health_events.py) and [supervised restart](../scripts/check_supervision.py). The temporary user-level systemd unit recovered the stock executable in 2.225 seconds.
* Each build retained four votes through [binary switches](../scripts/check_binary_rollback.py) in each worker profile. The previous binary was `324c59f19c7036f81584620a5c7d0f135f2d360896615c985329b363f623de66`. The schema was readable by both versions.

In a separate 15-minute run, ten clients completed 206,108 requests.
All 25,764 confirmed votes were present after restart.
The 95th percentile was 94.53 ms. In a separate
[two-process check](../scripts/check_concurrent_writers.py), both profiles
preserved 352 concurrent votes, three more after peer shutdown and one
additional vote in a restored copy. The original database stayed unchanged
after restoration.

The host exhausted swap during concurrent runs. A browser pass timed out,
one Oracle test exceeded the per-test limit and an XML timing ratio failed.
Earlier failed attempts remain separate from the completed replays.
The XML retry used CPU affinity. No original assertion was changed.

## Recheck

Supply the pinned Django source archive. The final command reports
incomplete coverage until every open definition meets the strict rule.

~~~sh
python3 scripts/check_remaining.py --archive "$DJANGO_ARCHIVE"
python3 scripts/check_dispositions.py
python3 scripts/check_runner_evidence.py
python3 scripts/audit_test_depth.py
python3 scripts/review_dashboard.py /tmp/new-briar-review
python3 scripts/postgres_report.py --require-complete
~~~

[External deployment](operations.md#before-handling-real-traffic) still
requires a runtime decision, independent security review, service
objectives and operational acceptance of the actual target, backups,
alerting and rollback.
