# Django 5.2.20 verification checkpoint

**Keep this build in development.** The [method register](remaining.md), [public application review](application-surface.md) and [operating requirements](operations.md#before-handling-real-traffic) answer different questions. This checkpoint grants no production approval.

## Method coverage

The [original plan](parity-plan.md) contains 3,386 definitions. Of these, 3,302 have named adaptations and 84 remain open. Across all 16,802 definitions, 16,718 have named comparisons. The [open register](../compatibility/audits/remaining-review.csv) includes 71 [helper and fixture definitions](consumers.md) linked to 55 parents, five empty unconditional skips, seven [expected failures](expected-failures.md) and one [Oracle Spatial disagreement](oracle.md#unresolved-union-tolerance). Both Oracle XE 21.3 and Free 23.9 failed the exact vertex requirement. The strict check also flags 14 separately counted names with seven shared test bodies. Their upstream syntax matched as well. The [additional controls](control-pairs.md) receive no extra credit.

The following commands rebuild the review and check the strict result from the source and retained reports. Use the locked Django source archive.

~~~sh
python3 scripts/check_remaining.py --archive "$DJANGO_ARCHIVE"
python3 scripts/review_dashboard.py /tmp/new-briar-review
python3 scripts/postgres_report.py --require-complete
~~~

The last command exits unsuccessfully at this checkpoint. The downloadable summary and method CSVs in the review keep the open set visible even when the ordinary verification job passes.

## Checks on the patched framework

The Linux x86-64 runs used Blood 0.0.26. The [tested source tree](https://github.com/sadeh-cognition/bloody-django/tree/d00a8a8) produced a 3,116-file archive with SHA-256 `d01a89aafbb15b65461cd3aa5e1db5128ea44d84aa3da6d6ea1be8b5b9c52093`. Its independent extraction passed checksum, startup, generated project, note submission, rollback and upgrade checks. Later packages have their own digests. The [framework digest and native results](../compatibility/reports/native.json) include the four new sequence-slicing checks. They increase test coverage without adding another Django label.

* The 14,674 selected Django originals passed in a complete rerun. On the first attempt, `serializers.test_deserialization.TestDeserializer.test_crafted_xml_performance` exceeded the upstream time ratio on a busy host. The full rerun used the same assertion and a pinned CPU.
* The core release, AddressSanitizer, UndefinedBehaviorSanitizer and ThreadSanitizer suites each executed the same 16,052 tests with the same framework fingerprint. The verifier compared every name and rejected caching, skips, omissions and refusals. The [runner controls](../scripts/runner_controls.py) began with 23 passes. The four intentional mutations failed the targeted tests, and restoration returned to 23 passes.
* [PostgreSQL array selectors](postgres-arrays.md#choosing-expressions) ran on versions 16 and 17. Each profile passed 1,074 Django executions and 927 native tests in each of release and ASan. The [expected-failure diagnostics](expected-failures.md) remain separate.
* [Live assertion tracing](runtime-tracing.md), [GIS observations](gis-runtime.md), [Oracle](oracle.md) and the [Firebird and ClickHouse cases](../thirdparty/README.md) added 57 named definitions. The Oracle Spatial preflight has intermittently raised ORA-13199. The recorded complete comparison ran on a fresh instance.
* [The library site](application-surface.md#library-workflow) and [the Oracle catalog](oracle.md#use-the-public-driver-in-a-generated-project) ran over loopback HTTP in serial and four-worker configurations. The [spatial consumer](spatial-project.md) checked nine operations in each native mode, including rollback, persisted EWKB, point predicates and a raster. It uses a separate database layout from GeoDjango.

## Local operational results

These observations are for the Polls executable with SHA-256 `324c59f19c7036f81584620a5c7d0f135f2d360896615c985329b363f623de66`. The [serial comparison](../compatibility/reports/comparison.json) and [worker comparison](../compatibility/reports/workercomparison.json) each matched 65 reference observations.

| Exercise | Observation | Boundary |
| --- | --- | --- |
| [Mixed workload](../compatibility/reports/load.json) | 25,393 requests in 120.03 seconds. All 3,174 acknowledged votes persisted. The aggregate 95th percentile was 58.39 ms. | Six clients, four workers, synthetic SQLite workload on a shared machine. |
| [Process interruption](../compatibility/reports/recovery.json) | Five interruption timings passed readiness, integrity and the allowed bounds on unacknowledged writes. | Outstanding requests can have an unknown outcome. |
| [Local health monitor](../scripts/check_health_events.py) | Both profiles reported a live process with an unavailable database, a stopped server and both recoveries. Two confirmed votes survived each trial. | Loopback JSON events only. No external paging or operator response was tested. |
| [Automatic restart](../scripts/check_supervision.py) | A temporary user-level systemd unit recovered once in 2.248 seconds. A previously confirmed vote survived and the next succeeded. | Local process loss only. |
| [Binary rollback](../scripts/check_binary_rollback.py) | Both profiles retained four votes through previous, candidate, previous and candidate processes. | Previous Polls digest `a9a4ef62a81d541f53d4976a3d808692cbae8de71a470d15e406a0639fc38dd3`. Both versions could read the schema. |
| [Worker lifetime](worker-pool-experiment.md) | Stock Blood reported 15 direct leaks in 12,000 threaded exits. An opt-in standard library patch had no failures in the paired run. | The packaged executable uses the stock runtime. The experiment requires a separate build. |

The [benchmark](benchmark.json) varied between rounds. No production service level, recovery time or data-loss objective was established by these exercises. Before any deployment, resolve the runtime choice, obtain an independent security review and verify the actual target's database, failure handling, backups, observability and rollback with the responsible operator.
