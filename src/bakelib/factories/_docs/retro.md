# The retro

Part of the Factory design, whose `src/bakelib/factories/README.md` holds the principles cited by number: how the retro keeps Steering files small.

The retro is the one routine that changes Steering files, so it is where they are kept small. Its steps are bake's text in `docs/agents/steering.md`. Where debriefs are stored and read belongs to the ticket tracker variant.

What exists today: a run writes a debrief, each line with one of eleven labels (`DEBRIEF_LABELS` in `steering.py`), and the retro routes each line to a fix through the Steering map. A run reports only what it met. The retro also looks for three things no single run can see.

**Text nobody needs.** The prune step finds it, with evidence:

- A debrief gets a `Read` line listing the pointed files the run opened. It is not a label and routes nowhere. A pointed file no run read across a whole spec has a badly worded pointer or is not needed.
- The retro reads whole: `AGENTS.md` every time, every Steering file an approved edit touches, the docs of the code its spec changed (the module's README and the `docs/reference/` pages that name it), and the glossary entries and ADRs its spec touched, checked against the code by the `/domain-modeling` rules.
- It proposes cuts by the prune rule in the maintenance rules: stale, said elsewhere (the executable copy stays), found by reading the repo, followed by default, too vague to change behaviour, or in conflict with another line. A line that still matters but not on every run moves behind a pointer. It may propose a doubtful line without proof. The maintainer approves each cut, and the retro commit names each one.

An optional class adds a step after the prune step through `_get_retro_prune_steps()`. `DesignPrinciplesFactory` adds one for its doc (`src/bakelib/factories/_docs/design-principles-factory.md`).

**Time lost again and again.** A run cannot know that other runs lose the same time, so it reports what held it up under the `Slow` label, steps done by hand included. The Speed step of the ticket tracker variant reads these across debriefs, then picks, fixes and checks them.

**A rule that was written and still broken.** The Route step of "Running a retro" says how to fix such a finding without a second copy of the rule, and the Fix held step of the ticket tracker variant checks whether an earlier fix worked.

**What the retro reports besides findings:**

- The size in characters of each file with a budget, before and after its edits, so a retro that only adds text shows in its own commit.
- Every Factory file the bakebook replaces with a staged copy or detaches.

**When bake's own text is wrong.** A run reports the line as Stale steering and does not need to know who wrote it. The retro cannot edit a Managed block, so the maintenance rules in `docs/agents/steering.md` give the fix, in this order:

1. Change it through the bakebook class, when a setting or a seam covers it.
2. Fix it in bakelib, by a patch or an issue.
3. To fix it now, replace the template with a staged copy (`ManagedFile.from_text`) that changes only the wrong line, with a TODO comment that says what to fix in bakelib, and delete the copy when the release is out.

A staged copy keeps the file managed: its editable blocks still sync and lint still checks it, but it misses later upstream changes to its other lines until it is deleted. So a copy is meant to be short, and the retro lists each one. Detach only a file that has diverged for good: bake stops updating and checking all of it.
