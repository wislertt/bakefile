# Renames to phase, hook and check-setup-dev

Type: task
Status: ready-for-agent
Blocked by: None (can start immediately)

The spec's first ticket ([Checkpoint or phase](10-checkpoint-or-phase.md), [The name of the `assert-` commands](13-name-of-the-assert-commands.md)): every rename of the mechanism, one ticket, no behaviour change. It blocks the rest of the spec.

## What to build

`bake lint --plan`, the docs and the code read in the new vocabulary, and everything still passes:

- "Checkpoint" becomes "phase" for every stepped command: the constructor argument, `add_phase`, `.phases`, the `LINT_PHASES`/`SETUP_DEV_PHASES`/`UPDATE_PHASES` constants, the plan's `PHASE` column, internal names and error messages. `at=` stays: it is the placement argument, as `after=` is. A phase is a span that holds steps; the docs say a step is "in" a phase.
- `CiStep.phase` becomes `hook=`, `CiPhase` becomes `CiHook` (managed-content API; no outside users).
- `assert-setup-dev` becomes `check-setup-dev`, hard migration, no aliases; its help copy says check, not verify. Its overrides rename with it.
- ADR 0013 is rewritten in place: the word replaced throughout, title and file name say phases, one Considered Options line recording "checkpoint" until 2026-12. The same edit prunes it by the ADR rules in `docs/agents/steering.md`: no status frontmatter, no prototype-branch link, bare "hooks" named as builders, and the how-it-works already in `docs/site/bakelib/stepped-commands.mdx` cut. ADR 0025's wording follows the rename where it names checkpoints.
- The glossary (`docs/reference/GLOSSARY.md`): the Checkpoint entry becomes the Phase entry ("A named part of a stepped command's run that holds steps. Phases run in series: a step starts only after every step of the earlier phases has finished."), "checkpoint" joins its Avoid list (stage, priority, hook, fixed-point step), "phase" leaves Step's Avoid list, and the Context entry says "phases" for "checkpoints". No new term: "check" stays a plain word.
- The test helpers in `tests/utils/stepped.py` follow the rename: `plan_rows` asserts the `CHECKPOINT` header, and `documented_lint_steps` imports `LINT_CHECKPOINTS` and reads the "Checkpoint" table in `docs/site/bakelib/spaces.mdx`. Their callers rename with them: `test_lint_checkpoints.py` and `test_factory_lint_steps_are_listed_in_the_spaces_doc_tables` in `tests/unit/bakelib/factories/test_factory.py`, and `tests/unit/bakelib/test_init.py` lists `LINT_CHECKPOINTS` as an export. The Factory lint steps (`claude-md-link`, `steering` in `src/bakelib/factories/core.py`, `tracker-layout` in `src/bakelib/factories/tracker/local_markdown.py`) use `at="pre-format"`, which stays; they need no change beyond the sweep.
- Release-note lines drafted for: the phase renames, `CiStep` to `hook=`, the command rename, and the `--include` change that lands in ticket 17.

No aliases and no Migration for any rename. The rename breaks no known repo: nothing outside bakefile uses `add_checkpoint`, `checkpoints=`, `.checkpoints` or the constants; about a dozen repos use `at=`, which stays.

## Acceptance criteria

- [ ] No "checkpoint" spelling remains in the stepped-command API, docs or error messages (`phases=` everywhere; `at=` untouched)
- [ ] `bake lint`, `bake setup-dev` and `bake check-setup-dev` run exactly as before the rename; the full suite passes with no behaviour change
- [ ] The plan table's column says `PHASE`; a placement error names phases
- [ ] ADR 0013 is rewritten and the glossary changed as above, with no new term; the docs use "in a phase"
- [ ] Release-note lines exist in the ticket or the docs draft
