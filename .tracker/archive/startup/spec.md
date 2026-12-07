# Faster, tested startup for the `bake` and `bakefile` CLIs

Status: ready-for-agent

Evidence and background: [notes.md](notes.md) (where startup time goes, options, PoC numbers, compatibility analysis), [research/performance-testing-in-other-tools.md](research/performance-testing-in-other-tools.md) (mise, uv, ruff, ty, CPython, typer, matplotlib, pandas, CodSpeed), [poc/](poc/) (Python and Rust launcher PoCs, interleaved benchmark). Decided in a grilling session on 2026-12-06.

## Problem Statement

`bake` feels slow to start. A run that needs re-invocation pays for two Python processes, and the first process imports all of `bake` (pydantic_settings, typer, rich, loguru, every CLI module) only to decide which target Python to use, then the re-invoked process imports it all again. `bake --help` in this repo took about 1.0s quiet and 1.8s under load, of which about 0.4 to 0.6s is the first process. The re-invoked process also pays for bakelib modules no task uses (keyring about 130ms, pathspec about 70ms). Most `bakefile` commands (`which`, `lint`, `uv`, `venv`, `init`, `add-inline`) never re-invoke, yet each imports all of `bake` before doing a small job.

Startup is also where bugs hide. Unit tests mock `uv python find`, the import probes and `subprocess.run`, so neither a real slowdown nor a real break can show. Integration tests check that startup works, not what it costs, and drive bake through `python -m bake.cli.bake` with `-vvv` logs, which is not how users start it. Wall time is too noisy to assert on (1.1 to 3.4s for the same `bake hello`). A change that loads a heavy module eagerly, picks the wrong `bakefile.py`, loses a warning, or breaks an old/new version pair can ship unnoticed.

## Solution

Make both CLIs start faster without changing what they do, and guard startup with tests that never flake.

- A stdlib-only launcher becomes the entry point of `bake`, `bakefile` and `bf`. It finds the `bakefile.py`, chooses the target Python and either hands over to a re-invoked process or runs bake in-process, importing `bake` only when it must.
- bakelib and `bake` import their heavy, rarely used dependencies lazily, and each `bakefile` command imports only what it uses.
- A startup trace records phases, subprocesses and loaded modules. Tests assert on those deterministic facts (modules loaded, processes started, exit code, output), never on wall time, following what CPython, typer, matplotlib, pandas and mise do. Wall time is printed by a local benchmark task for before/after comparisons.
- A new CI job runs the real commands across environment states, entry points and old/new version pairs.

Users see the same commands, options, output and exit codes, only sooner. The change ships as `fix`/`test`/`perf` commits, not a breaking release.

## User Stories

