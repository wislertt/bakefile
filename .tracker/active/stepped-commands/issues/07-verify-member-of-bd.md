# Whether `bd` carries a verify member

Type: grilling
Status: open
Blocked by: 03

## Question

Is `bd` only `build` and `deploy`, or does it end with the `assert-deploy` steps?

Every service CI runs `bake build`, `bake deploy`, `bake assert-deploy` in a row. The developer wants `assert-deploy` to stay a command that CI calls by name, so the failing part is obvious in the workflow.

A third member that a plain `bake bd` leaves out breaks the rule in [Joining stepped commands](03-joining-stepped-commands.md) ("`bd` runs what its members would"), unless that rule gains a special case. Recommended at charting: no third member, and `assert-deploy` becomes a stepped command of its own. Decide once the join rule is settled.
