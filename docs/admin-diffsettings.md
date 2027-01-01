# Comparing application settings

`DiffSettingsCommand` compares a live or named configuration against defaults.
It emits a `CommandResult` with separate output, error text and exit status.
Keep this administrative command private. Settings values can include secrets
and are printed without redaction.

```blood
let local = Settings { allowed_hosts: ["public.example"],append_slash: false }
let cmd = DiffSettingsCommand {
    defaults: SettingsModule.from_http(Settings {}),
    current: SettingsModule.from_http(local),
}
let diff = cmd.run_from_argv(["manage","diffsettings","--output=unified"])
assert diff.code == 0
assert diff.stdout.contains("- APPEND_SLASH = True\n+ APPEND_SLASH = False\n")
```

`SettingsModule.from_http` exports the web configuration's allowed hosts,
append-slash behavior and trusted CSRF origins. Supply project settings,
including defaults, as typed pairs of names and `DataValue` values.

```blood
let defaults = SettingsModule { values: [("DEBUG",.Bool(false))] }
let production = SettingsModule { values: [("ENDPOINT",.Text("/api/"))] }
let staging = SettingsModule { values: [("ENDPOINT",.Text("/preview/"))] }
let cmd = DiffSettingsCommand {
    defaults,
    profiles: [("project.production",production),("project.staging",staging)],
}
let diff = cmd.invoke(["--settings=project.staging","--default=project.production"])?
assert diff.stdout == "ENDPOINT = '/preview/'\n"
```

A module may also supply `dynamic`, a function returning
`Vec<(str,DataValue)>` at invocation. Explicit values take precedence. Both
sides inherit the global defaults. The default comparison uses the current
module. The names given to `--settings` and `--default` must be registered
in `profiles`. Unknown names return an error. This API has no dependency
on Python modules or the process environment.

Only public uppercase keys appear, sorted by name. The default hash format
adds a trailing `###` to custom settings. With `--all`, unchanged defaults
appear with a leading `###`. Unified output prefixes removals, additions
and unchanged lines with `-`, `+` and space. A default-only entry from
a custom comparison profile is omitted when absent from the current module.
Values use Briar's `DataValue.repr()` representation. String quoting,
floating point formatting and set ordering can differ from Python.
