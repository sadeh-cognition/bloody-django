"""Generate typed, native parsing and round-trip tests from Django 5.2.20."""

from contextlib import nullcontext
import datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import django
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.forms.widgets import DateTimeBaseInput
from django.utils.translation import get_language, override


root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / "tests"))
if django.get_version() != "5.2.20":
    raise ValueError("Format tests require Django 5.2.20")
settings.configure(SECRET_KEY="input-formats-only", LANGUAGE_CODE="en-us", USE_TZ=False)
django.setup()
from forms_tests.tests import test_input_formats  # noqa: E402


def q(value):
    return json.dumps(value, ensure_ascii=False).replace("$", "$$")


def typed(value):
    if isinstance(value, datetime.datetime):
        return f'.DateTime(FormMoment {{ date: {day(value.date())}, time: {clock(value.time())} }})'
    if isinstance(value, datetime.date):
        return f'.Date({day(value)})'
    if isinstance(value, datetime.time):
        return f'.Time({clock(value)})'
    raise TypeError(value)


def clock(value):
    return ("std.time.TimeOfDay { " + f"hour: {value.hour}, minute: {value.minute}, "
            f"second: {value.second}, nano: {value.microsecond * 1000}" + " }")


def day(value):
    return f'std.time.parse_date({q(str(value))})?'


def formats_for(kind):
    if get_language() is not None:
        return f'InputFormats.for_language({q(get_language())})'
    # The source tests disable translation when overriding the project defaults.
    defaults = getattr(settings, kind.upper() + "_INPUT_FORMATS")
    return "InputFormats { " + f"{kind.lower()}s: {q(defaults)}" + " }"


# The six simple tests in Django 5.2.20 construct the default field, even
# in the methods named "localized". Keep every original operation and add
# one separate Django comparison for each default or localized contract.
TEMPORAL_CASES = {
    "SimpleTimeFormatTests": (forms.TimeField, "timeField", "nl", "13.30:05", "25.30:05",
                              "23:59:59.123456", "24:00:00"),
    "SimpleDateFormatTests": (forms.DateField, "dateField", "de", "29.02.2024", "29.02.2023",
                              "02/29/2024", "02/29/2023"),
    "SimpleDateTimeFormatTests": (forms.DateTimeField, "dateTimeField", "de", "29.02.2024 13:30",
                                  "29.02.2023 13:30", "02/29/2024 23:59", "02/29/2024 24:00"),
}


def temporal_control(test):
    case = TEMPORAL_CASES.get(type(test).__name__)
    if not case:
        return
    cls, method, language, local, bad_local, plain, bad_plain = case
    if test._testMethodName not in ("test_" + method, "test_localized_" + method):
        return
    localized = test._testMethodName == "test_localized_" + method
    raw, bad = (local, bad_local) if localized else (plain, bad_plain)
    base = cls()
    with override(language if localized else "en-us"):
        field = cls(localize=localized)
        with test.assertRaises(ValidationError):
            field.clean(bad)
        parsed = field.clean(raw)
        display = field.widget.format_value(parsed)
    target = "bound"
    if localized:
        with test.assertRaises(ValidationError):
            base.clean(raw)
        kind = cls.__name__.removesuffix("Field")
        yield "// Compare the same value inside and outside its locale."
        yield f"assert bound.field.validate({q(raw)}).is_err()"
        yield f'let local = FormField {{ name: "value", kind: .{kind}, localized: true }}'
        yield f'let .Some(regional) = InputFormats.for_language({q(language)}).bind(local) else {{ assert false; return }}'
        target = "regional"
    else:
        yield "// Exercise the boundary of the default parser and widget."
    yield f"assert {target}.field.validate({q(bad)}).is_err()"
    yield f"let .Ok(control) = {target}.field.validate({q(raw)}) else {{ assert false; return }}"
    yield f"assert control == {typed(parsed)}"
    yield f"assert {target}.widget.format_value(control) == .Some({q(display)})"
    if localized:
        yield f"assert bound.widget.format_value(control) == .Some({q(base.widget.format_value(parsed))})"


def generate(test, label):
    lines, values = [], {}
    clean = forms.Field.clean
    display = DateTimeBaseInput.format_value

    def capture(field, raw):
        if not lines:
            kind = type(field).__name__.removesuffix("Field")
            if kind not in ("Date", "Time", "DateTime"):
                raise TypeError(kind)
            explicit = vars(field).get("input_formats", [])
            lines.append("let formats = " + formats_for(kind))
            lines.append(f'let spec = FormField {{ name: "value", kind: .{kind}, '
                         f'localized: {str(field.localize).lower()}, input_formats: {q(explicit)} }}')
            lines.append('let .Some(bound) = formats.bind(spec) else { assert false; return }')
        try:
            result = clean(field, raw)
        except ValidationError:
            lines.append(f"assert bound.field.validate({q(raw)}).is_err()")
            raise
        # Keep each actual parsed value live through its subsequent format call.
        ident = f"value{len(values)}"
        values[id(result)] = (result, ident)
        lines.append(f"let .Ok({ident}) = bound.field.validate({q(raw)}) else {{ assert false; return }}")
        lines.append(f"assert {ident} == {typed(result)}")
        return result

    def render(widget, value):
        text = display(widget, value)
        ident = values[id(value)][1]
        lines.append(f"assert bound.widget.format_value({ident}) == .Some({q(text)})")
        return text

    with (patch.object(forms.Field, "clean", capture),
          patch.object(DateTimeBaseInput, "format_value", render)):
        test.debug()
    if not values:
        raise ValueError(test.id())
    print(f'\ntest "{label} {test.id()}" {{')
    lines.extend(temporal_control(test))
    for line in lines:
        print("    " + line)
    print("}")


print("namespace briar\n")
print("// Generated by compatibility/port_input_formats.py from Django tests/forms_tests/tests/test_input_formats.py.")
print("// Copyright Django Software Foundation and contributors. See compatibility/LICENSE.Django.")
for obj in vars(test_input_formats).values():
    # In 5.2.20 translation.override(None) wraps these three classes in a
    # function. Django's unittest loader cannot invoke them by method label.
    # Replay the underlying tests explicitly, but classify them as partial.
    wrapped = getattr(obj, "__wrapped__", None)
    cls = wrapped or obj
    if not isinstance(cls, type) or cls.__module__ != test_input_formats.__name__:
        continue
    with override(None) if wrapped else nullcontext():
        cls.setUpClass()
        try:
            for method in unittest.defaultTestLoader.getTestCaseNames(cls):
                generate(cls(method), "related" if wrapped else "django")
        finally:
            cls.tearDownClass()
            cls.doClassCleanups()
