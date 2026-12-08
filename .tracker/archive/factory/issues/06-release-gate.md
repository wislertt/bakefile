# 06: Release gate

Status: ready-for-human
Blocked by: 03, 04, 05, factory-steering 07 (`../../active/factory-steering/issues/07-full-loop-on-factory.md`)

Spec: [../spec.md](../spec.md), "Further Notes".

## What to build

The checks before the integration branch `factory` lands on `main` as one squash merge. The merge itself is the operator's call.

## Acceptance criteria

- [ ] `bake test` green on `factory`.
- [ ] bakefile on the new bases: `bake mc sync` up to date, `bake lint` passes.
- [ ] dotfiles tried with bakefile as a git dependency on `factory`: takeover diff shows header and Agent skills changes only, `bake lint` passes. Notes in `.tracker/.scratch/factory/`.
- [ ] An `/interrogate` pass over the `factory` diff against `main`; findings fixed or recorded.
- [ ] Rollout tickets drafted for dotfiles and agent-home (`ready-for-human`, in those repos), not filed until the operator says.

## Comments