1. As a bake user, I want `bake <command>` to start noticeably faster, so that running small tasks does not feel sluggish.
2. As a bake user, I want `bake --help` to start faster, so that discovering commands is quick.
3. As a bakefile user, I want `bakefile which`, `bakefile lint`, `bakefile uv`, `bakefile venv`, `bakefile init` and `bakefile add-inline` to start faster, so that managing my `bakefile.py` is quick.
4. As a bakefile user, I want `bakefile env` and `bakefile export` to skip the wasted first-process import, so that they gain the same speed-up as `bake`.
5. As a `bf` user, I want `bf` to behave exactly like `bakefile`, so that the short alias stays a true alias.
6. As a bake user, I want every option, command name and exit code to stay the same, so that my scripts and habits keep working.
7. As a bake user, I want `-C path`, `-C=path`, `--chdir`, `-g`, `--file-name` and `--book-name` to resolve the same `bakefile.py` as before, so that the launcher never runs commands from the wrong file.
8. As a bake user, I want options the launcher does not recognise to still work, so that rare or new options are never broken by the fast path.
9. As a bake user on Windows, I want argument expansion to work as before, so that globs and quoting behave the same.
10. As a bake user, I want `Using: <path>` from `bakefile env` and `bakefile export` printed exactly once, so that output is neither lost nor doubled.
11. As a bake user, I want the many-script-envs warning printed exactly once when it applies, so that I still learn about piled-up environments.
12. As a bake user, I want `-vv` and `-vvv` debug logs to stay complete, so that I can still diagnose startup.
13. As a bake user, I want the broken-environment and re-sync messages unchanged, so that I know what bake did to heal my environment.
14. As a bake user with a gutted script environment, I want bake to re-sync and retry once as today, so that a broken cache does not block me.
15. As a bake user with a script environment missing a dependency, I want the same self-heal, so that a half-installed environment fixes itself.
16. As a bake user, I want Ctrl+C to exit with code 130 as before, so that shells and CI read the interrupt correctly.
17. As a bake user, I want a task's exit code passed through unchanged, so that CI fails when the task fails.
18. As a bake user running `bake` from inside my project venv (`uv run bake`, `.venv/bin/bake`), I want bake to run in one process, so that I do not pay for re-invocation I do not need.
19. As a bake user, I want bake not to run `uv python find` twice when no re-invocation is needed, so that the single-process path is as fast as possible.
20. As a bake user whose task starts a nested `bake` (foreach, post-update, a shell script), I want the nested `bake` to detect its own target Python and print its own `Using:`, so that it runs the right `bakefile.py` in the right environment.
21. As a bake user with a global `bake` newer than the bakefile pinned in my script environment, I want re-invocation to work, so that upgrading the global tool never breaks a repo.
22. As a bake user with a global `bake` older than the bakefile pinned in my script environment, I want re-invocation to work, so that a repo can upgrade before I upgrade my global tool.
23. As a bake user who installed bakefile with pipx, mise or `uv tool`, I want the upgrade to keep `bake`, `bakefile` and `bf` working, so that I need no manual step.
24. As a bake user, I want `from bake import ...` and `python -m bake.cli.bake` to keep working, so that code and scripts that use them do not break.
25. As a bake user with a global `bakefile.py`, I want `bake -g` to start as fast and behave as before, so that global commands stay convenient.
26. As a bake user with a Bakefile-level `bakefile.py`, I want startup to stay correct when the PEP 723 header changes, so that a stale environment is still detected.
27. As a bake user with a Project-level `bakefile.py` and a stale `uv.lock`, I want startup to behave as before, so that a lock drift is handled the same way.
28. As a bake user with no `bakefile.py`, I want the same messages and exit codes as before, so that I know what to do.
29. As a downstream repo maintainer whose `bakefile.py` uses bakelib, I want bakelib not to import keyring, pathspec, tenacity or zerv until a task needs them, so that every command starts faster.
30. As a downstream repo maintainer, I want bakelib's public names to stay importable from the same places, so that my `bakefile.py` needs no change.
31. As a downstream repo maintainer, I want a missing optional dependency to fail when the task that needs it runs, with the same error as before, so that lazy imports do not hide problems.
32. As a bakefile maintainer, I want a test that fails when the launcher loads any non-stdlib module, so that the launcher stays thin.
33. As a bakefile maintainer, I want a test that fails when `bake --help` with a bakelib `bakefile.py` loads keyring, pathspec, tenacity or zerv, so that bakelib lazy imports cannot slip back.
34. As a bakefile maintainer, I want a test that fails when `bake` loads `rich.traceback` or sets up loguru before it is needed, so that the `bake` deferrals cannot slip back.
35. As a bakefile maintainer, I want a test per `bakefile` command that fails when it loads modules it does not need (starting with pydantic_settings for `bakefile which` and `bakefile --help`), so that each command's budget is pinned.
36. As a bakefile maintainer, I want these import-budget tests to run on every Python and OS in the unit suite, so that a regression fails fast and everywhere.
37. As a bakefile maintainer, I want the import budgets to come from real runs of the installed commands, so that they reflect what users load, not what an isolated import loads.
38. As a bakefile maintainer, I want blocklists for `bake` and `bakelib` rather than allowlists, so that the tests do not churn on every dependency update.
39. As a bakefile maintainer, I want every blocklist entry added in the same commit as the change that makes it pass, so that the test history matches the code history.
40. As a bakefile maintainer, I want a startup trace that records phases, every subprocess started before the command runs, the interpreter that ran the command, the resolved `bakefile.py`, and the modules loaded at handover and at command start, so that tests can assert on deterministic facts.
41. As a bakefile maintainer, I want the startup trace to be internal and off by default, so that users pay nothing for it and it can change freely.
42. As a bakefile maintainer, I want tests that assert subprocess counts before the command runs per scenario, so that an extra probe or uv call fails a test.
43. As a bakefile maintainer, I want end-to-end startup tests that run the real `bake`, `bakefile` and `bf` wrappers in an isolated uv cache, so that they never touch my real environments.
44. As a bakefile maintainer, I want the end-to-end tests to cover inline, project-level, global and missing `bakefile.py`, so that every kind of bakefile starts correctly.
45. As a bakefile maintainer, I want them to cover fresh, healthy, gutted, missing-dependency and stale-lock environments, so that every environment state starts correctly.
46. As a bakefile maintainer, I want them to cover `bake`, `bakefile` and nested `bake` entries, so that every way in is tested.
47. As a bakefile maintainer, I want old/new version pairs tested both ways against the last PyPI release, so that a compatibility break fails CI before it ships.
48. As a bakefile maintainer, I want the end-to-end tests to assert outcome, output and trace counts but never wall time, so that they never flake on a loaded runner.
49. As a bakefile maintainer, I want the end-to-end tests in their own concurrent `test-startup` CI job, so that they do not lengthen the critical path and show as their own check.
50. As a bakefile maintainer, I want the full matrix on Ubuntu and a smaller set on macOS and Windows, so that CI minutes stay reasonable while each OS is still covered.
51. As a bakefile maintainer, I want each environment kind built once per test module and cells run in parallel with their own temp dir and uv cache, so that the job stays within a few minutes per OS.
52. As a bakefile maintainer, I want a parity test that runs a fixed list of argument cases through the launcher's parser and bake's typer parse, so that the two can never disagree on chdir, file name, book or `-g` on the fast path.
53. As a bakefile maintainer, I want the parity test to also check which cases take the fallback, so that the fast path's boundary is pinned.
54. As a bakefile maintainer, I want a local `bake bench-startup` task that runs a scenario N times alternating two builds and reports median, p10 and p90 per phase, so that I can measure each optimisation before and after under the same load.
55. As a bakefile maintainer, I want `bake bench-startup` to optionally capture `-X importtime`, so that I can see which import costs what.
56. As a bakefile maintainer, I want a baseline report of where startup time goes per scenario before any optimisation, so that I choose targets from data.
57. As a bakefile maintainer, I want a measured answer on caching the target Python, so that I know whether it is worth the stale-path risk.
58. As a bakefile maintainer, I want the stdlib-only resolution code (finding `bakefile.py`, parsing PEP 723 headers, choosing the target Python) in one place shared by the launcher and `bake`, so that there are never two copies to drift apart.
59. As a bakefile maintainer, I want an ADR explaining why a module lives outside the `bake` package, so that nobody moves it back in and reintroduces the full import.
60. As a bakefile maintainer, I want the re-invoked process to remove `_BAKE_REINVOKED` from its environment after reading it, so that nested `bake` runs are not silently mis-detected.
61. As a bakefile maintainer, I want each phase as its own commit in one PR, so that the work lands together but is reviewable step by step.
62. As a bakefile maintainer, I want the decision to keep `Bakebook` on pydantic-settings `BaseSettings` recorded ([ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md)), so that nobody reopens it expecting a large saving.

