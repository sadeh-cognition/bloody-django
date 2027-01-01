# System checks

Use a `CheckRegistry` to collect configuration issues before serving traffic or applying migrations. A command returns a [CommandResult](management.md). Its status is nonzero if any visible issue meets the selected failure level. Callers must act on this status. Registering a check alone does not block application startup.

```blood
let checks = CheckRegistry {}
checks.register(Deployment.from_settings(settings).system_check())?
checks.register(SystemCheck {
    name: "public_paths",tags: ["urls"],
    issues: check_url_settings("/static/","/uploads/")
})?
let result = checks.run_from_argv(["manage","check","--deploy","--fail-level","WARNING"])?
```

This example assumes the caller has constructed `settings`. The built-in deployment adapter uses the security policy as configured in that snapshot. Rebuild the registry after changing settings. This is a local configuration check. It cannot verify DNS, proxy rules, permissions or the services actually running in a deployment.

## Scope and output

- To defer a check, set `run` to `.Some(callback)`. A callback has signature `fn(CheckScope) -> Vec<CheckMessage>`. An empty list of apps includes all registered apps. An empty database list requests no database checks. Run any I/O separately and provide the resulting issues through `SystemCheck.issues`.
- Pass the installed app labels and database aliases to `run_from_argv`. Repeat `--database` to include multiple aliases. Unknown aliases, apps, flags and levels fail with `CommandError`.
- `--tag` or `-t` selects checks matching any supplied tag. Each selected check runs once. `--deploy` adds deployment-only checks. `--list-tags` lists the available tags in sorted order. Unknown tags produce a nonzero result.
- `--fail-level` accepts `DEBUG`, `INFO`, `WARNING`, `ERROR` and `CRITICAL`. The default is `ERROR`. Pass specific identifiers in the `silenced` argument to count matching issues without printing them or failing on them.
- Use `run_checks()` for structured output. It includes silenced issues. Use `command()` or `check_report()` for the grouped, sorted report. When visible issues exist the output goes to `stderr`. A clean summary goes to `stdout`.

## Sources of diagnostics

| Input | Check |
| --- | --- |
| Models and admin | Convert existing `ModelCheck` and `AdminCheck` results with `.message()`. |
| Application routes | Use `UrlDeclaration.from_route()` for ordinary Briar routes. Supply relative path components, nested children and `url_namespace` before flattening Django declarations. `check_url_config()` examines include boundaries, duplicate namespaces, slashes, brackets and common regex migration errors. |
| Public prefixes | `check_url_settings()` checks the final slash in static and media URLs. |
| Languages | `check_language_codes()` accepts typed scalar configuration values. `LanguagePolicy.check_default()` checks the default against the available languages and supported variants. |
| Uploads and caches | `check_upload_temp_dir()` inspects an optional directory. `CacheSettings.check()` checks the default alias and absolute file paths. `CacheSettings.exposure()` compares resolved file-cache paths with media and static directories. A static directory pair contains its URL prefix and local path. Keep file caches in private locations even if the check passes. |
| Templates | `check_template_settings()` combines backend errors, verifies `string_if_invalid` and reports ambiguous template tag library names within each backend. Supply both discovered and explicit library aliases. |

Apps supply explicit typed declarations and callbacks. The registry does not import Python, infer module contents, or introspect Python call signatures. Settings checks return diagnostic text that can include paths or invalid values. Keep this output in administrative tools.

## Optional Pillow dependency

For deployments that use Python's Pillow library, call
`FieldDeconstructSpec.check_pillow` with a trusted, absolute interpreter path.
The check imports `PIL.Image` with Python's isolated mode and returns
`fields.E210` on import failure. It reports an interpreter error on a failed
launch or timeout. Other field kinds skip the probe. The Blood test uses
`/usr/bin/python3` on Linux. Ordinary framework startup does not launch Python.
