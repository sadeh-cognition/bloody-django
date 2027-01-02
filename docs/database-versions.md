# Version-specific query tests

The three profiles below use disposable local database servers. They check specific Django behaviors that the primary SQLite and PostgreSQL inventories either skip or do not discover. Use these versions only for isolated tests with trusted data. The build archive includes the code and dependency digests. It contains no database server packages.

| Profile | Engine | What the comparison covers |
| --- | --- | --- |
| [mysql80](../mysql80/mysql_compounds.blood) | MySQL 8.0.28 | Both input queries are valid. INTERSECT raises the expected unsupported-operation error. A control exercises UNION and UNION ALL. |
| [maria105](../maria105/maria105_locks.blood) | MariaDB 10.5.23 | A locking read works within a transaction. The server rejects SKIP LOCKED and the adapter reports the unsupported feature. |
| [geomysql](../geomysql/geomysql.blood) | MySQL 8.0.28 | Six tests exercise raw distance and lookup units, unsupported geodetic operations, and index handling when geometry columns become nullable or are removed. A separate regression checks a non-null spatial index and invalid schema changes. |

The spatial and ordinary MySQL runs share a client and server package list. The [spatial query](../geomysql/geomysql.blood) supports geodetic or projected metre inputs. It cannot reproject between coordinate systems. Review the [DDL implementation](../geomysql/geomysql_schema.blood) before using it. The [main MariaDB adapter](mariadb.md) has its own test matrix and transaction limitations.

## Replay

On Ubuntu 24.04 x86-64, use an unprivileged user with a writable private temporary directory. From `compatibility/` run each command separately.

```sh
uv run --locked python -B mysql80_ports.py
uv run --locked python -B maria105_ports.py
uv run --locked python -B geomysql_ports.py
```

For offline runs, use `--packages DIR` with the exact files from the [MySQL lock](../mysql80/ubuntu-amd64.lock) or [MariaDB lock](../maria105/reference/amd64.lock), and `--archive PATH` for the Django source distribution pinned in `uv.lock`. Use `--reports NEWDIR` to retain the per-test results. The spatial replay also needs the GDAL and GEOS libraries described in [the GIS guide](gis.md). The runners use private Unix sockets with network listeners and local file loading disabled.