## Implementation Decisions

### Vocabulary

Uses the glossary terms **target Python**, **re-invocation** and **re-invoked process**. The process the user started is "the first process" (plain prose). Never "parent/child" (child names a subclass Space). "Launcher" names code, not a domain term.

### Phases (one PR, one commit per phase, in this order)

1. Fix the `_BAKE_REINVOKED` leak.
2. Startup trace, import-budget tests, `bake bench-startup`, baseline report, and the target-Python cache PoC result.
3. End-to-end startup tests and the `test-startup` CI job.
4. The launcher, with its ADR.
5. bakelib lazy imports.
6. `bake` deferrals and lazy imports for each `bakefile` command.

Tickets: [issues/](issues/), 01 to 13, each with its `Blocked by:` line; phases map to tickets as 1: 01, 2: 02 and 03, 3: 04 to 06, 4: 07 to 09, 5: 10, 6: 11 and 12, then 13 measures the result.

Tests and measurement come first, so they run against today's code and then prove each optimisation changed no behaviour. Dropping pydantic_settings from `Bakebook` is not pursued ([ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md)).

### `_BAKE_REINVOKED` leak (phase 1)

- The re-invoked process reads `_BAKE_REINVOKED` into settings as today, then removes it from its own `os.environ`, so task subprocesses (including a nested `bake`) do not inherit it.
- Compatible both ways: an old first process still sets it; an old re-invoked process just keeps leaking.

