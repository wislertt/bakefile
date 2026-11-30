# 02: Slim BaseSpace

Type: grilling

Status: resolved

Blocked by: None

## Question

What does every project need from `BaseSpace`, and what leaves it?

Candidates to move out, with evidence in the [repo survey](../research/repo-survey.md):

- `test`, `test_all`, `test_integration` and `version`: stubbed or excluded through `__exclude_command_methods__` in agent-home, xbrain and company Terraform and monorepo roots. Move into the Spaces that have tests or a version source?
- The blanket `brew upgrade` in platform tool setup, and the upgrades inside `_setup_tools`: dotfiles overrides both without `super()`. Upgrades belong in `update` only?
- `pre-commit install` in `_setup_project`: ai-coding-crash-course skips the whole method to avoid it.
- `_assert_tools` only prints a missing tool; dotfiles adds a failing check.

## Answer

Resolved in a grilling session (2026-11-28). BaseSpace is not slimmed: nothing leaves it. It is fixed in four places instead.

- **Stays as is.** `test`, `test_integration`, `test_all` and `version` stay in BaseSpace: many Spaces have tests, and a version from git works in any repo. `setup-dev` keeps upgrading platform tools (brew, mise, uv python) while the repo level stays locked; `update -f`/`-ff` already skip upgrades. No pre-commit or other Space is split out; oxfmt and bun stay.
- **"No tests" is declared once, by exclusion.** A repo without tests lists `test`, `test_all` and `test_integration` in `__exclude_command_methods__` and writes no empty `test` stub. `assert-setup-dev` skips its test step when `test` is excluded, and an exclude entry that matches no method fails at load (xbrain lists `test-all` and `test-integration`, which match nothing, so those commands still show).
- **`assert-setup-dev` fails on a missing tool.** `_assert_tools` reports every missing tool, then exits non-zero; an unexpected location stays a warning.
- **Version from git by default.** BaseSpace's default `_get_version` reads git through zerv with `_version_schema` instead of raising, and still raises outside a git repo; `_set_version` stays a no-op. Python and Rust keep overriding it. Implemented as its own slice: test no repo, no tags, a shallow CI clone, and a stack override.
- **BaseSpace manages `.pre-commit-config.yaml`.** The template holds pre-commit-hooks (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files), gitleaks and the local `bake lint` hook, each `rev` an editable block so Renovate bumps survive, plus a trailing editable block for repo hooks (`nb-to-py`, `typecheck`). Spaces add hooks through a hook method, the way they add gitignore templates (DvcSpace contributes `dvc-push`). `pre-commit install` stays unconditional.

Evidence: 11 personal repos carry a near-identical pre-commit config (only `dvc-push`, `nb-to-py` and `typecheck` differ; content-factory lacks gitleaks). xbrain and agent-home both stub `test` and exclude it, because `assert-setup-dev` calls `self.test()` and the base stub exits 1.
