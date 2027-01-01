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

## Extract messages and build the command

From the repository root, assemble the package in an unused directory, then build the executable outside the project to scan.

~~~sh
work=$(mktemp -d)
(cd compatibility && uv run --locked python gettext_ports.py --prepare "$work/lib")
(cd "$work/lib/cli" && blood build --frozen --release briar.main -o "$work/briar-extract")
cd /path/to/your/project
mkdir -p locale
"$work/briar-extract" makemessages -l de -e html,txt,py
# Translate the entries in locale/de/LC_MESSAGES/django.po before compiling.
"$work/briar-extract" compilemessages -l de
~~~

Use `help makemessages` or `help compilemessages` for flags. The [entry point](../gettext/cli/main.blood) runs both commands without loading a Python project. The Python step above assembles the pinned fixtures and shared framework sources for this workspace. The executable calls the GNU tools at runtime. It does not need the Django test fixtures.

For embedding, use `makemessages(root, ExtractOptions { ... })` or pass an argument vector including the program name to `makemessages_command`. The result includes discovered files, paths written, warnings and console output. `TranslationProject` keeps the runtime translation switch separate from extraction. The template lexer emits translation calls for extraction only. It never evaluates source templates. The catalog update uses a private staging directory and replaces one file at a time. If a later target fails, earlier successful updates remain.

Use a canonical writable project root controlled by the developer. Use UTF-8 paths, keep referenced source files inside that tree and avoid concurrent edits. Ignore patterns support `*` and `?`. Extraction limits include 20,000 visited entries, 4 MiB per source file and 30 seconds per external tool. Supply explicit settings such as the locale path and any trusted plural catalog directory. Symlink tests use `/usr/bin/ln`. The verifier rebuilds the CLI for release and AddressSanitizer and runs it from fresh project directories, including one with no settings.

The Django comparison covers 66 extraction methods, 21 compilation methods and one multiple-plural merge. The fuzzy compilation tests load a fresh message catalog instead of resetting a process-global Python translation cache.

## Check that the tests detect missing behavior

The optional [negative controls](../scripts/gettext_controls.py) use a disposable workspace and the same locked archive. Choose a new output directory.

~~~sh
python3 scripts/gettext_controls.py --archive /path/to/django-5.2.20.tar.gz --reports /tmp/gettext-controls
~~~

For each control the runner executes the affected test file, changes one production behavior in the temporary copy, then restores the source and reruns the tests. It checks fuzzy translations, suppressed source locations, the POT charset header, translator comments and trimmed translation blocks. During the changed run only the expected assertion may fail. Missing observations, crashes, timeouts, cached results and other failing tests invalidate the check. The original and restored versions must both pass. Each phase writes a separate native JSON report.

These checks establish that the selected assertions respond to the specific behavior under test. They do not measure other ports or add to the number of named Django adaptations.
