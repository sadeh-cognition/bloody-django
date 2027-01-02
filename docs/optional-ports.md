# Running the optional comparisons

Each extension builds in a temporary directory with this release's core sources. The Django runner uses the archive pinned in `compatibility/uv.lock`. It checks every execution of inherited cases and compares bundled fixtures byte for byte with that archive. The native runner checks the source, runs lint and requires the complete test list to pass in both optimized and AddressSanitizer builds. See [the runner](../compatibility/optional_ports.py) for exact evidence inputs.

Use a fresh writable checkout. From `compatibility` on Linux or WSL run the relevant command. To use a local source distribution append `--archive /path/to/django-5.2.20.tar.gz`. Add `--reports /path/to/new-directory` to keep the raw test results.

~~~sh
uv run --locked --with Pillow==13.0.0 python optional_ports.py images
uv run --locked --with Jinja2==3.1.6 python optional_ports.py jinja
uv run --locked --with PyYAML==6.0.5 python optional_ports.py yaml
uv run --no-project --python 3.14.2 --with Django==5.2.20 --with numpy==2.6.0 python -B optional_ports.py arrays
uv run --locked --with docutils==0.23.2 python -B optional_ports.py docviews
uv run --locked --with bcrypt==5.1.0 --with argon2-cffi==25.1.0 python -B optional_ports.py hashers
uv run --no-project --python 3.14.2 --with Django==5.2.20 python -B optional_ports.py annotations
~~~

## Local service comparisons

These commands run in the same directory on Ubuntu 24.04 x86-64. The [browser suite](changelist.md) uses Chrome Headless Shell with the matching driver and a local HTTP server controlled by Blood. The [MariaDB](mariadb.md), [Redis](../redis/README.md) and [Memcached](../memcached/README.md) runners unpack pinned packages and start local processes on disposable Unix sockets. Use a non-root account with the required browser libraries, apt package lists, binutils and dpkg-deb. Each runner accepts the same archive and reports options. Use a separate output directory per suite.

~~~sh
python3 ../scripts/check_browser_fixtures.py
uv run --locked --with selenium==4.55.0 --with Pillow==13.0.0 --with tzdata==2026.6 python -B changelist_ports.py
uv run --locked python -B mariadb_ports.py
python3 -B watchman_ports.py
uv run --locked python -B zoned_ports.py
uv run --locked python -B ../scripts/check_zoned_templates.py
python3 -B redis_ports.py
python3 -B memcached_ports.py
uv run --no-project --python 3.13.11 --with Django==5.2.20 --with redis==5.2.1 python3 -B ../scripts/check_redis_interop.py
~~~

## Inspecting a library extension

To inspect a standalone workspace, use `python3 optional_ports.py yaml --prepare /tmp/briar-yaml-check` with a new destination. Replace `yaml` with any extension name. For application use omit the test sources and test fixtures, and supply your own templates and storage. These extensions are verified independently. Combining multiple providers in a single build needs an application-specific integration check.

## Image fields

The [image guide](images.md) lists the supported formats, bounds, storage requirements and recovery behavior. Use trusted storage directories. The dimension reader recognizes more inputs than the upload validator accepts.

## Jinja templates

`JinjaEngine.from_string` and `get_template` build a bounded instruction stream with origin and line diagnostics. `JinjaContext` binds strings, explicitly trusted HTML, named members and iterable rows. The parser supports set, if/else, for/else, simple tuple unpacking, literal or variable includes and standalone named blocks. The expression subset includes dotted values, simple quoted strings, boolean tests, explicitly exposed zero-argument methods and registered calls with named string arguments. Macro expansion, inheritance, arbitrary filters and general whitespace control are unsupported.

Use trusted, stable template roots. Keep uploaded files separate. The loader rejects absolute paths, traversal and symlinks beneath the configured roots. A writer racing to replace directories is outside this model. Source length is limited to 1 MiB, output to 8 MiB, nesting and total includes to 64 and loop inputs to 4,096 rows. Rendering is synchronous. Keep escaping and sandboxing enabled. The default read-only service does not execute external calls. Only register actions trusted templates should be allowed to invoke.

