# 12: TrivySpace

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a repo adds `TrivySpace` and can scan locally with `bake scan`, without slowing `lint`.

- [x] `TrivySpace(BaseSpace)` in `spaces/misc`: trivy through mise, a `scan` command, not part of `lint`
- [x] Independent of `SecurityGitHubActionsSpace`
- [x] CLI-seam tests: tool declared, `scan` runs trivy, `lint` does not
- [x] Exported; glossary if needed, docs-site page, README

## Comments

- 2026-11-28: `TrivySpace` lives in `spaces/misc/trivy.py`; `scan` runs `trivy fs --exit-code 1 .` through the overridable `_trivy_scan()`, with trivy in mise and in the required CLI tools. Docs are a list entry plus a `## TrivySpace` section in `docs/site/bakelib/spaces.mdx` (small enough not to need its own page, unlike the Node Spaces' `node.mdx`). No glossary entry: individual Spaces are not glossary terms. No README change: neither the root README nor `src/bake/bakebook/README.md` lists bakelib Spaces.
