# Model callbacks and template lookups

## Model registration

`AppRegistryState.lazy_model_operation(callback, keys)` waits for the first unresolved key, then checks the next one when the model registers. Arguments retain their original order, including repeated keys. An empty list calls the callback immediately. Multiple callbacks may wait on the same model, and a callback can register another model.

The callback receives the registry and a list of `RegisteredAppModel` handles. A handle identifies a registration in that registry by position and normalized name, with any supplied schema attached. The comparison with Django's `AppsTests.test_lazy_model_operation` checks each of the three registration stages. Further tests cover cloned registries, reentrant callbacks and unrelated registrations.

## Model properties

Declare a property or descriptor with `ModelMember.accessor`. Pass the ancestor classes to `ModelClass.attribute_namespace(ancestors)` in resolution order. The first declaration wins, so a plain field can hide an inherited property. Discovery never calls getters. Use `ModelNamespace.attribute` for class access or pass a `DbInstance` for instance access. A descriptor can reject access through the class. By default `pk` resolves to the actual primary key.

The `PropertyNamesTests.test_person` port checks the inherited property on an instance, the error from class access and the names discovered on the abstract model.

## Template sorting

`Record.set_sort_source` accepts a `SortSource` made of string-keyed mappings, sequences of `TemplateItem` and objects implementing `TemplateAccess`. Both `dictsort` and `dictsortreversed` use `Record.sort_property`. Each dotted component tries item lookup before attribute access. A private component fails before any callback. Bound methods keep their receiver and callback. Sorting never invokes the method.

Integer keys index sequences. Numeric-looking strings remain strings. This API has a 64-component limit and does not provide general Python reflection or integer indexing into scalar strings. Incomparable aggregates are rejected. The `FunctionTests.test_property_resolver` port exercises six successful and seven rejected lookups. A template regression sorts nested objects both ways and rejects a method as an ordering key.
