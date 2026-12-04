# Test and measure bake startup

Status: needs-triage

Found on 2026-12-04 while changing the script environment check (f6c5721) and adding the re-sync after a failed run. Startup and reinvocation are hard to catch in tests, and bake feels slow to start, so a later performance pass needs a reliable way to test and measure it first.

## Why it slips through today

- Unit tests mock what matters: `find_python_path`, `_can_import` and `subprocess.run`. A real slowdown or a real break cannot show.
- Integration tests check that startup works, not what it costs, and each builds its own uv environment (10 to 25s), so there are few of them.
- Wall time is too noisy to assert on: `bake hello` ranged from 1.1s to 3.4s locally under load.
- The interesting environment states (gutted, a missing dependency) take hand setup; both were checked with throwaway tests.

## The idea, in order

1. **Startup trace.** An internal `_BAKE_STARTUP_TRACE=1` that records each startup phase and every subprocess bake starts before the task (probes, uv calls, the switch). The counts are deterministic, so tests can assert on them, for example "a healthy inline bakefile starts N subprocesses before the switch, and the env check does not import bake".
2. **Baseline report.** Where startup time goes today, per scenario (Python import, probes, uv, the switch, loading the bakefile), to choose what to optimise.
3. **Scenario matrix** as integration tests under `tests/integration/startup/`, run in CI by the existing `test-integration` job (Ubuntu, Windows, macOS). Each cell asserts the outcome and the trace counts, never wall time. Build each environment kind once per module to keep it to about 2 to 4 minutes per OS.
    - Bakefile: inline, project-level, global (`-g`), none.
    - Environment: fresh, healthy, gutted, missing a dependency, stale lock.
    - Entry: `bake`, `bakefile`, a nested bake (foreach, post-update).
4. **Benchmark command**, local only (for example `bake bench-startup`): runs a scenario N times, alternating two builds, and reports median and spread per phase, with an optional `python -X importtime` profile.
5. **Skill** (`startup-testing`): when to use it (changes to `bake/cli/common/reinvocation.py`, `bake/manage/find_python.py`, the CLI entry or import paths), which scenarios to run, how to compare benchmarks, and the safety rules (an isolated uv cache, never the developer's real environments).

## Open

- No performance target yet: the trace and baseline report are meant to find it.
- Write a spec with tickets under `.tracker/` before building.
