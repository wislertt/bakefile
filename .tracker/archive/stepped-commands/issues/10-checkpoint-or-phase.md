# Checkpoint or phase

Type: grilling
Status: resolved

## Question

Does "checkpoint" become "phase" everywhere, for `lint`, `setup-dev` and `update` as well as for joined commands?

Raised by the developer on 2026-12-09 while working [Joining stepped commands](03-joining-stepped-commands.md). In a joined plan, `build` and `deploy` read as spans that hold steps, not as points, and the developer feels "phase" fits the whole concept better. Nothing in the join depends on the word.

Facts found that day:

- "Phase" is already a public name in bakelib: `CiStep` has a `phase=` field (`before_tools`, `after_install`, `after_test`), exported and described in `docs/site/bakelib/managed-content.mdx`.
- `docs/reference/GLOSSARY.md` lists "phase" under Avoid for Step, and the map lists it under Avoid for Checkpoint and Step.
- "Checkpoint" is shipped API: `checkpoints=`, `add_checkpoint`, `.checkpoints`, the constants `LINT_CHECKPOINTS`, `SETUP_DEV_CHECKPOINTS` and `UPDATE_CHECKPOINTS`, the CHECKPOINT column of `--plan`, and the title of ADR 0013. The word appears 349 times in `src`, `docs` and `tests`.
- Downstream repos override the three step hooks (see [personal repos](../research/personal-repos.md)), so a rename can break them.
- The mechanism spec already carries one breaking change (`--include`), so the beta is the cheapest time to rename.

Decide:

- The word: "checkpoint", "phase", or another.
- What `at=` becomes: "at a phase" reads less well, and `in` is a Python keyword, so the field stays `at=` or becomes `phase=`.
- What `CiStep.phase` is called if a step gains a phase of its own.
- Whether the old names stay as deprecated aliases until a Migration's expiry, or go at once in the beta.
- Whether ADR 0013 is amended or superseded.

It blocks no other ticket. It must be resolved before the spec is written, since the spec uses the word throughout.

## Answer

Resolved on 2026-12-09 with the developer. "Checkpoint" becomes "phase" for every stepped command, joined or not, and nothing changes in behaviour.

### Decisions

- **The word is "phase".** "Checkpoint" reads as a gate between things, and a joined plan shows `build` holding six steps. "Stage" was the name in the rejected first version of ADR 0013 (`LintStage.FORMAT + 5`), and bakelib already uses it for git stages.
- **A phase is a span that holds steps, not a point.** The glossary entry becomes: "**Phase**: A named part of a stepped command's run that holds steps. Phases run in series: a step starts only after every step of the earlier phases has finished." The docs say a step is "in" a phase.
- **`at=` stays** (`Step(fn, at="check")`), with no `phase=` field on a step. It is the placement argument, as `after=` is.
- **The other names follow**: `phases=`, `add_phase(name, before=... or after=...)`, `.phases`, `LINT_PHASES`, `SETUP_DEV_PHASES`, `UPDATE_PHASES`, and the `PHASE` column of `--plan`. Internal names and error messages follow too. The join's prefix is unchanged: `build:prepare` is the prepare phase of `build`.
- **No aliases and no Migration.** The old names go at once. The release note lists the renames beside the `--include` change.
- **`CiStep.phase` becomes `hook=`, and `CiPhase` becomes `CiHook`**, also at once. Its value names a Template hook in the shared workflow (`shared_ci.py` passes it to `managed_file.insert`), so it is a spot and not a span. After this, "phase" means one thing in bakelib.
- **ADR 0013 is amended, not superseded.** It keeps its number and decisions. The word is replaced throughout, the title and file name say "phases", and Considered Options gains one line: "Checkpoint" as the name, until 2026-12: it read as a point, and a joined command made it a span.
- **Glossary**: the entry is "Phase", "checkpoint" joins its Avoid list beside stage, priority, hook and fixed-point step, and "phase" leaves Step's Avoid list.

### Facts the decisions rest on

Searched on 2026-12-09 across every repo under `~/vault/repos`, personal and company:

- Nothing outside bakefile uses `add_checkpoint`, `checkpoints=`, `.checkpoints` or the `*_CHECKPOINTS` constants. About a dozen repos use `at="..."`. With `at=` kept, the rename breaks no known repo.
- Nothing outside bakefile constructs `CiStep` or uses `CiPhase`.
- A Migration acts on a project's managed files, not on its `bakefile.py`, so it could not rewrite an override.

### What the spec must carry

- The rename is the mechanism spec's first ticket and blocks the rest. It is one ticket with no behaviour change: the checkpoint to phase rename in `src`, `tests` and `docs`, the `CiStep` rename, the amended ADR 0013 and the glossary change.
- `docs/reference/GLOSSARY.md` and ADR 0013 change with that ticket, not on resolving this one. Changed earlier, they would disagree with the shipped code and docs, and `main` may release in between. This is an exception to the map's rule that a term enters the glossary when its ticket resolves.
- The `CiStep` rename is managed-content API, so the spec names it as a side change.

### For the rest of this map

- Open tickets and their answers say "phase" in prose.
- Prototype code on `prototype/stepped-commands` keeps the shipped names (`checkpoints=`, `add_checkpoint`), since it runs against today's `src`.
- The resolved answers of 01 to 03 stay as written. Their "checkpoint" is "phase".
