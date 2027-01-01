# Development reloads

A Blood application can poll its own project files, rebuild its template registry and ask a development supervisor to restart after a code change. This is an opt-in service for trusted development directories. Installing the library starts no subprocesses or threads.

## Poll a project

Use an absolute POSIX working directory and supply the filesystem service. In this example, `templates` is an existing `TemplateReloader`. Register its directory watches and application files, then take one initial snapshot.

~~~blood
let watcher = StatReloader { cwd: "/srv/project" }
watcher.watch_templates(templates)?
watcher.watch_dir("src","**/*.blood")?
let _ = watcher.tick_templates(mut templates)?
~~~

In the application's polling loop, wait between ticks and inspect the event.

~~~blood
let event = watcher.tick_templates(mut templates)?
for path in event.changed {
    if path.ends_with(".blood") { return 3 }
}
~~~

The example assumes a development entry point returning a process status. The event lists every changed path once, including source files outside the template roots. A template change triggers at most one full rebuild per tick. The optional `event.template_reset` contains the loader counts. Failed builds retain the previous template registry and restore the old timestamps so another tick can retry.

- `watch_file` also accepts a file that has yet to appear. A new path establishes a baseline. Increasing modification times trigger events. Deletion alone produces no event. A replacement with a later timestamp triggers a change even after an intervening missing-file scan. `reset_baseline()` clears the history.
- `watch_dir` accepts a filename pattern with `*` and `?`, optionally prefixed by `**/` for recursion. Character classes and intermediate directory patterns are unsupported. For example, watch `src/lib` with `*.blood`. Traversal avoids symlinks in discovered entries and ignores inaccessible files. Configure trusted roots and ancestors.
- The default budget is 65,536 directory entries per scan and 65,536 retained timestamps. Overlapping scans consume the shared budget. There are limits of 512 distinct subscriptions and 64 nested directories for recursive walks. Bounds are checked after each filesystem directory listing.
- `run_loop` starts a caller-supplied iterator once and advances it until exhaustion or `stop()`. The driver controls the delay. `wait_for_apps_ready` checks the application's liveness before requesting a 100 millisecond readiness wait. These hooks do not spawn an application thread.

## Register module origins and failures

A build service or importer can report module metadata through `ReloadModule`. Supply a module's real source, bytecode or archive origin. For `__main__` and `__mp_main__`, provide `main_file`. A missing origin is ignored. Bytecode stays associated with the compiled file even after the corresponding source disappears. The registry does not import, decode or execute any module.

~~~blood
let registry = ReloadRegistry { cwd: "/srv/project" }
let modules = [
    ReloadModule { name: "app.orders",origin: .Some(.File("src/orders.blood")) },
]
watcher.watch_modules(mut registry,modules)?
~~~

`ReloadRegistry.files` returns absolute `std.path.OsPath` values. It caches the latest module and extra-file lists. Call `clear()` when the on-disk files change without an input change. To replace a watch set rather than extend it, construct a new watcher.

`ReloadFailures<E>` stores the actual application error and failed file names. `check_errors` invokes the supplied loader and returns its typed result. Pass `errors.files()` as the third argument to `watch_modules` to keep a failed module under observation. `raise_last_exception` takes a rethrow callback so applications retain their error type and context. Clear the errors after successful recovery.

## Run a trusted development child

~~~blood
let command = ReloadCommand {
    entry: .Native("/srv/project/bin/devserver"),
    cwd: "/srv/project",
    args: ["serve","8080"],
    environment: ["APP_ENV=development"],
}
let exit_status = command.restart()?
~~~

The process service runs the argument vector directly. Provide executable names, working directories, environment entries and switches from trusted configuration. Use absolute executables. The child receives only explicitly provided environment entries plus `RUN_MAIN=true`. Terminal output is inherited. An exit status of 3 requests another launch, subject to `max_restarts` (128 by default). Other statuses return to the caller. A nonzero `timeout_ns` limits each invocation. The parent must perform any required rebuild itself, for example through a trusted build command as the entry point.

The optional `.Python(PythonReloadArgs)` adapter builds argument vectors for Python companion services, including named-module launchers, warning switches, extended options and entry-point suffixes. `child_arguments()` and `build()` only prepare commands. `restart_with` accepts a process runner for custom orchestration. `run_with_reloader` routes the `RUN_MAIN` value to the parent or child callbacks. Handle `ReloadError.Exit(code)` at the CLI boundary. No Python runtime is required by the native watcher or its Blood tests.

## Check the adapter

From the framework directory on Linux, run these checks.

~~~sh
blood check --frozen utils_reload*.blood
blood lint --frozen utils_reload*.blood
BLOOD_NO_VERDICT_CACHE=1 blood test --frozen --engine native utils_reload*.blood
~~~

Native tests use private temporary directories, real file timestamps, the in-memory filesystem and a harmless `/usr/bin/true` subprocess. Interpreter launch plans use injected runners. Tests involving actual Python imports, Watchman client operation, weak-reference proxies or Python thread creation are outside this adapter.
