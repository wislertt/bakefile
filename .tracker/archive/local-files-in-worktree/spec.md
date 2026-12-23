# Carry local files into a new worktree with `.worktreeinclude`

Status: ready-for-agent

Promoted on 2026-12-16 from the backlog item `local-files-in-worktree`, after a grilling the same day. Design revised and approved by the maintainer on 2026-12-22. Built by one ticket in `issues/`.

## Problem Statement

`git worktree add` checks out tracked files only. Files a repo keeps out of git on purpose, such as `.env` and `fnox.local.toml`, are missing in every new worktree. What reads them there fails, or runs without them and says nothing. Seen once: the `dvc-check` hook failed in an agent-home worktree without the Bitwarden token in `fnox.local.toml`.

## Solution

A bakebook has one list of **local files**: the developer's own gitignored files, which `bake clean` keeps and new worktrees receive. bake writes that list to a managed `.worktreeinclude` at the repo root, in `.gitignore` syntax. Orca and Claude Code read the file and copy what it lists, so bake ships no copying code.

## Decisions

Maintainer, 2026-12-16:

1. **The file only, no git hook.** A `post-checkout` hook would also cover a plain `git worktree add`, but it adds a script to every repo that runs on each branch switch, and it does not run with `--no-checkout`, which Orca sometimes uses. After a plain `git worktree add`, copy the files by hand.
2. **Not copied:** `.scratch/`, whose notes belong to one worktree, and SSH keys.
3. **Copies, not links.** A secret changed in the main checkout does not reach existing worktrees.

Maintainer, 2026-12-22:

4. **One list for clean and the include.** This replaces the earlier decision to keep the lists separate. A repo or Space adds a local file once, and both follow.
5. **Copied:** `.env`, `.env.local`, `*.local.toml`, `*.local.md`, `fnox.local.toml` and `.claude/settings.local.json` (approved 2026-12-22). Every one is already ignored by the managed `.gitignore`, which does not change. `*.local.*` is for clean only: a file such as `compose.local.yaml` can be one a repo commits.
6. **Secrets are copied.** Files such as `.env` land in every new worktree, and the maintainer accepts that.
7. **`bake clean` keeps at least what it keeps today.**

## Implementation Decisions

### The two lists

Both are on `CleanUtils` (`src/bakelib/bakebooks/misc/clean.py`). The maintainer approved this shape:

```python
class CleanUtils(Bakebook):
    def _get_local_files(self) -> set[str]:
        return {
            ".env",
            ".env.local",
            "*.local.toml",
            "*.local.md",
            "fnox.local.toml",
            ".claude/settings.local.json",
        }

    def _get_default_exclude_patterns(self) -> set[str]:
        return self._get_local_files() | {
            ".local",
            "*.local",
            "*.local.*",
            ".scratch",
            ".worktrees",
            ".claude/worktrees",
        }
```

- **`fnox.local.toml` stays although `*.local.toml` matches it.** Orca skips pattern lines, so without the literal name it does not copy the file. Give this reason in a one-line code comment, or a cleanup will remove it.
- **`.local`, `*.local` and `*.local.*` are for clean only.** `*.local` also matches a folder named `.local`, so in the include it would copy that whole folder. As a result `.dvc/config.local` is kept by clean but not copied; a repo that wants it copied adds its literal path.
- **Clean keeps all it keeps today.** `*.local.*` moves to clean's own extras, so the new set holds all seven current patterns, and each added name already matched one of them.
- **`DvcSpace` does not change.** It keeps extending `_get_default_exclude_patterns()` only, so `.dvc` and the tracked data never enter the include. One edge remains: a data file whose own name matches the list, such as `data/x.local.toml`.

### The managed file

- The class that writes managed content always has `CleanUtils` in its bases: `_ManagedContentSpace` > `_ToolsSpace` > `_LintSpace` > `_MigrationsSpace` > `_VersioningSpace` > `_CoreSpace(CleanUtils, Bakebook)`. So it calls `self._get_local_files()` directly, with no fallback, new base or duplicate hook. `CleanUtils` used alone, outside a Space, has the list but writes no file.
- `_get_managed_files()` on `_ManagedContentSpace` gains `.worktreeinclude` beside `.gitignore`, at the default repo root location, in every repo with `bake_manage_content = True`.
- `_get_managed_values()` gains the list, rendered by the existing `render_lines()`, which sorts it.
- The template. The comment lines are needed: a bakefile value and an editable block must have fixed text between them.

    ```gitignore
    # Local files copied into new worktrees; to change them, override _get_local_files()
    {{ bakefile.local_files_section }}

    # Your own entries go below
    {% editable repo %}
    {% endeditable %}
    ```

