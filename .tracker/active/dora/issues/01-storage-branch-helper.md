# 01: Storage branch helper

Status: resolved

**Blocked by:** None (can start immediately).

## What to build

One bakelib helper that adds and deletes files on a data-only branch of `origin` in one commit, as the spec's "Storage branch" and "Threat model" sections say: git plumbing with a temporary index, the checkout untouched; the first write creates the branch as an orphan with no parent; a non-force push, rebuilt from the new tip and retried on a non-fast-forward rejection (10 attempts, 0 to 0.5 s jitter); deletes chosen by a predicate run against each fresh tip; a commit whose tree equals its parent's skipped; any other rejection stopped with an error naming the branch, the `bake_data_branch` setting and git's message.

The helper takes the branch name as an argument; the setting itself lives on `DeployEventsSpace` (ticket 02).

## Files

- `src/bakelib/utils/data_branch.py` (new): the helper and its error.
- `tests/unit/bakelib/utils/test_data_branch.py` (new): every line, with `ctx.run` mocked.
- `tests/integration/fixtures/bakelib/test_data_branch.py` (new): real git against a local bare remote.

## Acceptance criteria

- [x] The first write to an absent branch makes a root commit holding only the given files; no file or history of `main` is reachable from it.
- [x] A later write keeps every existing file and adds the new ones; a delete predicate removes only the paths it matches in the tip it was run against.
- [x] Two clones writing at once both land, with no file lost (the grilling's race: 10 writers, two clones, one root commit, 10 files); a prune racing writers keeps every new file.
- [x] A write that changes nothing creates no commit and pushes nothing.
- [x] The checkout's HEAD, index, a staged file and a dirty file are unchanged after a write.
- [x] `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES` and `GIT_NAMESPACE` set in the caller's environment change nothing.
- [x] A `.gitattributes` clean filter in the checkout does not run (`hash-object --no-filters`); a pre-push hook in the checkout does not run.
- [x] The helper refuses a branch name `git check-ref-format --branch` rejects, the checked-out branch, and the remote's default branch, before any push.
- [x] The push is `<commit>:refs/heads/<branch>`, never forced.
- [x] A rejection that is not a fast-forward failure (a `pre-receive` hook on the bare remote printing GitHub's ruleset message, `GH013`) stops at once with the named error; the test asserts the branch and setting names appear.
- [x] The real push rejection text, and GitHub's `GH013` wording, are checked against git and GitHub's docs, and the test fixtures use that text; the ticket's comment says what was checked.

## Tests

- Integration: a temp clone with a local bare `origin` per test, pushes for real (this is the push the grilling could not run). Racing writers as two processes or threads on two clones.
- Unit: rejection parsing, retry count and jitter bounds, empty-commit skip, ref-name refusals, environment scrubbing, with `ctx.run` mocked.

## Comments

- 2026-12-19, implement: built in `src/bakelib/utils/data_branch.py` as `write_data_branch(ctx, branch, *, message, add, delete, remote, cwd)` and `DataBranchError`. Rejection text checked: git's `--porcelain` line format and the `[rejected]` / `[remote rejected]` summaries against the git-push docs (OUTPUT section), and the reasons git 2.54 printed in the race tests: `[rejected] (fetch first)`, `[rejected] (non-fast-forward)`, `[remote rejected] (incorrect old value provided)` and `[remote rejected] (reference already exists)`. GitHub documents no `GH013` sample; the fixtures use a captured one (renovatebot/renovate `lib/util/git/errors.spec.ts`): `remote: error: GH013: Repository rule violations found for refs/...` and `[remote rejected] (push declined due to repository rule violations)`. Since a remote's lost compare-and-swap has no fixed wording, a `[remote rejected]` push is retried only when the remote tip moved since the fetch; otherwise it stops with the named error. The tip is read with `git ls-remote` and fetched by sha into no ref, so writers sharing a clone never race on a tracking ref. Under `bake -n` the helper runs no git and returns `None`.
