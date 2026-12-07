# 07: Full loop on `factory`

Status: resolved
Blocked by: 03, 06, 08, 09

Spec: [../spec.md](../spec.md), user stories 62 and 63.

## What to build

Proof that the lifecycle works before release. The maintainer runs it; the merges and the retro commit are the maintainer's call.

## Acceptance criteria

- [x] Automated review of `factory-steering` against `factory`; its Retro notes file written; findings fixed (review-fix notes written).
- [x] `factory-steering` merged into `factory`.
- [x] One `/retro` on `factory`: moves `active/factory-steering/` to `archive/` (`active/factory/` stays until Factory v1 ticket 06 resolves), reads their `retro/` notes, routes at least one finding through the Steering map, deletes every note it read, in one `chore(retro): …` commit.
- [x] If retro skipped a step, the `steering.md` pointer or "Running a retro" text sharpened and the loop rerun; a wrapper skill only if sharpening fails. Outcome in Comments.
- [x] `bake lint` passes on `factory` afterwards.

## Comments

- Review and review-fix done during `/implement-spec` (notes `retro/2026-12-07-review.md`, `retro/2026-12-07-review-fix.md`); squash-merged into `factory` as `c96b4a96`.
- Resolved before `/retro` on purpose: the retro archives a folder only when every ticket in it is resolved, and this ticket is the retro. The remaining boxes are ticked after it.
- Criterion changed: `active/factory/` cannot be archived by this retro, since Factory v1 ticket 06 (release gate) runs after it.
- Retro run 2026-12-07: the archive move and the retro edits were first committed separately, then combined into one `chore(retro)` commit when `factory` was tidied for its PR. It read all 8 notes files (tickets 01 and 02 wrote none) and routed them through the Steering map.
- Retro skipped a step: a fresh `/retro` session followed the skill's default (review the current session) and reached `docs/agents/steering.md` only through the old session log. Sharpened the managed Steering files pointer in `AGENTS.md` to name `/retro` and say "Running a retro" replaces that default. The edits and note deletions are in that `chore(retro)` commit.
- The Read step now reports a spec folder with notes but no review notes, after this spec's review notes were missed.
- Rerun 2026-12-07 (fresh headless `/retro`, no hints): read `docs/agents/steering.md` first, nothing to archive, read or route; no wrapper skill needed. `bake lint` passed on `factory` after the retro commit.
