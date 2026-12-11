# The retro

Part of the Factory design, whose `src/bakelib/factories/README.md` holds the principles cited by number: how the retro keeps Steering files small.

The retro is the one routine that changes Steering files, so it is where they are kept small. Its steps are bake's text in `docs/agents/steering.md`. Where debriefs are stored and read belongs to the ticket tracker variant.

What exists today: a run writes a debrief, each line with one of ten labels (`DEBRIEF_LABELS` in `steering.py`), and the retro routes each line to a fix through the Steering map. Every label reports friction a run felt. The retro also looks for three things no run can feel.

**Text nobody needs.** The prune step finds it, with evidence:

- A debrief gets a `Read` line listing the pointed files the run opened. It is not a label and routes nowhere. A pointed file no run read across a whole spec has a badly worded pointer or is not needed.
- The retro reads whole: `AGENTS.md` every time, every Steering file an approved edit touches, the docs of the code its spec changed (the module's README and the `docs/reference/` pages that name it), and the glossary entries and ADRs its spec touched, checked against the code by the `/domain-modeling` rules.
- It proposes cuts by the prune rule in the maintenance rules: stale, said elsewhere (the executable copy stays), found by reading the repo, followed by default, too vague to change behaviour, or in conflict with another line. A line that still matters but not on every run moves behind a pointer. It may propose a doubtful line without proof. The maintainer approves each cut, and the retro commit names each one.

**Work done by hand again and again.** A label, Repeated work: steps a run did by hand that a command could do. A run cannot know it repeats another run, so it reports the steps, and the retro sees them in several debriefs. The route is a bake command when the steps are always the same, then a skill when they need judgement, then a doc behind a pointer. A command comes first because it adds no text to a Steering file (principle 7).

**A rule that was written and still broken.** The retro never adds a second copy of a written rule. When a finding repeats one, the fix is a lint step or a reworded line.

**What the retro reports besides findings:**

- The size in characters of each file with a budget, before and after its edits, so a retro that only adds text shows in its own commit.
- Every Factory file the bakebook detaches.

**When bake's own text is wrong.** A run reports the line as Stale steering and does not need to know who wrote it. The retro cannot edit a Managed block, so the maintenance rules in `docs/agents/steering.md` give the fix, in this order:

1. Change it through the bakebook class, when a setting or a seam covers it.
2. Fix it in bakelib, by a patch or an issue.
3. To fix it now, detach the file, with a TODO comment beside the `.detach()` call that says what to fix in bakelib, and attach it again when the release is out.

Detaching is per file: bake stops updating every Managed block in it, not only the wrong one. So a detach is meant to be short, and the retro lists each one.
