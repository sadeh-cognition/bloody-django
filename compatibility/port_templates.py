"""Generate native static template tests from Django 5.2.20's literal assertions.

Only inspect source via ast. Do not execute test files or interpolate arbitrary
Python expressions. Reject whole methods if a statement cannot be represented.
"""
import argparse
import ast
import csv
import datetime
import decimal
import json
from urllib.parse import urljoin
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = Path.home() / ".cache/briar/django-source/django-5.2.20/tests/template_tests"


# Literal assertions for which the current native implementation is incomplete.
# This list is reviewed manually. Generation does not run Blood or suppress
# new failures. Pass --candidates to exercise every translatable test.
PENDING = set()


# Only test fixture libraries are mapped here. Their callable implementations
# below are confined to generated tests, never registered by the framework.
LIBRARIES = {
    "template_tests.templatetags.custom": "django_custom_library",
    "template_tests.templatetags.testtags": "django_tags_library",
    "template_tests.templatetags.subpackage.echo": "django_echo_library",
}


class LiteralTuple(list):
    pass


class Safe(str):
    pass


def quote(text):
    return '"' + "".join(
        f"\\x{ord(c):02x}" if ord(c) < 32 and c not in "\r\n\t"
        else "$$" if c == "$" else json.dumps(c, ensure_ascii=False)[1:-1]
        for c in str(text)
    ) + '"'


REFERENCE = datetime.datetime(2024, 1, 15, 12, 0)
LOCAL = ZoneInfo("America/Chicago")
UTC_CLOCK = REFERENCE.replace(tzinfo=LOCAL)
CLOCK_VALUES = {
    "self.now": REFERENCE,
    "self.today": REFERENCE.date(),
    "self.now_tz": UTC_CLOCK,
    "self.now_tz_i": UTC_CLOCK.astimezone(datetime.timezone(datetime.timedelta(minutes=195))),
}


class FixtureObject:
    def __init__(self, owner):
        self.owner = owner


class TemplateSource(str):
    pass


def catalog_translations(folder, language, identifiers):
    """Extract plain, contextual and two-form PO records from test fixtures."""
    path = folder / language / "LC_MESSAGES/django.po"
    for stanza in path.read_text().split("\n\n"):
        messages = {}
        for line in stanza.splitlines():
            field, sep, value = line.partition(" ")
            if sep and field in ("msgctxt", "msgid", "msgid_plural", "msgstr", "msgstr[0]", "msgstr[1]"):
                messages[field] = ast.literal_eval(value)
        if messages.get("msgid") not in identifiers:
            continue
        for key, translation in (("msgid", "msgstr"), ("msgid", "msgstr[0]"), ("msgid_plural", "msgstr[1]")):
            if key in messages and translation in messages:
                args = [language]
                if "msgctxt" in messages:
                    args.append(messages["msgctxt"])
                if len(args) > 1:
                    yield (f'    catalog.add_context({quote(language)}, ContextMessage {{ context: {quote(args[1])}, '
                           f'id: {quote(messages[key])}, translation: {quote(messages[translation])} }})')
                else:
                    yield f'    catalog.add({quote(language)}, {quote(messages[key])}, {quote(messages[translation])})'


def activation_case(method, cls):
    """Translate the locale scopes and compiled template lifetimes in non-setup i18n tests."""
    if not any(ast.unparse(b) == "MultipleLocaleActivationTestCase" for b in cls.bases) and not (
            len(method.decorator_list) == 1 and ast.unparse(method.decorator_list[0]).startswith("override_settings(LOCALE_PATHS=")):
        raise ValueError
    lines = ["let engine = Templates.new()", "let ctx = Context.new()", 'django_test_locale(mut ctx, "en")']
    templates = {}
    pending = {}
    checks = 0

    def compile_source(expr, label):
        if not (isinstance(expr, ast.Call) and ast.unparse(expr.func) in ("Template", "self.get_template")
                and len(expr.args) == 1 and not expr.keywords):
            raise ValueError
        text = literal(expr.args[0], {})
        if type(text) is not str:
            raise ValueError
        lines.append(f'engine.add({quote(label)}, {quote(text)})')
        return label

    def render_expr(call):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "render"
                and len(call.args) == 1 and not call.keywords):
            raise ValueError
        source = call.func.value
        if isinstance(source, ast.Name):
            key = templates[source.id]
        else:
            key = compile_source(source, "inline")
            lines.append('engine.prepare_name("inline")?')
        ctx = call.args[0]
        if not isinstance(ctx, ast.Call) or ast.unparse(ctx.func) != "Context" or len(ctx.args) > 1 or ctx.keywords:
            raise ValueError
        values = literal(ctx.args[0], {}) if ctx.args else {}
        return key, values

    def walk(statements, language):
        nonlocal checks
        for st in statements:
            if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
                continue
            if isinstance(st, ast.With):
                expr = st.items[0].context_expr
                if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "self.assertRaisesMessage":
                    if len(st.items) != 1 or len(st.body) != 1 or ast.unparse(expr.args[0]) != "TemplateSyntaxError":
                        raise ValueError
                    failed = st.body[0]
                    if not isinstance(failed, ast.Expr):
                        raise ValueError
                    compile_source(failed.value, "invalid")
                    msg = literal(expr.args[1], pending)
                    lines.extend(["{", '    let .Err(issue) = try engine.check_template("invalid") else { fail TemplateError.Syntax }',
                                  '    assert issue.failure == .Syntax', f'    assert issue.message.contains({quote(msg)})', "}"])
                    checks += 1
                    continue
                new = language
                deactivate = False
                for item in st.items:
                    call = item.context_expr
                    if not (isinstance(call, ast.Call) and ast.unparse(call.func) == "translation.override" and len(call.args) == 1):
                        raise ValueError
                    new = literal(call.args[0], {"self._old_language": "en"})
                    for kw in call.keywords:
                        if kw.arg != "deactivate":
                            raise ValueError
                        deactivate = bool(ast.literal_eval(kw.value))
                    lines.append(f'ctx.set("LANGUAGE_CODE", {quote(new)})')
                walk(st.body, new)
                lines.append(f'ctx.set("LANGUAGE_CODE", {quote("" if deactivate else language)})')
                continue
            if isinstance(st, ast.Assign) and len(st.targets) == 1:
                target = ast.unparse(st.targets[0])
                # Each method has a fresh catalog, independent of global gettext state.
                if ast.unparse(st) in ("trans_real._active = Local()", "trans_real._translations = {}"):
                    continue
                if target == "rendered":
                    if target in pending:
                        raise ValueError
                    pending[target] = render_expr(st.value)
                elif target == "msg":
                    pending[target] = literal(st.value, {})
                else:
                    templates[target] = compile_source(st.value, target)
                    lines.append(f'engine.prepare_name({quote(target)})?')
                continue
            if not isinstance(st, ast.Expr) or not isinstance(st.value, ast.Call):
                raise ValueError
            call = st.value
            if ast.unparse(call.func) != "self.assertEqual" or len(call.args) != 2 or call.keywords:
                raise ValueError
            arg, expected = call.args
            key, values = pending.pop(arg.id) if isinstance(arg, ast.Name) else render_expr(arg)
            lines.extend(["{", "    let ctx = ctx.clone()"])
            for name, value in values.items():
                lines.extend(bind_value(name, value))
            lines.extend([f'    assert engine.render({quote(key)}, ctx)? == {quote(literal(expected, {}))}', "}"])
            checks += 1

    walk(method.body, "en")
    if not checks or "rendered" in pending:
        raise ValueError
    return lines


def namespace_case(method, decorator):
    """Compile the real URL tag, with request namespace and current_app overrides."""
    body = list(method.body)
    if ast.unparse(body.pop(0)) != "request = self.request_factory.get('/')":
        raise ValueError
    code = ['let ctx = Context.new()', 'django_template_routes(mut ctx)']
    if ast.unparse(body[0]).startswith("request.resolver_match = resolve("):
        path = ast.literal_eval(body.pop(0).value.args[0])
        code.extend([f'let .Some(info) = resolve(ctx.routes, {quote(path)}) else {{ fail TemplateError.Missing }}',
                     'ctx.set_current_app("app", info.name.split(":")[0])'])
    if ast.unparse(body[0]).startswith("request.current_app = "):
        current = ast.literal_eval(body.pop(0).value)
        code.append(f'ctx.set_current_app("app", {quote(current or "")})')
    load, context, render, assertion = body
    if not (ast.unparse(load).startswith("template = self.engine.get_template(")
            and ast.unparse(context) == "context = RequestContext(request)"
            and ast.unparse(render) == "output = template.render(context)"
            and ast.unparse(assertion).startswith("self.assertEqual(output, ")):
        raise ValueError
    templates = ast.literal_eval(decorator.args[0])
    key = ast.literal_eval(load.value.args[0])
    expected = ast.literal_eval(assertion.value.args[1])
    code.extend(["let engine = Templates.new()", f"engine.add({quote(key)}, {quote(templates[key])})",
                 f'check_django_render(move engine, [DjangoRender {{ key: {quote(key)}, ctx: move ctx, expected: {quote(expected)}, '
                 f'invalid: {quote(expected)}, check: true, error: "" }}])?'])
    return code


def include_error_case(method, decorator, constants):
    templates = {}
    for arg in decorator.args:
        templates.update(literal(arg, constants))
    statements = [st for st in method.body if not (isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant))]
    values = {}
    if ast.unparse(statements[0]).startswith("context = Context("):
        values = ast.literal_eval(statements.pop(0).value.args[0])
    key = None
    if ast.unparse(statements[0]).startswith("template = self.engine.get_template("):
        key = ast.literal_eval(statements.pop(0).value.args[0])
    if len(statements) != 1 or not isinstance(statements[0], ast.With):
        raise ValueError
    check = statements[0]
    if len(check.body) != 1 or len(check.items) != 1:
        raise ValueError
    error = {"self.assertRaises(TemplateDoesNotExist)": "Missing", "self.assertRaises(TemplateSyntaxError)": "Syntax",
             "self.assertRaises(RuntimeError)": "Library"}[ast.unparse(check.items[0].context_expr)]
    call = check.body[0]
    action = "diagnose_render" if key else "diagnose"
    if key:
        if ast.unparse(call) not in ("template.render(Context({}))", "template.render(Context())", "template.render(context)"):
            raise ValueError
    elif ast.unparse(call).startswith("self.engine.get_template("):
        key = ast.literal_eval(call.value.args[0])
    else:
        raise ValueError
    if key not in templates:
        raise ValueError
    code = ["let engine = Templates.new()", 'engine.register("bad_tag", django_bad_library())', "let ctx = Context.new()"]
    for name, template in templates.items():
        code.append(f'engine.add({quote(name)}, {quote(template)})')
    for name, value in values.items():
        code.extend(bind_value(name, value))
    if action == "diagnose_render":
        code.append(f"engine.prepare_name({quote(key)})?")
    code.append(f'check_django_render(move engine, [DjangoRender {{ key: {quote(key)}, ctx: move ctx, expected: "", '
                f'invalid: "", check: false, error: "{action}", category: .{error} }}])?')
    return code


class QueryInput:
    def __init__(self, value):
        self.value = value


class RequestInput:
    def __init__(self, path, values=None):
        self.query = QueryInput(values if values is not None else path.partition("?")[2])


class RequestValues(dict):
    def __init__(self, request, context=None):
        super().__init__(context or {})
        self["request.GET"] = request.query


def query_steps(body, names):
    """Unroll only literal cases from the QueryStringTagTests helper."""
    for statement in body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name):
            names[statement.targets[0].id] = literal(statement.value, names)
        elif isinstance(statement, ast.For) and not statement.orelse:
            rows = literal(statement.iter, names)
            if not isinstance(rows, list) or not rows or len(rows) > 64:
                raise ValueError
            targets = statement.target.elts if isinstance(statement.target, ast.Tuple) else [statement.target]
            if not all(isinstance(t, ast.Name) for t in targets):
                raise ValueError
            for row in rows:
                local = names.copy()
                local.update(zip((t.id for t in targets), row if isinstance(statement.target, ast.Tuple) else [row], strict=True))
                yield from query_steps(statement.body, local)
        elif isinstance(statement, ast.With) and len(statement.items) == 1:
            check = statement.items[0].context_expr
            if not isinstance(check, ast.Call) or ast.unparse(check.func) != "self.subTest":
                raise ValueError
            yield from query_steps(statement.body, names)
        elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call):
            call = statement.value
            if ast.unparse(call.func) != "self.assertRenderEqual":
                raise ValueError
            args = list(call.args)
            if len(args) == 2 and len(call.keywords) == 1 and call.keywords[0].arg == "expected":
                args.append(call.keywords[0].value)
            elif call.keywords:
                raise ValueError
            key, context, expected = [literal(x, names) for x in args]
            if not isinstance(context, dict) or type(expected) is not str:
                raise ValueError
            yield key, context, expected
        else:
            raise ValueError


def localized_statements(body, language="en"):
    for st in body:
        if isinstance(st, ast.With) and len(st.items) == 1:
            call = st.items[0].context_expr
            if isinstance(call, ast.Call) and ast.unparse(call.func) == "translation.override":
                if len(call.args) != 1 or call.keywords or not isinstance(call.args[0], ast.Constant):
                    raise ValueError
                yield from localized_statements(st.body, call.args[0].value)
                continue
        yield st, language


