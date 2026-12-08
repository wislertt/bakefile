# Joining stepped commands

Type: prototype
Status: open
Blocked by: 01

## Question

How does one stepped command take its steps from others, so `bd` is `build` then `deploy`, and a `build` can itself be made of smaller parts?

Flattening is decided (see the map). Build the join on `prototype/stepped-commands` and answer:

- **The rule**: recommended is that `bake bd FLAGS` runs exactly the steps `bake build FLAGS` then `bake deploy FLAGS` would, in one plan and one tally.
- **Tiers**: under that rule they resolve per member, so `-s` reaches one tier higher in each. What `--tier NAME` means when only one member has that tier.
- **Checkpoints**: recommended is that a member with none becomes one checkpoint named after it (`build`), and a member with its own keeps them, prefixed (`build:prepare`).
- **Step names**: recommended is unprefixed, with a clash between members an error at load, so `--include upload` means the same step in `bd` and in `deploy`.
- **Parameters**: `bd` resolves a shared one (the version) once and passes it to each member's builder.
- **Depth**: recommended is that a joined command can itself be a member. A plain command is never a member: its method is used as a step, and the plain command stays as a one-line entry (a Terraform `plan` beside a `build` made of clean, init and plan).
- **Children**: a child changes a member through that member's builder, and the joined command follows.
- The name of the operation and of the thing it makes, for the glossary.
