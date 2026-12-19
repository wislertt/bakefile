# Test constants copy managed template values

Label: Repeated work
Seen: 2026-12-19 (`2026-12-19-bakefile-tools.md`)
Seen: 2026-12-19 (`2026-12-19-small-fixes.md`)

A change to `_get_gitignore_lines` needs a hand edit to `SPACE_LINES` in `tests/unit/bakelib/spaces/base/test_managed_content.py`, which copies its lines.
