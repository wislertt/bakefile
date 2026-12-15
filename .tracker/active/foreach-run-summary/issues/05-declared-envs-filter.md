# 05: Skip sub-Bakebooks that do not offer the Env

Status: resolved

**Blocked by:** 04

**What to build:** a SubBakebook entry declares the Envs it offers, and `ENV=d1 bake foreach deploy` runs only the SubBakebooks that offer `d1`, skipping the rest with the reason on their rows, instead of half-deploying and failing. The environment-variable field `env` becomes `env_vars`. See the spec's "Declared Envs on an entry" and following Implementation Decisions.

- [x] `SubBakebook` gains `envs`; no `envs` declared means every Env. It applies to every SubBakebook the entry's glob matches.
- [x] MetaBakebook gains `env_var_name`, default `"ENV"`, read from the root's environment.
- [x] With the Env variable set and non-empty, a SubBakebook whose entry declares `envs` without it never starts; its row shows `skipped (no Env <env>)`, it counts as skipped, and it does not fail the run.
- [x] The filter applies after `--include`, `--exclude` and a Foreach command's own `sub_bakebooks`.
- [x] When the filter skips every selected SubBakebook, the run fails before starting any, naming the Env and listing the declared Envs.
- [x] An unset or empty Env variable skips nothing: every SubBakebook runs as today.
- [x] An entry that declares `envs` and also sets the Env variable in `env_vars` fails at load.
- [x] `SubBakebook.env` is renamed `env_vars`; `env` keeps working as a deprecated alias that warns, following the repo's deprecation conventions. Every use in bakelib, examples, tests and docs moves to `env_vars`.
- [x] Ticket 04's duplicate rule compares `envs` as well as `env_vars`.
- [x] Works under a dry run: skipped SubBakebooks are shown as skipped, not dry-run.
- [x] Unit tests with `FakeRunner` cover each case above; one integration test on a real `bake foreach` run with `EnvBakebooks` SubBakebooks, one lacking the Env, shows it skipped and the others run.

## Comments

- 2026-12-15, review fix: by maintainer decision, `SubBakebook.env` is a hard cut-over to `env_vars` with no deprecated alias. The alias, its warning and its tests are gone; `SubBakebook(path, env=...)` now raises a `TypeError`.
