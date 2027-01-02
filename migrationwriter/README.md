# Typed migration operations

`migrationwriter` is a dependency-free Blood library. A Blood application
supplies a constructor signature and deconstructed values. The writer emits
Python operation expressions and headerless Django migration modules.

Include the app and library in a workspace.

```blood
Workspace { members: ["app", "migrationwriter"] }
```

Add `Dep { name: "migrationwriter" }` to the app's package dependencies.
For example, the following function serializes a required positional argument,
a keyword-only argument and an optional omitted default.

```blood
pub fn invoice_migration() -> str fails { migrationwriter.WriterError } {
    let operation = migrationwriter.Operation {
        signature: migrationwriter.Signature {
            origin: .Custom("billing.operations"), name: "SetRate",
            parameters: [
                migrationwriter.Parameter { name: "code" },
                migrationwriter.Parameter { name: "rate", optional: true },
                migrationwriter.Parameter { name: "active", keyword_only: true },
            ],
        },
        args: [.Text("EUR")],
        kwargs: [("active", .Boolean(true))],
    }
    let file = migrationwriter.Migration {
        dependencies: [("billing", "0001_initial")], operations: [operation],
    }
    file.render()?
}
```

Run `blood pkg lock --offline` from the workspace. The generated module
requires the declared Python classes when Django imports it. Use trusted module
paths and review generated migrations before deployment.

`operation.serialize(0)?` returns the expression and sorted, deduplicated
custom imports. Use `.Django` for operations exported by
`django.db.migrations`, even when a custom operation has the same name.
The first argument to `serialize` counts four-space indentation levels.

Values support null, booleans, signed 64-bit integers, strings, lists, tuples,
string-keyed dictionaries and nested operations. Set `Parameter.expand` for
arguments in Django's `serialization_expand_args`. Names use ASCII Python
identifiers. The package does not introspect Python signatures or execute
migration code. General Python object serialization, raw expressions, model
field objects and swappable dependencies are outside its scope.

## Verification

Run the library's tests from this directory with
`blood test --frozen --engine native --release`. From the repository root,
use the reference Python environment and the Django source archive pinned in
`compatibility/uv.lock` for the cross-language comparison.

```sh
python3 -B scripts/check_custom_writer.py \
    --archive /path/to/django-5.2.20.tar.gz \
    --reports /tmp/briar-writer-evidence
```

The check uses a fresh report directory. It compares nine exact operation
outputs and their imports, then verifies a complete migration containing
classes with overlapping names. It loads the emitted module only after a
byte-for-byte match against the headerless output of Django's own writer.
The tests run in release and AddressSanitizer modes. These results are
supplemental and leave the upstream test inventory unchanged.
