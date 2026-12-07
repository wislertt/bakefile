# Test and measure bake startup

Status: taken by [spec.md](spec.md) on 2026-12-06; kept as the evidence behind it (findings, PoC numbers, compatibility analysis). Where this note and the spec differ, the spec wins.

Found on 2026-12-04 while changing the script environment check (f6c5721) and adding the re-sync after a failed run. Startup and reinvocation are hard to catch in tests, and bake feels slow to start, so a later performance pass needs a reliable way to test and measure it first.

## Why it slips through today

- Unit tests mock what matters: `find_python_path`, `_can_import` and `subprocess.run`. A real slowdown or a real break cannot show.
- Integration tests check that startup works, not what it costs, and each builds its own uv environment (10 to 25s), so there are few of them.
- Wall time is too noisy to assert on: `bake hello` ranged from 1.1s to 3.4s locally under load.
- The interesting environment states (gutted, a missing dependency) take hand setup; both were checked with throwaway tests.

## The idea, in order

Research behind the testing choices: [research/performance-testing-in-other-tools.md](research/performance-testing-in-other-tools.md) (mise, uv, ruff, ty, Python import guards, CodSpeed). Rule taken from it: gate only on deterministic numbers (modules loaded, processes started, instruction counts), print wall time but never assert on it.

1. **Import-budget tests** (unit suite, every OS). Each test starts a fresh `python -I` subprocess, imports one entry point and checks `sys.modules`. Prior art: typer's `test_rich_import.py`, CPython `test_site.StartupImportTests`, matplotlib `test_lazy_imports`.
    - **Launcher: allowlist.** Every loaded module must be in `sys.stdlib_module_names` (Python 3.10+) or the launcher's own module. Small, stable, and catches any third-party import, including ones nobody thought to forbid.
    - **`bake` and `bakelib`: blocklist.** They load about 484 modules whose set shifts with Python and dependency versions, so an allowlist would churn on every `bake update`. Forbid the known heavy ones per entry point: `import bakelib` must not load `keyring`, `pathspec`, `tenacity`; `import bake` must not load `rich.traceback`, `loguru` (once option 3 lands).
    - Not a module count: counts drift with versions too.
    - On Python 3.15, also run once with `PYTHON_LAZY_IMPORTS=none` so a broken lazy import still fails (if PEP 810 lazy imports are used).
2. **Startup trace.** An internal `_BAKE_STARTUP_TRACE=1` that records each startup phase and every subprocess bake starts before the task (probes, uv calls, the switch). The counts are deterministic, so tests can assert on them, for example "a healthy inline bakefile starts N subprocesses before the switch, and the env check does not import bake".
3. **Baseline report.** Where startup time goes today, per scenario (Python import, probes, uv, the switch, loading the bakefile), to choose what to optimise.
4. **Scenario matrix** as integration tests under `tests/integration/startup/`. Each cell asserts the outcome and the trace counts, never wall time. Build each environment kind once per module to keep it to about 2 to 4 minutes per OS. Isolated uv cache, never the developer's real environments (as mise's e2e suite isolates its fixtures).
    - **Keep it off the critical path in CI.** In `.github/workflows/test.yml`, `test` and `test-integration` are already separate jobs with no `needs:`, so they run concurrently, each with an OS matrix (`fail-fast: false`, 30 min timeout). Add startup scenarios as their own concurrent job (`test-startup`) or as a second matrix axis of `test-integration` (for example `suite: [examples, startup]`), so wall time grows by the slowest shard, not the sum. Within a shard, `pytest-xdist` (already a dev dependency) can run cells in parallel if each cell gets its own temp dir and uv cache.
    - **Full matrix on Ubuntu, a smaller set on macOS and Windows** (mise does the same: most e2e on Linux), to save CI minutes.
    - Bakefile: inline, project-level, global (`-g`), none.
    - Environment: fresh, healthy, gutted, missing a dependency, stale lock.
    - Entry: `bake`, `bakefile`, a nested bake (foreach, post-update).
