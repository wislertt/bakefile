# A seam for a repo's own retro steps

Status: needs-triage

Raised on 2026-12-20 by agent-home's retro; filed by the 2026-12-22 retro.

The managed "Running a retro" text fixes the Watch, Route, Prune and Close steps. agent-home keeps its counts, its approval rule and its last-retro date elsewhere, so the template contradicts them, and the repo cannot change those lines.

Proposal: a seam where a repo replaces or appends to those steps, as `USER_FACTORY_RETRO_STEPS` does for a repo's own steps, or a pointer from the template to the repo's own rules.

Settled in part on 2026-12-23, by changing the managed text itself: Close reads the debriefs that landed since the Read step and says when a retro ends, a declined finding keeps its watch with a `Declined:` line, and the Retro line in `AGENTS.md` does step 1 of the `retro` skill first, when it is installed. agent-home can drop its rewords for these. Still open: a repo's own counts, approval rule, last-retro date and extra Close steps (agent-home runs a command there).

One repo needs it today.
