"""Trace verified Django conditional_processing tests and emit native source."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import django
from django.conf import settings
from django.test import Client

sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "tests"))
settings.configure(SECRET_KEY="local-reference-only", ALLOWED_HOSTS=["testserver"],
                   ROOT_URLCONF="conditional_processing.urls", USE_TZ=False, TIME_ZONE="UTC")
django.setup()
from conditional_processing import tests as suite  # noqa: E402

if django.get_version() != "5.2.20":
    raise ValueError("Expected Django 5.2.20")

q = json.dumps
resources = {
    "/condition/": (suite.ETAG, suite.LAST_MODIFIED_STR),
    "/condition/no_etag/": ("", ""),
    "/condition/weak_etag/": (suite.WEAK_ETAG, ""),
    "/condition/unquoted_etag/": (suite.ETAG.strip('"'), ""),
}
for num in ("", "2"):
    resources[f"/condition/etag{num}/"] = (suite.ETAG, "")
    resources[f"/condition/last_modified{num}/"] = ("", suite.LAST_MODIFIED_STR)
original = Client.request


def trace(self, **kw):
    reply = original(self, **kw)
    meta = reply.wsgi_request.META
    tag, date = resources[meta["PATH_INFO"]]
    pairs.append((meta["PATH_INFO"], meta["REQUEST_METHOD"], reply))
    fields = {k[5:].lower(): v for k, v in meta.items() if k.startswith("HTTP_IF_")}
    params = ", ".join(f"{key}: {q(value)}" for key, value in fields.items())
    method = "." + meta["REQUEST_METHOD"].title()
    lines.append("    {")
    lines.append("        let c = Conditions { " + params + " }")
    lines.append(f"        let reply = c.precondition({method}, {q(tag)}, {q(date)})")
    lines.append(f"            ?? condition_headers(http.Response.ok({q(suite.FULL_RESPONSE)}), {method}, {q(tag)}, {q(date)})")
    lines.append(f"        assert reply.status == {reply.status_code}")
    if reply.status_code == 200:
        lines.append(f"        assert reply.body is .Text(s) && s == {q(reply.content.decode())}")
        for key in ["ETag", "Last-Modified"]:
            value = ".Some(" + q(reply[key]) + ")" if key in reply else ".None"
            lines.append(f'        assert reply.header("{key}") == {value}')
    else:
        if reply.content or reply.status_code not in (304, 412):
            raise ValueError("Unrepresented response")
        lines.append("        assert reply.body.len() == 0")
    lines.append("    }")
    return reply


def dispatched(calls):
    """Preserve the distinction between @condition and the two shortcuts."""
    paths = {path for path, _, _ in calls}
    if len(calls) != 2 or paths not in (
        {"/condition/etag/", "/condition/last_modified/"},
        {"/condition/etag2/", "/condition/last_modified2/"},
    ):
        return None
    source = []
    for path, method, reply in calls:
        meta = reply.wsgi_request.META
        fields = [(k[5:].replace("_", "-").title(), v) for k, v in meta.items()
                  if k.startswith("HTTP_IF_")]
        if method != "GET" or len(fields) != 1:
            raise ValueError(f"Unrepresented request for {path}")
        key, value = fields[0]
        header = f"    let header = {q(key + ': ' + value)}"
        if not source:
            source.append(header)
        elif header != source[0]:
            raise ValueError("The pair no longer shares a request header")
        tag = "/etag" in path
        hook = "conditional_tag" if tag else "conditional_modified"
        if path.endswith("2/"):
            factory = "etag" if tag else "last_modified"
            handler = f"ConditionalHandler.{factory}(conditional_full,{hook})"
        else:
            field = "etag_func" if tag else "modified_func"
            handler = f"ConditionalHandler {{ view: conditional_full,{field}: .Some({hook}) }}"
        source += [
            "    {",
            f"        let view = {handler}",
            f"        let req = conditional_request({q(path)},header)",
            "        let reply = view.dispatch(req)",
            f"        assert reply.status == {reply.status_code}",
        ]
        if reply.status_code == 200:
            check = "ETag" if tag else "Last-Modified"
            if reply[check] != resources[path][0 if tag else 1]:
                raise ValueError(f"Unexpected {check} response for {path}")
            source.append(f"        assert reply.body is .Text(s) && s == {q(reply.content.decode())}")
            source.append(f'        assert reply.header("{check}") == .Some({hook}(req))')
        elif reply.status_code == 304:
            source.append("        assert reply.body.len() == 0")
        elif reply.status_code != 412:
            raise ValueError(f"Unexpected status for {path}")
        source.append("    }")
    return source


print("namespace briar\n\n// Generated from Django 5.2.20 conditional_processing/tests.py. See compatibility/LICENSE.Django.")
for test in unittest.defaultTestLoader.loadTestsFromTestCase(suite.ConditionalGet):
    pairs = []
    lines = []
    with patch.object(Client, "request", trace):
        result = unittest.TestResult()
        unittest.TestSuite([test]).run(result)
    if not result.wasSuccessful() or result.skipped or not lines:
        raise ValueError((test.id(), result.errors, result.failures))
    print(f'\ntest "django {test.id()}" {{')
    print("\n".join(dispatched(pairs) or lines))
    print("}")

print()
for name, kind, value in (
    ("full", "http.Response", f"http.Response.ok({q(suite.FULL_RESPONSE)})"),
    ("modified", "str", q(suite.LAST_MODIFIED_STR)),
    ("tag", "str", q(suite.ETAG)),
):
    print(f"priv fn conditional_{name}(_req: WebRequest) -> {kind} {{ {value} }}")
print(r'''
priv fn conditional_request(path: str,header: str) -> WebRequest {
    let req = generic_request(.Get,path)
    req.raw_headers = std.bytes.of_str("$header\r\n")
    req
}''')
