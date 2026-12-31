"""Generate and execute Blood assertions using Django as a live behavior reference."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

import django
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.template import Context, Engine
from django.urls import NoReverseMatch, Resolver404, path, resolve, reverse

from compare import HOME

ROUTES = [
    ("special", "articles/2003/"),
    ("year", "articles/<int:year>/"),
    ("archive", "articles/<int:year>/<int:month>/"),
    ("photo", "images/<slug:slug>/"),
    ("user", "people/<str:name>/"),
    ("attachment", "assets/<path:name>"),
    ("detail", "files/<uuid:key>/"),
]
urlpatterns = [path(pattern, lambda request: None, name=name) for name, pattern in ROUTES]


def quote(value):
    """Emit a literal for the strings used in these test vectors."""
    return json.dumps(str(value), ensure_ascii=False).replace("$", r"\$").replace(r"\u0000", r"\0")


def form_cases():
    fields = [
        (
            "integer",
            forms.IntegerField(),
            ".Integer",
            [
                "",
                " ",
                "12",
                "-1",
                "-0",
                "+02",
                "1.0",
                "7.00",
                "-12.",
                "2.01",
                "  15 ",
                "3e4",
                "0x4",
                "4_2",
                "2.2.0",
                "one",
                "１２",
                "٣",
                "9223372036854775808",
                "1_000.0",
                "-2_2",
                "22_",
                "_22",
                "3__4",
                "1.0_0",
            ],
        ),
        (
            "bounds",
            forms.IntegerField(min_value=-1, max_value=11, step_size=3),
            ".Integer, min_value: -1, max_value: 11, step_size: 3",
            ["-2", "-1", "2", "3", "8", "11", "12"],
        ),
        ("text", forms.CharField(), ".Text", ["", " ", "  yes ", "café", "👋", "a\0b"]),
        (
            "length",
            forms.CharField(required=False, min_length=2, max_length=4),
            ".Text, required: false, min_length: 2, max_length: 4",
            ["", " ", "🌲", "山岳", "abcd", "abcde"],
        ),
        (
            "boolean",
            forms.BooleanField(required=False),
            ".Boolean, required: false",
            ["true", "false", "False", "on", "", "1", "0"],
        ),
        (
            "email",
            forms.EmailField(),
            ".Email",
            [
                " me@example.org ",
                "café",
                "a@localhost",
                "jan+tag@my.example",
                "x@bücher.de",
                "x@@y.com",
                "x@host",
                "a..a@host.example",
                "a@-b.example",
            ],
        ),
        (
            "date",
            forms.DateField(input_formats=["%Y-%m-%d"]),
            ".Date",
            ["2000-02-29", "2024-02-29", "2025-02-29", "2001-13-01", "not a date", ""],
        ),
        (
            "choice",
            forms.ChoiceField(choices=[("a", "Alpha"), ("b", "Beta")]),
            '.Select, choices: [("a","Alpha"),("b","Beta")]',
            ["", "a", "b", "Alpha", "c"],
        ),
    ]
    for name, field, body, examples in fields:
        for i, raw in enumerate(examples):
            code = [f'let field = FormField {{ name: "value", kind: {body} }}']
            try:
                cleaned = field.clean(raw)
            except ValidationError as error:
                code.append(f"assert field.error({quote(raw)}) == {quote(error.messages[0])}")
            else:
                value = int(cleaned) if isinstance(cleaned, bool) else cleaned
                code.append(f'assert field.error({quote(raw)}) == ""')
                code.append(f"assert field.clean({quote(raw)}) == {quote(value)}")
            yield f"forms {name} {i}", code


def formset_cases():
    """Compare one existing row and one extra row in every pair of states."""
    class Choice(forms.Form):
        text = forms.CharField(max_length=12)
        votes = forms.IntegerField(min_value=0)

    ChoiceSet = forms.formset_factory(
        Choice, min_num=1, max_num=3, absolute_max=5,
        validate_min=True, validate_max=True, can_delete=True, can_order=True,
    )
    initial = [{"text": "Tea", "votes": 1}]
    states = {
        "blank": {},
        "original": {"text": "Tea", "votes": "1"},
        "edited": {"text": "Y", "votes": "02", "ORDER": "1"},
        "invalid": {"text": "x", "votes": "bad"},
        "deleted": {"DELETE": "on"},
        "reordered": {"text": "Coffee", "votes": "2", "ORDER": "-1"},
    }
    for existing, extra in product(states, repeat=2):
        data = {"form-TOTAL_FORMS": "2", "form-INITIAL_FORMS": "1"}
        for i, state in enumerate((existing, extra)):
            data.update({f"form-{i}-{key}": value for key, value in states[state].items()})
        group = ChoiceSet(data, initial=initial)
        valid = group.is_valid()
        pairs = ", ".join(f"({quote(k)}, {quote(v)})" for k, v in data.items())
        code = [
            "let choice = Form.new()",
            'choice.add(FormField { name: "text", max_length: 12 })',
            'choice.add(FormField { name: "votes", kind: .Integer, min_value: 0 })',
            "let group = FormSet.new(choice, FormSetOptions { min_num: 1, max_num: 3, "
            "absolute_max: 5, can_delete: true, can_order: true })?",
            'group.initial([[("text", "Tea"), ("votes", "1")]])?',
            f"group.bind([{pairs}])",
            f"assert group.is_valid() == {str(valid).lower()}",
        ]
        if valid:
            # Only initial rows map to existing records. A deleted extra is discarded.
            removed = [i for i, form in enumerate(group.initial_forms) if form in group.deleted_forms]
            ordered = group.ordered_forms
            code.extend([
                f"assert group.deleted_indices() == {removed}",
                "let ordered = group.cleaned_rows()",
                f"assert ordered.len() == {len(ordered)}",
            ])
            for i, form in enumerate(ordered):
                code.append(f"assert ordered[{i}].index == {group.forms.index(form)}")
                for j, field in enumerate(("text", "votes")):
                    value = quote(form.cleaned_data[field])
                    code.append(f"assert ordered[{i}].values[{j}].1 == {value}")
        else:
            code.extend(["assert group.cleaned_rows().is_empty()", "assert group.deleted_indices().is_empty()"])
            for i, form in enumerate(group.forms):
                if form.cleaned_data.get("DELETE"):
                    continue
                for field, errors in form.errors.items():
                    code.append(f"assert group.field_error({i}, {quote(field)}) == {quote(errors[0])}")
        yield f"formsets {existing} {extra}", code


def template_cases():
    examples = [
        ("{{ x }}", "<&>'\""),
        ("{{ x }}", "Café 🌲"),
        ("{{ x|escape }} {{ x|safe }}", "x&y"),
        ("{{ x|safe|escape }}", "<tag>"),
        ("{{ x|escape|escape }}", "x&y"),
        ("{{ x|safe|force_escape }}", "x&y"),
        ("{% autoescape off %}{{ x }} {{ x|escape }}{% endautoescape %}", "x&y"),
        ("{{ missing }} | {{ missing|default:'empty' }}", ""),
        ("{{ x|lower }}", "FRANÇOIS"),
        ("{{ x|upper }}", "François"),
        ("{{ x|cut:'a' }}", "abracadabra"),
        ("{{ x|wordcount }}", " one  two\tthree "),
        ("{{ x|linebreaksbr }}", "<p>\nsecond"),
        ("{{ x|length }}", "é🌲"),
        ("{{ x|urlencode }}", "name here"),
        ("{{ x|add:'-3' }}", "17"),
        ("{{ x|add:'world' }}", "hello "),
        ("{{ x }} vote{{ x|pluralize }}", "0"),
        ("{{ x }} vote{{ x|pluralize }}", "1"),
        ("{{ x }} vote{{ x|pluralize }}", "2"),
        ("poll{{ x|pluralize:'y,ies' }}", "2"),
        ("{% if x %}yes{% else %}no{% endif %}", ""),
        ("{% if x %}yes{% else %}no{% endif %}", "value"),
        ("{% if x == 'a' %}a{% elif x == 'b' %}b{% else %}?{% endif %}", "b"),
        ("{% if 'fox' in x %}found{% endif %}", "red fox"),
        ("{% with key=x %}{{ key }}{% endwith %}{{ key }}", "<example>"),
        ("{% firstof missing x 'fallback' %}", "provided"),
        ("{# hidden #}{{ x }}{% comment %}ignored{% endcomment %}", "shown"),
        ("{% verbatim %}{{ x }}{% endverbatim %}", "verbatim"),
        ("{% for item in rows %}{{ item.name }}{% empty %}none{% endfor %}", ""),
        ("{{ x|urlencode }}", "résumé/docs + notes"),
        ("{{ x|urlencode:'' }}", "résumé/docs + notes"),
        ("{{ x|force_escape|force_escape }}", "A & B"),
        ("{% if not missing and x %}visible{% endif %}", "yes"),
        ("{% if 'fox' in x %}yes{% else %}no{% endif %}", "brown dog"),
    ]
    engine = Engine()
    for i, (source, raw) in enumerate(examples):
        rendered = engine.from_string(source).render(Context({"x": raw}))
        yield (
            f"templates filter or tag {i}",
            [
                "let ctx = Context.new()",
                f'ctx.set("x", {quote(raw)})',
                f"assert render_template({quote(source)}, ctx)? == {quote(rendered)}",
            ],
        )
    names = ["<Alpha>", "Beta", "Omega"]
    for i, source in enumerate(
        [
            "{% for item in rows %}{{ forloop.counter }}.{{ item.name }} {% endfor %}",
            "{% for item in rows reversed %}{{ item.name }}{% if not forloop.last %},{% endif %}{% endfor %}",
            "{% for item in rows %}{% cycle 'A' 'B' %}{{ item.name }}{% endfor %}",
        ]
    ):
        rendered = engine.from_string(source).render(Context({"rows": [{"name": n} for n in names]}))
        yield (
            f"templates loop {i}",
            [
                "let ctx = Context.new()",
                'for name in ["<Alpha>", "Beta", "Omega"] {',
                "    let item = Record.new()",
                '    item.set("name", name)',
                '    ctx.append("rows", move item)',
                "}",
                f"assert render_template({quote(source)}, ctx)? == {quote(rendered)}",
            ],
        )
    templates = {
        "base": "<article>{% block main %}base{% endblock %}</article>",
        "child": "{% extends 'base' %}{% block main %}{{ block.super }} {% include 'sub' %}{% endblock %}",
        "sub": "{{ title }}",
    }
    engine = Engine(loaders=[("django.template.loaders.locmem.Loader", templates)])
    rendered = engine.get_template("child").render(Context({"title": "<Example>"}))
    yield (
        "templates inheritance and include",
        [
            "let engine = Templates.new()",
            *[f"engine.add({quote(name)}, {quote(src)})" for name, src in templates.items()],
            "let ctx = Context.new()",
            'ctx.set("title", "<Example>")',
            f'assert engine.render("child", ctx)? == {quote(rendered)}',
        ],
    )


def url_cases():
    uid = "12345678-9abc-4def-8123-456789abcdef"
    routes = (
        "let routes = ["
        + ", ".join(f"route({quote(name)}, {quote('/' + pattern)}, [.Get])" for name, pattern in ROUTES)
        + "]"
    )
    paths = [
        "/articles/2003/",
        "/articles/2015/",
        "/articles/0015/",
        "/articles/0/",
        "/articles/-1/",
        "/articles/one/",
        "/articles/2015",
        "/articles/2015/03/",
        "/articles/1/2/3/",
        "/images/summer-day_1/",
        "/images/a b/",
        "/images/é/",
        "/people/Alice/",
        "/people/François/",
        "/people/",
        "/people/a/b/",
        "/assets/a/b c",
        "/assets/",
        f"/files/{uid}/",
        f"/files/{uid.upper()}/",
        "/files/bad/",
        "/unknown/",
    ]
    for i, value in enumerate(paths):
        call = f"resolve(routes, {quote(value)})"
        code = [routes]
        try:
            match = resolve(value)
        except Resolver404:
            code.append(f"assert {call}.is_none()")
        else:
            code.append(f"assert {call} is .Some(m) && m.name == {quote(match.url_name)}")
            for key, arg in match.kwargs.items():
                code.append(f"assert {call} is .Some(m) && m.args.get({quote(key)}) == .Some({quote(arg)})")
        yield f"urls resolve {i}", code
    for i, (name, kwargs) in enumerate(
        [
            ("special", {}),
            ("year", {"year": 2015}),
            ("year", {"year": "abc"}),
            ("archive", {"month": 3, "year": 2015}),
            ("archive", {"month": 3}),
            ("photo", {"slug": "one-two_3"}),
            ("photo", {"slug": "bad slug"}),
            ("user", {"name": "Zoë Smith"}),
            ("user", {"name": "a/b"}),
            ("attachment", {"name": "a/b c"}),
            ("attachment", {"name": "résumé.pdf"}),
            ("detail", {"key": uid}),
            ("detail", {"key": "bad"}),
            ("unknown", {}),
            ("user", {"name": "me+tag@example.com"}),
            ("user", {"name": "Bill & Bob"}),
            ("attachment", {"name": "reports/2025:quarter-1.pdf"}),
            ("attachment", {"name": "snow #1?.txt"}),
        ]
    ):
        args = ", ".join(f"({quote(k)}, {quote(v)})" for k, v in kwargs.items())
        call = f"reverse(routes, {quote(name)}, [{args}])"
        try:
            expected = reverse(name, kwargs=kwargs)
        except NoReverseMatch:
            assertion = f"assert {call}.is_none()"
        else:
            assertion = f"assert {call} == .Some({quote(expected)})"
        yield f"urls reverse {i}", [routes, assertion]


def pagination_cases():
    # Strict page selection used by the generic list view. Django's ListView
    # accepts 'last' in addition to the integer inputs of Paginator.page().
    for i, (n, size, orphans, empty) in enumerate(
        [(0, 3, 0, True), (0, 3, 0, False), (10, 4, 2, True), (9, 3, 0, True), (1, 5, 0, True)]
    ):
        paginator = Paginator(range(n), size, orphans=orphans, allow_empty_first_page=empty)
        for j, number in enumerate(["1", "2", "3", "last", "0", "-1", "   2  ", "x", "999", "+1"]):
            call = f"page_range({n}, {size}, {quote(number)}, {orphans}, {str(empty).lower()})"
            try:
                page = paginator.page(paginator.num_pages if number == "last" else number)
            except EmptyPage:
                code = [f"assert (try {call}) is .Err(.EmptyPage)"]
            except PageNotAnInteger:
                code = [f"assert (try {call}) is .Err(.InvalidPage)"]
            else:
                code = [
                    f"let p = {call}?",
                    f"assert p.number == {page.number} && p.total_pages == {paginator.num_pages}",
                    f"assert p.start_index() == {page.start_index()} && p.end_index() == {page.end_index()}",
                    f"assert p.has_next() == {str(page.has_next()).lower()}",
                    f"assert p.has_previous() == {str(page.has_previous()).lower()}",
                ]
            yield f"pagination {i} {j}", code


def run_tests(source, tests):
    # Compile a separate, temporary copy. Never edit the user's source tree.
    with tempfile.TemporaryDirectory(prefix="briar-contracts-") as directory:
        root = Path(directory)
        for file in source.glob("*.blood"):
            if not file.name.endswith("_tests.blood"):
                shutil.copyfile(file, root / file.name)
        shutil.copyfile(source / "package.lock", root / "package.lock")
        shutil.copytree(source / "native", root / "native")
        lines = ["namespace briar"]
        for name, statements in tests.items():
            lines.append(f'\ntest "Django {name}" {{')
            lines.extend(f"    {statement}" for statement in statements)
            lines.append("}")
        generated = root / "django_contract_tests.blood"
        generated.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = subprocess.run(
            ["blood", "test", "--frozen", "--json", generated.name],
            cwd=root,
            stdout=subprocess.PIPE,
            text=True,
            timeout=300,
            check=False,
        )
        try:
            response = json.loads(result.stdout)
            choices = response["choices"]
        except (ValueError, KeyError, TypeError):
            print(result.stdout[:5000], file=sys.stderr)
            raise SystemExit("Blood did not produce a test report") from None
        rows = {}
        for case in choices:
            name = case["name"].removeprefix("briar.Django ")
            if name not in tests:
                continue
            obs = case["observation"]
            ok = obs["stop"] == "Complete" and obs["ran"] == 1
            rows[name] = {"ok": ok, "detail": obs["detail"], "assertions": tests[name]}
            if not ok:
                print(f"FAIL {name}: {obs['detail']}")
                print("\n".join(tests[name]))
        if rows.keys() != tests.keys():
            raise SystemExit(f"Blood did not select all contract tests ({len(rows)} of {len(tests)})")
        return rows, result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework", type=Path, default=HOME.parent / "framework")
    parser.add_argument("--report", type=Path, help="Record generated assertions and per-case outcomes")
    args = parser.parse_args()
    settings.configure(ROOT_URLCONF=__name__, USE_I18N=False, SECRET_KEY="local-test-settings")
    django.setup()
    tests = dict([*form_cases(), *formset_cases(), *template_cases(), *url_cases(), *pagination_cases()])
    print(f"Django {django.get_version()} generated {len(tests)} Blood tests", flush=True)
    rows, code = run_tests(args.framework, tests)
    totals = Counter(name.split()[0] for name in rows)
    passed = Counter(name.split()[0] for name, row in rows.items() if row["ok"])
    for kind in sorted(totals):
        print(f"{kind}: {passed[kind]}/{totals[kind]} matched")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {
                    "django_version": django.get_version(),
                    "cases": rows,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
    return int(bool(code or passed != totals))


if __name__ == "__main__":
    sys.exit(main())

