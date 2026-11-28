# 02: Slim BaseSpace

Type: grilling

Status: open

Blocked by: None

## Question

What does every project need from `BaseSpace`, and what leaves it?

Candidates to move out, with evidence in the [repo survey](../research/repo-survey.md):

- `test`, `test_all`, `test_integration` and `version`: stubbed or excluded through `__exclude_command_methods__` in agent-home, xbrain and company Terraform and monorepo roots. Move into the Spaces that have tests or a version source?
- The blanket `brew upgrade` in platform tool setup, and the upgrades inside `_setup_tools`: dotfiles overrides both without `super()`. Upgrades belong in `update` only?
- `pre-commit install` in `_setup_project`: ai-coding-crash-course skips the whole method to avoid it.
- `_assert_tools` only prints a missing tool; dotfiles adds a failing check.
