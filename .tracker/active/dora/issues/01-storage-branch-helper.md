# 01: Storage branch helper

Status: ready-for-agent

**Blocked by:** None (can start immediately).

## What to build

One bakelib helper that adds and deletes files on a data-only branch of `origin` in one commit, as the spec's "Storage branch" and "Threat model" sections say: git plumbing with a temporary index, the checkout untouched; the first write creates the branch as an orphan with no parent; a non-force push, rebuilt from the new tip and retried on a non-fast-forward rejection (10 attempts, 0 to 0.5 s jitter); deletes chosen by a predicate run against each fresh tip; a commit whose tree equals its parent's skipped; any other rejection stopped with an error naming the branch, the `bake_data_branch` setting and git's message.

The helper takes the branch name as an argument; the setting itself lives on `DeployEventsSpace` (ticket 02).

## Files

- `src/bakelib/utils/data_branch.py` (new): the helper and its error.
- `tests/unit/bakelib/utils/test_data_branch.py` (new): every line, with `ctx.run` mocked.
- `tests/integration/fixtures/bakelib/test_data_branch.py` (new): real git against a local bare remote.

## Acceptance criteria

- [ ] The first write to an absent branch makes a root commit holding only the given files; no file or history of `main` is reachable from it.
- [ ] A later write keeps every existing file and adds the new ones; a delete predicate removes only the paths it matches in the tip it was run against.
- [ ] Two clones writing at once both land, with no file lost (the grilling's race: 10 writers, two clones, one root commit, 10 files); a prune racing writers keeps every new file.
- [ ] A write that changes nothing creates no commit and pushes nothing.
- [ ] The checkout's HEAD, index, a staged file and a dirty file are unchanged after a write.
- [ ] `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES` and `GIT_NAMESPACE` set in the caller's environment change nothing.
- [ ] A `.gitattributes` clean filter in the checkout does not run (`hash-object --no-filters`); a pre-push hook in the checkout does not run.
- [ ] The helper refuses a branch name `git check-ref-format --branch` rejects, the checked-out branch, and the remote's default branch, before any push.
- [ ] The push is `<commit>:refs/heads/<branch>`, never forced.
- [ ] A rejection that is not a fast-forward failure (a `pre-receive` hook on the bare remote printing GitHub's ruleset message, `GH013`) stops at once with the named error; the test asserts the branch and setting names appear.
- [ ] The real push rejection text, and GitHub's `GH013` wording, are checked against git and GitHub's docs, and the test fixtures use that text; the ticket's comment says what was checked.

## Tests

- Integration: a temp clone with a local bare `origin` per test, pushes for real (this is the push the grilling could not run). Racing writers as two processes or threads on two clones.
- Unit: rejection parsing, retry count and jitter bounds, empty-commit skip, ref-name refusals, environment scrubbing, with `ctx.run` mocked.
