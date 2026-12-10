# 22: The check lines say when each check runs

Status: resolved
Blocked by: 21

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 84 to 87 and 102). Source: [../review-checklist.md](../review-checklist.md), section 11, note 2 and the first bullet of note 4.

## What to build

The two check lines of the Commands part say when each runs, in the words of the `/software-factory` skill ("Automated checks"). The full check uses `--all-tiers`, which runs every tier, as CI does. The same two lines are in `CONTRIBUTING.md`, and the opening line of `CODING_STANDARDS.md` names the full command. The exact lines are in the spec, under Implementation Decisions.

## Acceptance criteria

- [x] Main seam: the synced `AGENTS.md` and `CONTRIBUTING.md` hold the two lines of the spec, and the third Commands line of `AGENTS.md` is unchanged. No managed file names `bake lint --slow` as the check to run.
- [x] The synced `CODING_STANDARDS.md` opens with: mechanical rules live in the automated checks (`bake lint --all-tiers`), and this file holds the judgement calls.
- [x] The Factory design doc follows under `AGENTS.md`, `CONTRIBUTING.md` and `CODING_STANDARDS.md`, and so does principle 2 if it names the check commands. The doc-versus-code test passes.
- [x] Checked and noted in Comments: whether a Factory repo can be without the `lint` pre-commit hook. If it can, "(pre-commit)" is reworded so that the line is true there.
- [x] bakefile is resynced. Its own rule on who runs `bake test` is reworded so that it agrees with the new lines: the agent runs the tests before it calls the work done. Its "More to read" line on `--all-tiers` in `CONTRIBUTING.md` is cut where it now repeats bake's text. `bake lint` passes.
- [x] `docs/site/bakelib/factories.mdx` follows where it quotes the check lines.

## Comments

- **Main seam**: the two lines now read "- Quick automated checks (before you commit): `bake lint`." and "- Automated checks (before you call the work done): `bake lint --all-tiers`, then `bake test`.", in `agents.md` and in the "Setup and checks" part of `contributing.md`. The third Commands line is unchanged, and no managed file names `bake lint --slow`. Covered by the `COMMANDS` and `CONTRIBUTING_FIXED` constants of `tests/unit/bakelib/factories/test_factory.py` and by the six expected renders of the template suite.
- **The `lint` pre-commit hook (the check this ticket asked for)**: a Factory repo can be without it, three ways, and none of them fails. A bakebook that lists no hook tool Space declares no `.pre-commit-config.yaml` at all (rendered live: `.pre-commit-config.yaml` is not in `_get_managed_files()`). One that empties `_get_git_hooks()`, the seam the design doc names, writes the config without the `lint` hook, because `_check_git_hooks_have_a_hook_tool` (`src/bakelib/spaces/base/_git_hooks.py`) exempts `lint`. And a hook that is written still runs only after `bake setup-dev` installs it. So "(pre-commit)" was false in such a repo, and the quick line now says "(before you commit)": true whether the hook exists, and parallel to "before you call the work done". The spec's Implementation Decisions block keeps its draft with "(pre-commit)"; fixed texts are drafts the ticket builds from (the same way ticket 21 left the spec's stories as written).
- **`CODING_STANDARDS.md`**: the opening line is "Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls." in the template, and the parts table of the design doc names the automated checks. Covered by `STANDARDS_OPENING` and `coding-standards.md.expected`.
- **Design doc**: the Commands bullets under `AGENTS.md` carry the two lines. Principle 2 needs no change: it says "the three check commands", still three, and names no command. `docs/site/bakelib/factories.mdx` quotes none of the check lines (no "Quick check", "Slow check" or `--slow` there), so nothing to change on the docs site. `tests/unit/bakelib/factories/test_design_doc.py` passes.
- **bakefile**: resynced with `bake mc sync`, then again after the edits to the editable blocks, so `bake.lock` records their new text. The Working rules line is reworded to "Run targeted tests (`uv run pytest <path>::<test> -v`) during development. The full suite (`bake test`) takes about 80 seconds; run it before you call the work done." The "More to read" line is cut where it repeats the Commands: "`bake lint --all-tiers` (`-a`) adds the locked-pins guard.", the "runs every tier, as CI does" clause gone. The locked-pins fact stays because it is this repo's own (ADR 0002), and it stays true: the guard is a slow-tier step (`bakefile.py`, `at="check"` with no tier), so the full check runs it and the quick check does not.
- **Checks**: `bake lint --all-tiers` passes (17 steps), `bake test` passes (5,143 tests), and a second `bake mc sync` reports the repo's managed content up to date.
