# Why five Django tests always skip

The [Django register](../compatibility/audits/remaining-review.csv) has five methods with an unconditional skip decorator and an empty body. The [source checks](../scripts/check_remaining.py) verify the decorator, reason and empty body against the locked archive. The [replay](../scripts/replay_unconditional.py) requires exactly five matching runtime and defining method identities and exactly one expected skip reason per identity. It rejects a change to a pass or an expected failure. None of the five counts as an executed Django assertion.

The [Blood controls](../applicability/unconditional_tests.blood) exercise the surrounding behavior. Each checks both normal and debug skip handling. The fixture control observes that a skipped invocation reaches none of its hooks, then clears the skip and requires preparation, execution and cleanup in order. Django wraps the skipped sentinel with a zero-query assertion. The Blood control checks hook order and supplies no independent measurement of SQL query count.

For the four signed-cookie overrides the replay exercises each backend's synchronous and asynchronous paths. The controls verify that loading an empty cookie requires no external session row, that a saved cookie round-trips, and that deletion clears the current session. A second client holding a copy can still read it while it remains valid. Applications requiring immediate revocation across clients need server-side revocation or a server-backed session strategy.

Run with Python 3.12, the pinned Blood toolchain and a fresh report directory.

~~~sh
uv run --project compatibility --locked python -B scripts/replay_unconditional.py \
    --archive "$DJANGO_ARCHIVE" --reports /tmp/briar-skips
~~~

Inspect `results.csv`, `reasons.json`, `release.json`, `asan.json` and `observations.json`. The two native builds require exact names, no cached results and five completed controls each. A new upstream implementation needs a fresh review before it can receive method credit.
