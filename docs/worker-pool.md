# Threaded pool leaves a 112-byte telemetry allocation at process exit

See the [isolated runtime patch and paired 12,000-exit checks](worker-pool-experiment.md). The default toolchain remains unchanged.

## Reproduction on a standalone executable

On Linux x86-64 (kernel 6.18.58.1-microsoft-standard-WSL2, Ubuntu Clang
18.1.3, Blood 0.0.26 build 9278c48e), the threaded scheduler produced
8 leak reports in 12,000 fresh processes. All 12,000 inline controls passed.
The same Blood code ran in both schedulers. It forks and joins three
integer calculations and returns a nonzero value for a wrong answer.
The executable uses only the standard library.

From the Briar checkout, use a fresh output directory.

```sh
python3 scripts/check_blood_pool.py /tmp/briar-worker-repro --jobs 4 --attempts 12000
```

The command exits unsuccessfully if **any** process fails. In this run,
the failing zero-based attempts were 388, 2429, 2451, 4051, 4078, 8878,
9030 and 11902. Each exited with status 23 and one direct leak of 112
bytes. The binary contained symbols from `blood build --asan --symbols`.
All eight resolved stacks include the same allocation path.

```text
___interceptor_malloc
std.rt.pool_rescue_loop [closure]      std/rt/buf.blood:97
  inlined by std.rt.pool_rescue_loop  std/rt/sync.blood:3931
blood_rt_run_job
std.rt.rt_try_run                     std/rt/sync.blood:1460
std.rt.pool_rescue_loop               std/rt/sync.blood:3930
blood_rt_run_job
std.rt.rt_try_run                     std/rt/sync.blood:1460
std.rt.pool_rescue_main               std/rt/sync.blood:4391
std.rt.pool_thread_entry              std/rt/sync.blood:6784
blood_rt_pool_entry                   std/rt/sync.blood:6778
```

To inspect ownership with the same compiler, change to the generated
`pool` directory and run the following.

```sh
blood show std.rt.pool_rescue_loop std.rt.pool_rescue_main std.rt.pool_rescue_free_snap
blood show std.rt.pool_page std.rt.POOL_PAGE_BYTES std.rt.POOL_RESCUE_SNAP_OFF
blood show --callers std.rt.pool_rescue_stop
blood show --callers std.rt.pool_rescue_free_snap
blood show std.rt.pool_rescue_budget_has_room std.rt.pool_cap_for_budget
```

## Source observations and limits

The rescue thread allocates one `TelemetrySnapshot` and stores its address
at offset 38032 on a memory-mapped pool page. The only direct caller of
`pool_rescue_free_snap` is `pool_rescue_main`. It frees the snapshot on
the trap path or after the rescue loop returns. The test-only function
`pool_rescue_stop` has no callers in the standalone package. Its
documentation says the rescue thread remains active for the lifetime of
a live pool.

A plausible explanation is that the process exits while the rescue
thread still owns its snapshot. The visibility of this pointer to
LeakSanitizer may depend on the exact thread state during its root scan.
The stack establishes where the object was allocated. It does not show
the exact scheduling interleaving, prove a per-request leak or identify
the original unsymbolized cache-test allocation.

An extra diagnostic run added a short sleep after the last join in
the standalone pool executable. Both 100 microseconds and 500 microseconds
still produced reports from this stack. The original gate stayed unchanged.
Waiting for an arbitrary duration lacks a synchronization guarantee.
The public task API provides no rescue-thread shutdown barrier in this
version. Switching schedulers or constraining OS thread limits would
change the behavior under test.

## Suggested runtime investigation

Consider reserving aligned storage for the snapshot within the existing
pool page. Verify offsets and layout assertions on every target. Keep the
published snapshot address and zero sentinel for the width probe. On
trap and shutdown clear the published address without freeing page-owned
storage. Another option is a coordinated runtime shutdown that waits for
the rescue thread after all workers are quiescent. Exercise normal
returns, rescue-loop traps, narrow thread budgets, quota changes and
multiple concurrent workers. Re-run both schedulers with leak detection
enabled. Neither design has been verified here.
