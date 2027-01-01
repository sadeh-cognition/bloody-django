"""Replay reviewed Django tests and emit native Blood tests with immutable expectations.

Run under compatibility's locked Python environment with the verified Django
5.2.20 checkout as the first argument. Only the generated file is needed by Blood.
"""
from __future__ import annotations

import ast
import datetime
import decimal
import importlib
import inspect
import json
import re
import sys
import textwrap
import unittest
import uuid
from contextlib import ExitStack
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import django
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import formats

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / "tests"))
assert django.get_version() == "5.2.20"
settings.configure(
    SECRET_KEY="forms-tests-only",
    USE_TZ=False,
    LANGUAGE_CODE="en-us",
    TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates"}],
)
django.setup()
from forms_tests.field_tests import FormFieldAssertionsMixin  # noqa: E402

# These modules' simple tests exercise clean(), has_changed(), bound widget HTML
# and field attributes. Python class identity and custom subclasses are excluded.
kinds = {
    "DurationField": "Duration",
    "DateField": "Date", "TimeField": "Time", "DateTimeField": "DateTime",
    "BooleanField": "Boolean", "CharField": "Text", "ChoiceField": "Select",
    "TypedChoiceField": "Select", "MultipleChoiceField": "MultipleSelect",
    "TypedMultipleChoiceField": "MultipleSelect", "IntegerField": "Integer",
    "NullBooleanField": "NullBoolean", "EmailField": "Email", "UUIDField": "Uuid",
    "GenericIPAddressField": "IpAddress", "RegexField": "Regex", "SlugField": "Slug",
    "URLField": "Url", "FloatField": "Float", "DecimalField": "Decimal",
}
skip = set("""
overflow_translation durationfield_render durationfield_prepare_value
form_field l10n_date_changed l10n_invalid_date_in form_label_association datefield_strptime
change_regex_after_init boolean_picklable charfield_length_not_int charfield_widget_attrs clean_non_string
choicefield_callable_may_evaluate_to_different_values choicefield_enumeration
typedchoicefield_special_coerce typedmultiplechoicefield_special_coerce
integerfield_subclass nullbooleanfield_2 nullbooleanfield_3 nullbooleanfield_4
emailfield_unable_to_set_strip_kwarg generic_ipaddress_invalid_arguments
urlfield_unable_to_set_strip_kwarg custom_validator_longer_max_length
floatfield_widget_attrs decimalfield_widget_attrs get_regex
""".split())
# Typed inputs, callable providers and grouped choices are exercised directly
# by forms_choices_tests.blood and forms_typed_tests.blood.
skip.update("""
charfield_1 charfield_2 integerfield_2 choicefield_4 choicefield_mapping
choicefield_grouped_mapping choicefield_grouped_mapping_inner_dict
choicefield_callable choicefield_callable_mapping choicefield_callable_grouped_mapping
multiplechoicefield_3
""".split())
partial = set()


def q(x):
    return json.dumps(str(x), ensure_ascii=False).replace("\\u0000", "\\0").replace("$", "$")


def wire(value):
    return q("" if value is None else value)


def vector(items):
    return "[" + ", ".join(wire(x) for x in items or []) + "]"


def clock_value(x):
    return (
        f"std.time.TimeOfDay {{ hour: {x.hour}, minute: {x.minute}, "
        f"second: {x.second}, nano: {x.microsecond * 1000} }}"
    )


def duration_value(delta):
    micros = delta.seconds * 1_000_000 + delta.microseconds
    return f"FormDuration {{ days: {delta.days}, micros: {micros} }}"


def typed(x):
    if isinstance(x, datetime.timedelta):
        return f".Duration({duration_value(x)})"
    if isinstance(x, datetime.datetime):
        day = f"std.time.parse_date({q(x.date())})?"
        clock = clock_value(x.time())
        zone = x.utcoffset()
        minutes = ".None" if zone is None else f".Some({int(zone.total_seconds() // 60)})"
        return f".DateTime(FormMoment {{ date: {day}, time: {clock}, offset_minutes: {minutes} }})"
    if isinstance(x, datetime.date):
        return f".Date(std.time.parse_date({q(x)})?)"
    if isinstance(x, datetime.time):
        return f".Time({clock_value(x)})"
    if x is None:
        return ".Null"
    if isinstance(x, bool):
        return f".Boolean({str(x).lower()})"
    if isinstance(x, int):
        return f".Integer({q(x)})"
    if isinstance(x, float):
        return f".Float({x!r})"
    if isinstance(x, decimal.Decimal):
        return f".Decimal({q(format(x.normalize(), 'f'))})"
    if isinstance(x, list):
        return ".Many([" + ", ".join(map(typed, x)) + "])"
    if isinstance(x, uuid.UUID):
        return f".Uuid(std.Uuid.parse({q(x)})?)"
    assert isinstance(x, str), x
    return f".Text({q(x)})"