def django_catalog(source):
    """Read language names and translations from pinned Django fixtures, independently of expected text."""
    root = source.parents[1] / "django"
    locale = root / "conf/locale"
    info = next(ast.literal_eval(stmt.value) for stmt in ast.parse((locale / "__init__.py").read_bytes()).body
                if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "LANG_INFO")
    yield "priv fn django_test_locale(mut ctx: Context, language: str) {"
    yield "    let catalog = Catalog.new()"
    # Keep fixtures small. Include the language metadata exercised in the
    # upstream renderings plus a bidirectional and right-to-left locale.
    languages = ("cs", "de", "en", "es", "fa", "fi", "fr", "hu", "it", "nl", "no", "ru", "sl")
    for lang in languages:
        row = info[lang]
        yield (f'    catalog.language(LanguageInfo {{ code: {quote(lang)}, name: {quote(row["name"])}, '
               f'name_local: {quote(row["name_local"])}, bidi: {str(row["bidi"]).lower()} }})')
    inputs = [
        ("de", root / "contrib/admin/locale", ["Page not found"]),
        ("de", root / "contrib/auth/locale", ["Password"]),
        ("ru", root / "contrib/admin/locale", ["%(counter)s result"]),
        ("cs", locale, [info[lang]["name"] for lang in languages]),
    ]
    for language, folder, keys in inputs:
        lines = (folder / language / "LC_MESSAGES/django.po").read_text().splitlines()
        for key in keys:
            lookup = f'msgid "{key}"'
            if lookup not in lines:
                continue
            index = lines.index(lookup) + 1
            if lines[index].startswith("msgid_plural"):
                index += 1
            field, value = lines[index].split(" ", 1)
            if field not in ("msgstr", "msgstr[0]"):
                raise ValueError(f"Unexpected PO metadata for {key}")
            yield f'    catalog.add({quote(language)}, {quote(key)}, {quote(ast.literal_eval(value))})'
    for lang in ("fr", "nl", "de"):
        yield from catalog_translations(locale, lang, {"Yes", "No", "yes,no,maybe"})
    extra = source.parent / "i18n/other/locale"
    yield from catalog_translations(extra, "fr", {"My name is %(person)s.", "My other name is %(person)s."})
    yield from catalog_translations(extra, "de", {
        "May", "%(number)s super result", "There are %(num_comments)s comments",
        "The result was %(percent)s%%", "%(percent)s%% represents %(num)s object",
    })
    yield "    ctx.localize(catalog, language)"
    yield "}\n"


class LazyText:
    def __init__(self, value, callback="django_lazy_identity"):
        self.value = value
        self.callback = callback

    def native(self):
        return f'HtmlValue {{ text: {quote(self.value)}, resolve: .Some({self.callback}) }}'


class LazyMessage(str):
    pass


class EmptyObject:
    pass


class LiteralSet(list):
    pass


def literal(expr, names):
    if isinstance(expr, ast.Set):
        return LiteralSet(literal(v, names) for v in expr.elts)
    if isinstance(expr, ast.Call) and not expr.keywords:
        fn = ast.unparse(expr.func)
        if fn == "self.now_tz.tzinfo.tzname" and ast.unparse(expr.args[0]) == "self.now_tz":
            return CLOCK_VALUES["self.now_tz"].tzname()
        if fn == "timezone.get_fixed_timezone" and len(expr.args) == 1:
            return datetime.timezone(datetime.timedelta(minutes=ast.literal_eval(expr.args[0])))
        if fn == "gettext_lazy" and len(expr.args) == 1:
            return LazyMessage(literal(expr.args[0], names))
        if fn == "lazystr" and len(expr.args) == 1:
            return LazyText(literal(expr.args[0], names))
        if fn == "object" and not expr.args:
            return EmptyObject()
        if fn == "complex" and len(expr.args) == 2:
            return complex(*[ast.literal_eval(v) for v in expr.args])
        if fn == "float" and len(expr.args) == 1 and isinstance(expr.args[0], (ast.Constant, ast.UnaryOp)):
            return float(ast.literal_eval(expr.args[0]))
        if fn == "lazy" and len(expr.args) == 2 and ast.unparse(expr.args[1]) == "str":
            return {
                "lambda string: string": "django_lazy_identity",
                "lambda string: 'Header\\n\\n' + string": "django_lazy_header",
                "lambda string: '<script>this</script>' + string": "django_lazy_script",
                "lambda url: 'www.' + url": "django_lazy_www",
            }[ast.unparse(expr.args[0])]
        if isinstance(expr.func, ast.Name) and isinstance(names.get(fn), str) and names[fn].startswith("django_lazy_"):
            if len(expr.args) != 1:
                raise ValueError
            return LazyText(literal(expr.args[0], names), names[fn])
        if fn == "dict" and not expr.args:
            return {}
        if isinstance(expr.func, ast.Attribute) and expr.func.attr == "join" and len(expr.args) == 1:
            return literal(expr.func.value, names).join(literal(expr.args[0], names))
    if isinstance(expr, ast.Call) and ast.unparse(expr.func) in ("date","time","datetime") and expr.keywords:
        factory = {"date": datetime.date, "time": datetime.time, "datetime": datetime.datetime}[ast.unparse(expr.func)]
        if len(expr.keywords) != 1 or expr.keywords[0].arg != "tzinfo":
            raise ValueError
        return factory(*(literal(v, names) for v in expr.args), tzinfo=literal(expr.keywords[0].value, names))
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mult):
        left = literal(expr.left, names)
        right = literal(expr.right, names)
        if type(left) is int and type(right) is int and abs(left * right) < 2**64:
            return left * right
        if type(left) is list and type(right) is int and 0 <= right <= 256:
            return left * right
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Div):
        a,b = literal(expr.left, names), literal(expr.right, names)
        if type(a) is float and type(b) is float and b != 0:
            return a/b
        raise ValueError
    if isinstance(expr, ast.Lambda) and ast.unparse(expr) == "lambda: 'foo bar'":
        return FixtureObject("lambda")
    if isinstance(expr, ast.Call) and not expr.args and not expr.keywords:
        owner = ast.unparse(expr.func)
        if owner in ("SomeClass", "SilentGetItemClass", "SilentAttrClass", "TestObj", "SafeClass", "UnsafeClass", "UTF8Class"):
            return FixtureObject(owner)
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mod):
        mask = literal(expr.left, names)
        param = literal(expr.right, names)
        if type(mask) is str and type(param) is str and mask.count("%") == 1 and "%r" in mask:
            return mask % param
    if isinstance(expr, ast.JoinedStr):
        parts = []
        for field in expr.values:
            if isinstance(field, ast.Constant):
                parts.append(field.value)
            elif (isinstance(field, ast.FormattedValue) and field.conversion == -1 and field.format_spec is None
                  and isinstance(field.value, ast.Name)):
                parts.append(str(literal(field.value, names)))
            else:
                raise ValueError
        return "".join(parts)
    if isinstance(expr, ast.DictComp) and ast.unparse(expr) == "{i: i * 2 for i in range(3)}":
        return {i: i * 2 for i in range(3)}
    if isinstance(expr, ast.Call) and not expr.keywords:
        function = ast.unparse(expr.func)
        if isinstance(expr.func, ast.Attribute) and expr.func.attr == "format" and isinstance(expr.func.value, ast.Constant):
            pattern = expr.func.value.value
            if len(expr.args) != 1 or pattern.count("{") != 1 or pattern.count("}") != 1 or "{}" not in pattern:
                raise ValueError
            return pattern.replace("{}", literal(expr.args[0], names))
        if function == "self.engine.from_string" and len(expr.args) == 1:
            value = literal(expr.args[0], names)
            if type(value) is not str:
                raise ValueError
            return TemplateSource(value)
        if function == "QueryDict" and len(expr.args) <= 1:
            return QueryInput(literal(expr.args[0], names) if expr.args else "")
        if function == "self.request_factory.get" and 1 <= len(expr.args) <= 2:
            return RequestInput(*(literal(arg, names) for arg in expr.args))
        if function == "RequestContext" and 1 <= len(expr.args) <= 2:
            return RequestValues(*(literal(arg, names) for arg in expr.args))
        if function == "float" and len(expr.args) == 1 and ast.unparse(expr.args[0]) == "'inf'":
            return float("inf")
        if function == "date_format" and len(expr.args) == 1:
            day = literal(expr.args[0], names)
            months = ("Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec.")
            return f"{months[day.month-1]} {day.day}, {day.year}"
    if isinstance(expr, ast.Attribute):
        return names[ast.unparse(expr)]
    if isinstance(expr, ast.BinOp):
        lhs = literal(expr.left, names)
        rhs = literal(expr.right, names)
        if isinstance(expr.op, ast.Mod) and isinstance(lhs, str) and isinstance(rhs, LiteralTuple):
            if lhs.count("%d") != len(rhs) or "%" in lhs.replace("%d", "") or not all(type(v) is int for v in rhs):
                raise ValueError
            return lhs % tuple(rhs)
        if isinstance(expr.op, ast.Add) and isinstance(lhs, (str, datetime.date, datetime.timedelta)):
            return lhs + rhs
        if isinstance(expr.op, ast.Sub) and type(lhs) is int and type(rhs) is int:
            return lhs - rhs
        if isinstance(expr.op, ast.Sub) and isinstance(lhs, (datetime.date, datetime.timedelta)):
            return lhs - rhs
        if isinstance(expr.op, ast.Mult) and isinstance(lhs, str) and isinstance(rhs, int) and len(lhs)*rhs < 4096:
            return lhs * rhs
        raise ValueError
    if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "timedelta":
        return datetime.timedelta(*(literal(v, names) for v in expr.args),
                                  **{kw.arg: literal(kw.value, names) for kw in expr.keywords})
    if isinstance(expr, ast.Constant):
        return expr.value
    if isinstance(expr, ast.Name):
        return names[expr.id]
    if isinstance(expr, ast.Dict):
        return {literal(k, names): literal(v, names) for k, v in zip(expr.keys, expr.values)}
    if isinstance(expr, ast.Tuple):
        return LiteralTuple(literal(x, names) for x in expr.elts)
    if isinstance(expr, ast.List):
        return [literal(x, names) for x in expr.elts]
    if isinstance(expr, ast.Call) and not expr.keywords:
        function = ast.unparse(expr.func)
        if function == "urljoin" and len(expr.args) == 2:
            return urljoin(*(literal(v, names) for v in expr.args))
        if function in ("datetime.now", "date.today") and not expr.args:
            return REFERENCE if function == "datetime.now" else REFERENCE.date()
        if function == "list" and len(expr.args) == 1:
            return list(literal(expr.args[0], names))
        if function == "Decimal" and len(expr.args) == 1:
            return decimal.Decimal(literal(expr.args[0], names))
        if function in ("datetime", "date", "time"):
            factory = {"datetime": datetime.datetime, "date": datetime.date, "time": datetime.time}[function]
            return factory(*(literal(v, names) for v in expr.args))
        if function == "range":
            seq = range(*(literal(v, names) for v in expr.args))
            if len(seq) > 1024:
                raise ValueError
            return list(seq)
    if isinstance(expr, ast.UnaryOp):
        return ast.literal_eval(expr)
    if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "mark_safe" and len(expr.args) == 1 and not expr.keywords:
        return Safe(literal(expr.args[0], names))
    raise ValueError


def native_item(v):
    if isinstance(v, list):
        items = ", ".join(native_item(item) for item in v)
        kind = "tuple" if type(v) is LiteralTuple else "list"
        return f'TemplateItem {{ text: "{len(v)}", kind: "{kind}", children: [{items}] }}'
    if isinstance(v, LazyText):
        return f'TemplateItem {{ text: "", lazy: .Some({v.native()}) }}'
    if isinstance(v, LazyMessage):
        return native_item(LazyText(str(v)))
    if isinstance(v, dict) and not v:
        return 'TemplateItem { text: "{}", kind: "mapping" }'
    kind = {int: "integer", TemplateSource: "template", bool: "boolean", type(None): "none", str: "text", Safe: "text"}[type(v)]
    return f'TemplateItem {{ text: {quote(v)}, safe: {str(type(v) is Safe).lower()}, kind: "{kind}" }}'


def val(x):
    if isinstance(x, LazyText):
        return f'TemplateValue {{ text: "", lazy: .Some({x.native()}) }}'
    if isinstance(x, LazyMessage):
        return f'TemplateValue {{ text: {quote(x)}, kind: "message" }}'
    if isinstance(x, EmptyObject):
        return 'TemplateValue { text: "opaque object", kind: "object" }'
    if isinstance(x, dict):
        fields = [f'TemplateEntry {{ key: {quote(k)}, value: {native_item(v)}, integer_key: {str(type(k) is int).lower()} }}'
                  for k,v in x.items() if type(k) in (str,int)]
        if len(fields) != len(x):
            raise ValueError
        return 'TemplateValue { text: "{}", kind: "mapping", fields: [' + ", ".join(fields) + '] }'
    if isinstance(x, datetime.timedelta) and x.seconds == 0 and x.microseconds == 0:
        return f'TemplateValue {{ text: "{x.days}", kind: "days" }}'
    if isinstance(x, LiteralSet):
        return f'TemplateValue {{ text: "{len(x)}", list: true, kind: "set", items: [' + ", ".join(map(native_item, x)) + "] }"
    if isinstance(x, list):
        return "template_sequence([" + ", ".join(map(native_item, x)) + "], " + str(isinstance(x, LiteralTuple)).lower() + ")"
    if isinstance(x, datetime.datetime) and x.tzinfo:
        return f'TemplateValue {{ text: {quote(x.isoformat())}, kind: "instant" }}'
    kind = {str: "text", decimal.Decimal: "decimal", float: "number", complex: "complex", datetime.datetime: "datetime", datetime.date: "date", datetime.time: "time", Safe: "text", bool: "boolean", int: "integer", type(None): "none"}[type(x)]
    return f'TemplateValue {{ text: {quote(x)}, kind: "{kind}", safe: {str(type(x) is Safe).lower()} }}'


