# Isolated worker runtime experiment

The [upstream Blood 0.0.26 runtime](https://github.com/anomalyco/blood/blob/5e39bf1df33b6f948a10ad29dc8060682bf0233d/std/rt/sync.blood#L3928-L3936)
allocates one telemetry snapshot for the pool's rescue thread. The live
pool can remain active until process exit. See the [standalone
investigation](worker-pool.md) for the observed stacks and limits on
attribution to Briar's original cache failure.

The [experimental patch](../scripts/blood-0.0.26-rescue.patch) moves that
scratch object into an unused 128-byte line of the pool's existing
49,152-byte page. The line begins at offset 47,360, immediately after
the off-pool active counter. Only the rescue thread reads and writes
the snapshot. Other workers continue to use the published address as
an availability indicator. The normal and trap cleanup paths clear that
indicator. Page ownership eliminates the separate allocation and its
dependency on a worker shutdown hook.

The patch keeps the scheduler, blocking paths and telemetry sampling.
It checks available size and alignment before publishing the address.
The runtime regression test covers two uses of the same page, checks
the neighboring data and clears the address twice. The upstream code
is under [Blood's MIT license](../notices/blood/LICENSE).

## Results

The [run record](worker-pool-experiment.json) covers the same two-job exit probe on the stock and experimental libraries.

| Runtime | Threaded exits | Deterministic exits |
| --- | ---: | ---: |
| Stock | 11,985 clean, 15 direct leaks of 112 bytes | 12,000 clean |
| Experimental | 12,000 clean | 12,000 clean |

The page alignment and reuse regression passed under ASan. All 22 application cache tests passed uncached under each of ASan, UBSan and TSan with both libraries. The small application run alone would have missed the intermittent problem in the stock runtime.

The first experimental build and the independent rebuild both produced the same SHA-256 for the sealed standard library. The committed patch omits the space on three blank context lines. The two patch digests differ. Both patched source files and the compiled library match byte for byte.

## Reproduce

Use the Linux x86-64 Blood 0.0.26 build reporting compiler 9278c48e,
Python 3.12, Git, Clang and GNU binutils. Run from a clean Briar checkout.
Keep the work directory outside the checkout. The build helper downloads
the exact 0.0.26 source archive and checks its SHA-256 digest. The
optional `--archive` flag accepts an already downloaded copy. It builds
only the standard library with the installed compiler. It leaves the
installed toolchain and default library untouched.

```sh
work=$(mktemp -d)
export BLOOD_JOBS=2 BLOOD_THREADS=2 BLOOD_NO_VERDICT_CACHE=1
python3 scripts/build_worker_std.py "$work/candidate"
```

Run the stock toolchain as a separate negative control. A leak makes this
command fail. Preserve its exit status and logs.

```sh
env -u BLOOD_STD_STORE BLOOD_CACHE_DIR="$work/control-cache" \
    python3 scripts/check_blood_pool.py "$work/control" --attempts 12000 --jobs 2
```

Then run the identical probe with the experiment's standard library.

```sh
BLOOD_STD_STORE="$work/candidate/std-store" BLOOD_CACHE_DIR="$work/candidate/cache" \
    python3 scripts/check_blood_pool.py "$work/treatment" --attempts 12000 --jobs 2
```

Each report directory contains one row per fresh process in
`attempts.csv`, both binaries, a summary and logs for failing processes.
The build receipt in `candidate/build.json` identifies the inputs.
`candidate/mounted-source.txt` shows which rescue loop the compiler
loaded from an independent package.

To repeat the application checks, use a temporary copy of the framework. For the stock comparison omit the `BLOOD_STD_STORE` export and choose another private build cache.

```sh
(
  export BLOOD_STD_STORE="$work/candidate/std-store" BLOOD_CACHE_DIR="$work/application-cache"
  cp -a framework "$work/application"
  cd "$work/application" || exit 1
  blood pkg fetch || exit 1
  for mode in asan ubsan tsan
  do
    ASAN_OPTIONS=allow_addr2line=1 blood test --frozen --engine native --"$mode" \
      cache_wave_async_tests.blood --json > "$work/cache-$mode.json" || exit 1
  done
)
```

## Scope

This is a local runtime change. Standard Briar builds continue to use
the installed upstream library. The experiment alone cannot establish
the allocation identity in the original unsymbolized cache-test failure,
prove absence of other leaks, establish performance under sustained load
or certify other compiler versions and targets.