def declaration(field):
    kind = kinds[type(field).__name__]
    result = ['name: "f"', f"kind: .{kind}"]
    for key in ["required", "disabled", "strip", "allow_unicode", "unpack_ipv4"]:
        value = getattr(field, key, key in ("strip", "required"))
        if value != (key in ("strip", "required")):
            result.append(f"{key}: {str(value).lower()}")
    if getattr(field, "empty_value", "") is None:
        result.append("null_empty: true")
    compiled_regex = getattr(field, "_port_compiled_regex", False)
    if hasattr(field, "regex") and not compiled_regex:
        result.append(f"pattern: {q(field.regex.pattern)}")
    if field._port_kwargs.get("input_formats"):
        result.append(f"input_formats: {vector(field.input_formats)}")
    if kind == "IpAddress":
        protocol = field._port_kwargs.get("protocol", "both").lower()
        if protocol != "both":
            result.append("protocol: ." + {"ipv4": "V4", "ipv6": "V6"}[protocol])
    if kind == "Url":
        result.append(f"assume_scheme: {q(field.assume_scheme)}")
    if "Select" in kind:
        if hasattr(field, "coerce"):
            result.append("coerce: ." + {int:"Integer", float:"Float", bool:"Boolean", str:"Text"}[field.coerce])
        opts = []
        for key, label in field.choices:
            if isinstance(label, (list, tuple)):
                opts.extend(label)
            else:
                opts.append((key, label))
        if opts:
            result.append("choices: [" + ", ".join(f"({q(k)}, {q(v)})" for k,v in opts) + "]")
    numeric = []
    for key in ["min_length", "max_length", "min_value", "max_value", "step_size", "max_digits", "decimal_places"]:
        value = getattr(field, key, None)
        if value is None:
            continue
        if key == "max_length" and key not in field._port_kwargs:
            continue
        if key == "decimal_places":
            numeric.append(f"{key}: .Some({value})")
        elif key == "max_digits":
            numeric.append(f"{key}: {value}")
        elif kind in ("Float", "Decimal"):
            name = {"min_value": "minimum", "max_value":"maximum", "step_size":"step"}[key]
            numeric.append(f"{name}: {q(value)}")
        else:
            result.append(f"{key}: {value}")
    if field.localize:
        result.append("localized: true")
        numeric.append("decimal_separator: " + q(formats.get_format("DECIMAL_SEPARATOR")))
        if settings.USE_THOUSAND_SEPARATOR:
            numeric.append("thousands_separator: " + q(formats.get_format("THOUSAND_SEPARATOR")))
    if numeric:
        result.append("numeric: NumericOptions { " + ", ".join(numeric) + " }")
    base = "FormField { " + ", ".join(result) + " }"
    if compiled_regex:
        ignore_case = ", true" if (field.regex.flags & re.IGNORECASE) else ""
        return f"FormField.with_compiled_regex({base}, ValidatorPattern.compile({q(field.regex.pattern)}{ignore_case})?)"
    return base


class Widget(HTMLParser):
    """Match Django's HTML comparison by ignoring attribute order."""

    def handle_starttag(self, tag, attrs):
        order = ["type", "name", "id", "disabled", "required", "min", "max", "step", "minlength", "maxlength", "value"]
        data = dict(attrs)
        assert not set(data) - set(order)
        self.parts.append("<" + tag)
        for key in order:
            if key in data:
                self.parts.append(" " + key + (f'="{data[key]}"' if data[key] is not None else ""))
        self.parts.append(">")

    def handle_data(self, data):
        self.parts.append(data)

    def handle_endtag(self, tag):
        self.parts.append("</" + tag + ">")


