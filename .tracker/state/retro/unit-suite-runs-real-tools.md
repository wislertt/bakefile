# The unit suite runs real tools

Label: Stale steering
Seen: 2026-12-17 (`2026-12-17-script-env-follows-lock.md`)
Seen: 2026-12-17 (`2026-12-17-pending-migrations-and-clean-dry-run-review-fix.md`)

`tests/README.md` says `tests/unit/` runs nothing outside the test process, but `tests/unit/bake/manage/test_find_python.py` runs real `uv add`, `uv lock` and `uv sync`, and `test_strip_matches_real_mise_list_keys` (`tests/unit/bakelib/spaces/base/test_base_space.py`) and `_mise_executable` in `src/bakelib/managed_content/testing.py` run real mise.
