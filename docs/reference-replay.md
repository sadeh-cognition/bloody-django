# Replaying skipped Django tests

The pinned SQLite and PostgreSQL inventories skipped 518 of the definitions still open at [42e6c3b](https://github.com/sadeh-cognition/bloody-django/tree/42e6c3b). The replay ran their 570 concrete tests again with the original SQLite settings, then repeated the run with optional dependencies available. Inherited methods can have several concrete tests.

| Environment | Passed executions | Skipped executions | Definitions with at least one pass |
| --- | ---: | ---: | ---: |
| [Original dependencies](../compatibility/audits/skips-42e6c3b.csv) | 0 | 570 | 0 |
| [Additional dependencies](../compatibility/audits/expanded-42e6c3b.csv) | 307 | 263 | 264 |

The second run used GNU gettext 0.21, Python 3.12 and [this package set](../compatibility/audits/expanded-42e6c3b.txt). It confirmed 88 internationalization methods, 49 admin documentation methods, 34 mail methods, 21 model field methods and 72 others. Each method still needs a Blood implementation and passing native tests. Of the 254 definitions still skipped, 85 need a configured Selenium browser. Other examples include Oracle, MySQL, optional cache services and Python 3.14 behavior.

The [probe](../scripts/replay_skips.py) validates Django and the source archive against `compatibility/uv.lock`, selects concrete cases by the recorded defining method and requires exactly one result per case. A skipped case can contain multiple skipped subtests. The CSV joins their reasons and counts the case once. All outcomes are supplemental. They never change the original inventory, grant native credit or remove a method from the strict gate.

The [dashboard](../scripts/review_dashboard.py) shows both original database columns and the results of this replay. Search a skip reason, or select **Passed with extra dependencies** to see newly confirmed work. The dashboard checks the historical files against their recorded digests and hides replay entries for methods that have since been ported.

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
