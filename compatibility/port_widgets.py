"""Replay Django's reviewed check_html methods and emit native widget assertions."""

import ast
import datetime
import importlib
import inspect
import json
from pathlib import Path
import sys
import textwrap
from unittest.mock import patch

import django
from django.conf import settings
from django.forms import ClearableFileInput, Form
from django.utils.safestring import SafeData
from django.utils.translation import get_language


root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / "tests"))
if django.get_version() != "5.2.20":
    raise ValueError("Widget ports require Django 5.2.20")
settings.configure(
    SECRET_KEY="widget-tests-only", USE_TZ=False, LANGUAGE_CODE="en-us",
    INSTALLED_APPS=["django.forms"], FORM_RENDERER="django.forms.renderers.TemplatesSetting",
    TEMPLATES=[{
        "BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
        "DIRS": [str(root / "tests/forms_tests/templates")],
    }],
)
django.setup()
from forms_tests.widget_tests.base import WidgetTest  # noqa: E402


def q(value):
    return json.dumps(str(value), ensure_ascii=False).replace("$", "$$")


def typed(value):
    if value is None:
        return ".Null"
    if isinstance(value, bool):
        return f".Boolean({str(value).lower()})"
    if isinstance(value, int):
        return f".Integer({q(value)})"
    if isinstance(value, (tuple, list)):
        return ".Many([" + ",".join(map(typed, value)) + "])"
    if isinstance(value, datetime.datetime):
        return f".DateTime(FormMoment {{ date: {day(value.date())}, time: {clock(value.time())} }})"
    if isinstance(value, datetime.date):
        return f".Date({day(value)})"
    if isinstance(value, datetime.time):
        return f".Time({clock(value)})"
    if isinstance(value, str):
        return f".Text({q(value)})"
    raise ValueError(f"Untranslated widget value of type {type(value)}")


def day(value):
    return f"std.time.parse_date({q(value)})?"


def clock(value):
    return ("std.time.TimeOfDay { " + f"hour: {value.hour}, minute: {value.minute}, "
            f"second: {value.second}, nano: {value.microsecond * 1000}" + " }")


def attributes(attrs):
    items = []
    for key, value in (attrs or {}).items():
        pair = f"name: {q(key)}, "
        if isinstance(value, bool):
            pair += f"flag: .Some({str(value).lower()})"
        else:
            pair += f"value: {q(value)}"
            if isinstance(value, SafeData):
                pair += ", safe: true"
        items.append("WidgetAttr { " + pair + " }")
    return "[" + ", ".join(items) + "]"


def options(choices, group=""):
    for value, label in choices:
        if isinstance(label, (tuple, list)):
            yield from options(label, value)
            continue
        data = f'value: {q("" if value is None else value)}, label: {q(label)}'
        if group:
            data += f", group: {q(group)}"
        if isinstance(label, SafeData):
            data += ", safe: true"
        yield "WidgetChoice { " + data + " }"


kinds = {
    "TextInput": "Text", "HiddenInput": "Hidden", "PasswordInput": "Password",
    "NumberInput": "Number", "CheckboxInput": "Checkbox", "MultipleHiddenInput": "MultipleHidden",
    "Textarea": "Textarea", "FileInput": "File", "ClearableFileInput": "ClearableFile",
    "ColorInput": "Color", "TelInput": "Tel", "SearchInput": "Search", "Input": "Input",
    "Select": "Select", "SelectMultiple": "SelectMultiple", "NullBooleanSelect": "NullBoolean",
    "RadioSelect": "Radio", "CheckboxSelectMultiple": "Checkboxes",
    "DateInput": "Date", "TimeInput": "Time", "DateTimeInput": "DateTime",
    "SplitDateTimeWidget": "SplitDateTime", "SplitHiddenDateTimeWidget": "SplitHiddenDateTime",
}


def config(widget, value):
    kind = kinds[type(widget).__name__]
    settings = [f"kind: .{kind}"]
    attrs = dict(widget.attrs)
    if "input_type" in vars(widget):
        attrs["type"] = widget.input_type
    if kind == "Textarea" and attrs == {"cols": "40", "rows": "10"}:
        attrs = {}
    if attrs:
        settings.append(f"attrs: {attributes(attrs)}")
    if widget.is_required:
        settings.append("required: true")
    if getattr(widget, "render_value", False):
        settings.append("render_password: true")
    if kind == "ClearableFile" and value is not None:
        settings.extend([f"file_url: {q(value.url)}", f"file_label: {q(value)}"])
        if widget.checked:
            settings.append("clear_checked: true")
    if kind != "NullBoolean" and hasattr(widget, "choices"):
        settings.append("choices: [" + ", ".join(options(widget.choices)) + "]")
    if get_language() != "en-us":
        settings.append(f"language: {q(get_language())}")
    if getattr(widget, "format", None):
        settings.append(f"format: {q(widget.format)}")
    if kind.startswith("Split"):
        for i, sub in enumerate(widget.widgets):
            if sub.attrs:
                key = "date_attrs" if i == 0 else "time_attrs"
                settings.append(f"{key}: {attributes(sub.attrs)}")
            if sub.format:
                key = "format" if i == 0 else "time_format"
                settings.append(f"{key}: {q(sub.format)}")
    return "Widget { " + ", ".join(settings) + " }"


