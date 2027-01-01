# GNU gettext workspace

The optional [Blood workspace](../gettext) runs on Linux with the GNU gettext tools. Verification needs `msgfmt`, `xgettext`, `msguniq`, `msgmerge` and `msgattrib` on a trusted executable search path. On Ubuntu these are in the `gettext` package. Run the checks as a regular user so file permission tests can exercise read-only directories.

## Verify the workspace

From the repository root, use a fresh output directory for the raw Django and Blood results.

~~~sh
cd compatibility
uv run --locked python gettext_ports.py --reports /tmp/briar-gettext-results
~~~

The [runner](../compatibility/gettext_ports.py) accepts `--archive /path/to/django-5.2.20.tar.gz` for offline use. It verifies the archive against the hash in `uv.lock`, runs the selected original Django tests with SQLite and checks the concrete execution and defining method of every result. Missing, duplicated, unexpected or skipped cases prevent credit. It uses a separate extraction for the native fixtures.

Use `--prepare /tmp/briar-gettext` to assemble a new workspace without running tests. It includes the pinned source fixtures and the framework's MO loader, language data, plural expression parser, lookup implementation and catalog declarations. The runner omits the template renderer extensions that refer to the full web application. The [merge test](../gettext/catalog_merge_tests.blood) compiles two French translations with different plural forms and checks which message the framework returns after each load.

The package and independent catalog tests require a successful frozen check and lint, followed by every native case in uncached release and AddressSanitizer runs. The [result](../compatibility/reports/gettext-ports.json) identifies the source digest, exact methods and all native tests. It covers the command workspace and catalog behavior tested here. A core application that only loads existing MO files does not need these programs at runtime.

The full verification command accepts `--gettext`. The combined report validates the recorded result against its sources before deducting a method skipped by the two original database inventories. The [earlier replay](reference-replay.md) alone gives no native credit.

## Compile translations

`compile_messages(root, options)` discovers app and project locale directories and accepts configured locale roots. `CompileOptions` controls selected languages, exclusions, directory patterns and fuzzy translations. `compile_messages_cli` accepts an argument vector and defaults, and `compile_messages_command` returns a process status. These functions invoke `msgfmt` directly. A malformed catalog produces a per-file diagnostic and leaves any previously compiled catalog in place. The tests exercise translated lookups, error propagation, permissions and files skipped as already current.

Use trusted, stable project and configuration directories. Discovery ignores symlinks. When exclusions remove all selected languages the command compiles nothing. It runs one child at a time with a 60-second timeout and a 64 MiB output limit per child. Supply locale configuration explicitly. The command does not import Python settings. Use the framework's catalog implementation for plural selection. The permission test uses FFI to change directory mode.
