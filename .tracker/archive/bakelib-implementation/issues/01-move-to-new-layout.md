# 01: Move bakelib to the new package layout

Status: resolved

Blocked by: None (can start immediately)

Spec: [bakelib restructure](../spec.md). Decided in: [Package layout](../../bakelib-restructure/issues/09-package-layout.md), [Baseline](../../bakelib-restructure/issues/01-baseline-decisions.md).

**What to build:** bakelib's modules, Spaces and templates move into their final homes, grouped by kind then topic (`spaces`, `factories`, `bakebooks`, plus `managed_content`, `refreshable_cache`, `utils`), so every later ticket lands in its final place and its diff shows behaviour only. This is a pure move: no class is renamed, no behaviour changes, and a downstream `bakefile.py` that imports from the top-level `bakelib` keeps working. Imports from old private module paths break (no aliases).

- [x] `spaces` groups: `base`, `python`, `rust`, `lib`, `github_actions`, `dvc`, `misc`, as in the Package layout decision; `node` and `factories` are created by their own tickets
- [x] `bakebooks` groups: `environ`, `secret`, `misc` (`meta` comes with ticket 15)
- [x] `bakelib.publisher` dissolves: the Publisher ABC goes to the lib group, PyPI to Python, crates to Rust
- [x] The Spaces' params module merges into the private top-level params module
- [x] `Fetch`, gitignore rendering and the brew and mise helpers leave the Spaces package for `utils` (brew and mise helpers private); `utils` holds plain functions only, and no Utils-kind class lives there
- [x] `BaseSpace` stays one public class, its internals split into private modules by concern (versioning, tools and setup, lint, Migrations, managed content, gitignore); `Migration` lives in the base group
- [x] DVC splits into a Space module and a report and remedy module
- [x] Each group's templates sit in that group's `managed/` folder; template expected files and block-name snapshots move with them and their content is unchanged
- [x] Tests move to mirror the new layout; the test diff is moves and import updates only
- [x] `mc sync` on bakefile's own repo changes only `template =` lines in `bake.lock` (ADR 0006)
- [x] Docs that name module paths (architecture reference, bakebook README, CONTRIBUTING, tests README) point at the new paths
- [x] `bake lint` and `bake test` pass

## Comments

- 2026-11-28: `BaseSpace` is split as a linear chain of private bases, one per module in `spaces/base/`: `_core` (`CleanUtils` + `Bakebook`, not-available helpers, test stubs, `_bake_command`) → `_versioning` → `_migrations` (built-in `RemovePrettierConfig`) → `_gitignore` → `_managed_content` (`bake_manage_content` field, `mc` commands) → `_lint` (`OXFMT_SUFFIXES`) → `_tools` (setup-dev, update, tools) → `BaseSpace` in `space.py` (empty body). Later tickets that touch `BaseSpace` edit the concern's module; `_core` is a seventh concern not named in the decision.
- 2026-11-28: Template homes: gitignore and oxfmt in `spaces/base/managed/`; every workflow plus `releaserc.mjs` in `spaces/github_actions/managed/`; `renovate.json5` already in `spaces/misc/managed/` (RenovateSpace's final home), so `GitHubActionsTools` declares it as `ManagedFile("bakelib.spaces.misc", ...)` until ticket 02 moves it to `RenovateSpace`.
- 2026-11-28: `CleanUtils` and `GitHubActionsEnvVars` (unrenamed) are in `bakebooks/misc`, `SecretUtils` in `bakebooks/secret`. Not exported top level yet (ticket 02); the docs site points at `bakelib.bakebooks.secret` for `SecretUtils` and should switch to `from bakelib import SecretUtils` once exported.
- 2026-11-28: Small helpers went to their only user rather than `utils`: `VENV_BIN` to `spaces/python/space.py`, `check_rust_version_matches_stable` to `spaces/rust/space.py`, `print_subprocess_output` to `spaces/lib/space.py`, `orjson_default` to `spaces/base/_tools.py`. Their old `test_utils.py` is split to follow them.
- 2026-11-28: ADR 0006 still cites `bakelib.space:ci.yml` as the key-format example; left as the historical record.
