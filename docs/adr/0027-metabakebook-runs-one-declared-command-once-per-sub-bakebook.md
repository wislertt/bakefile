# A MetaBakebook runs one declared command once per SubBakebook

A company monorepo moved its root to `MetaBakebook` and lost its hand-written `bd`, which ran every service once per env by setting `ENV` for each child. The task-runner comparison also showed where MetaBakebook could grow: a dependency graph between SubBakebooks (as turbo and nx have) and per-env fan-out.

A MetaBakebook stays a fan-out of one command: `bake foreach` runs a declared Foreach command once in each SubBakebook, with no graph between them and no SubBakebook run more than once. The env reaches a SubBakebook in two ways only: one env for every SubBakebook, chosen at run time through the environment the children inherit (`ENV=p bake foreach deploy`), and a fixed env per entry (`SubBakebook(path, env_vars=...)`), which wins over the inherited one. An entry may also declare the Envs its SubBakebooks offer (`envs`); when the MetaBakebook's Env variable is set, `bake foreach` skips a SubBakebook that does not offer it, so an Env only some SubBakebooks have never half-deploys. This filters runs and never adds one. Every env in one go is a shell loop of runs, or the CI matrix, which already has the locking and per-env gating a local fan-out would lack. `bake foreach` runs only declared Foreach commands, with no escape hatch such as `--any`: the root rejects a typo, and its help shows each command's default arguments and SubBakebooks.

## Considered Options

- **Named variants on `SubBakebook`** (`variants={"d": {"ENV": "d"}, ...}`, task names like `services/billing[d]`). Rejected: a new concept, plus a rule for which commands ignore variants, to replace a shell loop.
- **A `runs` callable on `ForeachCommand`** returning env overlays per SubBakebook. Rejected for the same reason, and it moves MetaBakebook toward a deploy orchestrator.
- **A dependency graph between SubBakebooks.** Rejected: lint, test, update and setup-dev need none, and cross-SubBakebook build and deploy belongs to CI.
- **A `bake foreach --env KEY=VALUE` option.** Rejected for now: it adds only help visibility and precedence over a pinned entry; a repeated key could not mean "loop" without bringing back per-env fan-out.
- **Ask each SubBakebook which Envs it offers** (a probe before the run). Rejected: a new contract between root and SubBakebook and an extra process per SubBakebook; the root declares them instead, accepting that a newly added Env is skipped until the root lists it.
- **`bake foreach --any <cmd>`.** Rejected: an undeclared command skips the typo check and the help, and adding a Foreach command is one line.
