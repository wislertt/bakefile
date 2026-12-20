# 03: `Regressed-in` PR check and squash message

Status: resolved

**Blocked by:** None (can start immediately).

## What to build

A fix PR's `Regressed-in: vX.Y.Z` line is validated before merge and reaches `main` as a trailer of the squash commit, as the spec's Decisions (3) and "The `Regressed-in` PR check" say. `bake check-regressed-in` reads the PR body and fails on a malformed value, a tag missing on the remote, or a `Regressed-in:` line outside the trailer block. `SquashMergeGitHubSettingsSpace` declares `squash_merge_commit_message: PR_BODY` for every repo.

The command is a method of `DeployEventsSpace`. Ticket 02 creates that class; if this ticket starts first, it creates the class with only this command in the module ticket 02 names, and the second of the two to merge into `integration/dora` keeps both class bodies. Ticket 05 renders `regressed-in.yml`.

## Files

- `src/bakelib/spaces/github_settings/space.py`: `COMMIT_MESSAGES` becomes `PR_BODY`.
- `bakefile.py`: drop the `_get_github_repository_settings()` override that replaced the same entry.
- `src/bakelib/spaces/deploy_events/regressed_in.py` (new): parse with `git interpret-trailers --parse`, check the value, check the tag with `git ls-remote --tags origin`.
- `src/bakelib/spaces/deploy_events/space.py`: the `check-regressed-in` command, reading the body from an option that defaults to an environment variable.
- Any `.expected` snapshot of `.github/settings.yml` (`bake update-expected`).
- `tests/unit/bakelib/spaces/deploy_events/test_regressed_in.py` (new), `tests/unit/bakelib/spaces/github_settings/test_github_settings.py`, `tests/integration/fixtures/bakelib/test_regressed_in.py` (new).

## Acceptance criteria

- [x] `SquashMergeGitHubSettingsSpace` declares `PR_TITLE` and `PR_BODY`; bakefile's rendered `.github/settings.yml` is unchanged by dropping its override.
- [x] A body with no trailer passes.
- [x] A body ending in its own paragraph `Regressed-in: v1.2.3`, with the tag on the remote, passes.
- [x] A missing tag fails, naming the tag.
- [x] `Regressed-in: 1.2.3`, `Regressed-in: v1.2`, and `Regressed-in: v1.2.3-rc1` fail, naming the expected form.
- [x] A `Regressed-in:` line glued to body text, or followed by another paragraph, fails with a message saying to put it in its own last paragraph (the grilling's verified case).
- [x] Two trailers naming two releases pass when both tags exist.

## Tests

- Integration: a temp repo with a local bare `origin` holding tags, real `git interpret-trailers` and `git ls-remote`.
- Unit: every line with `ctx.run` mocked, and the declared repository settings.

## Comments

- 2026-12-19, implement run: built `check-regressed-in` on a new `DeployEventsSpace` (only this command), body from `--body` or the `PR_BODY` variable; trailers parsed with `git interpret-trailers --parse --no-divider`, tags checked with one `git ls-remote --tags origin`. `bakelib/__init__.py` does not export `DeployEventsSpace` yet, left to ticket 02.
- 2026-12-20, final review fix: `SquashMergeGitHubSettingsSpace` declares `PR_BODY` only when the bakebook records deploy events (`_records_deploy_events()`), else `COMMIT_MESSAGES` as on `main`; bakefile's own bakebook lists `DeployEventsSpace`, so its `.github/settings.yml` keeps `PR_BODY`.
