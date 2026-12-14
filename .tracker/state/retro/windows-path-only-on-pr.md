# The Windows path runs only on a pull request

Label: Information access
Seen: 2026-12-14
Missed: 0

The Windows branch of `src/bakelib/bakebooks/misc/clean.py` (a helper deletes the running venv after bake exits) runs for real only on the `windows-latest` CI job, which `ci.yml` starts only on `pull_request`.