def generate_fieldset(case):
    """Keep the original assertion and remove only layout whitespace between controls."""
    lines = []
    original = Form.render

    def capture(form, *args, **kwargs):
        output = original(form, *args, **kwargs)
        if args or kwargs:
            return output
        rows, hidden, controls = [], [], []
        for i, bound in enumerate(form):
            widget, value = bound.field.widget, bound.value()
            raw = ".Null" if isinstance(widget, ClearableFileInput) else typed(value)
            lines.append(f"let control{i} = {config(widget, value)}")
            lines.append(f"assert control{i}.use_fieldset() == {str(bound.use_fieldset).lower()}")
            field = f"FormField {{ name: {q(bound.name)}, required: {str(bound.field.required).lower()} }}"
            if form.is_bound:
                pairs = [f"({q(bound.name)}, {q(item)})" for item in form.data.getlist(bound.name)]
                raw = f"control{i}.value_from_data(QueryDict.from_pairs([{','.join(pairs)}]),{q(bound.name)})"
            controls.append(f"WidgetField {{ field: {field}, control: control{i}.clone(), value: {raw} }}")
            if bound.is_hidden:
                hidden.append(str(bound))
            elif bound.use_fieldset:
                rows.append(f"<fieldset>{bound.legend_tag()}{bound}</fieldset>")
            else:
                rows.append(f"{bound.label_tag()}{bound}")
        if rows:
            rows[-1] += "".join(hidden)
            expected = "".join(f"<div>{row}</div>" for row in rows)
        else:
            expected = "".join(hidden)
        case.assertHTMLEqual(expected, output)
        lines.append("let fields = [" + ", ".join(controls) + "]")
        lines.append("assert render_widget_fields(fields) == " + q(expected))
        return output

    case.setUp()
    try:
        with patch.object(Form, "render", capture):
            getattr(case, case._testMethodName)()
    finally:
        case.tearDown()
    if not lines:
        raise ValueError(case.id())
    print(f'\ntest "django {case.id()}" {{')
    for line in lines:
        print("    " + line)
    print("}")


def generate(case):
    lines = []
    original = case.check_html
    previous = None

    def record(widget, name, value, html="", attrs=None, strict=False, **kwargs):
        nonlocal previous
        # First require the upstream assertion against its literal fixture.
        # Then retain Django's exact whitespace and attribute order as well.
        original(widget, name, value, html, attrs, strict, **kwargs)
        expected = widget.render(name, value, attrs=attrs, renderer=case.django_renderer, **kwargs)
        if not lines and case._testMethodName == "test_render_value" and type(widget).__name__ in (
                "DateInput", "TimeInput", "DateTimeInput"):
            lines.append(f'let raw = FormField {{ name: {q(name)} }}')
            lines.append(f'assert raw.prepare_value({typed(value)}) == .Some({q(value)})')
        setup = config(widget, value)
        if previous != setup:
            lines.append(f"let control{len(lines)} = {setup}")
            previous = setup
            record.control = f"control{len(lines)-1}"
        if isinstance(value, SafeData):
            if type(widget).__name__ != "Textarea":
                raise ValueError("Unsupported safe value")
            render = f"render_textarea({q(name)}, HtmlValue {{ text: {q(value)}, safe: true }}, {attributes(attrs)})"
        else:
            raw = ".Null" if type(widget).__name__ == "ClearableFileInput" else typed(value)
            render = f"render({q(name)}, {raw}, {attributes(attrs)})"
        lines.append(f"assert {record.control}.{render} == {q(expected)}")

    case.check_html = record
    case.setUp()
    try:
        getattr(case, case._testMethodName)()
    finally:
        case.tearDown()
    if not lines:
        raise ValueError(case.id())
    # Mapping and generator normalization at the Python constructor boundary
    # isn't reproduced by a native vector. Keep these out of the named total.
    adapted = case._testMethodName == "test_choices_constructor_generator" or (
        type(case).__name__ in ("SelectTest", "RadioSelectTest")
        and case._testMethodName in ("test_render", "test_choices_optgroup", "test_choices_select_outer",
                                    "test_choices_select_inner"))
    label = "related" if adapted else "django"
    print(f'\ntest "{label} {case.id()}" {{')
    for line in lines:
        print("    " + line)
    print("}")


print("namespace briar\n")
print("// Generated by compatibility/port_widgets.py from Django 5.2.20 tests/forms_tests/widget_tests.")
print("// Copyright Django Software Foundation and contributors. See compatibility/LICENSE.Django.")
for path in sorted((root / "tests/forms_tests/widget_tests").glob("test_*.py")):
    if path.stem in ("test_multiwidget", "test_selectdatewidget"):
        continue
    module = importlib.import_module("forms_tests.widget_tests." + path.stem)
    for cls in vars(module).values():
        if not isinstance(cls, type) or cls.__module__ != module.__name__ or not issubclass(cls, WidgetTest):
            continue
        cls.setUpClass()
        try:
            for name, method in vars(cls).items():
                if not name.startswith("test_") or name in (
                    "test_render_as_subwidget", "test_render_check_test", "test_attrs_with_type"
                ):
                    continue
                if name in ("test_fieldset", "test_fieldset_with_unhidden_field"):
                    generate_fieldset(cls(name))
                    continue
                tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
                calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
                         and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                         and node.func.value.id == "self"}
                if (name == "test_render_value" and path.stem in ("test_dateinput", "test_timeinput", "test_datetimeinput")):
                    calls.discard("assertEqual")
                if "check_html" not in calls or calls - {"check_html", "widget", "subTest"}:
                    continue
                generate(cls(name))
        finally:
            cls.tearDownClass()
