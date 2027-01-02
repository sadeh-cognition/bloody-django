# Oracle comparisons

The [optional Blood package](../oracle/) supplies [OCI sessions and transactions](oracle-driver.md), [SQL compilation, introspection and schema operations](oracle-operations.md) and [Oracle Spatial queries](../oracle/spatial.blood). The comparison runner uses a dedicated package and a shared hashing helper from the framework. The Polls application continues to use SQLite. Existing applications do not gain a general Oracle ORM by running these tests.

## Run locally

Use Linux x86-64, Docker, the pinned Blood toolchain, uv, Clang with ASan and UBSan, a C compiler, binutils and the [GIS libraries](gis.md). Allow space for the [full XE image](https://github.com/gvenzl/oci-oracle-xe#image-flavors), the client SDK, two Python versions and temporary database storage. Review the image terms before using it. Run from the repository root with a fresh private output directory.

```sh
uv run --project compatibility --locked --with oracledb==26.2.0 --with Pillow==13.0.0 \
  python -B compatibility/oracle_ports.py --reports /tmp/briar-xe
```

Add `--archive /path/to/django.tar.gz` for the exact Django 5.2.20 archive identified in the lock file. Without this option the runner fetches the locked source. The [service helper](../oracle/service.py) creates a disposable, digest-pinned XE 21.3 container. Only the local loopback interface receives a randomly assigned port. The runner generates credentials, uses distinct users for each profile and deletes the container when the run finishes. Do not point these tests at an existing service. Test creation requires administrative DDL in the disposable database. A forced interruption may require deleting the specific container left by that run.

The service enables [extended strings](https://docs.oracle.com/en/database/oracle/oracle-database/21/refrn/MAX_STRING_SIZE.html) in the disposable XEPDB1 pluggable database before creating the test schemas. A preflight user imports the real Texas polygon, loads the spatial index and reads the large WKT value back before the Django runs. This exercises the Spatial JVM and catches large-object setup errors. An earlier cold start reported ORA-13199 during that read. A second fresh instance reproduced the error during preflight. A failed preflight aborts the comparison. The recorded pass describes one complete run and does not resolve that intermittent server issue.

| Original profile | Methods | Execution |
| --- | ---: | --- |
| Ordinary | 38 | Python 3.12 and python-oracledb 26.2.0, including both collation checks |
| Legacy | 2 | Python 3.10 and cx_Oracle 8.3.0 for the pooling restriction and hidden NO_DATA_FOUND exception |
| Spatial | 4 | Python 3.10 and cx_Oracle 8.3.0 with GeoDjango and real spatial fixtures |

The legacy driver is for reference testing only. The modern driver encountered ORA-01461 while binding the large upstream polygon. The Blood tests call OCI directly. Python provisions the data, using the original fixture and GeoDjango's polygon orientation rules. Blood issues the spatial queries with bound values. The checks cover tolerance handling, unsupported distance expressions, invalid tolerance values and a positive indexed lookup. They do not establish support for all geometry types, coordinate systems or spatial lookups.

The [runner](../compatibility/oracle_ports.py) verifies the exact [selection](../oracle/labels), source digest and profile membership. It requires a distinct passing execution for each original. The native suite runs without verdict caching in release and ASan. The ASan run instruments the C bridge as well. A separate [four-thread test](../oracle/native/check_threads.c) checks overlapping checkouts, stale handle rejection and live borrows during pool shutdown with ASan and UBSan. No client libraries, database credentials or local log files ship in the repository. The [summary](../compatibility/reports/oracle-ports.json) contains the selected methods, the shared native test manifest and the profile versions.

## Unresolved union tolerance

The [original aggregation test](https://github.com/django/django/blob/5.2.20/tests/gis_tests/geoapp/tests.py#L895) inserts Forney and expects a 32,000-metre tolerance to retain Houston and Forney, in that order. On XE 21.3 the Django assertion failed. The [native probe](../oracle/probes/union_tests.blood) observed Houston and Dallas. Both Dallas and Forney are inside Texas and close enough to merge. The probe also requires all three distinct points at default tolerance. The exact upstream expectation stays unchanged.

A diagnostic run on Oracle Free 23.9.0.25.07 (image `gvenzl/oracle-free@sha256:d0ccda114c18bf788cd4b2d29d83b04e29c6dca85a3385f558a90453989f4e6a`, FREEPDB1, standard strings) exercised the same five GIS methods with the Free service name. Django and both uncached native builds passed four and failed the same fifth. Blood measured a coordinate difference of 0.334389 against a limit of 0.00001. This second profile is exploratory. The pinned comparison still runs on XE, and the inventory awards no credit for the failed method.

```sh
uv run --project compatibility --locked --with oracledb==26.2.0 --with Pillow==13.0.0 \
  python -B scripts/check_oracle_union.py --reports /tmp/briar-xe-union
```

This separate probe runs the original and both native modes even when the original fails. It returns a nonzero exit code for a failed comparison and never writes a parity report. Investigate ordering and aggregation on another supported server version before adding this case to the selection.

## Use the public driver in a generated project

The [scaffolding helper](../scripts/start_oracle_project.py) runs `polls startproject` and adds the Oracle drivers to the generated project's vendored Briar package. It builds the bridge with the supplied OCI SDK and links it in the package manifest. It keeps the standard Notebook example and the SQLite APIs. It gives the private CLI validation function a distinct name so the public `oracle_identifier` function remains available to OCI users. The destination must be new.

~~~sh
(cd framework && blood pkg fetch && blood build --frozen -o polls)
python3 scripts/start_oracle_project.py /tmp/new-oracle-project --sdk /path/to/instantclient/sdk
~~~

The project depends on a compatible Linux Oracle client at runtime. The generator does not distribute that client, install a system library or change the default database backend. The [example site](../examples/oracle/site.blood) uses the public `OracleConnection` methods directly. Handlers acquire a separate session per request and close it on every return. The shared service uses a threaded OCI environment and a synchronized handle registry. Keep each session under one request's ownership.

Run the [disposable HTTP comparison](../scripts/check_oracle_project.py) from a checkout with the built Polls executable, Docker and build prerequisites listed above. It provisions the SDK and client inside a temporary directory for this check.

~~~sh
uv run --project compatibility --locked --with oracledb==26.2.0 python -B scripts/check_oracle_project.py
~~~

Django creates the reference table from a model and uses the Django client with CSRF checks. Blood creates its own table, handles real loopback requests and restarts the server after a failed transaction. On XE 21.3, the serial and four-worker runs each matched all twelve statuses, including the missing token, empty title, length limit and duplicate-title cases. Seven accepted writes were present in each schema. Six were submitted concurrently to each Blood site. The comparison allows different commit order and checks the exact row multiset. The rendered response must follow the server's own primary-key order and preserve escaping.

This comparison covers explicitly bound SQL. The SQLite model, authentication and admin APIs still require SQLite. The test does not provide an Oracle implementation of those APIs or establish backend interchangeability.
