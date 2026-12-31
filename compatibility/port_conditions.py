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


print("namespace briar\n\n// Generated from Django 5.2.20 conditional_processing/tests.py. See compatibility/LICENSE.Django.")
for test in unittest.defaultTestLoader.loadTestsFromTestCase(suite.ConditionalGet):
    lines = []
    with patch.object(Client, "request", trace):
        result = unittest.TestResult()
        unittest.TestSuite([test]).run(result)
    if not result.wasSuccessful() or result.skipped or not lines:
        raise ValueError((test.id(), result.errors, result.failures))
    print(f'\ntest "django {test.id()}" {{')
    print("\n".join(lines))
    print("}")
