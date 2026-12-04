# 12: New editable parts and release_branch

**What to build:** Template parts that differ between repos become editable, and one `release_branch` setting drives every place the release branch appears (spec: Template conventions, Settings, user stories 30 to 38).

**Blocked by:** 11

**Status:** resolved

- [x] `concurrency` and `permissions` are editable in every workflow
- [x] semantic-pull-request has an editable `events` block and is named `semantic-pull-request`
- [x] Every pre-commit hook has an options block and the config has a top-level `exclude` block
- [x] renovate `extends` is editable
- [x] The whole trivy `with:` block is editable
- [x] `release_branch` (default `main`) feeds `releaserc.mjs`, the cd events default and the zerv versioning jobs; a test renders a non-`main` branch everywhere
- [x] Expected outputs and snapshots updated; `jactionlint` passes

## Comments

- `test.yml` and `pre-commit.yml` workflow blocks (`concurrency`, `permissions`) are delivered by ticket 14, which rebuilds those two templates; this ticket covers every other workflow.
- publish.yml gets an empty `concurrency` block (a reusable workflow had none, so the default stays none).
- Pre-commit names: `rev` blocks follow the pin convention as `pin_<owner>_<repo>` (no job in a pre-commit file); each hook's options block is `<hook id>_options`, so `check_yaml` became `check_yaml_options` and the inline `max_kb` became `check_added_large_files_options` holding the whole `args:` line. Added both to the naming table in "Rules for templates".
- `trivy_scan_with` keeps its name but now holds the whole `with:` key; a stored value from before (extra inputs only) would replace the defaults, called out in the release notes.
- `release_branch` lives on `ZervFlowGitHubActionsSpace` and feeds `.releaserc.mjs`, cd's `events` default and `allowed_workflow_dispatch_branches` in `cd-versioning.yml`; ci's versioning jobs hard-code no release branch (`develop` in `check-pre-release` is the pre-release branch, unrelated).
