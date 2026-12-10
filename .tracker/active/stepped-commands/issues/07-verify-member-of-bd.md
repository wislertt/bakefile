# Whether `bd` carries a verify member

Type: grilling
Status: resolved
Blocked by: 03

## Question

Is `bd` only `build` and `deploy`, or does it end with the `assert-deploy` steps?

Every service CI runs `bake build`, `bake deploy`, `bake assert-deploy` in a row. The developer wants `assert-deploy` to stay a command that CI calls by name, so the failing part is obvious in the workflow.

A third member that a plain `bake bd` leaves out breaks the rule in [Joining stepped commands](03-joining-stepped-commands.md) ("`bd` runs what its members would"), unless that rule gains a special case. Recommended at charting: no third member, and `assert-deploy` becomes a stepped command of its own. Decide once the join rule is settled.

Note, 2026-12-09: [Joining stepped commands](03-joining-stepped-commands.md) resolved with one tier list per joined command, so its rule now reads "`bd FLAGS` runs what its member commands would with the same flags, when they share their tiers". A third member command still has to fit that rule.

## Answer

Resolved on 2026-12-09 with the developer. `bd` is only `build` and `deploy`. The command called `assert-deploy` today becomes a stepped command of its own, which CI calls by name and a project may join after `bd`.

### Decisions

- **`bd` has two member commands**: `Steps.join(self.build(...), self.deploy(...))`. No third member command, no `bd --verify`, and no special case in the join rule of [Joining stepped commands](03-joining-stepped-commands.md).
- **`assert-deploy` is a stepped command**, with the builder `_get_assert_deploy_steps`. A Space or a child adds a check by name, `--plan`, `--include` and `--exclude` work on the checks, and it can be a member command.
- **bakelib ships no command of all three.** It ships `build`, `deploy`, `bd` and `assert-deploy`. A project that wants one command writes the join itself: `Steps.join(self.bd(version), self.assert_deploy())`, as `ship` does in the trial `_join.py` on `prototype/stepped-commands`. The stepped commands page can use it as the example of a joined command used as a member command.
- **Tiers**: bakelib's own `build`, `deploy` and `assert-deploy` declare no tiers, so a project's join of them needs no `tiers=`. A Space that wants tiers on one of them uses the same list and default on all three. This sharpens the convention in the answer of Joining stepped commands from "share one tier list" to "share one list, or have none".
- **`fail_fast`**: `assert-deploy` leaves it off, so every check reports. `build`, `deploy` and `bd` set it on ([Three real shapes on the prototype](05-three-real-shapes.md)). In a project's own join the joined command's setting decides.
- **Where a check goes is a guideline**, not something bake enforces: a check that the release landed (a rollout wait, the running digest) is a step in a late phase of `deploy`, so `bd` fails when the release did not land. A check that the deployed thing works (end-to-end tests, smoke requests) is a step of `assert-deploy`. The author decides.
- **The name is not decided here.** The developer is weighing `check` or `verify` against `assert`, for consistency with the software factory's "automated checks". It is [The name of the `assert-` commands](13-name-of-the-assert-commands.md). This answer says `assert-deploy`, the shipped name.

### For the adoption seed

- The decisions above, and the guideline on where a check goes.
- Open for the adoption spec: whether `assert-deploy` takes `--version`, and what the base's `assert-deploy` returns when no Space fills it. Both depend on [An option only one Space knows](12-option-only-one-space-knows.md) and on how the base's `build` and `deploy` turn out.

### Notes

- Not prototyped: the trial `_join.py` already joins `bd` with a `verify` command, with tiers that differ and a stated list. Nothing new was built for this ticket.
- No glossary term was added.
