# Tests keep hand-written copies of lists and text

Status: needs-triage

Label: Repeated work, Automated checks.

## Space and managed-file lists

Sightings: 2026-12-15, 2026-12-20, 2026-12-23.

A new Space or managed file is added by hand to:

- three places in `src/bakelib/__init__.py`;
- `EXPORTS` in `tests/unit/bakelib/test_init.py`;
- the lists in `docs/site/bakelib/managed-content.mdx` and `docs/site/bakelib/spaces.mdx`;
- `FILES_ONLY_SPACES` in `tests/unit/bakelib/spaces/base/test_files_only.py` and `REPO_ROOT_ONLY_SPACES` in `tests/unit/bakelib/spaces/base/test_repo_root_only.py`;
- `BASE_FILES` and the diamond test in `test_managed_content.py`, and `REPO_LEVEL` in `test_non_root_bakebook_managed_files.py`;
- for a new workflow, the list in `test_every_workflow_template_has_a_pedantic_case` (`tests/unit/bakelib/managed_content/test_templates.py`).

## Fixed text of `contributing.md`

Sightings: 2026-12-23, 2026-12-24, 2026-12-24.

`tests/unit/bakelib/factories/test_contributing.py` and `tests/unit/bakelib/factories/utils.py` hold the text by hand, beside the templates and `src/bakelib/factories/_docs/base-factory.md`. `bake update-expected` rewrites none of them.

## Modules listed in `no_local_mise_tools`

Sightings: 2026-12-24, four times.

A module that imports `local_mise_tools` or `mise_file_listing` by name needs an entry in `no_local_mise_tools` (`tests/unit/conftest.py`), or its unit tests read this checkout's real mise config or run the real mise. Patch `_mise._list_local_mise_tools` once instead, so that no module list is needed.

## `flaky_on_*_ci` never retries

Sighting: 2026-12-24. Wrong result, confirmed by reading the code.

`isolate_github_actions` (`tests/utils/fixtures.py`) sets `bake_settings.ci` to False in every test. The wrapper of `flaky_on_macos_ci` and `flaky_on_windows_ci` (`tests/utils/misc.py`) reads it when the test runs, so neither mark retries in CI. `tests/e2e/examples/test_clean_machine.py` reads it at import for that reason.

## Text of the total line

Sighting: 2026-12-24.

12 unit and 2 integration test files write out the text of the total line (`✗ 2 passed, 1 failed  2.4s`), so one change of its look edits them all. Hold it once in a helper in `tests/utils/`. A test that reads a child `bake` picks the marks from the child's output, since the child can print `ASCII_MARKS` on Windows.