def bind_value(name, data):
    if type(name) not in (str,int):
        raise ValueError
    if (isinstance(data, dict) and list(data) == ["callable"] and isinstance(data["callable"], FixtureObject)
            and data["callable"].owner == "lambda"):
        data = FixtureObject("dict")
    if isinstance(data, LazyMessage):
        return [f'    ctx.set_message({quote(name)}, {quote(data)})']
    if isinstance(data, FixtureObject):
        return [f"    ctx.set_object({quote(name)}, django_fixture_object, {quote(data.owner)})"]
    if isinstance(data, TemplateSource):
        return [f"    ctx.set_template({quote(name)}, {quote(data)})"]
    if isinstance(data, RequestInput):
        return bind_value(f"{name}.GET", data.query)
    if isinstance(data, QueryInput):
        if isinstance(data.value, dict):
            pairs = ", ".join(f"({quote(k)}, {quote(v)})" for k,v in data.value.items())
            return [f"    ctx.set_query(QueryDict.from_pairs([{pairs}]), {quote(name)})"]
        if type(data.value) is not str:
            raise ValueError
        return [f"    ctx.set_query(QueryDict.parse({quote(data.value)}), {quote(name)})"]
    if isinstance(data, dict):
        if all(type(key) in (str,int) and type(value) in (str,int,Safe) for key,value in data.items()):
            fields = []
            for key, value in data.items():
                kind = "integer" if type(value) is int else "text"
                item = f'TemplateItem {{ text: {quote(value)}, kind: "{kind}", safe: {str(type(value) is Safe).lower()} }}'
                fields.append(f'TemplateEntry {{ key: {quote(key)}, value: {item}, integer_key: {str(type(key) is int).lower()} }}')
            return [f"    ctx.set_mapping({quote(name)}, [" + ", ".join(fields) + "])"]
        return [line for field, value in data.items() for line in bind_value(f"{name}.{field}", value)]
    if isinstance(data, list) and data and all(isinstance(item, list) for item in data):
        lines = []
        for idx, row in enumerate(data):
            if row and all(isinstance(value, list) for value in row):
                child = f"{name}[{idx}]"
                lines += bind_value(child, row)
                lines += ["    {", "        let item = Record.new()", f'        item.set_list("", {quote(child)})',
                          f"        ctx.append({quote(name)}, move item)", "    }"]
                continue
            if any(type(value) not in (str,int,Safe) for value in row):
                raise ValueError
            items = ", ".join(f'TemplateItem {{ text: {quote(value)}, kind: "{("integer" if type(value) is int else "text")}", safe: {str(type(value) is Safe).lower()} }}' for value in row)
            lines.append(f"    ctx.append_tuple({quote(name)}, [{items}])")
        return lines
    if isinstance(data, list) and data and all(isinstance(item, dict) for item in data):
        lines = []
        for idx, record in enumerate(data):
            lines.append("    {")
            lines.append("        let item = Record.new()")
            for key, value in record.items():
                if type(value) is datetime.date:
                    lines.append(f'        item.set_item({quote(key)}, TemplateItem {{ text: {quote(value)}, kind: "date" }})')
                    continue
                if isinstance(value, list):
                    child = f"{name}[{idx}].{key}"
                    lines.extend(["    " + line for line in bind_value(child, value)])
                    lines.append(f"        item.set_list({quote(key)}, {quote(child)})")
                    continue
                if type(value) not in (str, int):
                    raise ValueError
                lines.append(f"        item.set({quote(key)}, {quote(value)})")
            lines.append(f"        ctx.append({quote(name)}, move item)")
            lines.append("    }")
        return lines
    return [f"    template_bind(mut ctx, {quote(name)}, {val(data)})"]


def render(method, decorator, libraries, constants, routes=False, tag_name=None, i18n=False, query=False):
    if not decorator.args or decorator.keywords:
        raise ValueError
    templates = {}
    for arg in decorator.args:
        templates.update(literal(arg, constants))
    names = dict(constants)
    if tag_name in ("trans", "blocktrans"):
        # The upstream setup decorators run every method with BOTH spellings.
        if tag_name == "trans":
            templates = {k: v.replace("{% translate ", "{% trans ") for k, v in templates.items()}
        else:
            templates = {k: v.replace("{% blocktranslate ", "{% blocktrans ").replace("{% endblocktranslate %}", "{% endblocktrans %}") for k,v in templates.items()}
    if tag_name:
        names["tag_name"] = tag_name
    locales = {}
    code = ["let engine = Templates.new()", "let steps: Vec<DjangoRender> = []"]
    for alias, library in sorted(libraries.items()):
        if library in LIBRARIES:
            code.append(f"engine.register({quote(alias)}, {LIBRARIES[library]}())")
    if len(decorator.args) == 1 and isinstance(decorator.args[0], ast.Name) and decorator.args[0].id == "inheritance_templates":
        code.append("django_inheritance_sources(mut engine)")
    else:
        for name, source in templates.items():
            code.append(f"engine.add({quote(name)}, {quote(source)})")

    def add_step(expr, expected=None, invalid=None, error="", extra=""):
        args = list(expr.args)
        if len(expr.keywords) == 1 and expr.keywords[0].arg == "context" and len(args) == 1:
            args.append(expr.keywords[0].value)
        elif expr.keywords:
            raise ValueError
        if not 1 <= len(args) <= 2:
            raise ValueError
        key = literal(args[0], names)
        ctx = literal(args[1], names) if len(args) == 2 else {}
        if key not in templates or not isinstance(ctx, dict):
            raise ValueError
        code.extend(["{", "    let ctx = Context.new()"])
        if not i18n and id(expr) in locales and locales[id(expr)] != "en":
            code.append(f'    ctx.set("LANGUAGE_CODE", {quote(locales[id(expr)])})')
        if i18n:
            code.append(f"    django_test_locale(mut ctx, {quote(locales.get(id(expr), 'en'))})")
        if "settings.STATIC_URL" in constants:
            code.append('    ctx.static_url = "/static/"')
            code.append('    ctx.media_url = "/media/"')
        if routes:
            code.append("    django_template_routes(mut ctx)")
        if any(isinstance(v, ast.Call) and ast.unparse(v.func) == "self.now_tz.tzinfo.tzname" for v in ast.walk(method)):
            code.append(f'    ctx.set_zone_name({quote(CLOCK_VALUES["self.now_tz"].tzname())})')
        if "self.now" in constants:
            code.append('    ctx.set_reference_time(std.time.parse_rfc3339("2024-01-15T18:00:00Z")?, -21600)?')
        for name, data in ctx.items():
            code.extend(bind_value(name, data))
        want = "" if expected is None else expected
        alternate = want if invalid is None else invalid
        code.append(f"    steps.push(DjangoRender {{ key: {quote(key)}, ctx: move ctx, expected: {quote(want)}, "
                    f"invalid: {quote(alternate)}, check: {str(expected is not None).lower()}, error: {quote(error)}{extra} }})")
        code.append("}")

    checks = 0
    renders = 0
    export = ""
    if query and not any(isinstance(n, ast.Call) and ast.unparse(n.func) == "self.assertRaisesMessage" for n in ast.walk(method)):
        for key, context, expected in query_steps(method.body, names):
            names["query_context"] = context
            add_step(ast.Call(args=[ast.Constant(value=key), ast.Name(id="query_context")], keywords=[]), expected)
            renders += 1
            checks += 1
        statements = []
    else:
        statements = list(localized_statements(method.body))
    if len(statements) == 1 and isinstance(statements[0][0], ast.Expr) and isinstance(statements[0][0].value, ast.Call):
        group = statements[0][0].value
        if ast.unparse(group.func) == "self.check_values" and not group.keywords and list(templates) == ["t"]:
            for args in group.args:
                value, expected = literal(args, names)
                names["value_ctx"] = {"value": value}
                add_step(ast.Call(args=[ast.Constant(value="t"), ast.Name(id="value_ctx")], keywords=[]), expected)
                checks += 1
                renders += 1
            statements = []
    for index, (st, locale) in enumerate(statements):
        invalid_result = None
        # A word-count assertion followed by a membership assertion for
        # every word. Require the complete final statement group.
        rest = [item for item, _ in statements[index:]]
        if (len(rest) == 3 and isinstance(st, ast.Assign) and len(st.targets) == 1
                and isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Attribute)
                and st.value.func.attr == "split" and len(st.value.args) == 1 and not st.value.keywords):
            target = ast.unparse(st.targets[0])
            sep = literal(st.value.args[0], names)
            expr = literal(st.value.func.value, names)
            assertion, loop = rest[1:]
            if not isinstance(assertion, ast.Expr) or not isinstance(assertion.value, ast.Call):
                raise ValueError
            call = assertion.value
            if (ast.unparse(call.func) != "self.assertEqual" or len(call.args) != 2 or call.keywords
                    or ast.unparse(call.args[0]) != f"len({target})" or not isinstance(loop, ast.For)
                    or ast.unparse(loop.iter) != target or len(loop.body) != 1 or loop.orelse):
                raise ValueError
            count = literal(call.args[1], names)
            item = ast.unparse(loop.target)
            if (type(count) is not int or count < 0 or sep != " " or not isinstance(expr, ast.Call)
                    or ast.unparse(loop.body[0]) != f"self.assertIn({item}, WORDS)"):
                raise ValueError
            words = constants["WORDS"]
            if not all(type(w) is str and " " not in w for w in words):
                raise ValueError
            add_step(expr, extra=f", count: {count}, allowed: {quote(' '.join(words))}")
            checks += 1
            break
        if isinstance(st, ast.If) and ast.unparse(st.test) == "self.engine.string_if_invalid" and len(st.body) == len(st.orelse) == 1:
            alternate = st.body[0]
            st = st.orelse[0]
            if isinstance(st, ast.With) and isinstance(alternate, ast.With):
                if not (len(st.body) == len(alternate.body) == len(st.items) == len(alternate.items) == 1
                        and ast.unparse(st.body[0]) == ast.unparse(alternate.body[0])
                        and ast.unparse(st.items[0].context_expr) == "self.assertRaises(TemplateSyntaxError)"
                        and ast.unparse(alternate.items[0].context_expr) == "self.assertRaises(TemplateDoesNotExist)"
                        and ast.unparse(st.body[0].value.func) == "self.engine.render_to_string"):
                    raise ValueError
                add_step(st.body[0].value, error="diagnose_render", extra=", category: .Syntax, alternate: .Some(.Missing)")
                renders += 1
                checks += 1
                continue
            if not isinstance(st, ast.Expr) or not isinstance(alternate, ast.Expr) or not isinstance(alternate.value, ast.Call):
                raise ValueError
            variant = alternate.value
            if (ast.unparse(variant.func) != "self.assertEqual" or len(variant.args) != 2 or variant.keywords
                    or not isinstance(st.value, ast.Call) or not st.value.args
                    or ast.unparse(variant.args[0]) != ast.unparse(st.value.args[0])):
                raise ValueError
            invalid_result = literal(variant.args[1], names)
            if type(invalid_result) is not str:
                raise ValueError
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            expr = st.value
            if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "self.engine.get_template" and st.targets[0].id == "template":
                names["template"] = literal(expr.args[0], names)
            elif isinstance(expr, ast.Call) and ast.unparse(expr.func) == "self.engine.render_to_string":
                names[st.targets[0].id] = expr
                locales[id(expr)] = locale
                renders += 1
            else:
                names[st.targets[0].id] = literal(expr, names)
        elif isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
            call = st.value
            if ast.unparse(call.func) == "self.engine.render_to_string":
                add_step(call)
                continue
            if ast.unparse(call.func) != "self.assertEqual" or len(call.args) != 2 or call.keywords:
                raise ValueError
            counted = call.args[0]
            if (isinstance(counted, ast.Call) and isinstance(counted.func, ast.Attribute)
                    and counted.func.attr == "count" and len(counted.args) == 1 and not counted.keywords):
                expr = literal(counted.func.value, names)
                marker = literal(counted.args[0], names)
                amount = literal(call.args[1], names)
                if (not isinstance(expr, ast.Call) or type(marker) is not str or not marker
                        or type(amount) is not int or amount < 0 or invalid_result is not None):
                    raise ValueError
                add_step(expr, extra=f", count: {amount}, marker: {quote(marker)}")
                checks += 1
                continue
            if isinstance(call.args[0], ast.Subscript):
                obj = call.args[0]
                if (ast.unparse(obj.value) != "ctx" or export or not isinstance(names.get("ctx"), dict)
                        or "output" not in names or invalid_result is not None):
                    raise ValueError
                field = literal(obj.slice, names)
                value = literal(call.args[1], names)
                if type(value) is not str or field in names["ctx"]:
                    raise ValueError
                export = f", field: {quote(field)}, exported: {quote(value)}"
                continue
            output, expected = [literal(x, names) for x in call.args]
            if isinstance(expected, ast.Call):
                output, expected = expected, output
            if type(expected) != str or not isinstance(output, ast.Call):
                raise ValueError
            add_step(output, expected, invalid_result, extra=export)
            export = ""
            checks += 1
        elif isinstance(st, ast.With) and len(st.items) == len(st.body) == 1:
            exc = st.items[0].context_expr
            if (isinstance(exc, ast.Call) and ast.unparse(exc.func) == "self.assertRaisesMessage"
                    and len(exc.args) == 2 and not exc.keywords and isinstance(st.body[0], ast.Expr)
                    and isinstance(st.body[0].value, ast.Call)):
                expr = st.body[0].value
                category = {"TemplateSyntaxError": "Syntax", "ValueError": "Unpack", "AttributeError": "Request"}[ast.unparse(exc.args[0])]
                message = literal(exc.args[1], names)
                if type(message) is not str or not message:
                    raise ValueError
                action = {"self.engine.get_template": "diagnose", "self.engine.render_to_string": "diagnose_render"}[ast.unparse(expr.func)]
                add_step(expr, error=action, extra=f", category: .{category}, message: {quote(message)}")
                renders += 1
                checks += 1
                continue
            error = ast.unparse(exc)
            if not isinstance(st.body[0], ast.Expr) or not isinstance(st.body[0].value, ast.Call):
                raise ValueError
            expr = st.body[0].value
            if ast.unparse(expr.func) == "template.render":
                if not (len(expr.args) == 1 and not expr.keywords and ast.unparse(expr.args[0].func) == "Context"
                        and len(expr.args[0].args) == 1):
                    raise ValueError
                expr = ast.Call(func=ast.parse("self.engine.render_to_string", mode="eval").body,
                                args=[ast.Constant(value=names["template"]), expr.args[0].args[0]], keywords=[])
                code.append(f'engine.prepare_name({quote(names["template"])})?')
            action = {"self.engine.get_template": "diagnose", "self.engine.render_to_string": "diagnose_render"}[ast.unparse(expr.func)]
            category = {
                "self.assertRaises(TemplateSyntaxError)": "Syntax",
                "self.assertRaises(NoReverseMatch)": "Missing",
                "self.assertRaises(TemplateDoesNotExist)": "Missing",
                "self.assertRaises(SomeOtherException)": "Lookup(.Application)",
                "self.assertRaises(TypeError)": "Lookup(.Type)",
                "self.assertRaises(AttributeError)": "Lookup(.Attribute)",
            }[error]
            add_step(expr, error=action, extra=f", category: .{category}")
            renders += 1
            checks += 1
        elif not (isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant)):
            raise ValueError
    if export or not checks or checks != renders:
        raise ValueError
    code.append("check_django_render(move engine, move steps)?")
    return code


