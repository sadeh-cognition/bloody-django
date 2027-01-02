# Time zones in templates and forms

The optional [ZonedTemplate](../zoned/zoned_templates.blood) renderer accepts trusted text templates, tagged values and an explicit `ZoneContext`. Copy the non-test Blood files in `zoned` into a separate core workspace. Use the same zone data as the deployment environment. The Linux tests use `/usr/share/zoneinfo`.

~~~blood
provide { std.sys.Host } {
    let scope = ZoneContext.new(zoneinfo("Africa/Nairobi")?)
    let ctx = ZonedTemplate.new(scope)
    ctx.set("stamp",.Moment(scope.now()?))
    ctx.set("target",.Zone(zoneinfo("Europe/Paris")?))
    let label = ctx.render("{% load tz %}{{ stamp|timezone:target|date:'Y-m-d H:i:s O' }}")?
}
~~~

The renderer accepts text, variables, comments, `load tz`, `localtime`, `timezone`, `get_current_timezone` and `now`. It supports explicit `localtime`, `timezone`, `utc`, `date` and `time` filters. The default datetime format is `c`. The request context option exposes `TIME_ZONE`. The renderer escapes variable output and keeps assignments local to one render. It bounds nesting at 32 levels, input at 1 MiB and output at 4 MiB. It implements this subset separately from the general template engine.

Django 5.2.20's explicit time zone filters construct a datetime subclass without passing its repeated-hour flag. In Paris at 01:00 UTC on 27 October 2024, automatic localization renders 02:00 +01:00, whereas the explicit localtime filter renders 02:00 +02:00. This can change the observed instant in a chain of filters. The compatibility renderer reproduces that output. Retain the original UTC timestamp for storage and calculations. The regular Blood timezone conversions preserve the repeated-hour flag.

## Timestamp administration

The [ZonedAdmin](../zoned/zoned_admin.blood) adapter registers standard integer-key models with non-null UTC-backed SQLite datetime columns. It exposes a bounded changelist and change forms. Wrap dispatch in the normal authenticated gateway, configure staff and model permissions and supply a request-local zone. Use read-only fields for creation timestamps and mark an optional automatic update field read-only before registering it. The adapter checks CSRF and change access on writes, rejects ambiguous or nonexistent local times and persists UTC values. Other field types, nullable timestamps, fieldsets, custom keys and inline editing require separate handling.

## How to verify

From `compatibility` run these commands.

~~~sh
uv run --locked python -B zoned_ports.py --reports /tmp/briar-zoned-check
uv run --locked python -B ../scripts/check_zoned_templates.py
~~~

Use a fresh reports directory. The first runner accepts `--archive /path/to/django-5.2.20.tar.gz`. The [case factories](../scripts/translation_settings.py) handle five classes decorated with `translation.override(None)`. This decorator makes the public class name a function. Ordinary discovery missed the methods. The runner invokes each original factory with the method name, verifies its class and identity and runs under the same translation override. Its separate results leave the SQLite and PostgreSQL inventories unchanged.

The [31 original methods](../zoned/labels) cover 12 form input format cases, 13 template cases and six admin cases. The native package reuses the [full 36-test forms file](../framework/forms_input_formats_tests.blood). The 24 already credited form cases count only once. The differential check compares 768 renderings across six pairs of time zones in both time zone modes, including spring transitions, repeated hours, midnight, fractional offsets and fractional seconds.
