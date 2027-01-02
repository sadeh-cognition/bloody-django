# Typed utility callbacks

These utilities use trusted Blood callbacks registered by the host. Import paths and class names select values in that registry. They cannot load arbitrary code, inspect a Python module, or evaluate text as a program.

## Calling and inspecting registered methods

Create a table with `CallableType.new(name)`. Use `define` with a name, a sequence of `MethodParameter` entries and a Blood function taking `CallableArgs`. The table supplies the receiver. A method can have required arguments, defaults, positional extras, keyword-only parameters after the extras, and named extras. Pass `class_method: true` to bind the class name automatically. Use `method` to bind an instance and `call` to invoke it.

`get_callable_parameters` returns the stable slot for that binding in that table. Inspect it using `parameters` or `get_func_full_args`. Keep handles with the table that created them. These APIs inspect the registered declaration.

`subclass` copies the declaration table. Later definitions override inherited entries. `LazyDispatch` presents the declared interface while dispatching on the concrete receiver. `add_property` stores a descriptor whose cached value is held on the `PropertyOwner`. Use a separate owner per receiver. For concrete JSON data, `LazyObject.encode_json` resolves the value before encoding. It does not serialize callbacks.

## Web views and text

`decorator_from_middleware` accepts a `MiddlewareHook`. Call `call` with a view function or `call_view` with a `DecoratorView`. Call `render` before reading the content of a deferred template response. Response processing runs once, after rendering.

`strip_tags` removes tags with a bounded number of passes. It follows Django's Python 3.12.13 reference behavior for incomplete entities. Always escape its result in HTML. `urlize` uses the template URL filter's target validation and quoting. Its defaults preserve input markup. For untrusted plain text, keep the input's safe flag false and set `UrlizeOptions { autoescape: true, nofollow: true }`. `TextSymbols` interns strings within a table owned by the caller. Discard the table when its entries are no longer needed.

## Modules, constructors, and development reload

`AppModules.new<T>()` registers named `AppModule<T>` entries. A module may declare dependencies, a package flag, and a data source. Use `module_has_submodule` to probe package paths without running an initializer. Use `import_module` or `autodiscover_modules` to run initializers. A top-level import stages registry state and commits it with the import cache on success. Use a value-semantic T whose clone isolates writes. External callback side effects cannot be rolled back.

Use only trusted local source paths. An initializer receives bytes, with a 1 MiB input limit. ZIP support is restricted to the existing single-member fixture reader, with a matching member name and decompressed size limit. Python eggs are unsupported. The independent `ModuleSymbols<T>` registry resolves explicitly published values by dotted path. `SerializableType.construct` captures the arguments and calls a factory. Export the type under its deconstruction path before using `deconstruct` and `reconstruct`. A subclass uses its own path.

`get_reloader` accepts a host availability probe and a change reader, falling back to stat polling. The host supplies any Watchman transport. `start_django` accepts terminal handling, error wrapping, and worker startup callbacks. Its launch record carries arguments, a thread name and a daemon policy. `ReloadThread.run_scoped` forks a Blood task, polls once, and joins the task. Hosts that need a persistent monitor should provide their own worker lifetime policy.
