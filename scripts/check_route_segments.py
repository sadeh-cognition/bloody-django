"""Differential checks against the locked Django release for mixed path segments."""
import itertools
from pathlib import Path
import subprocess
import tempfile

import django
from django.conf import settings
from django.urls import NoReverseMatch, Resolver404, path, resolve, reverse

from check_storage import copy_framework

PROBE = r'''namespace probe

pub fn main() -> u8 fails { std.sys.IoError,std.Malformed,briar.WebBatch12Error,briar.ReverseError } {
    provide { std.sys.Host } {
        let cases = std.sys.Fs.read_text("cases")?
        let registry = briar.ConverterRegistry.new()
        let rows = ""
        for line in cases.split("\n") {
            if line.is_empty() { continue }
            let parts = line.split("\t")
            if parts.len() != 5 { return 1 }
            let routes = [registry.path("target",parts[1],[.Get])?]
            let value = parts[2]
            let other = parts[3]
            if parts[0] == "resolve" {
                let found = briar.resolve_checked(routes,value)?
                if found is .Some(m) {
                    let a = m.args.get("value") ?? ""
                    let b = m.args.get("suffix") ?? ""
                    rows.push("ok\t$a\t$b\n")
                } else { rows.push("no match\n") }
            } else {
                let args: Vec<str> = [value.clone()]
                if parts[4] == "two" { args.push(other.clone()) }
                let options = briar.ReverseOptions { args: move args }
                let answer = briar.reverse_url(routes,"target",options) catch {
                    briar.ReverseError.NoMatch(_) => "no match", _ => ?
                }
                rows.push("$answer\n")
            }
        }
        std.sys.Fs.write("answers",std.bytes.of_str(rows))?
        0
    }
}
'''


def handler(request, **kwargs):
    raise AssertionError("Only URL resolution and reversal are requested.")


VALUES = ("", "a", "U", "x-y", "001", "0", "324235", "42", "1.5", "a_b",
          "Ångström", "東京", "hello world", "nested/directory", "a%2Fb", "news@daily", "word?", "#fragment",
          "x=y", "ends.", "a+b", "a!b", "foo:bar", "9..2", "etc", "🇳🇿")
SUFFIXES = ("txt", "tar.gz", "", "csv", "svg", "xml", "html", "webp", "a/b", "día")
UUID = "07535e32-e39f-48f4-893c-4a2e3c9b8cb4"


def examples():
    # Build inputs independently of Django's success or failure.
    for converter in ("str", "int", "slug", "uuid", "path"):
        for stem, tail in (("articles/article-", ".html"), ("archive/", "-detail/"), ("objects/", "/")):
            source = f"{stem}<{converter}:value>{tail}"
            for value in (*VALUES, UUID, UUID.upper()):
                yield "resolve", source, f"/{stem}{value}{tail}", "", "one"
                yield "reverse", source, value, "", "one"
        source = f"media/part-<{converter}:value>.<str:suffix>"
        for value, ext in itertools.product((*VALUES, UUID), SUFFIXES):
            yield "resolve", source, f"/media/part-{value}.{ext}", "", "two"
            yield "reverse", source, value, ext, "two"


def reference(case, conf):
    mode, source, first, second, width = case
    try:
        if mode == "reverse":
            args = [first, second] if width == "two" else [first]
            return reverse("target", args=args, urlconf=conf)
        match = resolve(first, urlconf=conf)
        return f"ok\t{match.kwargs['value']}\t{match.kwargs.get('suffix', '')}"
    except (NoReverseMatch, Resolver404):
        return "no match"


def main():
    if django.get_version() != "5.2.20":
        raise RuntimeError("Run from compatibility using uv run --locked")
    settings.configure(SECRET_KEY="isolated-url-reference", USE_I18N=False, ALLOWED_HOSTS=["testserver"])
    django.setup()
    rows = list(examples())
    tables = {name: (path(name, handler, name="target"),) for name in {r[1] for r in rows}}
    expected = [reference(case, tables[case[1]]) for case in rows]
    with tempfile.TemporaryDirectory(prefix="briar-urls-") as directory:
        root = Path(directory) / "framework"
        copy_framework(root)
        (root / "url_probe.blood").write_text(PROBE, encoding="utf-8")
        (root / "cases").write_text("".join("\t".join(row) + "\n" for row in rows), encoding="utf-8")
        subprocess.run(["blood", "build", "--frozen", "--asan", "probe.main", "-o", "probe"], cwd=root, check=True)
        subprocess.run(["./probe"], cwd=root, check=True)
        actual = (root / "answers").read_text(encoding="utf-8").splitlines()
    errors = [(case, want, got) for case, want, got in zip(rows, expected, actual, strict=True) if want != got]
    if errors:
        for case, want, got in errors[:20]:
            print(case, "Django", repr(want), "Blood", repr(got))
        raise SystemExit(f"{len(errors)} mismatches in {len(rows)} operations")
    print(f"{len(rows)} URL operations agreed across {len(tables)} patterns, "
          f"including {expected.count('no match')} rejected inputs.")


if __name__ == "__main__":
    main()
