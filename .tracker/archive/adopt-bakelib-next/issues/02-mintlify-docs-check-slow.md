# 02: Mintlify docs-check in slow lint

**What to build:** Plain `bake lint` (and so the pre-commit hook) no longer runs `mint broken-links`; `bake lint --slow` does, so CI still catches broken links (spec: user stories 24, 25).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `MintlifySpace` runs `docs-check` in the slow tier only
- [x] `mint` stays a required CLI tool (`bake docs` needs it)
- [x] The Mintlify lint test shows plain `lint` does not run it and `lint --slow` does
- [x] The bakelib Spaces docs say `bake lint --slow` runs `docs-check`
- [x] A release-note line records the behaviour change

## Comments

`docs-check` moved from `_lint_fast()` to `_lint_slow()`; `mint` stays in `_get_required_cli_tools()` (covered by the existing tools test). Docs updated in `docs/site/bakelib/spaces.mdx` and `docs/site/README.md`.