def dictsort_cases(method, module):
    """Check all output fields, including projected nested keys and tuple indices."""
    code = []
    values = {}
    pending = {}

    def flat(data, head=""):
        for key, value in data.items():
            name = head + key
            if type(value) is dict:
                yield from flat(value, name + ".")
            elif type(value) in (str,int):
                yield name, value
            else:
                raise ValueError

    def sorted_check(call, expected, projection):
        if not (isinstance(call, ast.Call) and ast.unparse(call.func) == module and len(call.args) == 2 and not call.keywords):
            raise ValueError
        data, column = [literal(a, values) for a in call.args]
        code.extend(["{", "    let ctx = Context.new()"])
        if type(data) is list and all(isinstance(row, dict) for row in data):
            for row in data:
                code.extend(["    {", "        let row = Record.new()"])
                for key, value in flat(row):
                    code.append(f'        row.set_item({quote(key)}, {native_item(value)})')
                code.extend(['        ctx.append("x", move row)', "    }"])
        else:
            code.extend(bind_value("x", data))
        code.append(f'    template_bind(mut ctx, "key", {val(column)})')
        code.append(f'    let result = template_expr("x|{module}:key", ctx, [])?')
        if expected == "":
            code.append('    assert !result.list && result.text == ""')
        else:
            code.append(f'    assert result.list && result.records.len() == {len(expected)}')
            for index, row in enumerate(expected):
                root = f"result.records[{index}]"
                if projection == "bar":
                    code.append(f'    assert {root}.get("foo.bar") == {quote(row)}')
                    code.append(f'    assert {root}.types.lookup("foo.bar") == .Some("integer")')
                    continue
                if projection == "items":
                    row = dict(row)
                cells = list(flat(row)) if type(row) is dict else [(str(i),v) for i,v in enumerate(row)]
                code.append(f'    assert {root}.fields.len() == {len(cells)}')
                if isinstance(row, LiteralTuple):
                    code.append(f'    assert {root}.tuple.len() == {len(cells)}')
                for key, value in cells:
                    code.append(f'    assert {root}.get({quote(key)}) == {quote(value)}')
                    if type(value) is int:
                        code.append(f'    assert {root}.types.lookup({quote(key)}) == .Some("integer")')
        code.append("}")

    for st in method.body:
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
            continue
        if isinstance(st, ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0], ast.Name):
            key = st.targets[0].id
            if isinstance(st.value, ast.Call) and ast.unparse(st.value.func) == module:
                pending[key] = st.value
            else:
                values[key] = literal(st.value, values)
            continue
        if not (isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)
                and ast.unparse(st.value.func) == "self.assertEqual" and len(st.value.args) == 2 and not st.value.keywords):
            raise ValueError
        expr, expected = st.value.args
        projection = ""
        if isinstance(expr, ast.ListComp):
            projection = {
                "[sorted(dict.items()) for dict in sorted_dicts]": "items",
                "[d['foo']['bar'] for d in sorted_data]": "bar",
            }[ast.unparse(expr)]
            expr = pending.pop(expr.generators[0].iter.id)
        sorted_check(expr, literal(expected, values), projection)
    if pending or not code:
        raise ValueError
    return code


def filter_cases(method, module):
    """Expand literal table tests with all loop rows, type assertions and locale scopes."""
    if module in ("dictsort", "dictsortreversed"):
        return dictsort_cases(method, module)
    if module == "wordwrap" and method.name == "test_wrap_long_text":
        assign, assertion = method.body
        left, right = assign.value.left, assign.value.right
        if not isinstance(assign.value.op, ast.Mult) or ast.unparse(assertion.value.func) != "self.assertIn":
            raise ValueError
        needle, wrapped = assertion.value.args
        if ast.unparse(wrapped) != "wordwrap(long_text, 10)":
            raise ValueError
        return [f'let text = std.text.repeat({quote(ast.literal_eval(left))}, {ast.literal_eval(right)})',
                'let ctx = Context.new()', 'ctx.set("text", text)',
                f'assert template_expr("text|wordwrap:10", ctx, [])?.text.contains({quote(ast.literal_eval(needle))})']
    if module == "floatformat" and method.name == "test_too_many_digits_to_render_very_long":
        assignment, check = method.body
        if not (ast.unparse(assignment) == "value = '1' + '0' * 1000000" and isinstance(check, ast.If)
                and ast.unparse(check.test) == "PYPY" and len(check.orelse) == 1
                and ast.unparse(check.orelse[0]) == "self.assertEqual(floatformat(value), value)"):
            raise ValueError
        # The pinned reference runner is CPython.
        return ['let value = "1"', 'value.push(std.text.repeat("0", 1000000))',
                'let ctx = Context.new()', 'ctx.set("number", value)',
                'assert template_expr("number|floatformat", ctx, [])?.text == value']
    if module == "force_escape" and method.name == "test_escape":
        assignment, check, safe = method.body
        if not (ast.unparse(assignment.value.func) == "force_escape" and ast.unparse(safe) == "self.assertIsInstance(escaped, SafeData)"
                and ast.unparse(check.value.func) == "self.assertEqual" and ast.unparse(check.value.args[0]) == "escaped"):
            raise ValueError
        return ['let ctx = Context.new()', f'ctx.set("x", {quote(ast.literal_eval(assignment.value.args[0]))})',
                'let result = template_expr("x|force_escape", ctx, [])?',
                f'assert result.text == {quote(ast.literal_eval(check.value.args[1]))}', 'assert result.safe']
    code = []

    def unpack(target, value, names):
        if isinstance(target, ast.Name):
            names[target.id] = value
        elif isinstance(target, ast.Tuple):
            for child, entry in zip(target.elts, value, strict=True):
                unpack(child, entry, names)
        else:
            raise ValueError

    def expand(statements, names, language="en", grouping=None):
        for st in statements:
            if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
                continue
            if isinstance(st, ast.Assign) and len(st.targets) == 1:
                unpack(st.targets[0], literal(st.value, names), names)
                continue
            if isinstance(st, ast.For) and not st.orelse:
                cases = literal(st.iter, names)
                if not isinstance(cases, list) or not cases or len(cases) > 256:
                    raise ValueError
                for row in cases:
                    local = names.copy()
                    unpack(st.target, row, local)
                    expand(st.body, local, language, grouping)
                continue
            if isinstance(st, ast.With) and len(st.items) == 1:
                expr = st.items[0].context_expr
                if not isinstance(expr, ast.Call):
                    raise ValueError
                op = ast.unparse(expr.func)
                if op == "self.subTest":
                    expand(st.body, names, language, grouping)
                elif op == "translation.override" and len(expr.args) == 1 and all(k.arg=="deactivate" for k in expr.keywords):
                    expand(st.body, names, ast.literal_eval(expr.args[0]), grouping)
                elif op == "self.settings" and not expr.args:
                    options = {k.arg: ast.literal_eval(k.value) for k in expr.keywords}
                    if set(options) != {"USE_THOUSAND_SEPARATOR", "NUMBER_GROUPING", "THOUSAND_SEPARATOR"} or not options["USE_THOUSAND_SEPARATOR"]:
                        raise ValueError
                    expand(st.body, names, language, (options["THOUSAND_SEPARATOR"], options["NUMBER_GROUPING"]))
                else:
                    raise ValueError
                continue
            if not isinstance(st, ast.Expr) or not isinstance(st.value, ast.Call) or st.value.keywords:
                raise ValueError
            assertion = st.value
            if ast.unparse(assertion.func) == "self.assertIsNone":
                call, = assertion.args
                expected = None
            elif ast.unparse(assertion.func) in ("self.assertEqual", "self.assertIs"):
                call, right = assertion.args
                expected = literal(right, names)
            else:
                raise ValueError
            if not isinstance(call, ast.Call) or not 1 <= len(call.args) <= 2 or any(k.arg != "autoescape" for k in call.keywords):
                raise ValueError
            name = ast.unparse(call.func)
            if name == "len" and len(call.args)==1 and not call.keywords:
                text = literal(call.args[0], names)
                if type(text) is not str or type(expected) is not int:
                    raise ValueError
                code.append(f'assert std.text.char_count({quote(text)}) == {expected}')
                continue
            if name not in (module, module + "_filter"):
                raise ValueError
            source = call.args[0]
            prefix = ""
            if isinstance(source, ast.Call) and ast.unparse(source.func) == "urlencode" and not source.keywords and len(source.args) == 1:
                prefix = "|urlencode"
                source = source.args[0]
            incoming = literal(source, names)
            auto = literal(call.keywords[0].value, names) if call.keywords else True
            arg = literal(call.args[1], names) if len(call.args) == 2 else None
            expr = f"x{prefix}|{module}" + (":arg" if len(call.args)==2 else "")
            code.extend(["{", "    let ctx = Context.new()"])
            if language != "en":
                code.append(f'    ctx.set("LANGUAGE_CODE", {quote(language)})')
            if grouping:
                code.append(f'    ctx.set_number_grouping({quote(grouping[0])}, {grouping[1]})')
            code.append(f'    template_bind(mut ctx, "x", {val(incoming)})')
            if len(call.args)==2:
                code.append(f'    template_bind(mut ctx, "arg", {val(arg)})')
            code.append(f'    let result = template_expr({quote(expr)}, ctx, [], {str(auto).lower()})?')
            if type(expected) in (int, str, bool, type(None)):
                kind = {str: "text", int: "integer", bool: "boolean", type(None): "none"}[type(expected)]
                code.extend([f'    assert result.text == {quote(expected)}', f'    assert result.kind == "{kind}"'])
            elif type(expected) is list and all(type(v) is str for v in expected):
                code.append(f'    assert result.list && !result.tuple && result.items.len() == {len(expected)}')
                for i, value in enumerate(expected):
                    code.append(f'    assert result.items[{i}].text == {quote(value)} && result.items[{i}].kind == "text"')
            elif type(expected) is dict and not expected:
                code.append('    assert result.kind == "mapping" && result.fields.is_empty()')
            elif isinstance(expected, EmptyObject) and expected is incoming:
                code.append('    assert result.kind == "object" && result.text == "opaque object"')
            else:
                raise ValueError
            code.append("}")

    expand(method.body, {})
    if not code:
        raise ValueError
    return code


def direct(method, module):
    code = []
    for st in method.body:
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
            continue
        if not isinstance(st, ast.Expr) or not isinstance(st.value, ast.Call):
            raise ValueError
        assertion = st.value
        if ast.unparse(assertion.func) != 'self.assertEqual' or len(assertion.args) != 2 or assertion.keywords:
            raise ValueError
        call, expected = assertion.args
        if not isinstance(call, ast.Call) or not 1 <= len(call.args) <= 2:
            raise ValueError
        name = ast.unparse(call.func)
        if name not in {module, module + "_filter"}:
            raise ValueError
        if any(kw.arg != 'autoescape' for kw in call.keywords):
            raise ValueError
        auto = literal(call.keywords[0].value, {}) if call.keywords else True
        a = val(literal(call.args[0], {}))
        b = val(literal(call.args[1], {})) if len(call.args) == 2 else "TemplateValue { text: \"\" }"
        expr = f"x|{module}" + (":arg" if len(call.args) == 2 else "")
        result = literal(expected, {})
        if type(result) not in (str, bool, int):
            raise ValueError
        code.extend(["{", "    let ctx = Context.new()"])
        if any(isinstance(v, ast.Call) and ast.unparse(v.func) == "datetime.now" for v in ast.walk(call)):
            code.append('    ctx.set_reference_time(std.time.parse_rfc3339("2024-01-15T18:00:00Z")?, -21600)?')
        code.extend([f'    template_bind(mut ctx, "x", {a})',
                     f'    template_bind(mut ctx, "arg", {b})',
                     f'    let result = template_expr({quote(expr)}, ctx, [], {str(auto).lower()})?',
                     f'    assert result.text == {quote(result)}'])
        kind = {bool: "boolean", int: "integer", str: "text"}[type(result)]
        code.append(f'    assert result.kind == "{kind}"')
        code.append("}")
    if not code:
        raise ValueError
    return code


def source_templates(path):
    result = {}
    for node in ast.parse(path.read_bytes()).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.endswith("_templates") and isinstance(node.value, ast.Dict)):
            try:
                result[node.targets[0].id] = literal(node.value, {})
            except (TypeError, ValueError, KeyError):
                continue
    return result


