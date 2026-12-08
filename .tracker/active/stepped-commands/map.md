# Map: stepped commands that compose

Charted on 2026-12-08 from two backlog notes, now in [notes.md](notes.md).

## Destination

Every decision for the stepped command mechanism is made and proven on a prototype, so the spec can be written with `/to-spec`: a decorator, joining stepped commands (`bd` from `build` and `deploy`), a context that spans steps, and selection beyond tiers. The adoption decisions already made (build, deploy and `bd` replacing `publish`) are written into `.tracker/backlog/build-deploy-adoption.md` as the seed of a second spec, which starts only after the developer has tried the first.

## Notes

- Domain: bakelib's stepped commands. Read `docs/site/bakelib/stepped-commands.mdx`, `docs/adr/0013-stepped-commands-order-by-checkpoints.md` and the Steps section of `docs/reference/GLOSSARY.md` before any ticket. The code is `src/bakelib/spaces/base/steps.py` and `step_runner.py`.
- Seeds: [notes.md](notes.md) holds the decorator proposal and the publish problem this map started from.
- Research: [personal repos](research/personal-repos.md) and [patterns from service repos](research/service-repo-patterns.md). Read both before a prototype ticket: they hold the real shapes the design must serve.
- Skills: grilling tickets use `grilling` and `domain-modeling`; prototype tickets use `prototype`.
- This map carries prototype code. Every prototype ticket adds to one throwaway branch, `prototype/stepped-commands`, linked from the ticket and never merged. Nothing lands in `src/` from this map.
- The developer makes branches and commits. A session writes files and stops.
- Glossary: "stage", "phase" and "priority" are on the Avoid list for Checkpoint and Step. A new term goes into `docs/reference/GLOSSARY.md` when its ticket resolves.

## Decisions so far

Made in the charting session, so they have no ticket:

- **Composition is flattening**: `bd`'s steps are `build`'s steps followed by `deploy`'s in one collection, with one plan and one tally. Nesting a stepped command inside a step was rejected: `--include` could not reach an inner step. How flattening works in detail is [Joining stepped commands](issues/03-joining-stepped-commands.md).
- **Steps pass no values, with a stated convention**: a command's parameters (`--version`, `--target`) reach its steps through the builder's arguments. A value one step makes for a later one lives on `self`, and a consumer run alone computes it itself when it is missing. Artifacts travel on disk or in a registry. The spec states this convention.
- **No new flag for "only these steps"**: `--include NAME` already runs exactly the named steps whatever their tier. Its `--help` should say so.
- **Two specs**: the mechanism first, the adoption after the developer has tried the mechanism on a real bakebook.
- **Adoption scope** (second spec): `build`, `deploy`, `bd` and `assert-deploy` become stepped. `publish` is replaced by them and stays as a deprecated alias of `bd` until a Migration's expiry. `--registry` stays a parameter of `deploy`, one registry per run. `destroy`, `clean` and the single-step commands stay plain.

## Not yet specified

- The docs form: the decorator as the main example in the bakebook README and the stepped commands page.
- What `--plan` shows for a joined command and for a context that spans steps.
- Whether the "values on `self`" convention needs a helper, or stays a written rule.
- How the managed `publish.yml` offers build once, upload once.
- How an npm publisher fits the `deploy` steps: platform packages before the main one, and a rehearsal registry.
- What `bake deploy` does without `--version`, given that `bake build` computes one.

## Out of scope

- Changing zerv, data-kit or any other downstream repo: each has its own tracker.
- `test` as a stepped command: a real candidate with its own questions (coverage, durations, markers), so a backlog note.
- The MetaBakebook, `bake foreach` and positioning ideas from the task-runner comparison: they are in `.tracker/backlog/task-runner-comparison-ideas.md`.
