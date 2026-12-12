# `test` becomes a stepped command

Status: needs-triage

Split out of the build-deploy adoption spec in the grilling of 2026-12-12: nothing about `test`'s shape was decided, and the publishing fix should not wait for it.

## What ships today

- `test` is a plain `@command` on the base (`src/bakelib/spaces/base/_core.py`), with `test-integration` and `test-all` beside it. The Python Space adds `--durations`; the Node Space overrides it.
- zerv's `test` (`scripts/mixins/testing.py`) is rust, then python (with `maturin develop`), then js (with `cargo build`); CI runs them as separate jobs.
- portfolio's `test` is three gates; its `verify` and `perf` start with `self.build()`, a preview server, then checks. resume-as-code's `test` is `build()` then coverage.

## Open

- Do durations map onto tiers (`fast`/`slow`), onto a phase, or onto selection (`--include`/`--exclude`)?
- Where do coverage and markers sit: phases of a stepped `test`, options of a plain one, or selection?
- Does a Space add steps through `_get_test_steps` the way `lint` and `setup-dev` do? zerv's per-language `test` is the real case.
- What happens to `test-integration` and `test-all`?
- Does `bd`'s rule say anything about it (a `bdt` join, or nothing)?