### Startup trace (phase 2)

- Enabled by the internal env var `_BAKE_STARTUP_TRACE=<file>`; undocumented, off by default, free when off.
- Appends JSON lines to the file from every process in the run (first process and re-invoked process), each line tagged with its process id and role.
- Records: named startup phases with timestamps; every subprocess started before the command runs (argv, purpose such as probe, uv call or re-invocation); the resolved `bakefile.py`, book and invocation directory; the interpreter that runs the command; whether the launcher took the fast path or the fallback; the set of loaded module names at handover (or in-process start) and at command start.
- Timestamps are for the benchmark only; tests never assert on them.
- The trace is read and written by the launcher with stdlib only, and by `bake` through the same small helper.

### Benchmark task and baseline (phase 2)

- `bake bench-startup` is a dev task in this repo's `bakefile.py`, not shipped. It builds on the PoC benchmark: interleaves two builds (for example, an installed release and the checkout, or two git refs) N times, reports median, p10 and p90 per phase using the trace timestamps, and optionally runs one round under `-X importtime` for viewing in tuna. Not hyperfine (it cannot interleave).
- The baseline report records, per scenario (inline, project-level, global, `bake --help`, a bakelib `bakefile.py`, each `bakefile` command), where startup time goes before any optimisation. Time targets per scenario are set after it, not in this spec.
- Target-Python cache PoC: add a cached-path variant to the benchmark and record what it saves on top of the launcher. The result goes into the baseline report; building the cache is out of scope here.

### Launcher (phase 4)