class Trace:
    def __init__(self, case):
        self.lines = []
        self.fields = {}
        self.case = case
        self.method = getattr(case, case._testMethodName)
        self.source = textwrap.dedent(inspect.getsource(self.method))

    def record(self, field):
        key = declaration(field)
        if key not in self.fields:
            name = f"field{len(self.fields)}"
            self.fields[key] = name
            self.lines.append(f"let {name} = {key}")
        return self.fields[key]

    def widget(self, test, field, expected):
        parsed = Widget()
        parsed.parts = []
        parsed.feed(expected)
        self.lines.append(f'assert {self.record(field)}.widget("") == {q("".join(parsed.parts))}')
        return original_widget(test, field, expected)

    def wrap(self, cls, method):
        original = getattr(cls, method)
        trace = self

        def invoke(field, *args, **kwargs):
            if method == "__init__":
                original(field, *args, **kwargs)
                field._port_kwargs = kwargs
                raw_regex = args[0] if args else kwargs.get("regex")
                field._port_compiled_regex = isinstance(field, forms.RegexField) and isinstance(raw_regex, re.Pattern)
                return
            name = trace.record(field)
            raw = args[0]
            many = isinstance(field, forms.MultipleChoiceField)
            temporal = isinstance(raw, (datetime.date, datetime.time, datetime.timedelta))
            if isinstance(field, forms.DurationField) and isinstance(raw, int):
                temporal = True
            if method == "has_changed":
                value = original(field, *args, **kwargs)
                call, convert = ("changed_many", vector) if many else ("has_changed", wire)
                if temporal:
                    call, convert = "changed_value", typed
                    trace.lines.append(f"assert {name}.{call}({convert(raw)}, {wire(args[1])}) == {str(value).lower()}")
                    return value
                trace.lines.append(f"assert {name}.{call}({convert(raw)}, {convert(args[1])}) == {str(value).lower()}")
                return value
            call = f"{name}.validate_many({vector(raw)})" if many and isinstance(raw, (tuple,list)) else f"{name}.validate({wire(raw)})"
            if temporal:
                call = f"{name}.validate_value({typed(raw)})"
            if raw is None:
                call = f"{name}.validate_optional(.None)"
            try:
                value = original(field, *args, **kwargs)
            except ValidationError as error:
                if len(error.messages) > 1 and not isinstance(field, forms.GenericIPAddressField):
                    expected = vector(error.messages)
                    trace.lines.append(f"assert {name}.errors({wire(raw)}) == {expected}")
                else:
                    # IP validation checks only the length diagnostic in this case.
                    trace.lines.append(f"assert {call} == .Err({q(error.messages[-1])})")
                raise
            trace.lines.append(f"assert {call} == .Ok({typed(value)})")
            return value
        return invoke

    def properties(self):
        # Also port the original assertions on the configured limits. Blood
        # represents an unspecified integer bound with the endpoint sentinel.
        mapping = {"min_value": "std.i64.MIN", "max_value": "std.i64.MAX", "max_length": "0", "min_length": "0"}
        for node in ast.walk(ast.parse(self.source)):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in ("assertEqual", "assertIsNone"):
                continue
            target = node.args[0]
            if not isinstance(target, ast.Attribute) or target.attr not in (*mapping, "max_digits", "decimal_places", "step_size"):
                continue
            assert len(self.fields) == 1
            declaration_text, name = next(iter(self.fields.items()))
            prop = target.attr
            missing = len(node.args) == 1
            expected = None if missing else eval(compile(ast.Expression(node.args[1]), "expected", "eval"), {"decimal": decimal})
            if prop == "max_length":
                prop = "length_limit()"
                value = str(expected or 0)
            elif prop == "decimal_places":
                prop, value = "numeric.decimal_places", f".Some({expected})"
            elif prop == "max_digits":
                prop, value = "numeric.max_digits", str(expected)
            elif "kind: .Float," in declaration_text or "kind: .Decimal," in declaration_text:
                prop = "numeric." + {"min_value":"minimum","max_value":"maximum","step_size":"step"}[prop]
                value = q("" if missing else expected)
            else:
                value = mapping[prop] if missing else str(expected)
            self.lines.append(f"assert {name}.{prop} == {value}")

    def emit(self, cls):
        with ExitStack() as stack:
            for method in ["__init__", "clean", "has_changed"]:
                stack.enter_context(patch.object(cls, method, self.wrap(cls, method)))
            stack.enter_context(patch.object(FormFieldAssertionsMixin, "assertWidgetRendersTo", lambda *args: self.widget(*args)))
            self.method()
        self.properties()
        if not self.lines:
            raise ValueError(self.case.id())
        label = "related" if self.case._testMethodName[5:] in partial else "django"
        return f'test "{label} {self.case.id()}" {{\n    ' + "\n    ".join(self.lines) + "\n}\n"