def engine_cases(source):
    """Use MemFs with pinned paths and bytes and the actual loader APIs."""
    def put(paths):
        code = []
        dirs = set()
        for name in paths:
            path = Path(name)
            for parent in reversed(path.parents):
                if parent != Path(".") and parent not in dirs:
                    dirs.add(parent)
                    code.append(f'    std.sys.Fs.create_dir({quote("/" + parent.as_posix())})?')
            code.append(f'    std.sys.write_text({quote("/" + path.as_posix())}, {quote((source / path).read_text())})?')
        return code

    def snapshot(root="templates", names=("index.html",), mode="Filesystem"):
        return ["provide { std.sys.MemFs } {", "    let engine = Templates.new()",
                *put([root + "/" + name for name in names]),
                f'    let _ = engine.load_directories([{quote("/"+root)}], .{mode})?']

    def layer(data):
        pairs = ", ".join(f"({quote(name)}, {quote(body)})" for name, body in data.items())
        return f'    engine.load_memory([{pairs}])'

    def assertion(st, expected):
        if not (isinstance(st.value, ast.Call) and ast.unparse(st.value.func) == "self.assertEqual"
                and ast.unparse(st.value.args[0]) == expected):
            raise ValueError(f"Unmatched loader assertion {ast.unparse(st)}")
        return quote(ast.literal_eval(st.value.args[1]))

    for module in ("test_origin", "test_engine", "test_loaders", "test_extends", "test_extends_relative"):
        root = ast.parse((source / (module + ".py")).read_bytes())
        for cls in root.body:
            if not isinstance(cls, ast.ClassDef):
                continue
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef) or not method.name.startswith("test_"):
                    continue
                case = f"template_tests.{module}.{cls.name}.{method.name}"
                name = method.name
                body = [st for st in method.body if not (isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant))]
                if module == "test_origin":
                    if name == "test_repr":
                        load, path, check = body
                        key = ast.literal_eval(load.value.args[0])
                        assert ast.unparse(check.value.args[0]) == "repr(a.origin)"
                        assert ast.unparse(check.value.args[1]) == "'<Origin name=%r>' % name"
                        assert ast.literal_eval(path.value.args[-1]) == key
                        code = snapshot(names=[key])
                        expected = "<Origin name=%r>" % ("/templates/" + key)
                        code += [f'    let loaded = engine.get_template({quote(key)})?',
                                 f'    assert loaded.origin.repr() == {quote(expected)}']
                    elif name in ("test_origin_compares_equal", "test_origin_compares_not_equal"):
                        left, right, check, yes, no = body
                        a,b = ast.literal_eval(left.value.args[0]), ast.literal_eval(right.value.args[0])
                        code = snapshot(names=sorted({a,b}))
                        op = {"self.assertEqual": "==", "self.assertNotEqual": "!="}[ast.unparse(check.value.func)]
                        code += [f'    let a = engine.get_template({quote(a)})?',
                                 f'    let b = engine.get_template({quote(b)})?',
                                 f'    assert a.origin {op} b.origin']
                        for st in (yes,no):
                            expr, value = st.value.args
                            assert ast.unparse(expr) in ("a.origin == b.origin", "a.origin != b.origin")
                            code.append(f'    assert ({ast.unparse(expr)}) == {str(ast.literal_eval(value)).lower()}')
                    else:
                        continue
                elif module == "test_engine" and cls.name == "GetDefaultTests":
                    settings = ast.literal_eval(method.decorator_list[0].keywords[0].value)
                    code = ["let options = TemplateEngines.new()"]
                    for item in settings:
                        assert item["BACKEND"] == "django.template.backends.django.DjangoTemplates"
                        code += ["{", "    let engine = Templates.new()",
                                 f'    engine.file_charset = {quote(item["OPTIONS"]["file_charset"])}',
                                 f'    options.register({quote(item["NAME"])}, move engine)', "}"]
                    if settings:
                        check, = body
                        code.append(f'assert options.get_default()?.file_charset == {assertion(check, "Engine.get_default().file_charset")}')
                    else:
                        msg, block = body
                        assert ast.unparse(block.items[0].context_expr) == "self.assertRaisesMessage(ImproperlyConfigured, msg)"
                        assert ast.unparse(block.body[0]) == "Engine.get_default()"
                        code += ['let .Err(problem) = try options.get_default() else { fail TemplateError.Syntax }',
                                 f'assert problem.failure == .Configuration && problem.message.contains({quote(ast.literal_eval(msg.value))})']
                    yield case, code
                    continue
                elif module == "test_engine" and name in ("test_loader_priority", "test_cached_loader_priority"):
                    loaders, engine, *pairs = body
                    assert len(pairs) in (2,4)
                    assert ast.unparse(engine.value.keywords[0].value) == "[OTHER_DIR, TEMPLATE_DIR]"
                    code = ["provide { std.sys.MemFs } {", "    let engine = Templates.new()",
                            *put(["other_templates/priority/foo.html","templates/priority/foo.html"]),
                            '    let _ = engine.load_directories(["/other_templates", "/templates"])?',
                            '    let _ = engine.load_directories(["/templates"], .AppDirectories)?']
                    for load, check in zip(pairs[::2], pairs[1::2], strict=True):
                        key = ast.literal_eval(load.value.args[0])
                        value = assertion(check, "template.render(Context())")
                        if len(pairs)==4:
                            code.append(f'    let _ = engine.get_template({quote(key)})?')
                        code.append(f'    assert engine.render({quote(key)}, Context.new())? == {value}')
                elif module == "test_loaders":
                    if name == "test_get_template":
                        memory = cls.name == "LocmemLoaderTests"
                        app = cls.name == "AppDirectoriesLoaderTests"
                        if memory:
                            setup = next(st for st in cls.body if isinstance(st, ast.FunctionDef) and st.name == "setUpClass")
                            config = next(st.value for st in setup.body if isinstance(st, ast.Assign))
                            _, data = ast.literal_eval(config.keywords[0].value)[0]
                            code = ['{', '    let engine = Templates.new()', layer(data)]
                        else:
                            code = snapshot(mode="AppDirectories" if app else "Filesystem")
                        for st in body:
                            if isinstance(st, ast.Assign):
                                if ast.unparse(st.targets[0]) == "cache":
                                    continue
                                key = ast.literal_eval(st.value.args[0])
                                code.append(f'    let template = engine.get_template({quote(key)})?')
                                continue
                            left, right = st.value.args
                            if ast.unparse(left) == "template.origin.name" and not memory:
                                expected = "/templates/" + ast.literal_eval(right.args[1])
                                code.append(f'    assert template.origin.name == {quote(expected)}')
                            elif ast.unparse(left) in ("template.origin.name","template.origin.template_name"):
                                code.append(f'    assert {ast.unparse(left)} == {quote(ast.literal_eval(right))}')
                            elif ast.unparse(left) == "template.origin.loader":
                                code.append('    assert template.origin.loader == engine.loaders()[0]')
                            elif ast.unparse(left) == "template.origin.loader_name":
                                code.append(f'    assert template.origin.loader.name() == {quote(ast.literal_eval(right))}')
                            elif ast.unparse(left) == "cache['index.html']" and ast.unparse(right) == "template":
                                code.append('    assert engine.cached_template("index.html") == .Some(template.clone())')
                            else:
                                raise ValueError(case)
                    elif name == "test_get_dirs":
                        code = snapshot()
                        code += ['    let inner = engine.loaders()[0].directories.clone()',
                                 '    assert engine.get_dirs() == inner']
                    elif name in ("test_template_name_lazy_string", "test_template_name_leading_dash_caching"):
                        check, = body
                        key, skipped = check.value.args[0].args
                        assert ast.literal_eval(skipped) == []
                        value = literal(key,{})
                        item = value.native() if isinstance(value,LazyText) else f'HtmlValue {{ text: {quote(value)} }}'
                        yield case, [f'assert template_cache_key({item}) == {quote(ast.literal_eval(check.value.args[1]))}']
                        continue
                    elif name in ("test_get_template_missing_debug_off","test_get_template_missing_debug_on"):
                        setting, check, _, *tests = body
                        key = ast.literal_eval(check.body[0].value.args[0])
                        code = snapshot()
                        debug = ast.literal_eval(setting.value)
                        code += [f'    engine.debug = {str(debug).lower()}',
                                 f'    assert (try engine.get_template({quote(key)})) is .Err(.Missing)']
                        if debug:
                            assert len(tests) == 2 and ast.unparse(tests[0]) == "self.assertIsInstance(e, TemplateDoesNotExist)"
                            code += [f'    let .Some(.Debug(problem)) = engine.miss({quote(key)}) else {{ fail TemplateError.Syntax }}',
                                     f'    assert problem.failure == .Missing && problem.message == {assertion(tests[1], "e.args[0]")}']
                        else:
                            assert len(tests) == 1 and ast.unparse(tests[0]) == "self.assertEqual(e, TemplateDoesNotExist)"
                            code += [f'    assert engine.miss({quote(key)}) is .Some(.Missing)']
                    elif name in ("test_not_installed", "test_loaders_dirs_empty", "test_file_does_not_exist", "test_notafile_error"):
                        check = body[-1]
                        key = ast.literal_eval(check.body[0].value.args[0])
                        if name in ("test_not_installed", "test_loaders_dirs_empty"):
                            loader = "AppDirectories" if name == "test_not_installed" else "Filesystem"
                            code = ['provide { std.sys.MemFs } {','    let engine = Templates.new()',
                                    *put(["templates/index.html"]), f'    let _ = engine.load_directories([], .{loader})?']
                        else:
                            code = snapshot(names=["first/test.html","index.html"])
                        error = "IsDirectory" if name == "test_notafile_error" else "Missing"
                        code.append(f'    assert (try engine.get_template({quote(key)})) is .Err(.{error})')
                    else:
                        continue
                elif module == "test_extends_relative" and name in ("test_mixing_loop", "test_extend_error", "test_include_error"):
                    _, msg, failure = body
                    assert ast.unparse(failure.items[0].context_expr) == "self.assertRaisesMessage(TemplateSyntaxError, msg)"
                    key = ast.literal_eval(failure.body[0].value.args[0])
                    code = snapshot("relative_templates", [key])
                    code += [f'    let .Err(problem) = try engine.render_checked({quote(key)}, Context.new()) else {{ fail TemplateError.Syntax }}',
                             f'    assert problem.failure == .Syntax && problem.message.contains({quote(ast.literal_eval(msg.value))})']
                elif module == "test_extends" and name.startswith("test_extends_not_first_tag"):
                    if method.decorator_list:
                        yield case, render(method, method.decorator_list[0], {}, {})
                    else:
                        value, msg, check = body
                        assert ast.unparse(check.body[0]) == "Engine().from_string(template_string)"
                        yield case, ['let engine = Templates.new()',
                                     f'let .Err(problem) = try engine.check_source({quote(ast.literal_eval(value.value))}) else {{ fail TemplateError.Syntax }}',
                                     f'assert problem.failure == .Syntax && problem.message.contains({quote(ast.literal_eval(msg.value))})']
                    continue
                elif module == "test_extends" and name in (
                    "test_block_override_in_extended_included_template", "test_extend_cached", "test_extend_missing",
                    "test_extend_self_error","test_recursive_multiple_loaders", "test_unique_history_per_loader",
                ):
                    configure, *operations = body
                    code = ["provide { std.sys.MemFs } {", "    let engine = Templates.new()"]
                    config = {kw.arg: kw.value for kw in configure.value.keywords}
                    if "loaders" in config:
                        for item in ast.literal_eval(config["loaders"]):
                            if isinstance(item, (list, tuple)) and item[0].endswith(".locmem.Loader"):
                                code.append(layer(item[1]))
                    if "dirs" in config:
                        roots = ["recursive_templates/" + ast.literal_eval(item.args[-1]) for item in config["dirs"].elts]
                        files = [path.relative_to(source).as_posix() for root in roots for path in sorted((source/root).glob("*.html"))]
                        code.extend(put(files))
                        code.append('    let _ = engine.load_directories([' + ", ".join(quote("/"+root) for root in roots) + '])?')
                    if name in ("test_extend_missing","test_extend_self_error"):
                        load, error, tried, size, *checks = operations
                        assert ast.unparse(error.items[0].context_expr) == "self.assertRaises(TemplateDoesNotExist)"
                        assert ast.unparse(tried) == "tried = e.exception.tried"
                        assert ast.unparse(size) == "self.assertEqual(len(tried), 1)"
                        key = ast.literal_eval(load.value.args[0])
                        code += [f'    engine.prepare_name({quote(key)})?',
                                 f'    let .Err(problem) = try engine.render_checked({quote(key)}, Context.new()) else {{ fail TemplateError.Syntax }}',
                                 '    assert problem.failure == .Missing && problem.tried.len() == 1']
                        if len(checks) == 3:
                            code += [f'    assert problem.tried[0].origin.template_name == {assertion(checks[1],"origin.template_name")}',
                                     f'    assert problem.tried[0].reason == {assertion(checks[2],"message")}']
                        else:
                            code += [f'    assert problem.tried[0].origin.template_name == {assertion(checks[0],"tried[0][0].template_name")}']
                    elif name == "test_extend_cached":
                        for st in operations:
                            text = ast.unparse(st)
                            if text.startswith("template = engine.get_template("):
                                key = ast.literal_eval(st.value.args[0])
                                code.append(f'    let _ = engine.get_template({quote(key)})?')
                            elif text == "output = template.render(Context({}))" or text == "cache = engine.template_loaders[0].get_template_cache":
                                continue
                            elif text.startswith("self.assertEqual(output.strip(), "):
                                code.append(f'    assert engine.render_loaded({quote(key)}, Context.new())?.trim() == {assertion(st, "output.strip()")}')
                            elif text.startswith("self.assertEqual(len(cache), "):
                                code.append(f'    assert engine.cache_size() == {ast.literal_eval(st.value.args[1])}')
                            elif text.startswith("expected_path = os.path.join("):
                                suffix = "/".join(ast.literal_eval(x) for x in st.value.args)
                            elif text.startswith("self.assertTrue(cache["):
                                code += [f'    let cached = engine.cached_template({quote(key)}) ?? fail TemplateError.Missing',
                                         f'    assert cached.origin.name.ends_with({quote(suffix)})']
                            else:
                                raise ValueError(case)
                    else:
                        key = ast.literal_eval(operations[0].value.args[0])
                        if len(operations) == 3:
                            assert ast.unparse(operations[1]) == "output = template.render(Context({}))"
                            expected = assertion(operations[2], "output.strip()")
                            code.append(f'    assert engine.render({quote(key)}, Context.new())?.trim() == {expected}')
                        else:
                            assert len(operations)==2
                            expected = assertion(operations[1], "template.render(Context({}))")
                            code.append(f'    assert engine.render({quote(key)}, Context.new())? == {expected}')
                else:
                    continue
                yield case, code + ["}"]


