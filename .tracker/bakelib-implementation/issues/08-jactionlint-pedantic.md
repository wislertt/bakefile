# 08: Workflow templates pass jactionlint pedantic, then the default flips

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Split GitHubActionsTools](../../bakelib-restructure/issues/03-split-github-actions.md).

**What to build:** every workflow bakelib renders passes jactionlint pedantic, and `GitHubActionsSpace` lints with pedantic by default.

- [ ] Every workflow template's rendered output passes pedantic (about 67 findings across 7 templates at planning time: `require-shell`, `mutable-runner-label`, `undocumented-permissions`, `template-injection`, `self-repository`, `secrets-outside-env` and others)
- [ ] Runner labels become fixed versions (`ubuntu-24.04`) inside the existing editable `runs-on` blocks; no block renamed (snapshots unchanged); no managed `jactionlint.yaml`
- [ ] A test runs the rendered template cases through pedantic
- [ ] `jactionlint_profile` defaults to `"pedantic"`, then bakefile's own workflows pass `bake lint`
- [ ] Expected files regenerated and reviewed; docs mention the default
