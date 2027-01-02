# Managed files with editable blocks, state in `bake.lock`

Managed content takes one form: a managed file, rendered by a Space from a template with editable blocks (parts the project owns) and `bakefile.*` values (parts bake fills from the Bakebook). Templates ship in the Space's package at their latest version only. `bake.lock` at the project root records which files bake wrote and the editable blocks the project changed. So hand content survives template upgrades without a three-way merge, bake can delete files it no longer produces, and nothing depends on git state or `uv.lock`. The header, the template grammar and the lock format end up in every downstream repo, which is why they are recorded here.

Two rules decide how it behaves (set by the maintainer, 2027-01-02):

- **Who owns the text.** Fixed text always follows the template. An editable block starts at the template's default and follows it while the repo has never changed it. From its first change, the block belongs to the repo.
- **Content is only text.** Sync, the lock and the engine never look at what a block holds: a version, a timeout and plain text are all text. So a bug is fixed in the general mechanism, for every block, never for one kind of content. What must understand the content belongs to `bake update`, Renovate or the template.

## `bake.lock`

One TOML table per path holds the template key, a hash of the file as bake last locked or wrote it (after normalising line endings, BOM and final newline, so a CRLF checkout matches), the text of each editable block the repo owns (`editable.<name>`), and for every other block a short hash of the default it last followed (`follows.<name>`). The key is `<package>:<name>` as declared, or `repo:<path>` for a repo's own template. It never comes from install metadata, so the lock is the same on every machine; nothing compares keys. The lock holds no stored base, no versions and no `bakefile.*` values: settings and methods always win, so a copy would be a second source of truth. The text of an untouched block is not stored, so its default (a pinned tool version) follows template upgrades.

When the file changed since the lock, relock settles each block's owner: a stored block stays stored, even when its text equals the default, and text with the recorded hash follows. Any other text is the repo's. The current default decides only for a block with no record, and there bake keeps a text that differs and says that it cannot know. That covers every block of a lock from before the hashes (revision 1). Deleting a block's `editable.` line makes it follow again.

Every command that writes relocks first, and `bake lint` relocks too, so a stale lock never overwrites a hand edit or a Renovate bump, and Renovate needs no config for the lock. A sync stopped by a block that repeats a declaration writes no managed file but keeps that relock. Dropping the declaration changes the template, and edits missing from the lock would not read under the new one.

## Upgrades and cleanup

A file that reads under the current template is the source, with one exception. When the template dropped a block the lock records, a multi-line block above it may read the text that went with it, such as the jobs of a removed Registry. If the locked content of the inline blocks, put back, gives the locked file, that text is bake's, and sync exits 2 with nothing written. If not, the repo may have written it, as when it takes a job over, so bake keeps it with a note. A file that does not read is checked against the locked hash: a match means the lock is current, so bake renders the new template from it (the upgrade). On a mismatch bake puts the locked content of each edited block back into the file. If that gives the locked hash, only those places changed. The hash does not say which block owned a place. So bake keeps an edit only when the block's locked content is in the lock and appears once in the locked file, and the new content cannot end at an earlier fixed line. Any other mismatch exits 2 with nothing written, naming the package to reinstall before `bake mc lock`, or `bake mc sync --force`. `--force` keeps the same proven edits. Without a proof it takes every block from the lock. Blocks carry over by name. A block the template dropped is dropped with a note, and a template that renames one keeps its edits with `.move_block(old, into=new)`, repeated when one block becomes several.

The lock cleans up only files bake wrote: a file no Space produces is deleted while it matches its locked hash, and kept as a hand file once changed. Migrations (ADR 0008) clean up everything else, such as a prettier config (`remove-replaced-formatter-config`).

## Built for agents, not for every case

Managed content is designed to be run by an AI agent, which reads the diff after a sync and repairs what looks wrong. Every managed file is in git, so sync does not have to be right in every rare case. This decides which bugs get fixed:

- **Fix** a bug that leaves no way forward, or that loses text git cannot bring back.
- **Do not fix** a rare bug that an agent can see in the diff and repair with `bake mc sync --force`, a small edit or a few more commands. Record it below instead of in the backlog.

Known limits, accepted on these grounds:

- **An edit can be stored under the wrong block.** It needs an edit that is not synced yet, and an upgrade that swaps or renames a block, or removes an inline one, while the new template can still read the file. Such a file counts as the source, so sync does not look for a proof, with or without `--force`. The text stays in the file. To repair it, move the text to the right block and run `bake mc sync`. To avoid it, run `bake mc sync` and commit before upgrading bakefile.

## Headerless files

