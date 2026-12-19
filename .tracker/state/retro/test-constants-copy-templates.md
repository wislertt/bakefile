# Test constants copy managed template values

Label: Repeated work
Seen: 2026-12-19 (`2026-12-19-bakefile-tools.md`)
Seen: 2026-12-19 (`2026-12-19-small-fixes.md`)

A change to a managed template needs `bake update-expected` plus hand edits to constants that copy the template: `ubuntu-latest` in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`, `tests/unit/bakelib/spaces/base/test_managed_content.py` and `tests/unit/bakelib/managed_content/test_templates.py`, `MISE_PIN` in `test_zerv_flow.py` after every `bake update -ff`, and `SPACE_LINES` in `test_managed_content.py` for `_get_gitignore_lines`.
