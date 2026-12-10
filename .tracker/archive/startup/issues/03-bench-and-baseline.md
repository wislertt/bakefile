# 03: `bake bench-startup`, baseline report, target-Python cache PoC

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 2, "Benchmark task and baseline".

## What to build

A dev task in this repo's `bakefile.py` (not shipped), `bake bench-startup`, grown from the PoC benchmark in [../poc/](../poc/). It runs a scenario N times, interleaving two builds (an installed release against the checkout, or two git refs), and reports median, p10 and p90 overall and per phase from the trace timestamps. An option runs one round under `-X importtime` for viewing in tuna. Not hyperfine (it cannot interleave).

With it, write the baseline report in this folder: where startup time goes today per scenario (inline, project-level, global, `bake --help`, a bakelib `bakefile.py`, and each `bakefile` command), so tickets 10 to 12 pick their cuts from data.

Also the target-Python cache PoC: a variant that skips `uv python find` using a cached path, measured on top of the PoC launcher, with the saving recorded in the report. Building the cache is out of scope.

## Acceptance criteria

- [x] `bake bench-startup --help` documents scenario, rounds, the two builds and the importtime option.
- [x] Rounds interleave the two builds; output shows median, p10, p90 per phase.
- [x] The baseline report exists, covers every scenario above, and names the top costs per scenario.
- [x] The report states what the target-Python cache would save and a recommendation.
- [x] No test asserts on its output.

## Comments

- Task: `bake bench-startup` in `bakefile.py`; code in `scripts/bench_startup/` (`analysis.py` pure helpers with unit tests in `tests/unit/scripts/test_bench_startup.py`, `scenarios.py`, `runner.py`). It reuses `run_traced` from `tests/utils/startup_trace.py`, so the command puts the repo root on `sys.path` and imports the runner lazily (keeps pytest out of the `bakefile.py` load).
- Builds: `checkout`, `release[:<version>]` (PyPI), `ref:<git-ref>` (`git archive` into the temp folder). Each build gets its own tool venv and its own fixtures (inline, project, bakelib, Global, init, add-inline, venv) under `$TMPDIR/bake-bench-startup`, so the re-invoked process also runs that build's code. Rounds interleave and flip order every other round. A phase is named after the trace event that opens it; builds without the trace (any release before it) show only `total` and `start`.
- `--importtime DIR` writes one `-X importtime` file per process (split on the header each process prints). `--cache-poc` compares the checkout's `bake` with `poc/launcher.py` with and without `POC_CACHE`.
- Report: [../research/baseline.md](../research/baseline.md). Measured on a busy machine, so read it as shares. Cache recommendation: not worth building now (uv find is about 20ms).
- Tickets 10 to 13 rerun it with `-a ref:startup -b checkout` (or `-a release`) for before and after.
