# Native test diagnostics

The [tracing adapter](../compatibility/tracing_ports.py) pairs three Django 5.2.20 methods with native Blood cases on Linux. It uses GDB's Python API to inspect a child built with debug symbols. The observer stops only that child, which the test starts in a fresh directory. It never attaches to a running web server.

## Running the comparisons

Use the repository's pinned Blood toolchain, Linux x86-64, Python 3.12, uv, the [core build dependencies](../README.md) and GDB with Python support. The host must allow GDB to debug its own child. Choose a new output directory. Run from the repository root.

~~~sh
uv run --project compatibility --locked python compatibility/tracing_ports.py --reports /tmp/briar-tracing-results
~~~

Pass `--archive /path/to/django.tar.gz` for the pinned Django source archive. The reference runner verifies the archive digest and installed version against the lock. A missing original, an unexpected skip, a missing native test or an unreadable receiver fails verification.

The adapter builds a symbolized executable separately for release and AddressSanitizer. Each [native test](../tracing/trace_tests.blood) launches the matching child through GDB. The [observer](../tracing/trace.py) records the real function names, source files, lines and, when available, the type of the live variable named `self`. It resumes the process after each observation. It detaches before the child publishes the results, waits for shutdown and checks the exit status. This allows LeakSanitizer to run without an attached debugger.

## Assertion traces

The JSON comparison asserts that `1` equals `2`. The message comparison checks empty message storage against a nonempty expectation. On a mismatch the [Blood helper](../tracing/trace_api.blood) captures the actual caller stack before propagating a recoverable assertion. The [calling case](../tracing/trace_cases.blood) catches that assertion. The result collector removes consecutive internal helper frames and orders the surviving application frames from caller to callee.

Each of the Django cases requires exactly one application frame, checks its method name and matches its location to the raw observation. An extra nested call verifies that filtering preserves both application frames. Another control checks successful comparisons without requesting any trace.

## Live receiver

A temporary listener is installed over an existing callback. During `lazy_wrap`, the native program has constructed a real unresolved `LazyObject` around an absent value. GDB looks up its live local `self` through DWARF. An optimized-out or unavailable receiver cannot supply the expected type. Blood dispatches the event first to the new callback, then to the original. A second construction checks that only the original listener remains. A separate control verifies restoration after an observation error.

## Scope

The [paired report](../compatibility/reports/tracing-ports.json) includes raw frames and corresponding Blood results for each build. These checks cover instrumented comparisons and wrapper construction. They do not add arbitrary stack introspection, Python class semantics, process-wide line tracing or recoverability of the built-in fatal assertion to Blood. The adapter needs debug symbols and an explicit observation point. Treat trace directories as private test output and do not load untrusted input or enable debugging on deployed services.
