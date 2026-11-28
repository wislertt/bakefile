# 13: MintlifySpace

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a docs repo adds `MintlifySpace` and gets `bake docs` (dev server) and broken-link checks in `lint`.

- [ ] Confirm the current Mintlify CLI package name (`mintlify` or `mint`) from its official docs before fixing it
- [ ] `MintlifySpace(BaseSpace)` in `spaces/misc`: CLI through mise, `docs` and `docs-check`, `docs-check` runs in `lint`
- [ ] Docs directory is a field defaulting to `docs/site`
- [ ] Manages no `docs.json`, pages or `.mintignore`
- [ ] CLI-seam tests for both commands, the field and `lint`
- [ ] bakefile's own `bakefile.py` uses it in place of hand-written docs commands
- [ ] Exported; docs-site page, README
