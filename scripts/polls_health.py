"""Observe Polls liveness and readiness on loopback. Write state changes as JSON lines."""
import argparse
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
import json
import math
import time


def request(port, name, timeout):
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", f"/health/{name}/", headers={"Connection": "close"})
        reply = conn.getresponse()
        valid = (reply.getheader("Cache-Control") == "no-store"
                 and reply.getheader("Set-Cookie") is None and not reply.read(1))
        return reply.status, valid
    except (OSError, HTTPException):
        return None, False
    finally:
        conn.close()


def observe(port, timeout=3.0):
    start = time.monotonic()
    live, live_valid = request(port, "live", timeout)
    ready = None
    if live is None:
        state = "unreachable"
    elif live != 200 or not live_valid:
        state = "unexpected_response"
    else:
        ready, valid = request(port, "ready", timeout)
        if ready is None:
            state = "unreachable"
        elif not valid or ready not in (200, 503):
            state = "unexpected_response"
        else:
            state = "ready" if ready == 200 else "not_ready"
    return dict(observed_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                port=port, state=state, live=live, ready=ready,
                elapsed_ms=round((time.monotonic() - start) * 1000, 3))


def transition(previous, observation):
    state = observation["state"]
    if state == previous:
        return None
    if state == "ready":
        event = "initial" if previous is None else "recovery"
    else:
        event = "alert"
    return dict(observation, event=event, previous=previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--timeout", type=float, default=3, help="Seconds per socket operation")
    parser.add_argument("--watch", action="store_true", help="Continue until interrupted")
    parser.add_argument("--interval", type=float, default=10, help="Pause between samples in watch mode")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a TCP port from 1 through 65535")
    if not all(math.isfinite(value) and value > 0 for value in (args.interval, args.timeout)):
        parser.error("Choose positive finite intervals and timeouts")
    previous = None
    while True:
        sample = observe(args.port, args.timeout)
        event = transition(previous, sample)
        if event is not None:
            print(json.dumps(event), flush=True)
        previous = sample["state"]
        if not args.watch:
            return 0 if previous == "ready" else 1
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
