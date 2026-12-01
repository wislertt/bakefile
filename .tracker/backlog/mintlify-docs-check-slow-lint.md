# MintlifySpace: run docs-check in slow lint only

Status: needs-triage

Raised on 2026-11-30 while moving zerv and leetcode-py to `MintlifySpace` (bakelib 0.0.93). Follows [13: MintlifySpace](../archive/bakelib-implementation/issues/13-mintlify-space.md), which put `docs-check` in `_lint_fast`.

## Problem

`MintlifySpace._lint_fast` calls `docs_check()` (`mint broken-links`), so plain `bake lint` runs it. The managed `.pre-commit-config.yaml` hook runs `bake lint`, so the link check runs on every commit. The cost depends on the size of the docs site:

- zerv `docs/site`: about 1.5s.
- leetcode-py `docs/site` (thousands of generated problem pages): about 21s. leetcode-py's `check-consistency` also calls `lint()`, so it pays the cost again.

Broken links depend on the whole site, not on the files in a commit, so a per-commit check gains little. A network-free but slow check fits the slow tier, the same as `RustSpace` clippy and `GitHubActionsSpace` `jactionlint --online`.

## Proposal

- Move `self.docs_check()` from `MintlifySpace._lint_fast` to `MintlifySpace._lint_slow`. CI already runs `bake lint --slow` (managed `pre-commit.yml`), so CI still catches broken links.
- `_get_required_cli_tools` still lists `mint`, since `bake docs` needs it.
- Update the `lint` CLI-seam test in `tests/unit/bakelib/spaces/misc/test_mintlify.py` (fast lint does not run it; `lint -s` does).
- Docs: `docs/site/bakelib/spaces.mdx` lines that say `bake lint` runs `docs-check` should say `bake lint --slow`.
- Release note: a behaviour change for repos that relied on plain `bake lint` checking links.

## Downstream

leetcode-py and zerv pick it up with the next bakefile bump; no repo change needed.