- `comment_header()` in `src/bakelib/managed_content/engine.py` rejects the name `.worktreeinclude` today as an unsupported file type. Add the name to those that take a `#` header.

### Adding a file

- **Kept and copied:** extend `_get_local_files()` with `super()`. The file must also be gitignored; when no rule covers it yet, add one through `_get_gitignore_lines()` or the `.gitignore` `repo` block.
- **Copied only:** add the path to the `repo` block of `.worktreeinclude`. Clean does not read that block.
- **For Orca, write a literal path from the repo root**, such as `sub/.env`. The line `.env` brings only the root one there.
- Use no `!` entries in `_get_local_files()`: clean reads the list as an unordered set, and Orca skips them.
- A non-root bakebook writes no `.worktreeinclude`, so files it adds to its own `_get_local_files()` are kept by its clean but not copied. List them in the root bakebook, by their path from the repo root.

### Docs

- `docs/site/bakelib/managed-content.mdx`: a short section on what is copied and that it includes secrets, how to add a file, the difference between Orca and Claude Code, the hand copy after a plain `git worktree add`, and stale copies after a secret changes. Also the lists of files `BaseSpace` manages, the header table, and an upgrade note: a hand-written `.worktreeinclude` stops sync like any headerless file.
- `docs/site/bakelib/spaces.mdx`: the default excludes of `bake clean`.
- `src/bake/bakebook/README.md`: the hook in the table of hooks Spaces extend.

## Facts

Trial on 2026-12-22, Orca 1.4.314 and Claude Code 2.1.354:

| Tool                     | Copies                                                                                |
| ------------------------ | ------------------------------------------------------------------------------------- |
| Claude Code              | Everything listed, patterns and subfolders included                                   |
| Orca                     | Literal paths only, such as `sub/.env`; it silently skips a line with `*`, `?` or `!` |
| Plain `git worktree add` | Nothing                                                                               |

Both tools copy, not link. So Orca brings `.env`, `fnox.local.toml` and `.claude/settings.local.json` from the default list, and no file that only a pattern matches. `.env.local` was not in the trial; it is a literal path like the others.

Checked with git 2.54.0 in a throwaway repo on 2026-12-22, with bakefile's own `.gitignore`:

- `*.local` matches `.local/x` and `.local/sub/y`, and also `.env.local` and `.dvc/config.local`.
- `*.local.*` matches `fnox.local.toml`, `.claude/settings.local.json`, files in subfolders, and everything in a folder such as `conf.local.d/`. It does not match the folder `.local`, but does match a file in it such as `.local/z.local.toml`.
- `.env` matches at any depth.
- The `.gitignore` ignores `.env`, `fnox.local.toml` and `.claude/settings.local.json`, but not `a.local.json` or `a.local.yaml`. With the line `*.local.*` added, it ignores those too.

Earlier facts:

- Git runs `post-checkout` on `git worktree add`, with the null ref as its first argument, but not with `--no-checkout`. This was checked on 2026-12-16.
- Claude Code's `EnterWorktree` tool did not read the file, per an open bug report. This comes from the backlog item and was not checked again.

## Testing Decisions

- **Clean does not shrink:** the default excludes contain each of the seven patterns of today, written out in the test.
- **One list, both outputs:** a Space that extends `_get_local_files()` gets the entry in its default excludes and in the rendered `.worktreeinclude`.
- **Clean-only entries stay out:** the rendered file has no `.local`, `*.local`, `.scratch` or worktree folder, and with `DvcSpace` no `.dvc` or tracked data path.
- **Every listed path is ignored:** ask git (`git check-ignore --no-index`) in a temp repo with the rendered `.gitignore`, using a sample name for each pattern.
- **The managed file:** the template snapshot, the `#` header for `.worktreeinclude`, and a sync into a temp project that keeps the `repo` block.

The trial by hand that had to come before any code is done (see Facts).

## Further Notes

- **Folders left out, added beyond this spec (2026-12-23).** The template also has `!.scratch/**`, `!.worktrees/**` and `!.claude/worktrees/**` between the list and the `repo` block. A pattern such as `.env` matches at any depth, so without these lines the include lists the `.env` of a task's notes or of another worktree. Those files belong to one worktree. An entry in the `repo` block still wins.

## Out of Scope

- A git hook, or a bake command that copies the files.
- Making Orca expand patterns.
- Making bake's own readers fall back to the main checkout.
- Keeping copies in step after a secret changes.
