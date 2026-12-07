# 08: Ship PEP 810 lazy imports with a filter for 3.15+ targets

Status: resolved
Blocked by: None (05 resolved; the maintainer approved the direction on 2026-12-07, and [ADR 0021](../../../../docs/adr/0021-pep-810-lazy-imports-with-a-filter.md) is set to accepted when this lands)

Spec: [../spec.md](../spec.md), "PEP 810 experiment". Evidence: ticket 05's comments.

## What to build

On a 3.15+ target Python, the re-invoked process runs with lazy imports on for imports made by `bake`, `bakelib`, `_bake_launcher`, bake's known dependencies and the standard library, and eager for everything else (the user's `bakefile.py`, its sibling modules, other packages). The launcher passes a stdlib-only bootstrap (for example `-P -c <code>`) that calls `sys.set_lazy_imports_filter` and `sys.set_lazy_imports("all")` when `sys` has them, then runs `bake.cli.bake` or `bake.cli.bakefile` as `__main__` with `runpy`, so it is a no-op on 3.11 to 3.14 and works against an older bakefile in the target. The allowlist and the bootstrap live in `_bake_launcher` (ADR 0018: stdlib only). The `-I` probes (`can_import`, `can_find_package`) stay eager. Decide in the ticket whether the in-process path (no re-invocation) also sets the filter before it imports `bake`; ticket 05 measured only the re-invoked process.

## Acceptance criteria

- [x] On 3.15+, a `bake hello` re-invoked process loads about 293 modules (ticket 05), checked by a module budget in the startup integration tests; on 3.11 to 3.14 nothing changes.
- [x] A user's `bakefile.py` stays eager: a sibling module import used only in a task, a sibling module that registers commands at import, and a missing dependency that triggers the automatic `uv sync` all behave as today (tests).
- [x] The startup e2e matrix passes with the filter on, and with it forced off.
- [x] An old target bakefile (version pairs) still runs from a new launcher.
- [x] A test fails when a base dependency of `bakefile` is missing from the allowlist.
- [x] ADR 0021 set to accepted and linked from ADR 0018.
- [x] Paired timing before and after recorded in the comments.
- [x] Cleanup reminder for when 3.15 becomes the floor: the bootstrap gates on `sys.version_info >= (3, 15)` (not `hasattr`), so ruff's UP036 flags it once `requires-python` reaches 3.15. Hand-written laziness the filter makes redundant (imports moved into functions for startup, bakelib's `_EXPORTS` table, ADR 0020's `__getattr__`) carries one marker comment, and a unit test fails listing every marked place when `requires-python`'s floor is 3.15 or higher.

## Comments

- 2026-12-07: The maintainer approved this as a follow-up after the startup-lean branch lands, on its own branch. Added the cleanup reminder criterion at the maintainer's request.

- 2026-12-07: Built on the integration branch `perf/startup-lean` at the maintainer's request, not on its own branch.

### 2026-12-07: decision, shipped design and results

