# 10: bakelib lazy imports

Status: resolved
Blocked by: 03

Spec: [../spec.md](../spec.md), phase 5.

## What to build

A `bakefile.py` that uses bakelib stops paying for dependencies no task in the run uses. keyring, pathspec, tenacity and zerv, plus anything else the baseline report (ticket 03) shows above a few ms and not needed at load, move into the functions that use them. Public names stay importable from the same modules; type-only imports move under `TYPE_CHECKING`. A missing optional dependency raises the same error as today, at the point of use.

## Acceptance criteria

- [x] Import-budget blocklist (fast test, from the trace): `bake --help` with a `bakefile.py` that uses bakelib's common Spaces loads none of the moved modules; entries added in this commit.
- [x] A task that needs a moved dependency still works (existing tests), and a missing optional dependency gives the same error text at use.
- [x] Every public bakelib name still imports from its current module.
- [x] `bake bench-startup` gain recorded in the ticket comments.

## Comments

- 2026-12-06: Moved into the functions that use them: keyring (`KeyringCache` methods), tenacity (`RefreshableCache.__init__`, `catch_refresh`, `acatch_refresh`, `run_rustup_update`, `BaseLibSpace` publish token), pathspec (`remove_git_clean_candidates`), filelock (`machine_lock`), yaml (`PreCommitSpace._config_hook_types`) and zerv (`_versioning`, `PythonSpace`, `RustSpace`). Type-only uses (`FileLock`, `RetryCallState`, zerv's `StandardSchema` and `OutputFormat`) sit under `TYPE_CHECKING` with quoted annotations, checked on Python 3.11 where annotations are eager. filelock and yaml were not in the ticket's list but showed 12 to 24ms and 16ms in the baseline and the importtime run.
- Test: `tests/unit/startup/test_bakelib_import_budget.py` runs the installed `bake --help` on a project-level `bakefile.py` that imports `PythonLibSpace`, `GitHubActionsSpace`, `PreCommitSpace`, `RustLibSpace`, `CleanUtils` and `SecretUtils`, with `VIRTUAL_ENV` set to the test interpreter so it runs in one process, and checks the `command_start` module set against the blocklist `filelock, keyring, pathspec, tenacity, yaml, zerv`. Tests that patched `bakelib...cache.kr` or `bakelib.spaces.base._versioning.zerv` now patch `keyring.delete_password`, `zerv.flow` and `zerv.render`.
- Only third-party names left these modules (`kr`, `zerv`, `FileLock` and the like); no bakelib name moved, and `tests/unit/bakelib/test_init.py` still covers every `bakelib` export. Without `bakefile[lib]`, `import bakelib` now succeeds and the task that needs the extra raises `ModuleNotFoundError: No module named 'pathspec'` (or `tenacity`, `keyring`, `zerv`) when it runs, the same text as the old import-time error (checked by hand in a `uv run --isolated --no-dev` env).
- Bench, `bake bench-startup -a ref:c0cc18a3 -b checkout -s bakelib -s help -n 15`, median ms, busy machine. Loading `bakefile.py` (`reinvoked handover in_process`): `bake hello` 278 to 133, `bake --help` 217 to 144. Totals: `bake hello` 1536 to 1148, `bake --help` 1401 to 1331 (totals are inside the noise of the two `import bake` phases). `-X importtime` cumulative `bakelib` in the child: 389 to 211ms (`hello`), 260 to 227ms (`--help`).