def loader_cases(source):
    """Preserve real directory layout and file contents via Blood's MemFs."""
    for module in ("test_extends_relative", "test_extends"):
        tree = ast.parse((source / f"{module}.py").read_bytes())
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.decorator_list:
                continue
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef) or method.decorator_list or len(method.body) != 4:
                    continue
                setup, load, render, assertion = map(ast.unparse, method.body)
                if setup == "engine = Engine(dirs=[RELATIVE])":
                    roots = ["relative_templates"]
                elif setup == "engine = Engine(dirs=[os.path.join(RECURSIVE, 'fs')])":
                    roots = ["recursive_templates/fs"]
                elif setup == ("engine = Engine(dirs=[os.path.join(RECURSIVE, 'fs'), "
                               "os.path.join(RECURSIVE, 'fs2'), os.path.join(RECURSIVE, 'fs3')])"):
                    roots = ["recursive_templates/fs", "recursive_templates/fs2", "recursive_templates/fs3"]
                else:
                    continue
                if not (load.startswith("template = engine.get_template(")
                        and render.startswith("output = template.render(Context(")
                        and assertion.startswith("self.assertEqual(output.strip(), ")):
                    continue
                name = ast.literal_eval(method.body[1].value.args[0])
                context = ast.literal_eval(method.body[2].value.args[0].args[0])
                expected = ast.literal_eval(method.body[3].value.args[1])
                lines = ["provide { std.sys.MemFs } {", "    let engine = Templates.new()"]
                if roots[0].startswith("recursive_templates"):
                    lines.append('    std.sys.Fs.create_dir("/recursive_templates")?')
                for directory in roots:
                    lines.append(f'    std.sys.Fs.create_dir("/{directory}")?')
                    for path in sorted((source / directory).rglob("*")):
                        filename = quote("/" + path.relative_to(source).as_posix())
                        if path.is_dir():
                            lines.append(f"    std.sys.Fs.create_dir({filename})?")
                        else:
                            lines.append(f"    std.sys.write_text({filename}, {quote(path.read_text())})?")
                    lines.append(f'    let _ = engine.load_directory("/{directory}")?')
                lines.append("    let ctx = Context.new()")
                for key, value in context.items():
                    lines.extend(bind_value(key, value))
                lines += [f"    engine.prepare_name({quote(name)})?",
                          f"    assert engine.render({quote(name)}, ctx)?.trim() == {quote(expected)}", "}"]
                yield f"template_tests.{module}.{cls.name}.{method.name}", lines

    module = ast.parse((source / "test_loaders.py").read_bytes())
    for cls in module.body:
        if not isinstance(cls, ast.ClassDef) or cls.name != "FileSystemLoaderTests":
            continue
        for method in cls.body:
            if (not isinstance(method, ast.FunctionDef) or method.decorator_list or len(method.body) != 1
                    or not isinstance(method.body[0], ast.With)):
                continue
            check = method.body[0]
            if not ast.unparse(check.items[0].context_expr).startswith("self.source_checker("):
                continue
            roots = ast.literal_eval(check.items[0].context_expr.args[0])
            lines = ["let roots: Vec<str> = [" + ", ".join(map(quote, roots)) + "]"]
            for statement in check.body:
                if not ast.unparse(statement).startswith("check_sources("):
                    raise ValueError("untranslated directory assertion")
                path, expected = map(ast.literal_eval, statement.value.args)
                lines.extend(["{", f"    let matches = template_candidates(roots, {quote(path)})",
                              f"    assert matches.len() == {len(expected)}"])
                for i, item in enumerate(expected):
                    lines.append(f"    assert matches[{i}] == {quote(item)}")
                lines.append("}")
            yield f"template_tests.test_loaders.{cls.name}.{method.name}", lines

    # These methods use TEMPLATES_DIR. Preserve both the source and the
    # per-engine escaping option as well as the literal render assertions.
    fixture = quote((source / "templates/test_context.html").read_text())
    for method, auto, input_text, expected in (
        ("test_basic_context", "true", "test", "obj:test\n"),
        ("test_autoescape_off", "false", "<script>", "obj:<script>\n"),
    ):
        yield f"template_tests.test_engine.RenderToStringTest.{method}", [
            "provide { std.sys.MemFs } {",
            '    std.sys.Fs.create_dir("/templates")?',
            f'    std.sys.write_text("/templates/test_context.html", {fixture})?',
            "    let engine = Templates.new()",
            f"    engine.autoescape = {auto}",
            '    let _ = engine.load_directory("/templates")?',
            "    let ctx = Context.new()",
            f'    ctx.set("obj", {quote(input_text)})',
            f'    assert engine.render("test_context.html", ctx)? == {quote(expected)}',
            "}",
        ]
    fixture = quote((source / "templates/index.html").read_text())
    for name in ("test_engine.LoaderTests.test_origin", "test_loaders.FileSystemLoaderTests.test_loaders_dirs"):
        prefix = name.startswith("test_engine.")
        expected = 'origin.template_name == "index.html"' if prefix else 'origin.name == "/templates/index.html"'
        yield f"template_tests.{name}", [
            "provide { std.sys.MemFs } {",
            '    std.sys.Fs.create_dir("/templates")?',
            f'    std.sys.write_text("/templates/index.html", {fixture})?',
            "    let engine = Templates.new()",
            f'    engine.debug = {str(prefix).lower()}',
            '    let _ = engine.load_directory("/templates")?',
            '    engine.prepare_name("index.html")?',
            '    let .Some(origin) = engine.origin("index.html") else { fail TemplateError.Missing }',
            f"    assert {expected}",
            "}",
        ]


def direct_syntax_cases(source):
    """Native equivalents for tests outside @setup using several distinct engines."""
    for module, cls in (("test_include", "IncludeTests"), ("test_if_changed", "IfChangedTests"), ("test_cache", "CacheTests")):
        tree = ast.parse((source / f"syntax_tests/{module}.py").read_bytes())
        suite = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls)
        for method in suite.body:
            if not isinstance(method, ast.FunctionDef) or not method.name.startswith("test_"):
                continue
            body = list(method.body)
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body.pop(0)
            case = f"template_tests.syntax_tests.{module}.{cls}.{method.name}"
            output = ["let engine = Templates.new()"]
            files = []

            def from_string(assignment):
                call = assignment.value
                if ast.unparse(call.func) not in ("self.engine.from_string", "engine.from_string", "Engine(debug=True).from_string"):
                    raise ValueError(f"Unknown template source in {case}")
                text, = call.args
                return quote(ast.literal_eval(text))

            def assertion(st, var="output"):
                call = st.value
                if ast.unparse(call.func) != "self.assertEqual" or len(call.args) != 2 or ast.unparse(call.args[0]) != var:
                    raise ValueError(f"Unexpected assertion in {case}")
                return quote(ast.literal_eval(call.args[1]))

            def fixture(lines, names):
                result = ['provide { std.sys.MemFs } {', '    std.sys.Fs.create_dir("/templates")?']
                for name in names:
                    data = (source / "templates" / name).read_text()
                    result.append(f'    std.sys.write_text({quote("/templates/" + name)}, {quote(data)})?')
                result.extend(["    let engine = Templates.new()", '    let _ = engine.load_directory("/templates")?'])
                result.extend("    " + item for item in lines[1:])
                return result + ["}"]

            if method.name in ("test_include", "test_include_state", "test_include_cache"):
                # Start with an uncompiled engine. Each render should reuse each
                # resolved include without sharing the state of separate nodes.
                configure, render, test = body
                loaders = ast.literal_eval(configure.value.keywords[0].value)
                (backend, templates), = loaders
                assert backend == "django.template.loaders.locmem.Loader"
                for name, template in templates.items():
                    output.append(f"engine.add({quote(name)}, {quote(template)})")
                if len(configure.value.keywords) == 2:
                    assert ast.literal_eval(configure.value.keywords[1].value) == {"custom": "template_tests.templatetags.custom"}
                    output.append('engine.register("custom", django_custom_library())')
                key, ctx = render.value.args
                values = {"vars": list(range(9))} if ast.unparse(ctx) == "{'vars': range(9)}" else ast.literal_eval(ctx)
                output.append("let ctx = Context.new()")
                for name, value in values.items():
                    output.extend(bind_value(name, value))
                output.append(f'assert engine.render({quote(ast.literal_eval(key))}, ctx)? == {assertion(test)}')
            elif method.name == "test_ifchanged_render_once":
                template, render, test = body
                assert ast.unparse(render) == "output = template.render(Context({}))"
                output += [f'engine.add("inline", {from_string(template)})',
                           f'assert engine.render("inline", Context.new())? == {assertion(test)}']
            elif method.name == "test_include_immediate_missing":
                st, = body
                output += ["engine.debug = true", f'engine.add("inline", {from_string(st)})', 'engine.prepare_name("inline")?']
            elif method.name in ("test_include_missing_template", "test_extends_include_missing_baseloader",
                                 "test_extends_include_missing_cachedloader"):
                output.append("engine.debug = true")
                assert len(body) in (3, 5)
                for load, failure in zip(body[1::2], body[2::2], strict=True):
                    name = ast.literal_eval(load.value.args[0])
                    if name not in files:
                        files.append(name)
                        if name == "test_extends_error.html":
                            files.append("broken_base.html")
                    assert ast.unparse(failure.body[0]) == "template.render(Context())"
                    arg, msg = failure.items[0].context_expr.args
                    assert ast.unparse(arg) == "TemplateDoesNotExist"
                    output += ["{", f"    engine.prepare_name({quote(name)})?",
                               f"    let .Err(issue) = try engine.render_checked({quote(name)}, Context.new()) else {{ fail TemplateError.Syntax }}",
                               '    assert issue.failure == .Missing',
                               f'    assert issue.message.contains({quote(ast.literal_eval(msg))})', "}"]
            elif method.name == "test_include_template_argument":
                _, ctx, outer, render, test = body
                assert ast.unparse(render) == "output = outer_tmpl.render(ctx)"
                key = ast.literal_eval(ctx.value.args[0].keys[0])
                inner = ast.literal_eval(ctx.value.args[0].values[0].args[0])
                output += [f'engine.add("outer", {from_string(outer)})', "let ctx = Context.new()",
                           f'ctx.set_template({quote(key)}, {quote(inner)})',
                           f'assert engine.render("outer", ctx)? == {assertion(test)}']
            elif method.name == "test_include_template_iterable":
                _, outer, values, loop = body
                files = ["index.html"]
                output.append(f'engine.add("outer", {from_string(outer)})')
                render, test = loop.body[0].body
                assert ast.unparse(render) == "output = outer_temp.render(Context({'var': template_names}))"
                for sequence in literal(values.value, {}):
                    output += ["{", "    let ctx = Context.new()", *bind_value("var", sequence),
                               f'    assert engine.render("outer", ctx)? == {assertion(test)}', "}"]
            elif method.name == "test_include_template_none":
                _, outer, ctx, msg, check = body
                assert ast.unparse(check.body[0]) == "outer_temp.render(ctx)"
                assert ast.unparse(check.items[0].context_expr) == "self.assertRaisesMessage(TemplateDoesNotExist, msg)"
                output += [f'engine.add("outer", {from_string(outer)})', "let ctx = Context.new()"]
                for key, value in ast.literal_eval(ctx.value.args[0]).items():
                    output += bind_value(key, value)
                output += ['let .Err(issue) = try engine.render_checked("outer", ctx) else { fail TemplateError.Syntax }',
                           'assert issue.failure == .Missing',
                           f'assert issue.message.contains({quote(ast.literal_eval(msg.value))})']
            elif method.name == "test_include_from_loader_get_template":
                outer, render, test = body
                files = [ast.literal_eval(outer.value.args[0]), ast.literal_eval(render.value.args[0].values[0].args[0])]
                key = ast.literal_eval(render.value.args[0].keys[0])
                output += [f'engine.prepare_name({quote(name)})?' for name in files]
                output += ["let ctx = Context.new()", f'let source = engine.sources.lookup({quote(files[1])}) ?? fail TemplateError.Missing',
                           f'ctx.set_template({quote(key)}, source)', f'assert engine.render({quote(files[0])}, ctx)? == {assertion(test)}']
            elif method.name == "test_include_recursive":
                comments, *variants = body
                assert len(variants) == 3
                rows = bind_value("comments", ast.literal_eval(comments.value))
                output = []
                for variant in variants:
                    label = ast.literal_eval(variant.items[0].context_expr.keywords[0].value)
                    expected = quote(ast.literal_eval(variant.body[-1].value.args[0]))
                    step = ["let engine = Templates.new()", "let ctx = Context.new()", *rows]
                    if label == "tmpl":
                        _, sub, outer, render, test = variant.body
                        assert ast.unparse(render.value.args[0]) == "Context({'tmpl': engine.from_string(template), 'comments': comments})"
                        step += [f'engine.add("outer", {from_string(outer)})', f'ctx.set_template("tmpl", {quote(ast.literal_eval(sub.value))})']
                        name = "outer"
                    else:
                        _, load, test = variant.body
                        name = ast.literal_eval(load.value.args[0])
                        assert name == label
                    assert ast.unparse(test.value.args[1]).endswith(".replace(' ', '').replace('\\n', ' ').strip()")
                    step += [f'let rendered = engine.render({quote(name)}, ctx)?',
                             f'assert rendered.replace(" ", "").replace("\\n", " ").trim() == {expected}']
                    if label != "tmpl":
                        output.extend(fixture(step, [label]))
                    else:
                        output.extend(["{", *["    " + line for line in step], "}"])
            elif method.name == "test_cache_regression_20130":
                template, target, test = body
                assert ast.unparse(target) == "cachenode = t.nodelist[1]"
                output += [f'engine.add("inline", {from_string(template)})', 'engine.prepare_name("inline")?',
                           'let doc = engine.compiled.lookup("inline") ?? fail TemplateError.Missing',
                           f'assert doc.tokens[1].fragment_name == {assertion(test, "cachenode.fragment_name")}']
            elif method.name == "test_cache_fragment_cache":
                first, second, ctx, render1, render2, test1, test2 = body
                aliases = ast.literal_eval(method.decorator_list[0].keywords[0].value)
                assert all(item["BACKEND"].endswith(".LocMemCache") for item in aliases.values())
                assert [ast.unparse(st) for st in (ctx, render1, render2)] == ["ctx = Context()", "o1 = t1.render(ctx)", "o2 = t2.render(ctx)"]
                output += [f'engine.add("one", {from_string(first)})', f'engine.add("two", {from_string(second)})',
                           'let ctx = Context.new()', 'let store = TemplateFragments.new()']
                output += [f'store.register({quote(name)})' for name in aliases]
                output += [f'assert engine.render_cached("one", ctx, mut store, 0)? == {assertion(test1, "o1")}',
                           f'assert engine.render_cached("two", ctx, mut store, 0)? == {assertion(test2, "o2")}']
            elif method.name == "test_cache_missing_backend":
                template, ctx, check = body
                assert ast.unparse(ctx) == "ctx = Context()"
                assert ast.unparse(check.items[0].context_expr) == "self.assertRaises(TemplateSyntaxError)"
                assert ast.unparse(check.body[0]) == "t.render(ctx)"
                output += [f'engine.add("inline", {from_string(template)})', 'engine.prepare_name("inline")?',
                           'assert (try engine.render("inline", Context.new())) is .Err(.Syntax)']
            else:
                continue
            yield case, fixture(output, files) if files else output


