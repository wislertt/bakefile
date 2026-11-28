# 12: TrivySpace

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md).

**What to build:** a repo adds `TrivySpace` and can scan locally with `bake scan`, without slowing `lint`.

- [ ] `TrivySpace(BaseSpace)` in `spaces/misc`: trivy through mise, a `scan` command, not part of `lint`
- [ ] Independent of `SecurityGitHubActionsSpace`
- [ ] CLI-seam tests: tool declared, `scan` runs trivy, `lint` does not
- [ ] Exported; glossary if needed, docs-site page, README