original_widget = FormFieldAssertionsMixin.assertWidgetRendersTo
blocks = ["""namespace briar

// Generated by compatibility/port_forms.py from verified Django 5.2.20 tests.
// Copyright Django Software Foundation and contributors. See compatibility/LICENSE.Django.
// Submitted scalar inputs are represented as wire strings, with absence encoded
// as an empty value. Equal-looking assertions may cover different Python types.
"""]
for clsname in kinds:
    module = importlib.import_module(f"forms_tests.field_tests.test_{clsname.lower()}")
    cls = getattr(forms, clsname)
    case_class = getattr(module, clsname + "Test")
    for test in unittest.defaultTestLoader.loadTestsFromTestCase(case_class):
        suffix = test._testMethodName[5:]
        if suffix in skip:
            continue
        if suffix in ("choicefield_choices_default", "uuidfield_4"):
            continue
        blocks.append(Trace(test).emit(cls))


def duration_tests():
    """Trace the upstream parser and formatter separately and preserve round trips."""
    from utils_tests import test_dateparse, test_duration

    for cls in [
        test_dateparse.DurationParseTests,
        test_duration.TestDurationString,
        test_duration.TestISODurationString,
        test_duration.TestParseDurationRoundtrip,
        test_duration.TestParseISODurationRoundtrip,
    ]:
        module = inspect.getmodule(cls)
        for case in unittest.defaultTestLoader.loadTestsFromTestCase(cls):
            lines = []
            formatted = {}

            def record_format(delta, iso=False):
                formatter = duration_iso_string if iso else duration_string
                expected = formatter(delta)
                value = duration_value(delta)
                call = f"{value}.format({str(iso).lower()})"
                formatted[expected] = call
                lines.append(f"assert {call} == {q(expected)}")
                return expected

            def record_parse(value):
                delta = parse_duration(value)
                call = f"parse_form_duration({formatted.get(value, q(value))})"
                if delta is None:
                    lines.append(f"assert {call}.is_err()")
                else:
                    lines.append(f"assert {call} == .Ok({duration_value(delta)})")
                return delta

            parse_duration = module.parse_duration
            with ExitStack() as stack:
                stack.enter_context(patch.object(module, "parse_duration", record_parse))
                if module is test_duration:
                    duration_string = module.duration_string
                    duration_iso_string = module.duration_iso_string
                    stack.enter_context(patch.object(module, "duration_string", record_format))
                    stack.enter_context(patch.object(module, "duration_iso_string", lambda v: record_format(v, True)))
                getattr(case, case._testMethodName)()
            assert lines, case.id()
            yield f'test "django {case.id()}" {{\n    ' + "\n    ".join(lines) + "\n}\n"


def temporal_tests():
    from utils_tests import test_dateparse as suite

    for case in unittest.defaultTestLoader.loadTestsFromTestCase(suite.DateParseTests):
        name = case._testMethodName.removeprefix("test_")
        original = getattr(suite, name)
        lines = []

        def capture(value):
            call = f"{name}({q(value)})"
            try:
                result = original(value)
            except ValueError:
                lines.append(f"assert (try {call}) is .Err(.Invalid)")
                raise
            if result is None:
                lines.append(f"assert {call}?.is_none()")
            else:
                inner = typed(result).split("(", 1)[1][:-1]
                lines.append(f"assert {call}? == .Some({inner})")
            return result

        with patch.object(suite, name, capture):
            getattr(case, case._testMethodName)()
        assert lines, case.id()
        yield f'test "django {case.id()}" {{\n    ' + "\n    ".join(lines) + "\n}\n"


blocks.extend(temporal_tests())
blocks.extend(duration_tests())
print("\n".join(blocks))