def setup_cases(source):
    tree = ast.parse((source / "syntax_tests/test_setup.py").read_bytes())
    suite = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "SetupTests")
    method = next(node for node in suite.body if isinstance(node, ast.FunctionDef) and node.name == "test_setup")
    _, cases, decorated, call, *assertions = method.body
    assert ast.unparse(cases) == "cases = []"
    assert ast.unparse(call) == "method(self)"
    assert ast.unparse(decorated.decorator_list[0]) == "setup({})"
    assert ast.unparse(decorated.body[0]) == "cases.append([self.engine.string_if_invalid, self.engine.debug])"
    lines = ["let cases = django_template_modes()"]
    for index, st in enumerate(assertions):
        assert ast.unparse(st.value.func) == "self.assertEqual"
        assert ast.unparse(st.value.args[0]) == f"cases[{index}]"
        label, debug = ast.literal_eval(st.value.args[1])
        lines.append(f'assert cases[{index}].invalid == {quote(label)} && cases[{index}].debug == {str(debug).lower()}')
    yield f"template_tests.syntax_tests.test_setup.{suite.name}.{method.name}", lines


def lexer_cases(source):
    tree = ast.parse((source / "test_base.py").read_bytes())
    mixin = next(c for c in tree.body if isinstance(c,ast.ClassDef) and c.name == "LexerTestMixin")
    template, expected = [n.value for n in mixin.body if isinstance(n,ast.Assign)]
    kinds = {"TEXT":"Text", "BLOCK":"Block", "VAR":"Variable", "COMMENT":"Comment"}
    lines = []
    # The source mixin runs on both concrete lexer classes in Django.
    for debug in (False, True):
        lines.extend(["{", f"    let tokens = template_lex({quote(ast.literal_eval(template))}, {str(debug).lower()})",
                      f"    assert tokens.len() == {len(expected.elts)}"])
        for i,row in enumerate(expected.elts):
            kind, content, number, span = row.elts
            begin, end = ast.literal_eval(span)
            lines += [f"    assert tokens[{i}].kind == .{kinds[kind.attr]}",
                      f"    assert tokens[{i}].contents == {quote(ast.literal_eval(content))}",
                      f"    assert tokens[{i}].line == {ast.literal_eval(number)}"]
            if debug:
                lines += [f"    let .Some((start{i}, end{i})) = tokens[{i}].position else {{ fail TemplateError.Syntax }}",
                          f"    assert start{i} == {begin} && end{i} == {end}"]
            else:
                lines.append(f"    assert tokens[{i}].position.is_none()")
        lines.append("}")
    yield "template_tests.test_base.LexerTestMixin.test_tokenize", lines
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        for method in cls.body:
            if not isinstance(method,ast.FunctionDef):
                continue
            name = f"template_tests.test_base.{cls.name}.{method.name}"
            if method.name == "test_lazy_template_string":
                assign, check = method.body
                assert ast.unparse(check) == "self.assertEqual(Template(template_string).render(Context()), template_string)"
                text = ast.literal_eval(assign.value.args[0])
                yield name, [f'let source = {LazyText(text).native()}', 'assert render_lazy_template(source, Context.new())? == source.value()']
            elif method.name == "test_integer_literals":
                call, = method.body
                var, expected = call.value.args
                assert ast.unparse(var.value.func) == "Variable" and var.attr == "literal"
                yield name, [f'let value = template_literal({quote(ast.literal_eval(var.value.args[0]))}) ?? fail TemplateError.Syntax',
                             f'assert value.kind == "integer" && value.text == {quote(ast.literal_eval(expected))}']
            elif method.name == "test_nonliterals":
                _, _, loop, check = method.body
                assert ast.unparse(check.body[0].body[0]) == "self.assertIsNone(Variable(var).literal)"
                names = ast.literal_eval(loop.iter)
                yield name, [f"assert template_literal({quote(sign + token)}).is_none()" for token in names for sign in ("","-","+")]
    tree = ast.parse((source / "test_parser.py").read_bytes())
    cls = next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=="ParserTests")
    for method in cls.body:
        if not isinstance(method,ast.FunctionDef):
            continue
        name = f"template_tests.test_parser.{cls.name}.{method.name}"
        if method.name == "test_token_smart_split":
            _, token, split, check = method.body
            assert ast.unparse(split) == "split = token.split_contents()"
            contents = ast.literal_eval(token.value.args[1])
            expected = ast.literal_eval(check.value.args[1])
            lines = [f"let token = TemplateLexeme {{ kind: .Block, contents: {quote(contents)}, line: 1 }}",
                     "let pieces = token.split_contents()?", f"assert pieces.len() == {len(expected)}"]
            for i, piece in enumerate(expected):
                lines.append(f"assert pieces[{i}] == {quote(piece)}")
            yield name,lines
        elif method.name == "test_filter_parsing":
            ctx, config, helper, *statements = method.body
            assert ast.unparse(helper.body[0]) == "self.assertEqual(FilterExpression(s, p).resolve(c), val)"
            lines = ["let ctx = Context.new()"]
            for key, value in ast.literal_eval(ctx.value).items():
                lines.extend(bind_value(key,value))
            for call in statements[:-5]:
                assert ast.unparse(call.value.func)=="fe_test"
                expr, expected = [ast.literal_eval(a) for a in call.value.args]
                lines.append(f'assert template_expression({quote(expr)})?.resolve(ctx)?.text == {quote(expected)}')
            fe, filters, var, msg, raises = statements[-5:]
            assert ast.unparse(filters) == "self.assertEqual(fe.filters, [])"
            assert ast.unparse(raises.items[0].context_expr) == "self.assertRaisesMessage(TemplateSyntaxError, msg)"
            lines += [f'let fe = template_expression({quote(ast.literal_eval(fe.value.args[0]))})?',
                      'assert fe.filters.is_empty()', f'assert fe.variable == {quote(ast.literal_eval(var.value.args[1]))}',
                      f'let .Err(problem) = try template_expression({quote(ast.literal_eval(raises.body[0].value.args[0]))}) else {{ fail TemplateError.Syntax }}',
                      f'assert problem.failure == .Syntax && problem.message.contains({quote(ast.literal_eval(msg.value))})']
            yield name,lines
        elif method.name == "test_filter_args_count":
            lines = ["let library = TemplateLibrary.new()"]
            for st in method.body:
                if isinstance(st, ast.FunctionDef):
                    maximum = len(st.args.args)-1
                    required = maximum-len(st.args.defaults)
                    lines.append(f'library.filter({quote(st.name)}, django_noop, FilterArguments {{ required: {required}, maximum: {maximum} }})')
                elif isinstance(st, ast.For):
                    fail = isinstance(st.body[0],ast.With)
                    for text in ast.literal_eval(st.iter):
                        call = f'template_expression({quote(text)}, library)'
                        lines.append(f'assert (try {call}).is_err()' if fail else f'let _ = {call}?')
            yield name,lines


def generate(source):
    yield from lexer_cases(source)
    yield from setup_cases(source)
    yield from direct_syntax_cases(source)
    yield from loader_cases(source)
    yield from engine_cases(source)
    lorem = source.parents[1] / "django/utils/lorem_ipsum.py"
    latin = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(lorem.read_bytes()).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    for path in sorted(source.glob("*/test_*.py")) + sorted(source.glob("syntax_tests/i18n/test_*.py")):
        i18n = path.parent == source / "syntax_tests/i18n"
        if path.parent.name not in ("filter_tests", "syntax_tests") and not i18n:
            continue
        tree = ast.parse(path.read_bytes())
        constants = source_templates(path)
        if path.stem == "test_multiline":
            constants.update({n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
                              and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant)})
        if path.stem == "test_now":
            constants.update(CLOCK_VALUES)
            constants.update({f"datetime.now().{field}": getattr(REFERENCE, field) for field in ("year", "month", "day")})
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module == "test_basic":
                constants.update(source_templates(path.with_name("test_basic.py")))
            if isinstance(node, ast.ImportFrom) and node.module == "test_extends":
                constants.update(source_templates(path.with_name("test_extends.py")))
            if isinstance(node, ast.ImportFrom) and node.module == "django.utils.lorem_ipsum":
                for var in node.names:
                    constants[var.asname or var.name] = latin[var.name]
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef):
                continue
            routes = [ast.unparse(d) for d in cls.decorator_list] == ["override_settings(ROOT_URLCONF='template_tests.urls')"]
            static = [ast.unparse(d) for d in cls.decorator_list] == [
                "override_settings(INSTALLED_APPS=[], MEDIA_URL='media/', STATIC_URL='static/')"
            ]
            if cls.decorator_list and not (routes or static):
                continue
            values = constants.copy()
            if static:
                values.update({"settings.STATIC_URL": "/static/", "settings.MEDIA_URL": "/media/"})
            if any(ast.unparse(base) == "TimezoneTestCase" for base in cls.bases):
                values.update(CLOCK_VALUES)
            libraries = {}
            for declaration in cls.body:
                if isinstance(declaration, ast.Assign) and isinstance(declaration.targets[0], ast.Name) and isinstance(declaration.value, ast.Constant):
                    values["self."+declaration.targets[0].id] = declaration.value.value
                if (isinstance(declaration, ast.Assign) and len(declaration.targets) == 1
                        and ast.unparse(declaration.targets[0]) == "libraries"):
                    try:
                        libraries = literal(declaration.value, {})
                    except (ValueError, KeyError, TypeError):
                        libraries = {}
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef) or not method.name.startswith("test_"):
                    continue
                decorators = method.decorator_list
                if len(decorators) == 2 and ast.unparse(decorators[0]) == "requires_tz_support" and path.stem in ("test_timesince", "test_timeuntil"):
                    decorators = decorators[1:]
                try:
                    setup = len(decorators) == 1 and isinstance(decorators[0], ast.Call) and ast.unparse(decorators[0].func) == "setup"
                    if i18n and not setup:
                        code = activation_case(method, cls)
                    elif routes and method.name.startswith("test_url_namespace") and setup:
                        code = namespace_case(method, decorators[0])
                    elif path.stem == "test_include" and setup and any(
                        isinstance(node, ast.Call) and ast.unparse(node.func) == "self.assertRaises"
                        for node in ast.walk(method)
                    ):
                        code = include_error_case(method, decorators[0], values)
                    elif setup:
                        aliases = {"test_translate": ("trans", "translate"), "test_blocktranslate": ("blocktrans", "blocktranslate")}.get(path.stem, [None]) if i18n else [None]
                        code = []
                        for alias in aliases:
                            block = render(method, decorators[0], libraries, values, routes, alias, i18n, path.stem == "test_querystring")
                            if alias:
                                code.extend(["{", *["    " + statement for statement in block], "}"])
                            else:
                                code.extend(block)
                    elif not decorators and path.parent.name == "filter_tests":
                        try:
                            code = direct(method, path.stem[5:])
                        except (TypeError, KeyError, ValueError):
                            code = filter_cases(method, path.stem[5:])
                    else:
                        continue
                except (ValueError, KeyError, TypeError):
                    continue
                module = ".".join(path.relative_to(source).with_suffix("").parts)
                name = f"template_tests.{module}.{cls.name}.{method.name}"
                if i18n and method.name == "test_i18n38_2":
                    # Django uses the same decorated template twice. Keep both
                    # renders and probe the contract of each declaring module.
                    if path.stem == "test_filters":
                        pos = code.index('engine.register("custom", django_custom_library())')
                        code[pos:pos + 1] = [
                            "let custom = TemplateLibrary.new()",
                            'custom.filter("noop", django_quoted_noop, FilterArguments { required: 1, maximum: 1 })',
                            'engine.register("custom", custom)',
                        ]
                    elif path.stem == "test_get_language_info_list":
                        # Check order, duplicates and both writing directions.
                        rtl = "fa: Persian/فارسی/persky bidi=True; "
                        ltr = "fr: French/français/francouzsky bidi=False; "
                        expected = quote(rtl + ltr + rtl)
                        pos = code.index("check_django_render(move engine, move steps)?")
                        code[pos:pos] = [
                            "{", "    let ctx = Context.new()", '    django_test_locale(mut ctx, "cs")',
                            *bind_value("langcodes", ["fa", "fr", "fa"]),
                            '    steps.push(DjangoRender { key: "i18n38_2", ctx: move ctx, '
                            f'expected: {expected}, invalid: {expected}, check: true, error: "" }})',
                            "}",
                        ]
                yield name, code


