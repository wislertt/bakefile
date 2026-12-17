# Carry local files into a new worktree with `.worktreeinclude`

Status: needs-triage

Promoted on 2026-12-16 from the backlog item `local-files-in-worktree`, after a grilling the same day. Waiting for the maintainer's review, then tickets. Can share a pull request with `release-age-delay`.

## Problem Statement

`git worktree add` checks out tracked files only. Files a repo keeps out of git on purpose, such as `.env` and `fnox.local.toml`, are missing in every new worktree. What reads them there fails, or runs without them and says nothing. Seen once: the `dvc-check` hook failed in an agent-home worktree without the Bitwarden token in `fnox.local.toml`.

## Solution

bake manages a `.worktreeinclude` file at the repo root. It lists, in `.gitignore` syntax, the gitignored files to carry into a new worktree. Orca and Claude Code read it and copy those files themselves, so bake ships no copying code.

## Decisions (maintainer, 2026-12-16)

1. **The file only, no git hook.** A `post-checkout` hook would also cover a plain `git worktree add`, but it adds a script to every repo that runs on each branch switch, and it does not run with `--no-checkout`, which Orca sometimes uses. After a plain `git worktree add`, copy the files by hand.

The maintainer saw these as assumptions and did not object:

2. **Copied:** `.env`, `*.local.toml` and `.claude/settings.local.json`.
3. **Not copied:** `.scratch/`, whose notes belong to one worktree, and SSH keys.
4. **Copies, not links.** A secret changed in the main checkout does not reach existing worktrees.

## Implementation Decisions

- A managed file on the base Space, beside `.gitignore`, written at the repo root only, in every repo with `bake_manage_content = True`:

    ```gitignore
    .env
    *.local.toml
    .claude/settings.local.json

    {% editable repo %}
    {% endeditable %}
    ```

- No new setting or seam: a repo adds its own files in the `repo` block.
- The lists of the managed `.gitignore` and of `bake clean` stay separate. Joining them, as the backlog item proposed, is not needed for this.
- Docs: a short section in `docs/site/bakelib/managed-content.mdx` on what is copied, which tools read the file, the hand copy after a plain `git worktree add`, and stale copies after a secret changes.

## Facts

- Orca's installed app resolves and copies `.worktreeinclude` when it creates a worktree. This was read in its code on 2026-12-16, and the app was not run.
- `claude --worktree` and subagent worktrees read the file; Claude Code's `EnterWorktree` tool did not, per an open bug report. This comes from the backlog item and was not checked again.
- Git runs `post-checkout` on `git worktree add`, with the null ref as its first argument, but not with `--no-checkout`. This was checked on 2026-12-16.

## Testing Decisions

- The template snapshot, and a sync into a temp project that keeps the `repo` block.
- A test that the managed `.gitignore` ignores every listed path, since the tools copy only gitignored files.
- First, by hand, before any code: make a worktree with Orca and one with `claude --worktree` in a repo with a hand-written `.worktreeinclude` and dummy files, and check what arrives. If Orca copies nothing, stop and go back to the maintainer, because decision 1 rests on it.

## Out of Scope

- A git hook, or a bake command that copies the files.
- Making bake's own readers fall back to the main checkout.
- Keeping copies in step after a secret changes.
