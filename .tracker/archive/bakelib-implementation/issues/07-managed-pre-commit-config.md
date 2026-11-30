# 07: Managed .pre-commit-config.yaml

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Slim BaseSpace](../../bakelib-restructure/issues/02-slim-basespace.md).

**What to build:** `BaseSpace` manages `.pre-commit-config.yaml`, so repos stop copying it, and Spaces add their own hooks the way they add gitignore templates.

- [x] Template holds pre-commit-hooks (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files), gitleaks and the local `bake lint` hook
- [x] Each hook `rev` is an editable block so Renovate bumps survive; a trailing editable block takes repo hooks
- [x] A cooperative hook method on `BaseSpace` lets Spaces contribute hooks; `DvcSpace` contributes `dvc-push`
- [x] `pre-commit install` stays unconditional in `setup-dev`
- [x] Expected file and block-name snapshot, plus an `@DvcSpace` expected file
- [x] bakefile's own config is taken over (`mc sync --force` if headerless) with its repo hooks in the editable block
- [x] Bakebook README and docs-site page updated

## Comments

- 2026-11-28: The hook method is `_get_pre_commit_hooks() -> dict[str, str]` (hook id to the hook's YAML list item) in `spaces/base/_pre_commit.py`, a new link `_PreCommitSpace` between `_gitignore` and `_managed_content`. `BaseSpace` inserts each hook at the `space_hooks` template hook, sorted by id, as its own editable block `hook_<id>`; Spaces add local hooks only. Besides the two `rev` blocks the template has `max_kb` (inline, for `--maxkb`) and `check_yaml` (check-yaml options), because repos differ there and bakefile needs `exclude: /managed/`. bakefile has no repo hooks beyond `lint`, so its `repo` block is empty.
- 2026-11-28: `TemplateSuite` takes `space_attrs={SpaceCls: {...}}`, class attributes set on the rendering subclass, because `DvcSpace` refuses construction without its remote ClassVars. A later Space that validates at construction uses the same parameter.
