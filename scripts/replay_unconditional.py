"""Verify empty upstream skips and run the matching lifecycle controls in Blood."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile

import check_remaining
import replay_skips

COMPAT = check_remaining.COMPAT
sys.path.insert(0, str(COMPAT))
import optional_ports as opt

ROOT = COMPAT.parent
REPORT = ROOT / "applicability/observations.json"


def originals():
    return {name: row["evidence"] for name, row in
            check_remaining.keyed(COMPAT / "audits/remaining-review.csv").items()
            if check_remaining.reason(row) == "unconditional skip"}


def reconcile(labels, results, reasons):
    observed = replay_skips.reconcile({name: name for name in labels}, results, reasons)
    if len(labels) != 5 or observed != {name: ("skipped", [reason]) for name, reason in labels.items()}:
        raise ValueError("Missing or changed unconditional skips")


def cookie_reference():
    from django.conf import settings
    settings.configure(SECRET_KEY="applicability example", USE_TZ=True)
    from django.contrib.sessions.backends.signed_cookies import SessionStore

    store = SessionStore()
    if store.load() or store.exists():
        raise ValueError("Unexpected empty signed-cookie session")
    store["key"] = 7
    store.save()
    cookie = store.session_key
    other = SessionStore(cookie)
    if not cookie or other.load() != {"key": 7} or other.exists(cookie):
        raise ValueError("Signed-cookie session contract changed")
    other.delete()
    if other.get("key") is not None or SessionStore(cookie).get("key") != 7:
        raise ValueError("Unexpected signed-cookie deletion semantics")

    async def parallel_api():
        store = SessionStore()
        if await store.aload() or await store.aexists():
            raise ValueError("Unexpected empty asynchronous cookie session")
        await store.aset("key", 9)
        await store.asave()
        cookie = store.session_key
        other = SessionStore(cookie)
        if not cookie or await other.aload() != {"key": 9} or await other.aexists(cookie):
            raise ValueError("Asynchronous signed-cookie session contract changed")
        await other.adelete()
        if await other.aget("key") is not None or await SessionStore(cookie).aget("key") != 9:
            raise ValueError("Unexpected asynchronous signed-cookie deletion semantics")

    asyncio.run(parallel_api())


def summary():
    digest = hashlib.sha256(opt.ports.evidence_hash().encode())
    for path in (Path(__file__), ROOT / "applicability/unconditional_tests.blood",
                 ROOT / "scripts/replay_skips.py", ROOT / "scripts/replay_settings.py",
                 ROOT / "scripts/check_remaining.py", COMPAT / "uv.lock", COMPAT / "runtime_sqlite.py",
                 COMPAT / "optional_ports.py", COMPAT / "port_status.py"):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    labels = originals()
    return dict(django="5.2.20", source_sha256=digest.hexdigest(), skipped=labels,
                native_controls=sorted("briar.applicability " + name for name in labels),
                modes=list(opt.ports.PRIMARY), parity_credit=0)


def replay(archive, reports):
    check_remaining.verify(archive)
    before = summary()
    reports.mkdir()
    with tempfile.TemporaryDirectory(prefix="briar-skips-") as work:
        work = Path(work)
        labels = before["skipped"]
        results, reasons = replay_skips.run(archive, work, sorted(labels))
        reconcile(labels, results, reasons)
        for name in ("results.csv", "reasons.json"):
            (reports / name).write_bytes((work / name).read_bytes())
        cookie_reference()
        native = work / "native"
        opt.prepare("applicability", native)
        env = {**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"}
        for flags in (["pkg", "fetch"], ["check", "--frozen"], ["lint", "--frozen"]):
            subprocess.run(["blood", *flags], cwd=native, env=env, check=True)
        for mode in before["modes"]:
            with (reports / (mode + ".json")).open("xb") as stream:
                subprocess.run(["blood", "test", "--frozen", "--engine", "native", "--" + mode, "--json"],
                               stdout=stream, cwd=native, env=env, check=True)
    opt.verify_native(reports, before["native_controls"])
    if before != summary():
        raise ValueError("Inputs changed during verification")
    (reports / REPORT.name).write_text(json.dumps(before, indent=2, sort_keys=True) + "\n")
    print("Five original skips with exact reasons. Five native controls in both modes. Zero parity credit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    args = parser.parse_args()
    replay(args.archive.resolve(), args.reports.resolve())
