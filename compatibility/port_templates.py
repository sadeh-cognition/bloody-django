"""Generate native static template tests from Django 5.2.20's literal assertions.

Only inspect source via ast. Do not execute test files or interpolate arbitrary
Python expressions. Reject whole methods if a statement cannot be represented.
"""
import argparse
import ast
import csv
import datetime
import json
from pathlib import Path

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


def literal(expr, names):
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


def val(x):
    if isinstance(x, list):
        items = []
        for v in x:
            if type(v) not in (int, str, Safe):
                raise ValueError
            kind = "integer" if type(v) is int else "text"
            items.append(f'TemplateItem {{ text: {quote(v)}, safe: {str(type(v) is Safe).lower()}, kind: "{kind}" }}')
        return "template_sequence([" + ", ".join(items) + "], " + str(isinstance(x, LiteralTuple)).lower() + ")"
    kind = {str: "text", float: "number", datetime.datetime: "datetime", datetime.date: "date", datetime.time: "time", Safe: "text", bool: "boolean", int: "integer", type(None): "none"}[type(x)]
    return f'TemplateValue {{ text: {quote(x)}, kind: "{kind}", safe: {str(type(x) is Safe).lower()} }}'


def render(method, decorator, libraries, constants):
    if len(decorator.args) != 1 or decorator.keywords:
        raise ValueError
    templates = literal(decorator.args[0], {})
    names = dict(constants)
    code = ["let engine = Templates.new()", "let steps: Vec<DjangoRender> = []"]
    for alias, library in sorted(libraries.items()):
        if library in LIBRARIES:
            code.append(f"engine.register({quote(alias)}, {LIBRARIES[library]}())")
    for name, source in templates.items():
        code.append(f"engine.add({quote(name)}, {quote(source)})")

    def add_step(expr, expected=None, invalid=None, error="", extra=""):
        if expr.keywords or not 1 <= len(expr.args) <= 2:
            raise ValueError
        key = literal(expr.args[0], names)
        ctx = literal(expr.args[1], names) if len(expr.args) == 2 else {}
        if key not in templates or not isinstance(ctx, dict):
            raise ValueError
        code.extend(["{", "    let ctx = Context.new()"])
        for name, data in ctx.items():
            code.append(f"    template_bind(mut ctx, {quote(name)}, {val(data)})")
        want = "" if expected is None else expected
        alternate = want if invalid is None else invalid
        code.append(f"    steps.push(DjangoRender {{ key: {quote(key)}, ctx: move ctx, expected: {quote(want)}, "
                    f"invalid: {quote(alternate)}, check: {str(expected is not None).lower()}, error: {quote(error)}{extra} }})")
        code.append("}")

    checks = 0
    renders = 0
    for index, st in enumerate(method.body):
        invalid_result = None
        # A word-count assertion followed by a membership assertion for
        # every word. Require the complete final statement group.
        rest = method.body[index:]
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
            if isinstance(expr, ast.Call) and ast.unparse(expr.func) == "self.engine.render_to_string":
                names[st.targets[0].id] = expr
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
            output, expected = [literal(x, names) for x in call.args]
            if isinstance(expected, ast.Call):
                output, expected = expected, output
            if type(expected) != str or not isinstance(output, ast.Call):
                raise ValueError
            add_step(output, expected, invalid_result)
            checks += 1
        elif isinstance(st, ast.With) and len(st.items) == len(st.body) == len(templates) == 1:
            if ast.unparse(st.items[0].context_expr) != "self.assertRaises(TemplateSyntaxError)":
                raise ValueError
            if not isinstance(st.body[0], ast.Expr) or not isinstance(st.body[0].value, ast.Call):
                raise ValueError
            expr = st.body[0].value
            action = {"self.engine.get_template": "compile", "self.engine.render_to_string": "render"}[ast.unparse(expr.func)]
            add_step(expr, error=action)
            renders += 1
            checks += 1
        elif not (isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant)):
            raise ValueError
    if not checks or checks != renders:
        raise ValueError
    code.append("check_django_render(move engine, move steps)?")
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
        code.extend(["{", "    let ctx = Context.new()", f'    template_bind(mut ctx, "x", {a})',
                     f'    template_bind(mut ctx, "arg", {b})',
                     f'    let result = template_expr({quote(expr)}, ctx, [], {str(auto).lower()})?',
                     f'    assert result.text == {quote(result)}'])
        kind = {bool: "boolean", int: "integer", str: "text"}[type(result)]
        code.append(f'    assert result.kind == "{kind}"')
        code.append("}")
    if not code:
        raise ValueError
    return code


def generate(source):
    lorem = source.parents[1] / "django/utils/lorem_ipsum.py"
    latin = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(lorem.read_bytes()).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    for path in sorted(source.glob("*/test_*.py")):
        if path.parent.name not in ("filter_tests", "syntax_tests"):
            continue
        tree = ast.parse(path.read_bytes())
        constants = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module == "django.utils.lorem_ipsum":
                for var in node.names:
                    constants[var.asname or var.name] = latin[var.name]
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.decorator_list:
                continue
            libraries = {}
            for declaration in cls.body:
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
                try:
                    if len(decorators) == 1 and isinstance(decorators[0], ast.Call) and ast.unparse(decorators[0].func) == "setup":
                        code = render(method, decorators[0], libraries, constants)
                    elif not decorators and path.parent.name == "filter_tests":
                        code = direct(method, path.stem[5:])
                    else:
                        continue
                except (ValueError, KeyError, TypeError):
                    continue
                name = f"template_tests.{path.parent.name}.{path.stem}.{cls.name}.{method.name}"
                yield name, code


HELPER = """
namespace briar

// Blood equivalents of the upstream custom, testtags, and subpackage.echo
// fixture callbacks used below. Register them only in declaring test classes.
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

priv fn django_custom_library() -> TemplateLibrary {
    let lib = TemplateLibrary.new()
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

priv struct DjangoRender {
    priv key: str,
    priv ctx: Context,
    priv expected: str,
    priv invalid: str,
    priv check: bool,
    priv error: str,
    priv count: u64 = 0,
    priv marker: str = "",
    priv allowed: str = "",
}

// Django's setup() tests perform a cold and a cached render in each mode.
// Keep all method render calls in order, including unasserted cache warmups.
priv fn check_django_render(move engine: Templates, move steps: Vec<DjangoRender>) fails { TemplateError } {
    let store = TemplateFragments.new()
    for mode in 0..3 {
        engine.debug = mode == 2
        engine.compiled.clear()
        for pass in 0..2 {
            for step in mut steps {
                step.ctx.invalid = if mode == 1 { "INVALID" } else { "" }
                if step.error == "compile" {
                    assert (try engine.prepare()) is .Err(.Syntax)
                    continue
                }
                if pass == 1 && step.error != "render" { engine.prepare()? }
                if step.error == "render" {
                    assert (try engine.render_cached(step.key, step.ctx, mut store, 0)) is .Err(.Syntax)
                    continue
                }
                let actual = engine.render_cached(step.key, step.ctx, mut store, 0)?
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
                    if mode == 1 { assert actual == step.invalid }
                    else { assert actual == step.expected }
                }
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
