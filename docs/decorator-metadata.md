# Decorator metadata

A `DecoratedMethod` declares its name, module, docstring and optional attributes. Call `decorate` with an ordered list of `MethodHook` entries. To wrap a named method on a `MethodClass`, pass `MethodDecorators.Ordered` to `decorate`, or supply `FunctionDecorator` entries to `decorate_functions`. Existing method attributes take precedence over newly applied attributes. When a single list contains multiple assignments to a new attribute, the first listed wrapper takes precedence.

Use `MethodDescriptor.bind` to bind a receiver. The bound method has the same metadata as its class entry. Use `call` for direct methods or `call_async` for task-backed methods. The underlying callback and its enter and leave hooks still run.

A plain `FunctionDecorator.wrap_function` gives the result the wrapper's name, documentation and attributes. Use `method_decorator()` to adapt that same decorator into a method hook that preserves existing method metadata.

These APIs cover typed method tables and their native callbacks. Arbitrary Python function attributes and mixed lazy, authorization and HTTP wrapper stacks are outside this API.
