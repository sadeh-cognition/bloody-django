# Deferred functions, lazy objects and properties

The [typed API](../framework/utils_lazy.blood) separates repeated calls from one-time initialization. Keep each mutable object with the request or instance that owns its state.

| API | Evaluation | Use |
| --- | --- | --- |
| `Deferred.new(input,run)` | Every `call()` invokes `run` with mutable owned state. | Recompute a value each time it is consumed. |
| `LazyCell.new<T>()` | `resolve` caches a successful result until `clear()`. | Lazy database or filesystem reads that can fail. |
| `LazyObject.new(input,setup)` | `get()` invokes setup until it fills the cache. | Typed records or collections built from owned input. |
| `LazyObject.wrap(value)` | The first read populates its cache from the owned value. | An existing value with the same cache and copying interface. |

## Service-dependent loads

A cell accepts a fallible loader returning `Result<T,E>` in the current effect scope. This example assumes a database handle and a table called `user_profile`. An error leaves the cell uninitialized. Successful empty results are cached too.

```blood
let cell = LazyCell.new<Vec<Vec<str>>>()
let rows = cell.resolve(|| {
    try db_rows(mut db,"SELECT name FROM user_profile WHERE id = ?",["1"])
})
cell.clear()
```

See the [SQLite regression](../framework/utils_lazy_native_tests.blood) for a failed read, retry, cache hit after an update and explicit invalidation. The cell doesn't share state across requests or synchronize access across threads.

For a stored setup function, take the input and destination cell by mutable reference. Set the destination to finish initialization. An unset cell lets a later call retry. A `LazyCell<Option<str>>` distinguishes cached absence from an uninitialized slot. `duplicate()` and `deep_copy()` preserve unresolved state, and ordinary Blood records and vectors use value semantics. For shared handles, supply a custom copier to `deep_copy` for the cached payload.

## Mixed values

[LazyValue](../framework/utils_lazy_values.blood) uses [DataValue](../framework/utils_data.blood) for runtime result types. Choose `plain` for an eager operand, `deferred` for repeated computation, or `simple` for one-time setup. `deferred` optionally checks a list of allowed result kinds. `force()` returns the current value. An unevaluated simple object's `repr()` shows a loader label without executing the loader.

```blood
let values = LazyValue.wrap(.List([.Integer(1),.Integer(2)]))
values.set_item(.Integer(-1),.Integer(3))?
let last = values.item(.Integer(-1))?
```

Methods implement comparison, iteration, truth testing, negative indexing, list slices and mapping edits. Attribute lookup uses string-keyed mappings with optional missing-value and iteration callbacks. Recomputing values reject mutation. [Arithmetic helpers](../framework/utils_lazy_operators.blood) use checked 64-bit integers. Repetition defaults to a limit of 1,048,576 bytes or list items. Percent formatting supports one `%s` or `%r` argument and escaped `%%`.

## Property bindings

[CachedProperty](../framework/utils_lazy_properties.blood) uses an explicit `bind(name)` and caches per `PropertyOwner`. Reusing the same descriptor under another name returns a type error. Each instance needs its own owner. `owner.clear(name)` invalidates that property. `ClassProperty` dispatches to the class data even when the owner carries instance data. Use `getter` to replace the callback.

Blood callers use explicit methods and hooks. This API does not provide Python class identity, descriptor installation, inherited method discovery, transparent hash-key substitution, tracing or pickle protocols. [The direct test ports](../framework/utils_lazy_tests.blood) exercise both wrappers for each applicable inherited method.
