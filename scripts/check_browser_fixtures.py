"""Verify the changelist overlay's browser fixtures against the locked Django sdist.

Run with Python 3.12. Supply --archive django.tar.gz to work entirely offline.
This reads individual tar members without extracting the archive or executing Django.
"""
import argparse
import base64
import hashlib
from pathlib import Path
import re
import tarfile
import tempfile
import tomllib

import changelist_replay as replay


SOURCE = replay.ROOT / "changelist" / "changelist_fixtures_tests.blood"
EXPECTED = {
    "admin_de": "django/contrib/admin/locale/de/LC_MESSAGES/djangojs.mo",
    "views_de": "tests/view_tests/locale/de/LC_MESSAGES/djangojs.mo",
    "one_fr": "tests/view_tests/app1/locale/fr/LC_MESSAGES/djangojs.mo",
    "two_fr": "tests/view_tests/app2/locale/fr/LC_MESSAGES/djangojs.mo",
    "javascript": "tests/view_tests/templates/jsi18n.html",
    "multiple": "tests/view_tests/templates/jsi18n-multi-catalogs.html",
    "article": "tests/forms_tests/templates/forms_tests/article_form.html",
}
BLOCK = re.compile(
    r"^// (?P<name>[^\n]+)\n// SHA-256 (?P<digest>[0-9a-f]{64})\n"
    r"priv fn cl_fixture_(?P<key>\w+)\(\) -> [^\n]+ \{\n(?P<body>.*?)^\}$",
    re.MULTILINE | re.DOTALL,
)
ENCODED = re.compile(
    r'    let encoded = "[A-Za-z0-9+/=]+"\n'
    r'(?:    encoded\.push\("[A-Za-z0-9+/=]+"\)\n)*'
    r'    std\.enc\.base64_decode_vec\(encoded,\.Standard\) \?\? fail CatalogError\.InvalidFormat\n'
)


def embedded(text):
    """Recognize only literal HTML or the checked base64 fixture constructors."""
    data = {}
    for match in BLOCK.finditer(text):
        path, body = match["name"], match["body"]
        if path in data or EXPECTED.get(match["key"]) != path:
            raise ValueError(f"Unexpected or duplicate fixture {path}")
        if path.endswith(".mo") and ENCODED.fullmatch(body):
            encoded = "".join(re.findall(r'"([^"]+)"', body))
            value = base64.b64decode(encoded, validate=True)
        elif path.endswith(".html") and (raw := re.fullmatch(r'    r#"(.*)"#\n', body, re.DOTALL)):
            value = raw[1].encode("utf-8")
        else:
            raise ValueError(f"Unrecognized fixture constructor for {path}")
        if hashlib.sha256(value).hexdigest() != match["digest"]:
            raise ValueError(f"Embedded checksum mismatch for {path}")
        data[path] = value
    if data.keys() != set(EXPECTED.values()):
        raise ValueError("Incomplete embedded browser fixtures")
    return data


def verify(archive, temporary):
    lock = tomllib.loads((replay.COMPAT / "uv.lock").read_text(encoding="utf-8"))
    django, = (package for package in lock["package"] if package["name"] == "django")
    spec = django["sdist"]
    if archive is None:
        archive = temporary / "django.tar.gz"
        replay._download(spec["url"], archive, spec["size"])
    data = embedded(SOURCE.read_text(encoding="utf-8"))
    for name in ("test.png", "brokenimg.png"):
        data[f"tests/files/{name}"] = (replay.ROOT / "images/fixtures/files" / name).read_bytes()
    with archive.open("rb") as stream:
        replay._verify(stream, spec["size"], spec["hash"].removeprefix("sha256:"))
        with tarfile.open(fileobj=stream, mode="r:gz") as source:
            for name, value in data.items():
                member = source.getmember(f'django-{django["version"]}/{name}')
                if not member.isfile() or member.size != len(value):
                    raise ValueError(f"Unexpected member type or size for {name}")
                with source.extractfile(member) as fixture:
                    if value != fixture.read():
                        raise ValueError(f"Fixture differs from Django source for {name}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of the exact locked Django sdist")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="browser-fixtures-") as directory:
        data = verify(args.archive, Path(directory))
    for name in sorted(data):
        print(hashlib.sha256(data[name]).hexdigest(), name)
    print(f"Verified {len(data)} browser fixtures against the locked Django sdist.")


if __name__ == "__main__":
    main()
