# Local files are missing in a linked git worktree

Status: needs-triage

Raised by the 2026-12-15 retro, from an agent-home run.

## Problem

A repo keeps some files only in the main checkout, gitignored on purpose: secrets, local config, scratch notes. `git worktree add` checks out tracked files only, so every linked worktree starts without them, and whatever reads them there fails or silently runs without them.

Seen once: `_project_root()` in `src/bakelib/refreshable_cache/fnox.py` stops at the worktree, which has no `fnox.local.toml`, so the `dvc-check` hook fails without the Bitwarden token until `BAKE_FNOX_CACHE_FILE` points at the main checkout's copy.

Likely, not seen yet:

- `.env`: `BakeSettings` (`src/bake/utils/settings.py`), the `Bakebook` settings (`src/bake/bakebook/bakebook.py`) and the launcher (`src/_bake_launcher/settings.py`) read `.env` from the current folder, so a worktree runs without those values and no error says so.
- `.claude/settings.local.json` and `.scratch/` are missing too.

## Direction

Follow the `.worktreeinclude` convention, and do the copy with plain git, so no extra tool is needed.

1. **Managed `.worktreeinclude`.** A file at the repo root in `.gitignore` syntax listing the local files to carry into a new worktree. A tool copies each file that matches it and is gitignored. Claude Code reads it natively (`claude --worktree`, subagent worktrees, the desktop app; its `EnterWorktree` tool does not yet, per an open bug report), and so does Conductor. Git itself ignores the file.
2. **Managed `post-checkout` hook** for worktrees made by plain git or by tools that skip the file (check Orca). Git hooks live in the common git dir, so a hook installed once in the main checkout also runs on `git worktree add`. bake already manages pre-commit, which supports the `post-checkout` stage. The hook runs in the new worktree and copies from the main checkout:

    ```bash
    main="$(git rev-parse --path-format=absolute --git-common-dir)/.."
    git -C "$main" ls-files --others --ignored --exclude-from=.worktreeinclude \
      | git -C "$main" check-ignore --stdin \
      | rsync -a --files-from=- "$main/" ./
    ```

    The `ls-files | check-ignore` part was checked in a scratch repo: with `.worktreeinclude` listing `.env`, `*.local.toml` and `.scratch/`, it printed `.env`, `.scratch/note.md` and `fnox.local.toml`, and skipped an untracked file that is not gitignored and a gitignored file that is not listed.

3. **One list of local files.** The same list feeds the managed `.gitignore` lines, the `.worktreeinclude` entries and the `bake clean` default excludes. Today two of them differ:
    - `bake clean` default excludes (`_get_default_exclude_patterns` in `src/bakelib/bakebooks/misc/clean.py`): `.env`, `.scratch`, `.local`, `*.local`, `*.local.*`.
    - Managed `.gitignore` lines (`_get_gitignore_lines` in `src/bakelib/spaces/base/_managed_content.py`): `.env*`, `*.local.md`, `*.local.toml`, `.claude/settings.local.json`, `.claude/worktrees/`, `.playwright-mcp/`, `.scratch`, and the `.ssh` keys.

Rejected: the `git-worktreeinclude` CLI as a mise tool. It is not in mise's registry, and the plain git command above does the same job. Also rejected: a fallback in each bake reader (fnox, the `.env` loaders) to the main checkout's copy, which fixes bake's readers only, not other tools.

## Open questions

1. Which entries of the shared list go to which file: `.ssh` keys, `.claude/worktrees/` and `.playwright-mcp/` are gitignored but not copied; `bake clean` keeps `.local` and `*.local`, which the gitignore lines do not name.
2. The hook must copy only on `git worktree add`, not on every branch switch. githooks says the first argument is the null ref on a fresh checkout; check that `git worktree add` passes it, and that `rsync` overwrites nothing already there.
3. Does Orca create worktrees with `git worktree add` (so the hook runs) or read `.worktreeinclude` itself?
4. Copy versus link: tools copy, so each worktree gets a snapshot. A rotated secret in the main checkout does not reach existing worktrees.
5. `.scratch/` notes: copy them into each worktree, or keep them per worktree?
6. pre-commit installs the `post-checkout` hook only when it is listed in `default_install_hook_types` (or installed with `--hook-type post-checkout`); check how bake's setup installs hooks.
7. A repo with `.worktreeinclude` edits of its own: an editable `repo` block at the end, like the other managed config files.
