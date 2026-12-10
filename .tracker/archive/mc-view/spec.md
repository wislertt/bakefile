# `bake mc blocks` becomes `bake mc view`, and its index says what it lists

Status: resolved

Raised on 2026-12-09, after mc-blocks shipped ([../../mc-blocks/spec.md](../../mc-blocks/spec.md), PR #192). Grilled on 2026-12-10. Two problems, shipped together because they edit the same strings.

The command is the only noun in the `mc` group: `sync` and `lock` are verbs. It stopped listing blocks in PR #192 and draws the file now, so the name names what the command once did; its own help text reads "Show a managed file with its editable blocks marked".

The index, `bake mc blocks` with no path, prints one `path: N editable blocks` line per managed file and nothing else. A newcomer who lands here (from the "not a managed file" error, or exploring) has no idea what the list is, what an editable block is, or what to do next. In a repo with a tracker factory many lines are `no editable block` files (`.gitkeep`s, doc pages), and passing such a path to the command only replies "no editable block", so they are noise in a list meant to show where the editable parts are. bakefile's own repo has none: its index is 12 lines, all with blocks.

## Rename

`bake mc view <path>`. With no path it keeps printing the index. Hard cut off, no alias: the mc-blocks effort shipped a hard cut off with no compatibility code, and the first line of every managed file changed once before (commit `a5d99590`) the same way.

`block` stays the noun everywhere else: the legend, the Drift error, the docs, and the Shared glossary's Editable block. Only the command name changes.

The internals follow: the command method `managed_content_blocks` becomes `managed_content_view`, and `ManagedContent.blocks(path)` becomes `.view(path)`. `draw_blocks` in `view.py` keeps its name (it draws blocks). A downstream repo that lists `managed_content_blocks` in `__exclude_command_methods__` fails at load, which the hard cut off accepts.

Help text: `Show a managed file with its editable blocks marked; with no path, list the managed files`.

Rejected names: `show` (close second; the help text's verb), `inspect` (docker and cargo trained it to mean machine-readable output, which the spec puts out of scope), `draw` (the codebase's own verb, but quirky in a CLI).

## The first line

``managed by bakefile; run `bake mc view <path>` to see what you may edit``

The same in every file: a literal `<path>`, since the reader is already in the file. Backticks, not double quotes, as every other bake message quotes a command. Rejected: the file's own path (copy-pasteable, but about 100 characters on `semantic-pull-request.yml`, past yamllint and markdownlint line limits, and it changes with the path), and a bare `bake mc view` (one extra hop through the index).

## The index

A header, a blank, the files with blocks, the detached files, then the summary of files with no block. Colour shares the drawn view's language: green is yours to edit, dim is bake's. Sample:

> `12 managed files. Bake owns every line outside their editable blocks. \`bake mc view <path>\` draws a file with its blocks marked.` (dim)
>
> `.github/workflows/security.yml: 14 editable blocks` (the count green, the path plain)
>
> `gone.yml: detached` (dim, one line each)
>
> `no editable block (10): .tracker/active/.gitkeep, docs/agents/comments.md, ...` (dim, one summary line, every name listed)

- The header states what is true and the next command. It does not say bake restores lines: sync fails on a change outside a block (the Drift error) and offers `--force` or detaching. It goes to stdout with the list, so it survives piping.
- Files with blocks sort by path, not by count.
- The `no editable block` files collapse to one summary line that names every one, never cut off: the index lists every managed file, and piped output stays complete for grep.
- With managed content on and no managed file, the index prints only `No managed files.`, with no header.
- The styles come from `Text` objects echoed with `VERBATIM`, as the drawn view's lines are, so colour follows the terminal and piped output stays plain with no escape codes.
- The green and dim constants move out of `src/bakelib/managed_content/view.py` or are re-exported from it, so the two outputs share one definition.

## `view` on a file with no block

Stays a one-line reply, now saying what it means: `<path>: no editable block; bake owns every line`. Drawing a whole `.gitkeep` or doc page dim adds nothing.

## What changes

- `HEADER` and `comment_header` in `src/bakelib/managed_content/engine.py`: the first line bake writes on every managed file.
- `_outside_a_block`'s closing sentence in `engine.py`.
- In `src/bakelib/managed_content/content.py`: `_list_files` (header, green counts, dim detached and summary lines, the empty case), `_managed_path`'s "not a managed file" message, the no-block reply, and the `blocks` method renamed to `view`.
- The command name, method name and help in `src/bakelib/spaces/base/_managed_content.py`.
- The `HEADER` constants and expected strings of `tests/unit/bakelib/spaces/base/test_managed_content.py`, `tests/unit/bakelib/spaces/base/test_child_spaces.py` and `tests/unit/bakelib/managed_content/test_testing.py`.
- Every `.expected` file of the template suite: each starts with the first line.
- `docs/site/bakelib/managed-content.mdx`: the commands table, the drawn-view section and its index sentences, the first-line table, the Pins and "No comment markers" paragraphs, and the upgrade note.
- `docs/adr/0006-managed-files-and-bake-lock.md`: the header wording.
- `src/bake/ui/README.md`: the `MARKS` line names the command.

Ships as `feat(managed-content)!`. A repo's managed files drift by one line until the next `bake mc sync`; the upgrade note covers it, as it did for the previous first-line change.

## Comments

2026-12-10, built:

- The index draws its files as a table in the style of `bake lint --plan`: a dim `FILE  EDITABLE BLOCKS` header row, columns padded with two spaces, the green count in the second column, detached files as dim rows at the bottom with `detached` in that column. The `no editable block` summary line stays below the table, after a blank line.
- `draw_index` in `view.py` builds the index, so it shares the drawn view's green and dim without moving or re-exporting the constants; `_list_files` only counts.
- The upgrade note has a "From bakefile 0.0.100" paragraph: a file with the previous first line is not read, so `bake mc lock` with 0.0.100 comes before the upgrade.
- Open: the header's "N managed files" counts detached files too, though bake owns none of their lines. Recommended: count only the files bake still manages.
