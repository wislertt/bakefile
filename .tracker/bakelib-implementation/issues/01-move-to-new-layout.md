# 01: Move bakelib to the new package layout

Status: ready-for-agent

Blocked by: None (can start immediately)

Spec: [bakelib restructure](../spec.md). Decided in: [Package layout](../../bakelib-restructure/issues/09-package-layout.md), [Baseline](../../bakelib-restructure/issues/01-baseline-decisions.md).

**What to build:** bakelib's modules, Spaces and templates move into their final homes, grouped by kind then topic (`spaces`, `factories`, `bakebooks`, plus `managed_content`, `refreshable_cache`, `utils`), so every later ticket lands in its final place and its diff shows behaviour only. This is a pure move: no class is renamed, no behaviour changes, and a downstream `bakefile.py` that imports from the top-level `bakelib` keeps working. Imports from old private module paths break (no aliases).

- [ ] `spaces` groups: `base`, `python`, `rust`, `lib`, `github_actions`, `dvc`, `misc`, as in the Package layout decision; `node` and `factories` are created by their own tickets
- [ ] `bakebooks` groups: `environ`, `secret`, `misc` (`meta` comes with ticket 15)
- [ ] `bakelib.publisher` dissolves: the Publisher ABC goes to the lib group, PyPI to Python, crates to Rust
- [ ] The Spaces' params module merges into the private top-level params module
- [ ] `Fetch`, gitignore rendering and the brew and mise helpers leave the Spaces package for `utils` (brew and mise helpers private); `utils` holds plain functions only, and no Utils-kind class lives there
- [ ] `BaseSpace` stays one public class, its internals split into private modules by concern (versioning, tools and setup, lint, Migrations, managed content, gitignore); `Migration` lives in the base group
- [ ] DVC splits into a Space module and a report and remedy module
- [ ] Each group's templates sit in that group's `managed/` folder; template expected files and block-name snapshots move with them and their content is unchanged
- [ ] Tests move to mirror the new layout; the test diff is moves and import updates only
- [ ] `mc sync` on bakefile's own repo changes only `template =` lines in `bake.lock` (ADR 0006)
- [ ] Docs that name module paths (architecture reference, bakebook README, CONTRIBUTING, tests README) point at the new paths
- [ ] `bake lint` and `bake test` pass