HELPER = """
namespace briar

// Blood equivalents of the upstream custom, testtags, and subpackage.echo
// fixture callbacks used below. Register them only in declaring test classes.
// Direct translations of template_tests/utils.py's object fixtures.
// These callbacks are only reachable in tests that explicitly register them.
priv fn django_lazy_identity(text: str) -> str { text.clone() }
priv fn django_lazy_header(text: str) -> str { "Header\\n\\n$text" }
priv fn django_lazy_script(text: str) -> str { "<script>this</script>$text" }
priv fn django_lazy_www(text: str) -> str { "www.$text" }

priv fn django_method(_args: [str]) -> TemplateResult { .Value(TemplateItem { text: "SomeClass.method" }) }
priv fn django_other(_args: [str]) -> TemplateResult { .Value(TemplateItem { text: "OtherClass.method" }) }
priv fn django_echo_argument(args: [str]) -> TemplateResult {
    if args.is_empty() { return .Raised(.Type) }
    .Value(TemplateItem { text: args[0].clone() })
}
priv fn django_silent(_args: [str]) -> TemplateResult { .Silent }
priv fn django_type_error(_args: [str]) -> TemplateResult { .Raised(.Type) }
priv fn django_application_error(_args: [str]) -> TemplateResult { .Raised(.Application) }
priv fn django_is_true(_args: [str]) -> TemplateResult { .Value(TemplateItem { text: "True", kind: "boolean" }) }
priv fn django_is_false(_args: [str]) -> TemplateResult { .Value(TemplateItem { text: "False", kind: "boolean" }) }
priv fn django_lambda(_args: [str]) -> TemplateResult { .Value(TemplateItem { text: "foo bar" }) }

priv fn django_fixture_object(owner: str, member: str, step: TemplateAccess) -> TemplateLookup {
    if step == .Display {
        return match owner {
            "UnsafeClass" => .Value(TemplateItem { text: "you & me" }),
            "SafeClass" => .Value(TemplateItem { text: "you &gt; me", safe: true }),
            "UTF8Class" => .Value(TemplateItem { text: "ŠĐĆŽćžšđ" }),
            "lambda" => .Method(TemplateMethod { invoke: django_lambda }),
            _ => .Missing,
        }
    }
    if step == .Item {
        if owner == "SilentGetItemClass" { return .Silent }
        if owner == "SomeClass" {
            if member == "silent_fail_key" { return .Silent }
            if member == "noisy_fail_key" { return .Raised(.Application) }
        }
        if owner == "dict" && member == "callable" { return .Method(TemplateMethod { invoke: django_lambda }) }
        return .Missing
    }
    if owner == "SilentAttrClass" && member == "b" { return .Silent }
    if owner == "OtherClass" && member == "method" { return .Method(TemplateMethod { invoke: django_other }) }
    if owner == "TestObj" {
        return match member {
            "is_true" => .Method(TemplateMethod { invoke: django_is_true }),
            "is_false" => .Method(TemplateMethod { invoke: django_is_false }),
            "is_bad" => .Method(TemplateMethod { invoke: django_application_error }),
            _ => .Missing,
        }
    }
    if owner != "SomeClass" { return .Missing }
    match member {
        "otherclass" => .Child("OtherClass"),
        "method" => .Method(TemplateMethod { invoke: django_method }),
        "method2" => .Method(TemplateMethod { invoke: django_echo_argument, required: 1 }),
        "method3" => .Method(TemplateMethod { invoke: django_silent }),
        "method4" => .Method(TemplateMethod { invoke: django_application_error }),
        "method5" => .Method(TemplateMethod { invoke: django_type_error }),
        "silent_fail_attribute" => .Silent,
        "noisy_fail_attribute" => .Raised(.Application),
        "attribute_error_attribute" => .Raised(.Attribute),
        "type_error_attribute" => .Raised(.Type),
        _ => .Missing,
    }
}

// Verify that the quoted argument arrives as one unquoted string.
priv fn django_quoted_noop(value: TemplateItem, args: [TemplateItem]) -> Option<TemplateItem> {
    assert args.len() == 1 && args[0].text == "x y"
    .Some(value.clone())
}

priv fn django_noop(value: TemplateItem, args: [TemplateItem]) -> Option<TemplateItem> {
    if args.len() > 1 { return .None }
    .Some(value.clone())
}

priv fn django_upper(value: TemplateItem, args: [TemplateItem]) -> Option<TemplateItem> {
    if !args.is_empty() { return .None }
    .Some(TemplateItem { text: std.text.upper(value.text) })
}

priv fn django_minus_one(args: [str]) -> Option<str> {
    if args.len() != 1 { return .None }
    let n = std.num.parse_i64(args[0]) ?? return .None
    let result = std.i64.checked_sub(n, 1) ?? return .None
    .Some("$result")
}

priv fn django_minus_two(args: [str]) -> Option<str> {
    if args.len() != 1 { return .None }
    let n = std.num.parse_i64(args[0]) ?? return .None
    let result = std.i64.checked_sub(n, 2) ?? return .None
    .Some("$result")
}

priv fn django_echo(args: [str]) -> Option<str> {
    .Some(std.text.join(args.to_vec(), " "))
}

priv fn django_echo2(args: [str]) -> Option<str> {
    if args.len() != 1 { return .None }
    .Some(args[0].clone())
}

priv fn django_index(args: [str]) -> Option<str> {
    if args.len() != 1 { return .None }
    .Some(args[0].clone())
}

priv fn django_bad_tag(_body: str) -> Option<str> { .Some("I am a bad tag") }

priv fn django_bad_library() -> TemplateLibrary {
    let lib = TemplateLibrary.new()
    lib.tag("badtag", django_echo, true)
    lib.validate_tag("badtag", django_bad_tag)
    lib
}

priv fn django_custom_library() -> TemplateLibrary {
    let lib = TemplateLibrary.new()
    lib.indexed_tag("counter", django_index)
    lib.tag("minusone", django_minus_one)
    lib.tag("minustwo", django_minus_two)
    lib.filter("noop", django_noop)
    lib
}

priv fn django_tags_library() -> TemplateLibrary {
    let lib = TemplateLibrary.new()
    lib.tag("echo", django_echo, true)
    lib.tag("other_echo", django_echo, true)
    lib.filter("upper", django_upper)
    lib
}

priv fn django_echo_library() -> TemplateLibrary {
    let lib = TemplateLibrary.new()
    lib.tag("echo2", django_echo2)
    lib
}

// Equivalent named routes from template_tests/urls.py.
priv fn django_template_routes(mut ctx: Context) {
    ctx.set_routes([
        route("index", "/", [.Get]),
        re_path("client", "^client/([0-9,]+)/$$", [.Get], "/client/<str:client>/"),
        re_path("client_action", "^client/(?P<id>[0-9]+)/(?P<action>[^/]+)/$$", [.Get], "/client/<int:id>/<str:action>/"),
        re_path("client_action", "^client/(?P<client_id>[0-9]+)/(?P<action>[^/]+)/$$", [.Get], "/client/<int:client_id>/<str:action>/"),
        route("named.client", "/named-client/<int:client>/", [.Get]),
        route("метка_оператора", "/Юникод/<str:value>/", [.Get]),
        route("метка_оператора_2", "/Юникод/<str:tag>/", [.Get]),
        route("ns1:index", "/ns1/", [.Get]),
        route("ns2:index", "/ns2/", [.Get]),
        route("app:index", "/ns2/", [.Get]),
        route("ns1:named.client", "/ns1/named-client/<int:client>/", [.Get]),
        route("ns2:named.client", "/ns2/named-client/<int:client>/", [.Get]),
        route("app:named.client", "/ns2/named-client/<int:client>/", [.Get]),
    ])
}

priv struct DjangoRender {
    priv key: str,
    priv ctx: Context,
    priv expected: str,
    priv invalid: str,
    priv check: bool,
    priv error: str,
    priv message: str = "",
    priv category: TemplateFailure = .Syntax,
    priv alternate: Option<TemplateFailure> = .None,
    priv count: u64 = 0,
    priv marker: str = "",
    priv field: str = "",
    priv exported: str = "",
    priv allowed: str = "",
}

priv struct DjangoTemplateMode {
    priv invalid: str = "",
    priv debug: bool = false,
    priv cached: bool = false,
}

priv fn django_template_modes() -> Vec<DjangoTemplateMode> {
    let modes: Vec<DjangoTemplateMode> = []
    for mode in 0..3 {
        for pass in 0..2 {
            modes.push(DjangoTemplateMode {
                invalid: if mode == 1 { "INVALID" } else { "" },
                debug: mode == 2, cached: pass == 1,
            })
        }
    }
    modes
}

// Django's setup() tests perform a cold and a cached render in each mode.
// Keep all method render calls in order, including unasserted cache warmups.
priv fn check_django_render(move engine: Templates, move steps: Vec<DjangoRender>) fails { TemplateError } {
    let store = TemplateFragments.new()
    for mode in django_template_modes() {
        engine.debug = mode.debug
        if !mode.cached { engine.compiled.clear() }
        for step in mut steps {
            step.ctx.invalid = mode.invalid.clone()
            if step.error == "diagnose" || step.error == "diagnose_render" {
                let category = if !mode.invalid.is_empty() { step.alternate ?? step.category } else { step.category }
                if step.error == "diagnose" {
                    let .Err(issue) = try engine.check_template(step.key) else { fail TemplateError.Syntax }
                    assert issue.failure == category
                    if !step.message.is_empty() { assert issue.message.contains(step.message) }
                } else {
                    if mode.cached { let _ = try engine.prepare_name(step.key) }
                    let .Err(issue) = try engine.render_checked(step.key, step.ctx) else { fail TemplateError.Syntax }
                    assert issue.failure == category
                    if !step.message.is_empty() { assert issue.message.contains(step.message) }
                }
                continue
            }
            if mode.cached {
                // Setup maps also contain intentionally malformed templates.
                // Prewarm each independently, so unused invalid sources cannot
                // prevent an unrelated valid template from being rendered.
                let keys = engine.sources.keys()
                for name in keys {
                    let _ = try engine.prepare_name(name)
                }
            }
            let actual = if !step.field.is_empty() {
                let provided = step.ctx.clone()
                let output = engine.render_into(step.key, mut provided)?
                let assigned = template_atom(step.field, provided, [])?
                assert !assigned.missing && assigned.text == step.exported
                output
            } else { engine.render_cached(step.key, step.ctx, mut store, 0)? }
            if !step.marker.is_empty() {
                let pieces = actual.split(step.marker)
                assert pieces.len() == step.count + 1
            }
            if !step.allowed.is_empty() {
                let words = actual.split(" ")
                assert words.len() == step.count
                let choices = step.allowed.split(" ")
                for word in words {
                    let found = for choice in choices {
                        if word == choice { break true }
                    } else { false }
                    assert found
                }
            }
            if step.check {
                if !mode.invalid.is_empty() { assert actual == step.invalid }
                else { assert actual == step.expected }
            }
        }
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=ROOT / "framework/template_django_tests.blood")
    parser.add_argument("--audit", type=Path, help="write a CSV of all template cases and exclusions")
    parser.add_argument("--candidates", action="store_true", help="also emit known failing cases for development")
    parser.add_argument("--check", action="store_true", help="compare generated source with the committed file")
    args = parser.parse_args()
    if not (args.source / "utils.py").exists():
        parser.error("Provide the template_tests folder from Django 5.2.20")
    license_file = args.source.parents[1] / "LICENSE"
    lines = ["// Django 5.2.20 template tests. Generated by compatibility/port_templates.py."]
    lines.extend(("// " + line).rstrip() for line in license_file.read_text().splitlines())
    lines.append(HELPER)
    lines.extend(django_catalog(args.source))
    fixtures = source_templates(args.source / "syntax_tests/test_extends.py")["inheritance_templates"]
    lines.append("priv fn django_inheritance_sources(mut engine: Templates) {")
    for key, source in fixtures.items():
        lines.append(f"    engine.add({quote(key)}, {quote(source)})")
    lines.append("}\n")
    with (ROOT / "compatibility/reports/django-tests.csv").open(newline="", encoding="utf-8") as inventory:
        cases = {
            row["source_name"]: "outside literal filter and syntax suites"
            for row in csv.DictReader(inventory)
            if row["area"] == "template_tests"
        }
    for name in cases:
        if name.startswith(("template_tests.filter_tests.", "template_tests.syntax_tests.")):
            cases[name] = "unsupported fixture, value, decorator or assertion"
    candidates = dict(generate(args.source))
    if not PENDING.issubset(candidates) or not candidates.keys() <= cases.keys():
        parser.error("Django source, pending list and inventory disagree")
    count = 0
    for name, code in candidates.items():
        if name in PENDING:
            cases[name] = "unresolved native behavior"
            if not args.candidates:
                continue
        else:
            cases[name] = "ported"
        lines.append(f'test "django {name}" {{')
        lines.extend("    " + statement for statement in code)
        lines.append("}\n")
        count += 1
    generated = "\n".join(lines).encode()
    if args.check:
        if not args.output.is_file() or args.output.read_bytes() != generated:
            parser.error(f"{args.output} differs from generated tests")
    else:
        args.output.write_bytes(generated)
    if args.audit:
        with args.audit.open("w", newline="", encoding="utf-8") as report:
            writer = csv.writer(report)
            writer.writerow(("source_name", "status"))
            writer.writerows(sorted(cases.items()))
    print(count, "template cases")


if __name__ == "__main__":
    main()
