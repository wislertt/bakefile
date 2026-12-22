# A new Space needs many hand edits

Label: Repeated work
Seen: 2026-12-15
Seen: 2026-12-20 (`dora/debriefs/2026-12-20-02-follow-up.md`)

Tickets 01 and 04 of `github-settings` each added a Space name by hand to three places in `src/bakelib/__init__.py`, to `EXPORTS` in `tests/unit/bakelib/test_init.py`, and to lists in `docs/site/bakelib/managed-content.mdx` and `docs/site/bakelib/spaces.mdx`. Ticket 01 also edited `FILES_ONLY_SPACES` in `tests/unit/bakelib/spaces/base/test_files_only.py` and `REPO_ROOT_ONLY_SPACES` in `tests/unit/bakelib/spaces/base/test_repo_root_only.py`.

A new managed workflow also needs its name in the hand-written list of `test_every_workflow_template_has_a_pedantic_case` (`tests/unit/bakelib/managed_content/test_templates.py`).
