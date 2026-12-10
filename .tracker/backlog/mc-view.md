# `bake mc blocks` becomes `bake mc view`, and its index says what it lists

Status: needs-triage

Raised on 2026-12-09, after mc-blocks shipped ([../archive/mc-blocks/spec.md](../archive/mc-blocks/spec.md), PR #192). Two problems, shipped together because they edit the same strings.

The command is the only noun in the `mc` group: `sync` and `lock` are verbs. It stopped listing blocks in PR #192 and draws the file now, so the name names what the command once did; its own help text reads "Show a managed file with its editable blocks marked".

The index, `bake mc blocks` with no path, prints 27 lines of `path: N editable blocks` at bakefile's root and nothing else. A newcomer who lands here (from the "not a managed file" error, or exploring) has no idea what the list is, what an editable block is, or what to do next. Ten of the 27 lines are `no editable block` files (`.gitkeep`s, doc pages), and passing such a path to the command only replies "no editable block", so they are noise in a list meant to show where the editable parts are.

## Rename

`bake mc view <path>`. With no path it keeps printing the index. Hard cut off, no alias: the mc-blocks effort shipped a hard cut off with no compatibility code, and the first line of every managed file changed once before (commit `a5d99590`) the same way.

`block` stays the noun everywhere else: the legend, the Drift error, the docs, and the Shared glossary's Editable block. Only the command name changes.

Rejected names: `show` (close second; the help text's verb), `inspect` (docker and cargo trained it to mean machine-readable output, which the spec puts out of scope), `draw` (the codebase's own verb, but quirky in a CLI).

## The index

A header, a blank, the files with blocks, the rest dim at the bottom. Colour shares the drawn view's language: green is yours to edit, dim is bake's. Sample from bakefile's own repo:

> `27 managed files, written by bake. It restores every line outside the editable blocks. \`bake mc view <path>\` draws a file with its editable blocks marked.` (dim)
>
> `.github/workflows/security.yml: 14 editable blocks` (the count green, the path plain)
>
> `no editable block (10): .tracker/active/.gitkeep, docs/agents/comments.md, …` (dim, one summary line)
>
> `gone.yml: detached` (dim, one line each, above the summary)

- The header states the mechanism and the next command, reusing the drift error's sentence pattern. It goes to stdout with the list, so it survives piping.
- The `no editable block` files collapse to one summary line. They stay named: bake owns those files wholly, and the index keeps listing every managed file.
- The styles come from `Text` objects echoed with `VERBATIM`, as the drawn view's lines are, so colour follows the terminal and piped output stays plain with no escape codes.
- The green and dim constants move out of `src/bakelib/managed_content/view.py` or are re-exported from it, so the two outputs share one definition.

## What changes

- The first line bake writes on every managed file: `comment_header` in `src/bakelib/managed_content/engine.py`.
- Three error strings in the same file: `_outside_a_block`'s closing sentence, and `_managed_path`'s two "not a managed file" / "detached" messages.
- The command name and help in `src/bakelib/spaces/base/_managed_content.py`.
- `_list_files` in `src/bakelib/managed_content/content.py`: header, green counts, dim footer lines.
- The `HEADER` constant and expected strings of `tests/unit/bakelib/spaces/base/test_managed_content.py`.
- Every `.expected` file of the template suite: each starts with the first line.
- The managed-content docs page: the commands table, the index sentences, ADRs 0006 and 0011.

A repo's managed files drift by one line until the next `bake mc sync`; the upgrade note covers it, as it did for the previous first-line change.
