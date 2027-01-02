# Replaying skipped Django tests

The pinned SQLite and PostgreSQL inventories skipped 518 of the definitions still open at [42e6c3b](https://github.com/sadeh-cognition/bloody-django/tree/42e6c3b). The replay ran their 570 concrete tests again with the original SQLite settings, then repeated the run with optional dependencies available. Inherited methods can have several concrete tests.

| Environment | Passed executions | Skipped executions | Definitions with at least one pass |
| --- | ---: | ---: | ---: |
| [Original dependencies](../compatibility/audits/skips-42e6c3b.csv) | 0 | 570 | 0 |
| [Additional dependencies](../compatibility/audits/expanded-42e6c3b.csv) | 307 | 263 | 264 |

The second run used GNU gettext 0.21, Python 3.12 and [this package set](../compatibility/audits/expanded-42e6c3b.txt). It confirmed 88 internationalization methods, 49 admin documentation methods, 34 mail methods, 21 model field methods and 72 others. The [gettext workspace](gettext.md) now pairs the 88 internationalization methods with native tests. See the [combined list](../compatibility/reports/combined-outstanding.csv) for the other methods.

We selected additional cases that the second environment still skipped.

| Additional run | Passed executions | Further definitions |
| --- | ---: | ---: |
| [Selenium and Pillow](../compatibility/audits/selenium-42e6c3b.csv) | 89 | 88 |
| [Python 3.14 and optional libraries](../compatibility/audits/py314-42e6c3b.csv) | 21 | 20 |

The original run reported three image widget cases as missing Pillow and 86 others as missing a browser. The second run identified all 89 as browser tests. Five independent runs with Chrome Headless Shell and ChromeDriver 153.0.8010.12, Selenium 4.55.0, Pillow 13.0.0 and time zone data confirmed the expected results. The full Chrome build had failed admin interactions after login.

Python 3.14.2 covered 12 deferred annotation cases, four command-line color cases and two NumPy 2.6.0 cases on SQLite. The three Oracle command tests used oracledb 26.2.0 with no database setup or network access. They cover client argument construction only. No live Oracle server was tested.

Together, the optional runs established 372 additional definitions with passing Django behavior. That leaves 146 of the original 518 without a passing result in those runs.

The [probe](../scripts/replay_skips.py) validates Django and the source archive against `compatibility/uv.lock`, selects concrete cases by the recorded defining method and requires exactly one result per case. A skipped case can contain multiple skipped subtests. The CSV joins their reasons and counts the case once. All outcomes are supplemental. They never change the original inventory, grant native credit or remove a method from the strict gate.

The [dashboard](../scripts/review_dashboard.py) shows both original database columns and the results of this replay. Search a skip reason, or select **Passed with extra dependencies** to see newly confirmed work. Download `open-methods.csv` for a single row per unresolved definition, including each historical audit that flagged it. Its `reference_pass` column distinguishes original passes, supplemental passes and cases still unconfirmed in these runs. The dashboard checks the historical files against their recorded digests and hides replay entries for methods that have since been ported.

The [GNU gettext](gettext.md), [admin documentation](admin-docs.md),
[SMTP](smtp.md) and [command-line](python-boundaries.md) checks now pair
88, 49, 34 and 7 of those 372 definitions with executable Blood tests.
The [optional extensions](optional-ports.md) pair another 106 definitions
covering image fields, Jinja templates, YAML fixtures, typed arrays, deferred
annotations, documentation indexes and password encodings. The [browser suite](changelist.md) now pairs all 88 browser definitions, including both time zone variants. That accounts for all 372 definitions that passed those supplemental runs.

Separate local services confirmed another 56 of the originally skipped
methods on [MariaDB](mariadb.md), eight on [Redis](../redis/README.md),
11 on [Memcached](../memcached/README.md) and 13 with [Watchman](watchman.md).
Two more passed with the [legacy PostgreSQL driver](postgres-lifecycle.md) on PostgreSQL 16 and 17. The Python 3.11 replay confirms the eighth command-line port, which rejects `--durations`. The [SQLite 3.34](sqlite-reference.md) profile covers four more database cases. The separate [Windows run](windows-paths.md) exercised the path comparison that skips on POSIX. The [version-specific database checks](database-versions.md) exercise one further skip on MySQL and one on MariaDB. These runs leave 48 of the 518 without a passing result. MariaDB also
exercised two time zone methods that were absent from both earlier
database runs and therefore outside the original 518. The
[decorated class replay](zone-rendering.md) explicitly ran another 31
methods that ordinary discovery missed. All 31 passed with the same
class-level translation settings. They are outside the 518 as well.

For the original placeholder findings that still need a port,
choose **Original placeholders** under audit history or download
`open-placeholders.csv` from the dashboard.

## Reproduce the comparison

Use Linux with the matching Django source archive. Run the first command in an environment without the optional Python packages or GNU gettext commands on the search path. For the second run, make `xgettext` and `msgfmt` available, then use an isolated virtual environment. The output filenames must be unused.

~~~sh
archive=/path/to/django-5.2.20.tar.gz
(cd compatibility && uv run --locked python ../scripts/replay_skips.py --archive "$archive" --output /tmp/briar-baseline.csv)
uv venv --python 3.12 /tmp/briar-extra
uv pip install --python /tmp/briar-extra/bin/python -r compatibility/audits/expanded-42e6c3b.txt
/tmp/briar-extra/bin/python scripts/replay_skips.py --archive "$archive" --output /tmp/briar-expanded.csv
~~~

The probe selects the current open methods skipped in both original inventories. Later revisions can have fewer cases. Check the installed tools and backend configuration before comparing skip reasons across machines.

## Repeat the additional runs

Use the concrete labels from the `runtime_name` column of the additional run CSVs. In a fresh directory, extract the hash-verified Django archive and copy `scripts/replay_settings.py` and `compatibility/runtime_sqlite.py` from this repository into that directory. Set `PYTHONPATH` to include both the directory and its extracted `django-5.2.20` child. Start each invocation in `django-5.2.20/tests` so Django can find its image fixtures. Supply separate, unused absolute output paths in `BRIAR_RUNTIME_CSV` and `BRIAR_REASONS` for each run.

Run `python runtests.py --parallel=1 --settings=replay_settings --selenium=chrome --headless` followed by the browser labels with the matching browser and driver installed. Include US/Eastern in the system and Python time zone paths. Use the same command without the Selenium and headless flags for the Python 3.14 SQLite labels. Run the three `dbshell.test_oracle` labels separately with a settings module importing the replay settings and replacing `DATABASES["default"]` with `{"ENGINE": "django.db.backends.oracle", "NAME": "unused_local_alias"}`. Keep this last run isolated from the network and verify Django reports both connections unused.
