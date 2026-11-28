# 07: Managed .pre-commit-config.yaml

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** `BaseSpace` manages `.pre-commit-config.yaml`, so repos stop copying it, and Spaces add their own hooks the way they add gitignore templates.

- [ ] Template holds pre-commit-hooks (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files), gitleaks and the local `bake lint` hook
- [ ] Each hook `rev` is an editable block so Renovate bumps survive; a trailing editable block takes repo hooks
- [ ] A cooperative hook method on `BaseSpace` lets Spaces contribute hooks; `DvcSpace` contributes `dvc-push`
- [ ] `pre-commit install` stays unconditional in `setup-dev`
- [ ] Expected file and block-name snapshot, plus an `@DvcSpace` expected file
- [ ] bakefile's own config is taken over (`mc sync --force` if headerless) with its repo hooks in the editable block
- [ ] Bakebook README and docs-site page updated
