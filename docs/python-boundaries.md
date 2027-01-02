# Which Python behaviors have a Blood equivalent?

The [coverage guide](verification-scope.md) explains how the test runners count methods. The following differences matter when moving an application or reviewing a passing port.

## Runtime tracing

Three methods that passed in the original SQLite suite still require runtime functionality.

* [JSONEqualTests.test_method_frames_ignored_by_unittest](https://github.com/django/django/blob/5.2.20/tests/test_utils/tests.py) and [AssertMessagesTest.test_method_frames_ignored_by_unittest](https://github.com/django/django/blob/5.2.20/tests/messages_tests/tests.py) examine an actual exception traceback after `unittest.TestResult.addFailure()`. They require a single surviving application frame and verify its name.
* [SimpleLazyObjectTestCase.test_trace](https://github.com/django/django/blob/5.2.20/tests/utils_tests/test_lazyobject.py) installs a process trace hook during construction. It inspects the receiver's class through the live frame's local variables, forwards any earlier hook and restores it afterwards.

The Blood 0.0.26 native test recorder exits on a failed assertion. The immediate site information available to `std.dbg_site` cannot reconstruct a caught exception's stack or expose live frame locals. The VM tracing option has different semantics. To inspect these interfaces, run `blood show std.dbg_site std.test.RecordAsserts std.test.Asserts` and `blood test --help`. An equivalent test would need a native facility for observing recoverable assertion failures, filtering internal frames and inspecting live local variables at construction. These source methods stay in the [open list](../compatibility/reports/combined-outstanding.csv).

The same four diagnostic probes on Blood 0.0.30 also stopped at the failed leaf for the default and custom assertion checks. Direct service calls and typed recoverable failures continued without exposing the caught stack. The framework remains pinned to 0.0.26.

## Registered source locations

[View diagnostics](../framework/debug_trace.blood) use source files explicitly registered by the application. Only use trusted UTF-8 files up to one MiB. The reader locates top-level declarations and single-line expressions. The checked tag path can attach the implementation frame to a template error. An exception graph preserves cause and context links by identity and stops on cycles. These APIs cannot introspect arbitrary execution stacks.

Keep diagnostics private. `get_traceback_html_with_sharing(.Dpaste)` is an explicit opt-in that renders a form. Submitting that form would transfer diagnostic details to a third party. Rendering the form makes no network request. Ordinary application error pages, mail and console reporting leave it disabled.

[View composition](../framework/view_composition.blood) preserves the explicit name, documentation and application attributes. The supported order puts HTTP wrappers around access policy checks, then output modifiers. Arbitrary interleaving is rejected. Mark only trusted HTML as safe. Guarded responses stay out of the shared page cache.

[PostgreSQL diagnostics](postgres-lifecycle.md) likewise use the application's checked source file and line number. Keep those locations current when moving a caller.

## File and module discovery

[Archive extraction](../framework/archive_extract.blood) is for trusted inputs in private directories outside served paths. Use a fresh, existing destination controlled exclusively by the application. Parent directories of the input must also be trusted. The reader checks member names, checksums and limits before publication. File creation is exclusive. A mid-write I/O error may leave earlier files in the new directory, so publish the tree only after successful extraction.

* `ExtractPlan.read` removes one common leading directory when present. `read_zip` preserves it. `names` lists files and explicit directories. `member` returns file data by exact validated path.
* The default input and expansion limits are each 16 MiB, with up to 4,096 members. Hard limits are 64 MiB each and 4,096 members. Supported formats include ordinary USTAR and old GNU TAR entries, tar.gz, tar.bz2, tar.lzma, tar.xz and stored or DEFLATE classic ZIP. ZIP must have adjacent local records in directory order. ZIP64, descriptors, encryption, archive comments, PAX, link records and devices are unsupported.
* New directories are private. Only ordinary permission bits are eligible for restoration. Pass `preserve_permissions: false` for 0600 output. [POSIX moves](../framework/files_transfer.blood) can preserve mtime and ordinary permission bits over a staged copy. The fallback handles permission denial separately.
* [Egg discovery](../framework/utils_module_eggs.blood) reads trusted immutable ZIP files up to one MiB, including expanded data. It indexes source packages and simple absolute import declarations. The application supplies the typed initializer. The command index can be inspected without initializing a module. Python bytecode is never executed.
* The [reload registry](../framework/utils_reload_weak.blood) uses non-owning handles with generation checks to distinguish expired registrations. It does not expose a process-global Python module table.

## Serialization boundaries

[Lazy snapshots](../framework/utils_lazy_pickle.blood) emit a restricted protocol 0 through 5 pickle with two text fields. `schema` is an application label and `state` contains typed JSON. A reducer can update the materialized value before serialization. Choose an explicit projection to leave private fields out. `lazy_unpickle<T>` requires the same expected schema and reads only this canonical passive representation. It cannot load arbitrary Python objects. Use trusted input and validate restored values before relying on them.

The [fixture guide](fixture-formats.md) describes the separate Django JSON, JSONL, XML and Python-format data paths. See [account imports](django-passwords.md) for historical credentials.

## Management commands

[ParserInvocation](../framework/management_color.blood) captures flags and environment choices for terminal formatting separately from command styling. The ordinary help string stays plain. [Oracle argument planning](../framework/oracle_client.blood) resolves an optional wrapper and builds arguments for a trusted alias or host, port and SID. It refuses to put a password on a command line. The adapter does not provide an Oracle database driver or execute SQL*Plus.

The [CLI replay](../compatibility/cli_ports.py) runs four ordinary Django parser methods and three Oracle client methods on Python 3.14.2. It also runs the earlier `--durations` rejection case with Python 3.11.14. Set `TestCommand.supports_durations` to false for this parser behavior. A custom runner still sees a missing-value marker for this option in its argument map, where older Django runners omit the key. All eight methods still show skips in the original database inventories. The combined report requires fresh evidence for these methods in addition to the complete native results.
