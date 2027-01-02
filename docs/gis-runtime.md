# GIS runtime comparisons

The [GIS runtime adapter](../compatibility/georuntime_ports.py) pairs seven defining Django 5.2.20 methods with native Blood cases. Thirteen upstream tests run because three GeoIP methods also run on each of two subclasses. Two additional native regressions receive no Django method credit.

## Replay

Use the [GIS dependencies](gis.md), the pinned Linux Blood toolchain, Python 3.12, uv and GDB with Python support. GDB must be able to trace a child that it starts. Run from the repository root with a fresh report directory.

~~~sh
uv run --project compatibility --locked --extra postgres --extra gis python compatibility/georuntime_ports.py --reports /tmp/briar-georuntime-results
~~~

Pass `--archive /path/to/django.tar.gz` to use a local copy. The GIS runner checks the source archive against uv.lock and runs the unmodified upstream tests. A skip, an unexpected identity or a missing original fails the comparison.

The adapter copies the GIS implementation, its package lock, its framework dependency and seven test databases into a temporary workspace. It adds [the Blood runtime extension](../georuntime/), a [C allocation helper](../georuntime/typed_pointer.c) and five explicit FFI symbols to that workspace. It compiles the bridge separately for release and AddressSanitizer. The native runners use their default mode flags. Only the symbolized ASan child uses `--opt 0` so its receiver remains available to the debugger.

## Observations

| Defining methods | What the comparisons check |
| --- | --- |
| OGR dimension setter, GeoIP open and coordinates | The [warning emitters](../georuntime/geo_observer.blood) obtain the caller file from a live stack observation. Blood checks the category, exact text, source and actual dimension, lookup or coordinates. |
| GEOS subclass construction | A [generic polygon constructor](../georuntime/geo_family.blood) preserves the requested extension type. The test verifies the live receiver type, custom display, original geometry, WKT and decoded GeoJSON. |
| GeoIP deletion | A [scoped owner](../georuntime/geo_lifetime.blood) releases the reader's in-memory database automatically. The caller observes a working reader, lets the owner leave scope and verifies the reader is closed and rejects further lookups. A separate regression exercises a failed lookup. |
| Pointer access and destructor import error | A linear owner checks the assigned input type and prevents NULL access. The tests cover real C float storage, an incompatible C string, integer rejection, optional destructors, exact pointer identity at finalization and a callback returning an import error. A child process checks that rejected assignments leave a live pointer intact and unrelated finalizer errors remain visible. |

The [observer](../tracing/trace.py) records native source locations and receiver types through DWARF. It detaches before the child writes its results and checks the child's exit status, allowing LeakSanitizer to run. The [paired report](../compatibility/reports/georuntime-ports.json) retains the observed frames and corresponding Blood results. The adapter checks these against the expected callers, receiver and returned values as well as both complete native test manifests.

## Scope

These comparisons use Blood traits, deterministic scope exit and typed callback errors. They exercise the observed contracts without reproducing Python's inheritance machinery, garbage collector, dynamic imports or general-purpose ctypes interface. Pointer snapshots support identity comparison and cannot dereference freed storage. Opaque identifiers are never dereferenced. The source inspection path requires explicit observation points and debug symbols. Run it in an isolated test environment. These results provide compatibility evidence for the seven methods and do not assess deployment readiness.
