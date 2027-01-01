# Author Django migration files in Blood

`MigrationAuthor` writes Django-compatible migration modules from typed model declarations and a dependency graph. This is an optional export path for an application sharing schema changes with Django. Briar's SQLite executor continues to apply `NamedMigration` snapshots. The exporter never imports migrations or runs Python.

## Generate a migration

Supply one app, a trusted source directory and its complete list of current model definitions. Pass existing migrations as `MigrationProgram` values containing their keys, dependencies and ordered `SchemaChange` operations. Start with an empty history only for an app without migrations.

```blood
provide { std.sys.Host } {
    let entry = SchemaChange.create(Model {
        table: "Entry",
        fields: [Field { name: "title",kind: .Text,max_length: 255 }],
    })
    let author = MigrationAuthor {
        app: "journal",
        directory: "journal/migrations",
        models: [entry],
    }
    let preview = author.run_from_argv(["manage","makemigrations","journal","--dry-run"])?
    let result = author.run_from_argv(["manage","makemigrations","journal","--noinput"])?
    assert preview.value.is_none() && result.code == 0
    assert result.value.is_some()
}
```

This example creates `journal/migrations/0001_initial.py` and an empty package initializer if needed. The returned `CommandResult` contains captured stdout and stderr, exit status, and the published path in `value`. Source or graph validation failures are separate `GraphError` failures. Keep your typed history up to date between commands. Reading arbitrary Python into a schema graph is outside this API.

## Command options

- `makemigrations [app] [--name NAME] [--empty] [--check] [--dry-run] [--noinput]` compares historical project state with the configured definitions. Preview and check skip prompts and writes. Check returns exit status 1 when changes are pending.
- `makemigrations [app] --merge [--name NAME]` connects diverging leaves that share an ancestor. Review the branches for conflicting operations before accepting. A merge creates a dependency-only migration.
- `optimizemigration APP PREFIX [--check]` optimizes the selected module. Check returns 1 for a reducible module. In-place replacement requires the original file to match the unformatted output of its typed program exactly. An edited, reformatted or missing file is refused.
- `squashmigrations APP PREFIX [--no-optimize] [--noinput]` creates a replacement for a contiguous initial ancestor chain and keeps the originals. The replacement names every original and preserves external dependency keys. Only one unsquashed app history is accepted.

Interactive commands receive a sequence of answers as the second argument to `run_from_argv`. Missing answers cancel publication. A questioner can confirm field renames, select a one-off fill, retain a future manual correction for nullable alterations, or accept a unique callable default with a warning. Input is restricted to integers, Boolean literals and quoted strings. Automatic date fields also accept `timezone.now`. Python expressions are never evaluated.

Use `MigrationField.field_type` for AutoField, BigAutoField, CharField, TextField, IntegerField, BooleanField, PositiveIntegerField, SlugField, DateField, DateTimeField, FloatField or ForeignKey. The structured `attributes` strings `auto_now_add` and `timezone.now` represent automatic creation dates and persistent callable defaults. Foreign keys use SET_NULL for nullable columns and CASCADE otherwise. Verify these policies match your source app before export. The writer supports basic model and field creation, deletion, alteration and renaming, plus unique-together groups. Custom field implementations, opaque model options, index and constraint expressions and arbitrary defaults are outside the supported subset.

## Safety and integration

New modules use exclusive publication with a staged file. Optimizing an existing generated module uses an advisory lock, a bounded no-follow read, a byte comparison and an atomic replacement. Other writers must respect the same lock. Always use an application-owned directory. A configured formatter is a trusted executable path. The command invokes it with `--` and the generated path after publication. Launch or exit failures are reported on stderr.

Both optimization and squashing compare the original and resulting model states before publication. A data callback is represented by a `Barrier` carrying its function name. It blocks reductions across the callback and forces optimization into a new replacement file. The generated RunPython operation raises NotImplementedError until a developer supplies the original callback. Review its reverse operation as well. A state comparison cannot establish equivalent data transformations.

The optional `autodetector` callback overrides change detection for both source generation and `MigrationAuthor.migrate`. The latter runs the existing SQLite catalog for that same app and checks for outstanding model changes. The optional `history_probe` callback reports operational failures through the warning stream. Use `MigrationAuthor.state(key)` to inspect a historical ProjectState without executing any data callbacks.
