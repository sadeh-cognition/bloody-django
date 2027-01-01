# Task-based views and shortcuts

Use Blood's scoped tasks with a provider such as `std.tasks.PoolTasks`. The shortcut calls schedule work and join before returning. A scheduled view returns a pending reply that the caller resolves explicitly.

## SQLite lookups

~~~blood
let store = AsyncShortcutStore.new(path)?
let person = aget_object_or_404(store,.Table(people),Q.empty(),[("pk","1")])?
let active = aget_list_or_404(store,.Query(people.objects()),Q.compare("active",.Eq,"1"))?
~~~

The source is an existing `ObjectSource`. Table, queryset and manager filters apply before the supplied Q and equality conditions. Use `Model.children` for a reverse foreign-key manager. Keyword `pk` refers to `id`. Return values follow the existing row layout with the primary key first. Missing matches raise `ShortcutError.Http404` and ambiguous single-object lookups raise `MultipleObjectsReturned`.

Supply an existing, migrated file-backed database. Each task opens a separate connection and closes it before returning. Do not expect uncommitted changes from a caller's transaction to be visible. The task API needs the file system, clock, random and task providers.

## Dispatch and sync-only operations

A `TaskView` registers server-selected handler names by HTTP method. For example, create a callback with `TaskView { name: "People", handlers: [(.Get,.Scheduled("people"))] }.as_view()?`. Supply a shareable `TaskViewHandlers` layer that implements `invoke` and accepts the name, owned request data and execution context.

Calling `callback.call(request)?` returns an immediate or pending reply. Resolve it once using `reply.resolve()?` to receive an `http.Response`. The caller owns the conversion between a web request and `TaskViewRequest`. GET supplies an implicit HEAD handler. OPTIONS and method rejection inherit the view's scheduling mode. Non-OPTIONS handlers must all use the same mode.

Use `ctx.sync_only` around synchronous operations inside a handler. The `ctx.list_sync` adapter checks before opening a database. Scheduled handlers raise `SynchronousOnlyOperation` unless the environment explicitly supplies a nonempty `DJANGO_ALLOW_ASYNC_UNSAFE` value. Prefer the task shortcuts. This guard covers the explicit adapters. It cannot intercept arbitrary synchronous calls elsewhere in the program.

## Cache references

Construct one `TaskCacheRegistry.new()?` per application and register any additional named `LocalCache` instances at startup. Move that registry into one `std.sync.Mutex`. Reuse this mutex across workers and release it with `Mutex.into_inner` on shutdown. Do not clone the registry. The opaque references from `aget_cache(store)?` and `aget_cache(store,"default")?` refer to the same registered cache. Use `handle.get(store,key)?` and `handle.set(store,key,value)?`. A handle from a different registry is rejected.

This API uses explicit application ownership and scoped worker tasks. It does not provide Python coroutine objects, thread-local globals, or an ambient event loop.
