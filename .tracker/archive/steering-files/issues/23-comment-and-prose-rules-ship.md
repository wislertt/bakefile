# 23: The comment rules and the prose rules ship with the repo

Status: resolved
Blocked by: 22

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 88 to 94). Source: [../review-checklist.md](../review-checklist.md), section 11, note 5.

## What to build

Two new Managed files, the same in every Factory repo: `docs/agents/comments.md` holds the comments worth keeping and the rules for removing the rest, and `docs/agents/prose.md` holds the prose rules. The Comments and Prose sections of `CODING_STANDARDS.md` become a short summary and a line that tells a review to check what the diff adds against the file. A review that reads `CODING_STANDARDS.md` then applies both rule sets with no extra command.

The text is written in bake's own words from the pstack skills `no-comments` (its `references/comment-sicko.md`) and `unslop`, both under `~/.claude/skills/`. Left out: the skills' own steps, the persona voice, flags for a fix run, lines about one language, and the `unslop` rule on dashes and parentheses. The draft of the two sections is in note 5.

## Acceptance criteria

- [x] Main seam: sync writes both files with the shared first line; a second sync changes nothing; a hand edit fails `bake lint` as drift. Neither file has an Editable block.
- [x] `docs/agents/comments.md` reads as rules a reviewer applies to one comment at a time: the keep-list, a surprise in the repo's own code gets a rename or a restructure, no story of the change, and when unsure the comment goes.
- [x] `docs/agents/prose.md` holds the prose rules, with no rule on dashes or on parentheses, and no line that only makes sense to a tool that rewrites text.
- [x] The Comments and Prose sections of the synced `CODING_STANDARDS.md` are the summary and the review line. The file stays under its budget.
- [x] Both files are bake rows on the Steering map of `docs/agents/steering.md`, with load, the stages that read them and the labels routed to them. The `steering` lint step passes.
- [x] The Factory design doc has a section for each file, names the two skills as the source, and its `CODING_STANDARDS.md` section follows. The doc-versus-code test passes.
- [x] Noted in Comments: the licence of `no-comments`, and the credit the design doc gives.
- [x] bakefile is resynced, and `bake lint` passes. `docs/site/bakelib/factories.mdx` lists the two files.

## Comments

- **Main seam**: `BaseFactory` declares `docs/agents/comments.md` and `docs/agents/prose.md` (`src/bakelib/factories/core.py`), each `take_over_hand_file()` with no Editable block, so sync writes them with the shared first line and `bake mc blocks` reports none. Covered by `TestCommentsAndProseDocs` in `tests/unit/bakelib/factories/test_factory.py` (sync, no `(editable)` text, empty lock entries), by the whole-project byte comparison of `TestSync.test_a_second_sync_changes_nothing`, by the drift test per file, and live here: a second `bake mc sync` reports the managed content up to date.
- **`docs/agents/comments.md`**: the keep-list (license header, behaviour forced by a dependency, platform, vendor or protocol, a public API doc comment, an issue or RFC link), the outside-rule comment that stays until its claim is checked, the surprise in the repo's own code that gets a rename, extraction, type or restructure, no story of the change, the work-deferral and lint-suppression lines, the long justification that goes whole, and "when unsure, the comment goes". Left out as the ticket says: the persona voice, the `MUST KILL` flags, the fix-run flags, the TypeScript and `prettier-ignore` lines, and the skill's own steps. The one-line rule is stated without naming a lint step, because the Factory does not know the stack; the Python Space's step of ticket 25 enforces it where a repo has that Space.
- **`docs/agents/prose.md`**: the `unslop` rules in two groups, Write and Cut, less rule 13 (dashes and parentheses) and less the lines that only make sense to a tool that rewrites text (straight quotes, the scan-then-rewrite instruction, the rule numbers other skills cite).
- **`CODING_STANDARDS.md`**: the two sections are the summary and the review line of note 5, word for word. The file is 5,463 characters against the 12,000 budget. The Steering files section stays as ticket 22 left it; ticket 24 moves it.
- **Steering map**: two bake rows after `CODING_STANDARDS.md`, Load pointed, Read by Implement and Automated review, Edit when Coding standards and Stale steering. The `steering` lint step passes: the review lines of `CODING_STANDARDS.md` make both files reachable from `AGENTS.md` in two hops.
- **Design doc**: a section per file under Base Factory, each naming its skill as the source and what was left out; the `CODING_STANDARDS.md` section now describes the summary and review line, and "How shared standards ship" says the full rules ship as the two files, with no Editable block and no budget. `tests/unit/bakelib/factories/test_design_doc.py` passes.
- **Licence**: `no-comments` is MIT, copyright 2026 Lauren Tan, the same as `unslop` (the spec's Further Notes left this unverified). The credit the design doc gives: each file section names its skill, `no-comments` with its `references/comment-sicko.md`, as the source, says the text is bake's own words, and lists what was left out.
- **Checks**: `bake lint --all-tiers` passes (17 steps), `bake test` passes (5,156 tests, 1 skipped, 3 xfailed), the template suite expected files rewritten with `BAKE_UPDATE_EXPECTED=1` and the diff reviewed, and `docs/site/bakelib/factories.mdx` lists the two files in "What you get".
