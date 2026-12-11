# Write the adoption seed as a backlog note

Type: task
Status: resolved
Blocked by: 05, 07, 13

## Question

Nothing to decide. Write `.tracker/backlog/build-deploy-adoption.md` as the seed of the second spec, from "Adoption" in [notes.md](../notes.md):

- The decisions under "Adoption scope" in the map, the answer to [Whether `bd` carries a verify member](07-verify-member-of-bd.md), and the answer to [The name of the `assert-` commands](13-name-of-the-assert-commands.md).
- What [Three real shapes on the prototype](05-three-real-shapes.md) showed for a library's `build` and `deploy`, with a pointer to the prototype branch.
- The questions still open for that spec, taken from the map's "Not yet specified": `bake deploy` without `--version`, the managed `publish.yml`, the npm publisher.
- Add a backlog note for `test` as a stepped command.

Carry over the zerv 0.8.48 problem statement and the npm use case from the notes.

## Answer

Resolved on 2026-12-09. Nothing to decide; the seed is one backlog note, [build-deploy-adoption.md](../../../backlog/build-deploy-adoption.md), `Status: needs-triage`. It carries the adoption scope of the map (with `check-deploy` in the new name and the relay wording of ticket 12), the decisions of [Whether `bd` carries a verify member](07-verify-member-of-bd.md) (membership, tiers, `fail_fast`, the where-a-check-goes guideline) and of [The name of the `assert-` commands](13-name-of-the-assert-commands.md) (hard migration, no aliases, `check-deploy` rides this spec), what [Three real shapes on the prototype](05-three-real-shapes.md) showed for a library's `build` and `deploy` with the pointer to `prototype/stepped-commands`, the map's open questions for this spec plus the two open items tickets 07 and 13 left (whether `check-deploy` takes `--version`, what the base's `check-deploy` returns when no Space fills it), and the zerv 0.8.48 problem statement, the npm use case and the interim note carried over from [notes.md](../notes.md) verbatim. It states it starts only after the developer has tried the mechanism on a real bakebook.

The map's out-of-scope note for `test` is folded into the same file, under Scope and Open, on the developer's call of 2026-12-09: one backlog, one spec.
