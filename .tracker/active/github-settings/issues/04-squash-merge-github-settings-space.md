# 04: `SquashMergeGitHubSettingsSpace` opts a repo into the squash-merge set

Status: ready-for-agent

**Blocked by:** 01

**What to build:** A repo maintainer lists `SquashMergeGitHubSettingsSpace` in place of `GitHubSettingsSpace` and `.github/settings.yml` declares the five squash-merge settings the zerv flow's versioning relies on, and nothing else. See the spec's "Repository settings" table and Q1.

- [ ] `SquashMergeGitHubSettingsSpace` builds on `GitHubSettingsSpace` (as `SecurityGitHubActionsSpace` builds on `GitHubActionsSpace`) in the same module, exported from `bakelib.spaces.misc` and `bakelib`.
- [ ] It declares `allow_squash_merge: true`, `allow_merge_commit: false`, `allow_rebase_merge: false`, `squash_merge_commit_title: PR_TITLE` and `squash_merge_commit_message: COMMIT_MESSAGES`; not `delete_branch_on_merge`, and no label.
- [ ] Seam 1 test: the five settings written, sorted. Seam 2: an expected file for the Space.
- [ ] Docs: its row in "What each Space manages", its entry in the prebuilt Spaces and "root bakebook only" lists, and the opt-in Space bullet of item 6.
