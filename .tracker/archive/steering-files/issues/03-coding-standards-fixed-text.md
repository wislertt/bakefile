# 03: Fixed Comments and Prose in `CODING_STANDARDS.md`

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), `CODING_STANDARDS.md` (stories 20 to 24, 27).

## What to build

Every Factory repo gets three fixed parts in `CODING_STANDARDS.md`: an opening line saying mechanical rules live in the lint command, the Comments lines and the Prose lines. The text is in the Factory design doc (`src/bakelib/factories/README.md`), under `CODING_STANDARDS.md`; treat it as a draft the maintainer refines at PR review. The repo's own block keeps its content on upgrade, and a repo can change or drop a fixed line through its bakebook class by the means managed content already gives.

## Acceptance criteria

- [x] Main seam: sync writes the file with the parts in the doc's order, and a second sync changes nothing.
- [x] A repo upgrading from today's template keeps the content of its block.
- [x] A bakebook class that replaces one fixed line gets its own text, shown by a test.
- [x] The template suite has the file's expected text and block names.
- [x] bakefile is resynced and `bake lint` passes; the doc's marks for these parts are removed.

## Comments

- The title `# CODING_STANDARDS.md` moved from the `body` block to fixed text, because the opening line comes before the block and needs a title above it. After an upgrade the block still holds the repo's old title, which the repo deletes by hand once (done here for bakefile).
- A repo replaces a fixed line by overriding `_get_managed_files()` and passing the shipped template text, with the line replaced, to `ManagedFile.from_text(..., package=, name=)`. No new mechanism was added.
- bakefile's block: the old title and opening line were folded into one line that keeps the tagline and the `ruff` and `ty` fact.
- `bake lint` passes in the main checkout layout only: in a git worktree the `steering` step fails on `tests/README.md` naming `.git/info/exclude`, because `.git` is a file there. Every other step passes.