The header is fixed text naming `bake mc view <path>`, with no template key or version; bake matches a file to its template by path. Takeover of a headerless file happens only when it reads under the template outside its editable blocks, `bakefile.*` values included, since nothing is lost. Any other headerless file exits 2 for every file type: `--force` writes the template with default blocks (the old text stays in git), or `.detach()` keeps it.

Files a Factory manages opt in to more with `take_over_hand_file(into=, until=)`: `--force` keeps the hand text in the named block. A repo starting a Factory already has an `AGENTS.md` that is almost all repo text, so the general rule would lose it every time. Every other Space keeps the general rule.

A Detached file is set per file with `.detach()` in `_get_managed_files()`, not in `bake.lock` or a Bakebook field, so it shows in review.

## Child Spaces

The most-derived Space on the MRO wins a path. A child changes a parent template by returning a changed copy from `super()._get_managed_files()`: `insert(hook, text)` adds text at a Template hook, and `set_default(block, text)` replaces a block's default. Inserted text is template, so its editable blocks are locked like the parent's and a repo's edits and pin bumps inside a child's job survive. Every mistake raises at the child's own call, so it fails in the Space author's CI, not in a user's repo. A repo turns off a child's insert through a switch the child offers; there is no removal by name, except the zerv flow jobs (ADR 0011). A child cannot change fixed text by matching it: `edit(old, new)` was removed, because raw text is not part of the template's contract and broke whenever the parent reworded it.

A `bakefile.*` value is text from one mapping, `_get_managed_values(fetch)`, which children extend with `super()`. It matches anything when read, is re-rendered on every write and is never locked.

A Space may parse another managed file, as the sync will write it, to derive such a value. `CodecovSpace` needs the number of coverage uploads, and the repo edits the test matrix in blocks of `test.yml`, so no Space's methods know it. The Space that writes the parsed file does the parsing, behind a method on `BaseSpace` that names no service (`_get_ci_uploads_waited()`).

## Network values and formatting

A value may come from the network, such as the `.gitignore` stack section (github/gitignore has no releases, and shipping it would grow the wheel by about 40%). The command passes the fetch mode to `_get_managed_values(fetch)` as an argument, and the committed file is the cache, so there is no cache directory and `lint` never fetches.

Bake never runs a formatter. Templates are written in the oxfmt style of `BaseSpace`'s managed `oxfmt.config.ts`, so formatting them is a no-op; per-repo style is not supported.

## The switch

Managed content is on only when the bakebook sets `bake_manage_content = True`, a `ClassVar` on `BaseSpace`, off by default. An upgrade then never starts writing files into a repo, and no environment variable can make CI and a laptop disagree. A Space that only writes files sets `files_only` and fails at load while the switch is off, so it cannot silently write nothing.

## Considered Options

- **copier** (three-way merge from a versioned template repo). Rejected: hand edits produce conflict markers, it refuses a dirty tree, and its answers instead of the Bakebook's Spaces would decide the project kind.
- **A stored base or template history** for a three-way merge. Rejected: the file, the lock's blocks and a hash cover every upgrade.
- **Bake-owned sections marked `BEGIN`/`END`** in a hand-edited file. Rejected: a template that is mostly editable blocks covers it with one parser and one lock entry.
- **Formatting templates into repo style.** Rejected: formatter discovery per file type and placeholders that survive every formatter, for output a shared config makes equal anyway.
- **Comparing an edited file with the current defaults**, with no hash in the lock. Dropped: an untouched block still at the old default was stored as the repo's and stopped following, and a repo's block lost its owner once the default reached its text.
- **`--keep-defaults`**, storing every block. Rejected: untouched defaults would never upgrade.
- **An adopt block** that moved a headerless file's text into one block. Rejected: it worked only for ignore files and markdown, the kept text repeated the managed text beside it, and in `.gitignore` it came last and overrode the managed rules.
- **The Factory takeover for every Space.** Rejected: in config files it repeats the managed text beside the kept text, as the adopt block did.
- **A `bakefile.*` value for child content.** Rejected: values are never locked, so a repo's edits and pin bumps inside them are reverted.
- **`ManagedContentSpace`**, managed content as a Space listed in the bases, with every file-writing Space built on it. Dropped: most listed Spaces wrote files, so it was on in nearly every repo with no repo-wide off, it split the gitignore methods across two classes, needed a base order, and left an override on a Space not built on it silently unread.
- **One class per managed file.** Rejected: `.detach()` already drops a file, and per-file classes multiply the bases.
- **On by default.** Rejected: an upgrade would start writing `.gitignore` and CI files into repos that never asked.
