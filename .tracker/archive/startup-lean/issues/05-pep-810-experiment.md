# 05: PEP 810 lazy imports for 3.15+ targets, time-boxed experiment

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "PEP 810 experiment".

## What to build

A recommendation with evidence, not shipped behaviour. Time-boxed to one working session. On a 3.15+ target Python, run the re-invoked process in three modes: lazy imports off, all, and a filter limited to bake's packages and known dependencies (`-X lazy_imports` or `sys.set_lazy_imports_filter`). Compare module counts, paired timing and behaviour on the startup e2e matrix and `bake bench-startup`. Look for side effects that change when deferred: loguru setup (ADR 0020), settings reading the environment, import-time registration in a user's `bakefile.py`, and errors that move from import to first use. Nothing changes on 3.11 to 3.14.

## Acceptance criteria

- [x] Results for the three modes recorded in the comments: module counts, paired timing, and every behaviour difference found (review's first check: identical output in 8 cases, 480 to 304 modules, 62 to 89ms less CPU).
- [x] A recommendation: adopt, adopt with a filter, or drop, with the reason.
- [x] If adopting: an ADR draft and a follow-up ticket for shipping it; nothing shipped in this ticket.
- [x] A note on what the result means for ticket 06's scope.

## Comments

### 2026-12-06: results and recommendation

**Recommendation: adopt with a filter.** On 3.15+ targets, make imports lazy when the importer is in `bake`, `bakelib`, `_bake_launcher`, a known dependency or the standard library, and keep everything else eager (the user's `bakefile.py`, its sibling modules, unknown packages). It keeps 94% or more of the `all` saving (30 to 33% of child CPU) with no behaviour change found, while `all` changes what a `bakefile.py` does in four ways and fails 3 e2e cells. Draft: [ADR 0021](../../../../docs/adr/0021-pep-810-lazy-imports-with-a-filter.md) (proposed). Shipping: [08](08-ship-pep-810-filter.md).

**Setup.** Python 3.15.2, a scratch venv with this branch's `bakefile[lib]` installed (not editable), scripts in `/tmp/startup-lean-pep810/` (outside the repo). The re-invoked process is run as `python -P <wrapper> bake.cli.bake <args>` with `_BAKE_REINVOKED=1`; the wrapper sets the mode with `sys.set_lazy_imports("all")` and, for the filters, `sys.set_lazy_imports_filter(importer -> top-level package in allowlist)`, then `runpy.run_module(..., run_name="__main__")`. Modes: `off`; `all`; `filter` (bake's packages plus known dependencies: typer, click, rich, pydantic, pydantic_core, pydantic_settings, typing_extensions, typing_inspection, annotated_types, annotated_doc, loguru, orjson, dotenv, yaml, filelock, beautysh, shellingham, markdown_it, mdurl, pygments, keyring, pathspec, tenacity, zerv, jaraco, more_itertools, colorama, editorconfig, uv, ruff, ty, and `__main__`); `filter+stdlib` (the same plus `sys.stdlib_module_names`). Machine load: 55 to 120 (other agents' test runs); every timing is paired and interleaved in random order per round.

**Module counts** (`sys.modules` at `command_start` from `_BAKE_STARTUP_TRACE`; at exit in parentheses):

| case                                     | off       | all       | filter    | filter+stdlib |
| ---------------------------------------- | --------- | --------- | --------- | ------------- |
| `bake hello`, plain                      | 478 (479) | 293 (306) | 331 (344) | 293 (306)     |
| `bake -vvv hello`                        | 507       | 327       | 367       | 327           |
| `bake hello`, bakelib (6 names imported) | 573 (574) | 335 (351) | 380 (396) | 338 (354)     |
| `bakefile env greeting`                  | 490       | 293       | 331       | 293           |

**Paired timing** (child user+sys CPU, median of 40 rounds, saving against `off` with a bootstrap 95% interval; wall time is reported but too noisy at this load to rank modes):

| scenario               | off CPU | all                     | filter                  | filter+stdlib           |
| ---------------------- | ------- | ----------------------- | ----------------------- | ----------------------- |
| `bake hello`, plain    | 316ms   | 91ms (84 to 97), 29%    | 65ms (63 to 69), 21%    | 94ms (86 to 98), 30%    |
| `bake hello`, bakelib  | 429ms   | 149ms (143 to 155), 35% | 115ms (109 to 122), 27% | 140ms (132 to 145), 33% |
| `bake --help`, bakelib | 390ms   | 131ms (114 to 143), 34% | 101ms (92 to 109), 26%  | 124ms (111 to 130), 32% |

Absolute CPU is higher than the review's (load), but the plain `all` saving matches its 27%. `bake bench-startup` compares two builds, not modes, so it cannot express this comparison; the paired harness above times the same phase (the re-invoked process) instead.

**Behaviour, 30 cases per mode** (exit code, stdout and stderr compared after masking times): plain `hello`, `hello --name`, `--help`, `--version`, unknown command, `-v`, `-vvv`, `--dry-run`; bakelib `hello`, `--help`, `lint --help`, `--dry-run clean`; a task that reads a settings field with and without its env var; failing task (exit 3); crashing task (rich traceback); a task logging through stdlib `logging` and loguru, plain, with `-v` and with `BAKE_LOG=DEBUG`; `ctx.run`; `bakefile env`, `export`, `--version`, `--help`, `find-python`; and three side-effect fixtures below. `filter` and `filter+stdlib` match `off` in all 30. `bakelib --dry-run clean` prints a Python set whose order changes run to run in `off` too (hash seed), so it is not a difference.

Every difference under `all`, all from deferring the user's own imports:

1. A sibling module imported at the top of `bakefile.py` and used only in a task fails at first use: `ModuleNotFoundError: No module named 'helpers'`, because bake takes the bakefile's folder off `sys.path` after load.
2. A sibling module that registers commands on the bakebook at import (`from bakefile import bakebook; @bakebook.command()`) never runs: "No such command 'extra'", exit 2.
3. Import-time side effects in such a module never happen (an env var it sets reads `None`).
4. A missing dependency no longer fails the load: `bake hello` succeeds, a task using it fails with a traceback, and the automatic `uv sync` retry never runs.

**Startup e2e matrix** (47 cells, `STARTUP_E2E_FULL=1`, mode forced through a `sitecustomize` on `PYTHONPATH` in every Python child, so the first process too; `-I` probes stay eager): `off` 47 passed; `filter` 47 passed; `filter+stdlib` 47 passed; `all` 3 failed (`test_bake_heals_a_project_venv_missing_a_dependency` and `test_bake_reports_a_project_lock_behind_pyproject` in `test_project_states.py`, `test_bake_reports_an_inline_header_ahead_of_its_lock` in `test_inline.py`), all difference 4: the bakefile's unused import of a missing package no longer raises at load.

**Side-effect hunt.** Loguru setup (ADR 0020): log output identical in all modes, plain, `-v` and `BAKE_LOG`. Settings reading the environment: identical (the `Bakebook` is built at bakefile import, which stays eager under the filters). Import-time registration in `bakefile.py`: safe under the filters, broken under `all` (2). Errors moving from import to first use: under the filters only inside bake and known dependencies, which are installed together, and the e2e cells for gutted and half-installed environments still pass because the healing probe (`-I -c "import bake.cli.bake"`) stays eager. Imports inside `try` blocks and functions are never lazy (PEP 810), so optional-import fallbacks are unaffected.

**Why `filter+stdlib` over `filter`.** `filter` leaves imports made by the standard library eager, which costs 38 to 42 modules and 25 to 30ms for no behaviour gained in any case; standard-library imports cannot reach the user's modules. Shipping needs a stdlib-only bootstrap in the re-invocation that sets the filter before `bake` is imported (a `-X lazy_imports` flag cannot carry a filter); ticket 08 has the design and the checks.

**What this means for ticket 06.** On 3.15+ the filter already loads bakelib's modules on first use (a bakelib `bake hello` is 338 modules against 293 for a plain one, against 573 against 478 eager), so lazy exports in bakelib add little there. Ticket 06 stays worth doing for 3.11 to 3.14, where it is the only way to get its 22 to 38ms; its scope is unchanged, but measure its before and after with lazy imports off (or on 3.14), and its ADR should say lazy exports serve 3.11 to 3.14 and are compatible with ADR 0021 (bakelib is in the filter's allowlist). Ticket 06 is unblocked.