**Decision: the in-process path sets the filter too.** When the first process is already the target Python (`uv run bake`, an activated project venv, bake in the project's dev dependencies), the launcher calls `_bake_launcher.lazy_imports.enable()` before it imports `bake`, the same call the re-invocation bootstrap makes. Reasons: it is the common project-level case, so leaving it out would leave most of the saving on the table (53 to 68ms of CPU, 24%, below); the risks are the ones ticket 05 cleared for the re-invoked process, because the same filter keeps `bakefile.py` (module name `bakefile`, never in the allowlist), its siblings and other packages eager; and the in-process cells of the e2e matrix and the new sibling-module tests pass either way. One difference: in process there is no healing run, so an import error inside bake or a known dependency surfaces at first use with a traceback instead of at load; this is the risk ADR 0021 already accepts, and that environment is the user's own project venv, not a script environment bake manages.

**Shipped design.**

- `src/_bake_launcher/lazy_imports.py` (stdlib only) holds the allowlist (`PACKAGES`: bake's three packages, `__main__`, and the import names of the base and `lib` dependencies with theirs), the filter `defers()` (allowlist plus `sys.stdlib_module_names`, so `filter+stdlib` from ticket 05) and `enable()`, gated on `sys.version_info >= (3, 15)`.
- The re-invocation is `<python> -P -c <bootstrap> bake.cli.bake|bake.cli.bakefile <args>`. The bootstrap is that file's own source, passed as text, so the target needs nothing new: its `__main__` block calls `enable()` and runs the CLI module as `__main__` with `runpy.run_module(..., alter_sys=True)`. A new launcher against an old target bakefile works (version pairs pass), and an old launcher still sends `-m`, which runs eager as before. Both re-invocation paths (the launcher, and bake's own fallback in `bake.cli.common.reinvocation`) share `run_cli`, so both get it. The `-I` probes are untouched and stay eager.
- Off switch: `enable()` does nothing when `PYTHON_LAZY_IMPORTS` is set or `-X lazy_imports` is given, so a user keeps their own mode and `PYTHON_LAZY_IMPORTS=normal` forces eager. Python 3.15 has no `none` mode (`PYTHON_LAZY_IMPORTS=none` is a fatal startup error) and `sys.flags.lazy_imports` is `-1` for both unset and `normal`, so the environment variable itself is the signal.
- The import budget tests for hand-written cuts (`test_bakefile_import_budget.py`, `test_bakelib_import_budget.py`, `test_bake_help_startup.py`, `test_version_deferred.py`) now run with `EAGER_IMPORTS` (`PYTHON_LAZY_IMPORTS=normal`), so on 3.15 they still check what 3.11 to 3.14 get instead of passing because of the filter.
- Cleanup reminder: 29 places carry `# pre-3.15-lazy` (both `__getattr__` of ADR 0020, bakelib's `_EXPORTS`, and the imports moved into functions for startup that a budget test guards: `importlib.metadata`, `yaml`, `ruff`, `ty`, `bake.samples`, `rich.traceback`, `urllib.request`, `http.client`, `filelock`, `keyring`, `pathspec`, `tenacity`, `zerv`). Imports moved into functions to break a cycle or to delay an import side effect (beautysh's logging handler) are not marked: the filter does not make them redundant. `test_hand_written_laziness_goes_once_python_3_15_is_the_floor` fails with the list once `requires-python` reaches 3.15.

**Tests.** Unit: `tests/unit/_bake_launcher/test_lazy_imports.py` (filter allow and deny cases, `enable()` on and off, the allowlist against every installed base dependency of `bakefile` and theirs, which fails with the missing name when one is removed, checked by dropping `rich`; the marker reminder). Integration: `tests/integration/startup/test_lazy_imports.py` (re-invoked and in-process `bake hello` within a 320-module budget on 3.15, forced off loads 100+ more, identical module list before 3.15; a sibling module imported by `bakefile.py` and used only in a task, and a sibling module that registers a command and sets an env var at import, both re-invoked and in process). The missing dependency that triggers the automatic `uv sync` is covered by the e2e cells `test_bake_heals_a_project_venv_missing_a_dependency`, `test_bake_reports_a_project_lock_behind_pyproject` and `test_bake_reports_an_inline_header_ahead_of_its_lock`, which ticket 05 found fail under `all`.

Results:

- `bake lint` passes.
- Full unit suite on 3.15.2: 4726 passed.
- `tests/integration/startup` and `tests/integration/fixtures/bake/test_reinvocation.py` on 3.15.2: 175 passed, 1 skipped (the before-3.15 test).
- Same on 3.14.10, plus the launcher unit tests: 368 passed. 3 failed in `test_bake_help_startup.py` because the test venv was a separate 3.14 venv and the repo's `bakefile.py` resolves to the repo's 3.15 `.venv`, so it re-invokes. That test assumes the repo venv runs it; this change does not cause it, and the re-invoked 3.14-to-3.15 run exits 0.
- Startup e2e matrix with `STARTUP_E2E_FULL=1` on 3.15.2, version pairs included: 47 passed with the filter on, and 47 passed with `PYTHON_LAZY_IMPORTS=normal`.

**Module counts** at `command_start`, before (`-P -m`, or `PYTHON_LAZY_IMPORTS=normal` in process) and after, with output identical in every case. The counts are lower than ticket 05's because tickets 01 to 06 have landed:

| case (3.15.2)                     | before | after |
| --------------------------------- | ------ | ----- |
| re-invoked `bake hello`, plain    | 456    | 279   |
| re-invoked `bake hello`, bakelib  | 523    | 324   |
| re-invoked `bake --help`, bakelib | 523    | 324   |
| in-process `bake hello`, plain    | 459    | 296   |
| in-process `bake hello`, bakelib  | 526    | 338   |

On 3.14.10 every count is the same before and after (453, 520, 520, 456, 523).

**Paired timing.** Child CPU (user+sys from `wait4`) is the median of 40 rounds, run interleaved in random order each round. The saving has a bootstrap 95% interval. Load was 8 to 11. Wall time is shown for reference only. Script: `/tmp/pep810-08/bench.py` (outside the repo).

| scenario (3.15.2)                 | before CPU | after CPU | saving                | before wall | after wall |
| --------------------------------- | ---------- | --------- | --------------------- | ----------- | ---------- |
| re-invoked `bake hello`, plain    | 212ms      | 154ms     | 56ms (51 to 60), 26%  | 349ms       | 256ms      |
| re-invoked `bake hello`, bakelib  | 269ms      | 200ms     | 69ms (65 to 71), 26%  | 459ms       | 321ms      |
| re-invoked `bake --help`, bakelib | 318ms      | 220ms     | 99ms (89 to 111), 31% | 562ms       | 355ms      |
| in-process `bake hello`, plain    | 226ms      | 174ms     | 53ms (47 to 62), 24%  | 413ms       | 292ms      |
| in-process `bake hello`, bakelib  | 290ms      | 218ms     | 68ms (63 to 79), 24%  | 502ms       | 371ms      |

On 3.14.10 (30 rounds), every saving is between -2ms and 0ms, and every interval includes 0. Passing the bootstrap with `-c` costs nothing measurable before 3.15.

### 2026-12-07: review fixes

- ADR 0022 now calls ADR 0021 accepted. ADR 0021 says the allowlist and marker tests are startup integration tests.
- `# pre-3.15-lazy` may now sit at the end of a line, so it never stacks on a why comment: inline in `version.py`, on bakelib's `_SUBMODULES` and `_EXPORTS_BY_MODULE`, and above bakelib's `__getattr__` (31 places). The test matches lines ending with the marker.
- `enable()` checks `sys.version_info >= (3, 15)` in its own `if`. With `requires-python = ">=3.15"` set for the check, ruff flags it with UP036 (reverted after). The allowlist comment now says why.
- The allowlist test, the pyproject floor test and the marker test moved from `tests/unit/_bake_launcher/test_lazy_imports.py` to `tests/integration/startup/test_lazy_imports.py`, since they read installed distributions and repo files. The floor test now skips below 3.15 instead of passing.
- `LAZY_IMPORTS`, `needs_lazy_imports` and `NO_ACTIVE_VENV` live in `tests/utils/startup_trace.py`; one `_bake(..., in_process=)` replaces the two runners; the launcher test takes the bootstrap from `reinvoke._bootstrap()`. `test_enable_keeps_the_mode_python_lazy_imports_sets` is now `test_enable_leaves_lazy_imports_alone_when_the_user_sets_a_mode`.
- The sibling test asserts `helpers` is in `sys.modules` at `command_start`, before the task body runs. Adding `bakefile` to the allowlist makes it fail in both the re-invoked and in-process cells.
- Forced off in the normal suite: both bakefile behaviour tests run re-invoked and in process, with the default mode and, on 3.15 only, `PYTHON_LAZY_IMPORTS=normal` (8 cells, no network). The full e2e matrix forced off stays a manual command.
- A missing dependency that triggers the automatic `uv sync` has no focused test here: healing needs a real `uv sync` against a lock, so a network or a filled uv cache. The e2e cell `test_bake_heals_a_project_venv_missing_a_dependency` (`tests/e2e/startup/test_project_states.py`, `@ubuntu_only`) covers it: CI runs it in `test-e2e` on Ubuntu for Python 3.11 to 3.15, so with lazy imports on for 3.15, and any OS runs it with `STARTUP_E2E_FULL=1`.

### 2026-12-07: heal re-runs only when the bakefile never loaded

- With lazy imports, a broken dependency can fail at first use partway through a task, and healing then ran the task a second time. The bootstrap now exits with a reserved code, 86, when an exception escapes the CLI before `bakefile` is in `sys.modules`; the launcher resyncs and runs again only on that code and reports it as 1. Any other failure in a broken env keeps its code and prints the `uv sync --script` hint.
- Same signal on 3.11 to 3.14: hand-written function-level imports could already fail mid-task there, and one path is simpler.
- Tests: bootstrap subprocess tests in `tests/unit/_bake_launcher/test_lazy_imports.py` (fails before load, fails on a deferred import after load, task codes pass through) and launcher tests in `tests/unit/bake/cli/common/test_reinvoke.py`.