- A private top-level module `_bake_launcher`, shipped in the same wheel as `bake` and `bakelib` (added to the build backend's module list). `[project.scripts]` points `bake`, `bakefile` and `bf` at its entry functions. It imports only the standard library on the fast path.
- It owns the stdlib-only resolution code: walking up to `bakefile.py`, global `bakefile.py` lookup, reading PEP 723 inline metadata with `tomllib`, finding the project root and lock, and choosing the target Python through `uv python find`, including the script-env check. `bake`'s existing resolution and Python-finding modules import these functions from the launcher module instead of keeping their own copies.
- Option parsing: a hand-written stdlib parser for a fixed set: `-C`/`--chdir` (separate value and `=` forms), `-g`, `--file-name`, `--book-name`, `-v` counts, `--`, and where bake options end and the command begins. Any option it does not recognise before the command name, any ambiguous parse, and any verbosity of `-vv` or more take the fallback. Windows argument expansion matches bake's before parsing.
- Fallback: import `bake` and run today's path unchanged. A wrong guess costs speed, never correctness.
- Decision after parsing:
    - Re-invocation needed: start `<target Python> -P -m bake.cli.bake <original args>` (or `bake.cli.bakefile`) with `_BAKE_REINVOKED=1`, the same contract as today, so old and new versions interoperate both ways.
    - Already in the target Python: import bake and call its entry in-process, passing the resolution and target Python already found as arguments, so bake does not run `uv python find` again. It does not set `_BAKE_REINVOKED` in `os.environ`.
    - No `bakefile.py`, or a command that does not need one (for example `bakefile init`): hand over to bake in-process.
- Output before re-invocation: the launcher prints `Using: <path>` for `bakefile env` and `bakefile export`, the many-script-envs warning and error messages itself, importing `bake.ui` lazily only when there is something to print, so text and styling stay identical. The re-invoked process keeps suppressing them when `_BAKE_REINVOKED` is set.
- Failed run: after a non-zero exit, the launcher keeps today's flow (check the target Python can import the CLI module, re-sync the script environment, retry once, then the broken-environment error), importing the needed `bake` modules lazily on that path only.
- Exit codes: passes the re-invoked process's code through; Ctrl+C exits 130.
- `bake.cli.bake` and `bake.cli.bakefile` keep working as module entry points and as the re-invocation target; `from bake import ...` is unchanged.
- Typer costs about 30ms warm (measured 2026-12-06, `-X importtime`, 30 to 33ms; 239ms on a cold disk cache) against about 0.7s for all of `bake`. The stdlib parser was chosen to keep the launcher near 55ms. If the parity test proves hard to keep complete, the fallback plan is a small options module that depends only on typer, shared by the launcher and bake (about 40ms more per run).
- ADR: a module outside `bake` because any `bake.*` import runs `bake/__init__.py`; rejected alternatives are lazy exports in `bake/__init__.py` (import side effects move, type checkers need extra imports) and a Rust launcher (duplicate logic in a second language, per-platform wheels, about 40ms more saving, within noise).

### bakelib lazy imports (phase 5)

- keyring, pathspec, tenacity and zerv (and anything else the baseline shows above a few ms and not needed at load) move into the functions that use them.
- Public names stay importable from the same modules; type-only imports move under `TYPE_CHECKING`.
- A missing optional dependency raises the same error as today, at the point of use.

### `bake` deferrals and `bakefile` commands (phase 6)

- `rich.traceback` installs and loguru setup happen when first needed, not at `import bake`. Typer stays.
- Each `bakefile` command's module imports only what that command uses, and the `bakefile` app registers commands without importing every command's dependencies. The targets come from the baseline, starting with `bakefile which` and `bakefile --help` not loading pydantic_settings, if the baseline shows that is achievable.
- Import side effects that move later (settings reading env, logging setup) are checked against the end-to-end tests for any change in output.

### Compatibility contracts (all phases)

- The re-invocation command stays `<python> -P -m bake.cli.bake|bake.cli.bakefile <same args>` with `_BAKE_REINVOKED=1` meaning "skip detection, the first process already printed its pre-run output".
- Command names stay `bake`, `bakefile`, `bf`.
- No `!` commits.

## Testing Decisions

- Good tests here assert what a user can see or what is deterministic about a run: exit code, stdout and stderr, which `bakefile.py` ran, which interpreter ran the command, which modules were loaded, how many subprocesses started before the command. They never assert wall time, internal function calls, or debug log wording that the launcher's fast path does not produce.
- Seam 1, the real command as a subprocess with the startup trace on. Tests run the installed `bake`, `bakefile` and `bf` wrappers (the ones `[project.scripts]` generates), not `python -m bake.cli.bake`, in a temp directory with its own uv cache, with `_BAKE_STARTUP_TRACE` set, and read the trace file.
    - Fast tier (unit suite, every Python and OS): runs in the repo's own environment, where the first process is already the target Python. Covers import budgets (launcher allowlist: stdlib plus the launcher module only; blocklists for `bake --help` with a plain and a bakelib `bakefile.py`; per-`bakefile`-command blocklists), subprocess counts, and the single-process path running `uv python find` once.
    - Slow tier (`test-startup` job): builds real environments. Matrix of bakefile kind (inline, project-level, global, none) × environment state (fresh, healthy, gutted, missing a dependency, stale lock) × entry (`bake`, `bakefile`, nested `bake` from a task). Asserts the eight bug classes: wrong target Python, wrong `bakefile.py` (`-C`, `-g`, `--file-name`), re-invocation looping or missing, a broken environment not healed, pre-run output lost or doubled, wrong exit code (including 130), `_BAKE_REINVOKED` leaking into a nested `bake`, and old/new version pairs. Version pairs install the last PyPI release (a constant starting at 0.0.95, bumped by the release flow) into the script environment against the checkout, both ways round, Ubuntu only.
    - Import budgets come from the trace's module sets, not separate `python -c "import x"` checks, so they reflect real runs.
    - Launcher allowlist uses `sys.stdlib_module_names`. `bake` and `bakelib` use blocklists, not module counts, because their module sets drift with dependency versions.
    - On Python 3.15 runs, no special handling unless PEP 810 lazy imports are adopted (then also run once with lazy imports forced off).
- Seam 2, parser parity: a pure-function test over a fixed list of argument cases, comparing the launcher's parser with bake's typer parse. It asserts the same fast-path or fallback decision, and on the fast path the same chdir, file name, book and `-g`.
- Kept: existing unit tests that mock `subprocess.run` for the re-sync-after-failure flow, retargeted at the launcher's functions.
- CI: a new `test-startup` job in the test workflow, concurrent with `test` and `test-integration` (no `needs:`), `fail-fast: false`, full matrix on Ubuntu with the target Python, a smaller set on macOS and Windows. Environment kinds are built once per test module; cells run in parallel under pytest-xdist, each with its own temp dir and uv cache. Wall time from the trace is printed in the job log, never asserted.
- Prior art in this repo: the re-invocation integration tests (real `bake` runs against uv fixture projects, gutted-env self-heal, isolated `UV_CACHE_DIR`) and the reinvoke unit tests (mocked subprocess). Outside: typer's rich-not-imported test, CPython `test_site.StartupImportTests`, matplotlib `test_lazy_imports`, pandas' import check, mise's hermetic e2e fixtures and its rule of gating only on deterministic numbers.

## Out of Scope

- Dropping pydantic_settings from `Bakebook` (option 4): rejected, see [ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md).
- Building a target-Python cache (option 5): only the PoC measurement is in scope.
- Wall-time or instruction-count gating in CI (CodSpeed, cachegrind): revisit after this lands, report-only first.
- A public trace or `--profile` option for users.
- A Rust (or other native) launcher.
- A long-running warm bake server.
- Setting `UV_COMPILE_BYTECODE` when bake syncs a script environment.
- Investigating slow file opens on macOS (suspected endpoint security).
- Fixed per-scenario time targets: set after the baseline report.

## Further Notes

- PoC numbers (notes.md): current `bake --help` 1038ms quiet; Python launcher 662ms; re-invoked process alone (the floor) 620ms; launcher alone 55ms. The launcher saves about 0.4s quiet, 0.6s loaded. bakelib lazy imports about 0.1 to 0.2s, `bake` deferrals about 0.1s.
- The re-invoked process is now the floor. After this spec, what remains is mostly pydantic, typer and rich, which stay. pydantic_settings adds about 40 to 50ms warm and stays ([ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md)).
- Running `bake` from inside the target environment (`uv run bake`, `.venv/bin/bake`) already avoids re-invocation; after this spec it also avoids the second `uv python find`.
- Measured after tickets 01 to 12 ([research/baseline.md](research/baseline.md), "Before and after"; 2026-12-06, M1 Pro, load average 2 to 7, 20 interleaved rounds against the code of 0.0.96, median ms): `bake hello` 1191 to 564 (inline), 1491 to 765 (project-level), 1755 to 866 (Global); bakelib `bake hello` 1725 to 1000; `bake --help` with bakelib 1983 to 1103; `bakefile export` 1622 to 768, `bakefile env NAME` 1391 to 705. That is 40 to 53%, 0.6 to 0.9s per run. The first process fell from 470 to 790ms to 93 to 130ms (122 stdlib modules, was 524), the re-invoked `import bake` by 120 to 400ms (478 modules, was 526), and loading a bakelib `bakefile.py` from about 380 to about 245ms. The `bakefile` commands that run in one process gain 100 to 240ms in their import phase (497 to 503 modules, was 563), 7 to 20% of the run in the per-phase run, inside the noise of the headline run.
- What remains is mostly the re-invoked process's `import bake` (55 to 62% of `bake hello`). pydantic_settings is 20 to 26% of that import (median 92ms of 469ms over 21 `-X importtime` runs; 91 to 106ms of wall time under load, about twice the 40 to 50ms warm figure above) and stays per ADR 0019. Next largest: `bakefile which`'s version probe (about 740ms, half its run), `bake.__version__` reading dist metadata at import (20 to 48ms, loads `email`), and bakelib's own modules (about 170ms, no large third-party import left). Proposed per-scenario targets for a follow-up are in research/baseline.md, marked as proposals.
