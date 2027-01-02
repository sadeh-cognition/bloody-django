"""GDB Python observer for a local, symbolized Blood process launched by the tests.

Each snapshot is published synchronously while that thread is stopped. Keep
the oldest harness frames out of the report. Leave assertion filtering and
callback dispatch to Blood.
"""
import json
import os
from pathlib import Path

import gdb


def self_type(frame):
    try:
        value = frame.read_var("self")
    except ValueError:
        return ""
    if value.is_optimized_out:
        raise RuntimeError("The live receiver was optimized out")
    value.fetch_lazy()
    if not value.type.sizeof or not value.address:
        raise RuntimeError("No accessible receiver in this frame")
    return value.type.tag or value.type.name or str(value.type)


def capture(frame):
    rows = []
    while frame is not None:
        site = frame.find_sal()
        if not site.symtab:
            break
        filename = Path(site.symtab.filename).name
        if filename == "trace_entry.blood":
            break
        name = frame.name()
        if not name or not site.line:
            raise RuntimeError("Missing symbol or source line")
        rows.append([name, filename, str(site.line), self_type(frame)])
        frame = frame.older()
    if not rows:
        raise RuntimeError("No caller frames")
    return rows


class Snapshot(gdb.Breakpoint):
    events = []

    def stop(self):
        try:
            rows = capture(gdb.newest_frame().older())
            self.events.append(rows)
            Path("event.json").write_text(json.dumps(rows), encoding="utf-8")
        except Exception as error:
            gdb.write("Unable to capture native trace: %s\n" % error, gdb.STDERR)
            return True
        return False


gdb.execute("set pagination off")
gdb.execute("set startup-with-shell off")
gdb.execute("set disable-randomization off")
hook = Snapshot("briar.native_trace_point")
finish = gdb.Breakpoint("trace_entry.publish")
gdb.execute("run")
if not hook.events or finish.hit_count != 1:
    raise RuntimeError("Trace program did not reach publication")
# Let the inferior perform its normal shutdown without a debugger.
# LeakSanitizer requires an untraced process at exit. Keep all checks on
# and propagate the real process exit status, including sanitizer failures.
pid = gdb.selected_inferior().pid
gdb.execute("detach")
if os.waitpid(pid, 0) != (pid, 0):
    raise RuntimeError("Trace child failed or produced no events")
Path("raw.json").write_text(json.dumps(hook.events, indent=2) + "\n", encoding="utf-8")