`JinjaSite.apps` searches the Django template engine first. Jinja reads files on demand and is independent of cached Django template reloads. `TemplateResponse.render_with_jinja` handles named or candidate templates and ordinary scalar context values. `JinjaForms` uses the original div and paragraph layouts and div formsets with Briar form validation and widget markup. Applications must configure a trusted directory containing the corresponding templates.

## Typed template arrays

`Context.set_array` snapshots a one-dimensional vector of signed integers, finite floats or Unicode strings. The template resolver decodes the snapshot on access. Missing indices use the engine's invalid-variable path. Exposed attributes are `size`, `dtype` and `ndim`. Text uses normal autoescaping. Limits are 4,096 elements and 1 MiB per snapshot. NumPy runs only in the reference tests. The Blood adapter has no shared NumPy memory or computational operations.

## YAML fixtures

Use `FixtureCodec.yaml(records)` and `read_yaml(text)` for whole documents or `yaml_bytes(bytes)` and `yaml_reader(text)` for iteration. Use the core save or forward-reference APIs. For table inheritance with natural keys, `FixtureCommand.natural_yaml` and `restore_yaml` remap parent links. `FixtureCommand.loaddata_yaml` resolves one uncompressed YAML fixture by name in trusted roots.

The reader accepts a single sequence of fixture mappings. It handles block sequences, inline arrays, empty field mappings, quoted scalars including folded quoted continuations, plain scalar values, comments, and implicit dates and datetimes in Django's representation. YAML tags, aliases, anchors, merge keys, duplicate mapping keys and multiple documents are rejected. The limits are 8 MiB, 100,000 nodes, 12 levels and 1 MiB per scalar. See the [fixture guide](fixture-formats.md) for the other formats.

## Password imports

The [interchange check](../scripts/check_account_interop.py) verifies fresh synthetic credentials in both directions. The [hashers](../hashers) build adds `libargon2.so.1` and `libcrypt.so.1` from Ubuntu packages `libargon2-1` and `libcrypt1`. Its separate manifest registers the extra provider symbols. Use a private, trusted database and bound concurrency. The default [login policy](django-passwords.md) is unchanged.

* `AccountArgon.new()` writes Argon2id through libargon2 and verifies supported Argon2i and Argon2id records. Inputs must use valid UTF-8 salts of 8 to 64 bytes, digests of 16 to 64 bytes, one to eight lanes, at most four passes and at most 128 MiB of configured memory.
* `AccountBcrypt.sha256()` uses the Django SHA-256 preprocessing convention. `AccountBcrypt.legacy()` is for raw historical records. The adapter accepts `$2b$` records with cost 4 to 12. Raw inputs over 72 bytes or containing NUL are rejected. The SHA-256 profile accepts up to 4,096 bytes.
* `verify` checks a credential. `check_with_setter` invokes the caller's callback after a successful check requiring an upgrade. Install application policy, input validation, concurrency limits and transactional persistence separately. The test vectors include empty passwords and historic work factors for compatibility testing. Do not copy fixture credentials into an application.

## Dispatch and admin documentation

The [deferred annotation adapter](deferred-annotations.md) keeps symbolic type metadata separate from argument binding. The [documentation indexes](doc-indexes.md) expose authorized tag and filter lists for explicitly registered libraries.

## Discovery evidence

The [source context report](../compatibility/reports/discovery.csv) lists definitions without ordinary test observations and the separate expected failures. Run `python3 scripts/review_discovery.py --archive /path/to/django-5.2.20.tar.gz` from the repository root to verify it. Use `--write` after updating the combined open list. The report reads the syntax tree without importing the test modules. A class decorator or nested function needs inspection in its enclosing context. These categories never grant credit or remove a source entry.
