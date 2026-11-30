# 13: MintlifySpace

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a docs repo adds `MintlifySpace` and gets `bake docs` (dev server) and broken-link checks in `lint`.

- [x] Confirm the current Mintlify CLI package name (`mintlify` or `mint`) from its official docs before fixing it
- [x] `MintlifySpace(BaseSpace)` in `spaces/misc`: CLI through mise, `docs` and `docs-check`, `docs-check` runs in `lint`
- [x] Docs directory is a field defaulting to `docs/site`
- [x] Manages no `docs.json`, pages or `.mintignore`
- [x] CLI-seam tests for both commands, the field and `lint`
- [x] bakefile's own `bakefile.py` uses it in place of hand-written docs commands
- [x] Exported; docs-site page, README

## Comments

- 2026-11-28: The CLI package is `mint` (`npm:mint` in mise; `mint dev`, `mint broken-links`). Mintlify calls `mintlify` legacy and says not to install it in scripts or CI. Source: https://www.mintlify.com/docs/installation and https://mintlify.com/docs/cli. bakefile's `.mise.toml` now lists `npm:mint`; repos still on `npm:mintlify` (zerv, leetcode-py) should drop it when they adopt `MintlifySpace` (no Migration ships for it).
- 2026-11-28: The docs directory field is `mintlify_docs_dir` (prefixed because Bakebook fields read env vars, so a bare `docs_dir` would read `DOCS_DIR`). `docs-check` runs in `_lint_fast`, so plain `bake lint` needs `mint` installed. No glossary entry: the glossary names kinds, not individual Spaces.