5. **Benchmark command**, local only (for example `bake bench-startup`): runs a scenario N times, alternating two builds, and reports median and spread per phase, with an optional `python -X importtime` profile (view with tuna). Build it before the launcher work, to measure before and after. Build on the PoC [`poc/bench.py`](poc/bench.py) approach, not hyperfine: hyperfine cannot interleave the commands it compares ([sharkdp/hyperfine#21](https://github.com/sharkdp/hyperfine/issues/21), open).
6. **CI benchmark, later and report-only.** Revisit after options 1 to 3 land. CodSpeed is affordable for open source (free Hobby plan with $50 credits a month, plus an Open Source program on application). Before adopting, confirm two things: whether its simulation mode counts the child process (its CLI docs and runner source disagree, see the research note), and that it leaves out system calls, which is where this Mac's slow file opens sit. Never gate on wall time; mise gates only on instruction counts, on a pinned runner.
7. **Skill** (`startup-testing`): when to use it (changes to `bake/cli/common/reinvocation.py`, `bake/manage/find_python.py`, the CLI entry or import paths), which scenarios to run, how to compare benchmarks, and the safety rules (an isolated uv cache, never the developer's real environments).

## Findings so far (2026-12-04, investigation only, no code changed)

Measured with `bake --help` in this repo (project-level bakefile, no PEP 723 header), installed `bake` 0.0.94 from mise pipx, macOS. Wall time is noisy: the same run read 2.4 to 2.8s under load and about 1.0s on a quieter machine.

### Where startup goes

A run that switches Python is two processes:

1. **Parent** (the `bake` the user ran): Python starts (about 20ms), imports all of `bake` (`bake/__init__.py` imports everything: `bake._params` → `bakebook.py` → pydantic_settings, typer, rich, loguru), parses options through typer (`get_bakefile_object` in `bake/cli/common/obj.py`), runs `uv python find -v` (about 0.1s), then starts the child. Everything except uv is wasted when the child does it again. About 0.4s quiet, 0.8 to 1.0s under load.
2. **Child** (`<python> -P -m bake.cli.bake <args>` with `_BAKE_REINVOKED=1`): imports `bake` again (about 0.6s), loads `bakefile.py` (about 0.75s here, mostly bakelib), builds the Typer app (about 0.1s). This is the floor: about 0.6s quiet, 1.2s under load.

Other findings:

- **bakelib imports eagerly**: `bakelib.bakebooks.secret` → `refreshable_cache` → `keyring` about 120 to 145ms; `bakelib.bakebooks.misc.clean` → `pathspec` about 70ms, even when no task uses them.
- **Child cannot drop much of `bake`**: `Bakebook` subclasses pydantic_settings `BaseSettings`, and typer and rich build the CLI. Smaller items (`rich.traceback`, loguru setup) could be deferred.
- **File opens are slow on this Mac**: cProfile of the child showed `_io.open_code` at 0.62s of 1.49s over 675 module files (about 1ms each). Suspected endpoint security scanning, not verified. Every module not imported saves about 1ms here. Affects every Python tool on the machine.

### Options

1. **Thin launcher for the parent** (biggest win). Decide "which Python, switch or not" with stdlib only, import `bake` only when needed (no switch, a warning to print, an error, `-vv` logs). Two variants:
    - An entry module outside the `bake` package (any `bake.*` import runs `bake/__init__.py` first). Preferred.
    - Lazy exports in `bake/__init__.py` (module `__getattr__`, or Python 3.15 `__lazy_modules__` from PEP 810, to check). Riskier: import side effects (loguru, `bake_settings` reading env) move later, and type checkers need `TYPE_CHECKING` imports.
2. **Lazy imports in bakelib** (about 0.1 to 0.2s): keyring, pathspec, tenacity, zerv inside the functions that use them. Cheapest real win in the child.
3. **Lazy imports in the child's `bake`** (about 0.1s): defer `rich.traceback` (about 40ms+) and loguru (about 40ms+) until needed. typer stays (it builds the CLI).
4. **Drop pydantic_settings from `Bakebook`** (about 0.2 to 0.3s): pydantic_settings costs 180 to 300ms of the `bake` import and itself imports `asyncio` at the top of `pydantic_settings/main.py`, so it cannot be trimmed while it stays. `Bakebook` subclasses `BaseSettings`, and its fields load from env through it, so removing it is a design change and may break users. Discuss, not a quick win. Decided 2026-12-06: not pursued, and the marginal cost measured about 40 to 50ms warm, see [ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md).
5. **Cache the chosen Python** keyed on mtimes of `bakefile.py`, `uv.lock`, `pyvenv.cfg` (about 0.1s). Stale-path risk, low priority.
6. **`os.execv` instead of `subprocess.run`**: no real time saved, and the parent must stay alive to re-sync and retry after a failed run. Skip.

### The child is where most of the remaining time goes

Option 1 only fixes the parent; "floor" means no launcher can make a run faster than the child. The child itself is optimisable (options 2 to 4). Child cost by part, from `-X importtime` (partly under load, so read as shares, not fixed numbers; `import bake` read 0.94 to 1.25s in one check, 0.6s in another):

| Part                                                   | Cost                                                             | Cut?                                                                                                                               |
| ------------------------------------------------------ | ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| bakelib imports (when `bakefile.py` uses bakelib)      | keyring 120 to 145ms, pathspec about 70ms, smaller ones          | Yes, option 2                                                                                                                      |
| `bake` itself (pydantic_settings, typer, rich, loguru) | about 0.6s quiet, about 1s loaded                                | Partly, option 3; pydantic_settings only via option 4                                                                              |
| User's own `bakefile.py`                               | here `scripts.demo` about 44ms, `scripts.locked_pins` about 20ms | Up to each repo                                                                                                                    |
| Building the Typer app                                 | about 0.1s; `--help` also loads rich markdown                    | Small                                                                                                                              |
| First run in a new script env                          | one-off                                                          | `uv sync` does not compile `.pyc` by default, so the first import compiles them (`UV_COMPILE_BYTECODE` would move it to sync time) |

Rough order of gains: launcher (option 1) about 0.4s, bakelib lazy imports (option 2) 0.1 to 0.2s, smaller `bake` deferrals (option 3) about 0.1s, dropping pydantic_settings (option 4) 0.2 to 0.3s as a design change. Going well below 0.4 to 0.5s total would need a different design, such as a long-running warm bake server; not recommended (complexity).

### Proof of concept: Python launcher vs Rust launcher

Throwaway code in [poc/](poc/) (kept for reference and as the start of the benchmark command; not production code):

- `launcher.py`: stdlib only. Walk up from cwd to `bakefile.py`, reject a PEP 723 header (not covered), walk up to `pyproject.toml`, run `uv python find -v`, check the `Found ... at ...` line, start the child the same way bake does. `POC_DRY=1` exits before the child, to time the launcher alone.
- `rlaunch/`: the same in Rust, std only, release build (about 500KB). Build with `cargo build --release` in `poc/rlaunch/` (`target/` is gitignored).
- `bench.py`: runs every variant in turn (interleaved, so load hits all alike) N times, reports median, p10, p90. Compares against the `bake` on PATH (its interpreter runs `launcher.py`) and this repo's `.venv` (the child). Run from the repo root with `/usr/bin/python3 -I .tracker/backlog/startup-testing/poc/bench.py 20`. Build `rlaunch` first.

Both launchers printed `bake --help` output identical to the current `bake`.

| Variant                         | Run 1, 20 rounds (quieter) | Run 2, 30 rounds (loaded) |
| ------------------------------- | -------------------------- | ------------------------- |
| Current `bake --help`           | 1038ms                     | 1792ms                    |
| Python launcher (option 1)      | 662ms                      | 1213ms                    |
| Rust launcher                   | 619ms                      | 1398ms                    |
| Child only (floor)              | 620ms                      | 1156ms                    |
| Python launcher alone, no child | 55ms                       | 79ms                      |
| Rust launcher alone, no child   | 18ms                       | 26ms                      |

Conclusions:

- Option 1 saves about 0.4s quiet (about 0.6s loaded), 35 to 40% of the run.
- Rust saves about 40ms more than option 1, less than run-to-run noise (run 2 had Rust slower than Python).
- No launcher goes below the child's floor; only options 2 and 3 lower that.
- Rust is not worth it: it duplicates bakefile resolution, PEP 723 parsing, Python detection, heal and resync in a second language, and turns bakefile from a pure-Python package into per-platform native wheels (maturin, CI, pipx/mise/uv tool installs). Reconsider only if, after options 1 to 3, the parent is still the main cost and sub-100ms runs matter.

POC limits: project-level bakefile only (a standalone bakefile also runs the `_can_find_package` probe, one more Python start, about 20 to 50ms, for either launcher); no heal or resync, warnings, `-C` or `-g`; baseline was installed 0.0.94, the child ran this repo's code.

### Is option 1 a breaking change?

No for users, if two contracts hold:

1. **Child command stays** `<python> -P -m bake.cli.bake <same args>` with `_BAKE_REINVOKED=1`. A script env can pin an older bakefile, so new launcher → old child and old launcher → new child must both work.
2. **Command names stay** `bake`, `bakefile`, `bf`. Repointing `[project.scripts]` is fine: pipx, mise and `uv tool` regenerate the wrappers on upgrade.

Nothing outside the CLI depends on the re-invocation code (checked bakelib, `bake/ui`, `bake/bakebook`). `_BAKE_REINVOKED` is internal (`bake/utils/settings.py`). With the entry-module variant, `from bake import ...` and `python -m bake.cli.bake` are unchanged. Ships as `feat`/`perf`, not `!`.

Behaviour that could change silently (what the scenario tests must pin):

- **Option parsing without typer** (main risk): `-C`, `-g`, `--file-name`, `--book-name`, verbosity, `-C=path`, combined short flags, `--help`/`--version`, Windows argument expansion (`_expand_args`), `bakefile init`. A mismatch could make the launcher pick a different `bakefile.py` than the child.
- **Output before the switch**: the many-script-envs warning, `bakefile`'s `Using: <path>`, `-vv` debug logs, broken-env and re-sync warnings, error text.
- **No-switch path**: when the current Python is already right, run in-process, do not start a child.

## Open

- No performance target yet: the trace and baseline report are meant to find it. Candidate after option 1 and 2: about 0.4s saved by the launcher plus about 0.2s from bakelib.
- Order: import-budget tests, trace, scenario tests and the benchmark command first (they prove option 1 changed nothing and measure the gain), then option 1 (entry module outside `bake`), then option 2.
- Scenario tests in CI: a separate `test-startup` job, or a `suite` matrix axis on `test-integration`.
- Where the launcher lives and how it shares bakefile resolution and PEP 723 parsing with the Python code without importing `bake`.
- Whether to investigate the slow file opens (endpoint security) separately.
- Whether dropping pydantic_settings from `Bakebook` (option 4) is worth a design change, and whether it breaks users.
- Whether bake should set `UV_COMPILE_BYTECODE` (or `--compile-bytecode`) when it syncs a script env, to move the first-run compile cost.
- Write a spec with tickets under `.tracker/` before building.
