# 16: PoC: managed files with no `(editable)` comment at all

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), `AGENTS.md` sections and seams (story 76).

## What to build

A throwaway PoC that answers one question: can every template bake ships drop its `(editable)` comments and still work? The comments are plain text in the templates, not something the engine adds, so the PoC removes them from a copy of each shipped template and runs the engine's own checks. The code is not merged. The answer, the evidence and a recommendation go under `## Answer` in this ticket, and the PoC files in `poc/` beside the spec.

Known facts to start from:

- The engine reads a file without the comments only when the split is unambiguous (`read_without_markers` in `src/bakelib/managed_content/engine.py`): two blocks with nothing fixed between them cannot be told apart.
- Workflow templates have blocks that are empty by default (`# (editable) more jobs below`), inline blocks on one line (`runs-on`), and pins (`# (editable) pin`).

## Acceptance criteria

- [x] For each shipped template: does it still read back its own defaults, keep a changed block over a resync, and upgrade from the file with comments? A table lists every template that fails, with the reason.
- [x] For each failure: what fixed text would have to replace the comment, or why the comment must stay.
- [x] What a reader loses: which blocks become invisible (empty or inline), and what `bake lint` and `bake mc sync` print today for an edit outside a block.
- [x] A proposed error message that names a file's blocks and their lines, with a note on what it would take to build.
- [x] A proposed wording for the first line of every managed file, to replace `edit only the parts marked "editable"`, if the comments can go.
- [x] A recommendation: drop everywhere, drop for some file types, or keep. If it means more work, the work is written as a backlog item, not built here.

## Answer

**No, not everywhere. Recommendation: drop the comments in the Steering markdown files only, keep them in every workflow and config file.**

Evidence: `../poc/no_editable_comments.py` (run it from the repo root with `uv run python`) and its output `../poc/no-editable-comments-results.md`. The script removes the comments when a template loads, then runs each of the 59 template cases of `tests/unit/bakelib/managed_content/test_templates.py` through the engine: read back the defaults, read back an edit to each block (a line added, the block replaced, a line added after a blank line, the block emptied), a resync, the suite's own `assert_clean_and_stable` and jactionlint, and an upgrade from the file with comments.

### Which templates work

| Templates                                                                                                          | Cases | Result                                                                                                              |
| ------------------------------------------------------------------------------------------------------------------ | ----- | ------------------------------------------------------------------------------------------------------------------- |
| `domain.md`, `gitkeep`, `shared-glossary.md`, `local-markdown-issue-tracker.md`, `local-markdown-triage-labels.md` | 8     | No block and no comment today. Nothing to drop.                                                                     |
| `agents.md`, `coding-standards.md`, `contributing.md`, `glossary-map.md`, `steering.md`                            | 9     | Pass every check. Fixed text (a heading, or the end of the file after one block) bounds every block.                |
| `releaserc.mjs`                                                                                                    | 1     | Passes every check: one block before the closing `}`. The block is empty by default, so a reader no longer sees it. |
| `cd.yml`, `ci.yml`, `lint.yml`, `test.yml`, `publish.yml`, `security.yml`, `semantic-pull-request.yml`             | 36    | Fail. See below.                                                                                                    |
| `pre-commit-config.yaml`, `renovate.json5`                                                                         | 3     | Fail to load.                                                                                                       |
| `gitignore`, `oxfmt-config.ts`                                                                                     | 2     | Fail.                                                                                                               |

### Failures and what would replace the comment

| Template                                                                           | Failure                                                                                                                                                                                                                                                                    | Fixed text that could replace the comment                                                                                                                                                                                                               |
| ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| All 7 workflows                                                                    | `events`, `permissions` and `concurrency` have only a blank line between them. A block edited to hold a blank line reads back into its neighbours (`permissions` content lands in `concurrency`).                                                                          | The keys `permissions:` and `concurrency:` as fixed text, with only their body editable. Then a repo cannot remove the key, and `lint.yml`, `test.yml` and `publish.yml` ship `concurrency` empty, which would leave a bare key. The comment must stay. |
| `lint.yml`, `test.yml`, `publish.yml`, `security.yml`, `semantic-pull-request.yml` | The last job's steps catch-all and the `jobs` catch-all sit at the end of the file with a blank line between them. An edit reads back into the other block, and the blank line left behind fails `oxfmt --check`. Removing the blank line makes the template fail to load. | None: nothing follows them in the file. The comment is the only fixed text there is.                                                                                                                                                                    |
| `cd.yml`, `ci.yml`                                                                 | The section catch-alls of the zerv flow leave a blank line where the comment was, so `oxfmt --check` fails.                                                                                                                                                                | None, for the same reason.                                                                                                                                                                                                                              |
| `security.yml`                                                                     | `trivy_scan_with` runs straight into `trivy_scan_steps`, and `gitleaks_env` into `gitleaks_steps`.                                                                                                                                                                         | None: a step's inputs are its last lines.                                                                                                                                                                                                               |
| `pre-commit-config.yaml`                                                           | Does not load: `editable block 'repo' needs fixed text between it and the editable block 'lint_options' before it`.                                                                                                                                                        | None: a hook's options are its last lines, and the catch-all follows.                                                                                                                                                                                   |
| `renovate.json5`                                                                   | Does not load: `repo` follows `extends` with nothing between.                                                                                                                                                                                                              | Merging the two into one block, which renames a block and drops every repo's stored edits. The comment must stay.                                                                                                                                       |
| `gitignore`                                                                        | The `repo` block follows the bakefile value `gitignore_lines_section` with only a blank line between. The split is ambiguous, and text read into a bakefile value is rewritten on sync.                                                                                    | None that is not itself a comment.                                                                                                                                                                                                                      |
| `oxfmt-config.ts`                                                                  | `oxfmt --check` fails: without the comment inside it, the empty `ignorePatterns` array must be written `[]`, which leaves no line for the block.                                                                                                                           | None. The comment keeps the array open.                                                                                                                                                                                                                 |

