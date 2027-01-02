# Database capability comparisons

This optional profile checks three Django 5.2.20 methods that the four
bundled backend profiles skip. It uses two [third-party Django
backends](https://docs.djangoproject.com/en/5.2/ref/databases/#using-a-3rd-party-database-backend)
with their published feature settings. The runner checks the actual
connected features before and during the Django tests.

| Django method | Backend and server | Behavior checked |
| --- | --- | --- |
| [test_window_not_supported](https://github.com/django/django/blob/5.2.20/tests/prefetch_related/tests.py#L2060) | [django-firebird 5.0.4](https://pypi.org/project/django-firebird/5.0.4/) on Firebird 3.0.15 | The backend advertises window support starting at Firebird 4. A sliced prefetch against nonempty parents raises the expected error. |
| [test_unsupported_nowait_raises_error](https://github.com/django/django/blob/5.2.20/tests/select_for_update/tests.py#L346) | The same Firebird profile | The backend supports locking reads and rejects NOWAIT. The Blood test first fetches the fixture row under a real lock. |
| [test_subtract_temporals](https://github.com/django/django/blob/5.2.20/tests/backends/base/test_operations.py#L184) | [django-clickhouse-backend 2.0](https://pypi.org/project/django-clickhouse-backend/2.0/) on ClickHouse 25.8.33.6 | The base operation rejects DurationField subtraction before dereferencing absent SQL operands. The original method issues no subtraction query. Blood checks the live server version separately. |

These are Django backend capabilities. A database server may accept SQL
that its Django backend does not advertise.

## Replay

From the repository root on Linux x86-64, use Python 3.12, uv, Docker,
Blood 0.0.26 and the native test toolchain. Supply a fresh report directory.

```sh
python3 compatibility/thirdparty_ports.py --reports /tmp/briar-database-replay
python3 compatibility/thirdparty_ports.py --audit
```

The optional `--archive` argument accepts the Django 5.2.20 source
distribution matching `compatibility/uv.lock`. The runner creates a private
virtual environment, installs hash-locked driver dependencies, starts
digest-pinned disposable containers with generated passwords and publishes
only loopback ports. It temporarily extracts the Firebird client libraries
for the Python driver. Django discovers and runs the original methods,
including fixture setup and teardown. Test schemas synchronize all apps
together so that cross-app foreign keys can reference contenttypes tables.
No backend feature flags are patched.

The Blood tests execute the vendor clients inside those containers. They
send trusted Firebird SQL through stdin and use the ClickHouse version
query to check the selected profile. The runner serializes native cases
to avoid concurrent schema changes. The evidence includes a CSV per
backend, a combined `runtime.csv` and complete uncached release and
AddressSanitizer reports. Only a successful paired run writes
`compatibility/reports/thirdparty-ports.json`.

## Limits

These are isolated feature comparisons. The Blood transport accepts
trusted test statements and simple single-line Firebird LIST results.
The lock lasts through the fetch. Transactions do not span separate
client calls. The profile does not validate production connection pools,
general SQL value binding, arbitrary data types, or the complete ORM on
either database. AddressSanitizer covers the native Blood test binaries.
The vendor clients and database servers run outside those processes.

An earlier experimental in-process C transport produced LeakSanitizer
reports in the Firebird client and libtommath at exit. That experimental
transport is excluded from this profile. These results do not establish
memory safety for those libraries.