Inline blocks and pins never fail on their own: the text around them on the line is fixed. They fail only as part of a workflow that fails for the reasons above.

### Upgrading from the file with comments

- Unchanged since `bake.lock` was written, or changed and locked: works for every template that loads. Every block's content is kept and a second sync changes nothing. `bake lint` and `bake update` both lock before they check or upgrade, so this is the usual path.
- Edited and not locked, or no `bake.lock` entry: in a workflow, sync stops at the first old comment line with the usual mismatch message. In the markdown files, `releaserc.mjs`, `oxfmt-config.ts` and `gitignore`, sync succeeds but the old comment line becomes repo text inside the block it sat above.
- Removing the comment lines from the file on disk first makes the unlocked upgrade work for every template that loads, so a migration of a few lines can cover that case.
- Rewording only the first line has the same split, with a worse message: locked files sync, but a file edited and not locked fails with `managed header missing on a file bake.lock manages; run bake mc sync --force`, whose only hint drops the edit.

### What a reader loses

| Files                                                               | Comment lines per file | Blocks empty by default | Inline blocks |
| ------------------------------------------------------------------- | ---------------------- | ----------------------- | ------------- |
| Steering markdown                                                   | 1 to 2                 | 0                       | 0             |
| `gitignore`, `releaserc.mjs`, `oxfmt-config.ts`, `renovate.json5`   | 1 to 2                 | 1 to 2                  | 0             |
| `pre-commit-config.yaml` (read from the template, it does not load) | 9 or more              | 6 or more               | 2 pins        |
| Workflows                                                           | 5 to 16                | 1 to 4                  | 1 to 10       |

- An empty block has no line in the file, so nothing shows that more steps, more jobs, hook options or more entries may be added there. These are the catch-alls, the blocks a repo is most likely to want.
- An inline block (`runs-on`, `timeout-minutes`, a pin) looks like any other fixed line.
- In the Steering markdown files every block has default text and sits under or above a fixed heading, so nothing becomes invisible.

For an edit outside a block, `bake lint` (its `managed-content-drift` step) and `bake mc sync` print the same two lines and exit 2, with or without comments:

```
.github/workflows/lint.yml: expected 'name: lint', but line 2 is 'name: lint edited'; the file changed since bake.lock was written. If bakefile was upgraded since, reinstall the previous bakefile and run `bake mc lock` first; or run `bake mc sync --force` to overwrite it (git diff shows what is dropped), or to keep it as is, call `.detach()` on its entry in `_get_managed_files()` in bakefile.py
nothing written
```

It names the first line that differs, and nothing about where an edit is allowed.

### Proposed error message

```
.github/workflows/lint.yml: line 2 is not yours to edit: expected 'name: lint', but it is 'name: lint edited'.
You may edit, by line of the file as bake last wrote it:
    lines 7-8 (permissions)
    new lines after line 9 (concurrency, empty)
    line 18, after `runs-on:` (lint_runs_on)
    line 22, after `uses: actions/checkout@` (pin_lint_actions_checkout)
    new lines after line 46 (lint_steps, empty)
    new lines after line 47 (jobs, empty)
To change another line, override it in bakefile.py. To drop your change, run `bake mc sync --force`.
```

What it takes to build:

- The line span of each block, from the template's parts and the block contents. `block_lines` in the PoC does it in 25 lines.
- The contents come from the `bake.lock` entry, because a file that does not match cannot be read. So the lines are those of the last written file, and they shift when the edit added lines above. Exact lines need a diff between that file and the current one.
- A long file has 16 blocks, so the message should list only the blocks nearest the line, or point to a new `bake mc blocks <path>` that lists them all.
- The upgrade hint moves to its own case, since it is noise for a plain hand edit.

### First line

The comments cannot go everywhere, so the shared first line stays as it is: `managed by bakefile; edit only the parts marked "editable"`. No wording replaces it for every managed file. A template that drops its comments sets its own sentence, which is the setting ticket 15 builds. For the Steering markdown files: `managed by bakefile; read docs/agents/steering.md before editing`.

### For ticket 15

- Build the per-template sentence. This ticket does not reword the first line of every managed file.
- The second criterion holds for a locked file. Test the file edited and not locked as well: it fails on the new first line before it reaches the comments. Accepting the previous first line and removing the old comment lines before reading would cover it.

### More work

Tickets 17 to 20 of this spec: the rule for a fixed line between two blocks, `bake mc blocks` and the better error message, one first line for every managed file, and dropping the comments that are only labels.

## Comments
