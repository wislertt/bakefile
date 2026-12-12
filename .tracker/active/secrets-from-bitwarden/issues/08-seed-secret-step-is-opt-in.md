# 08: The seed-secret step becomes an Opt-in step

Status: resolved

**What to build:** setup-dev never prompts for a seed secret. Its step is an Opt-in step whose check is that every seed secret is available (its env var is set, or the age cache holds it) and whose command is `setup-fnox`. `check-setup-dev` reports without failing. `setup-fnox` is the only place that prompts, keeping today's rules: skip what is cached, skip with no terminal, an empty paste declines, an env value wins over a freshly stored one. The age-key step stays a normal step.

**Blocked by:** 06, 07

- [x] setup-dev does not prompt, even with a terminal attached
- [x] Rows for: available from env, available from cache, missing (naming `bake setup-fnox`); tally passes in all three
- [x] `check-setup-dev` reports a missing seed secret without failing
- [x] `setup-fnox` prompts and stores, with the existing skip and decline behaviour covered

## Comments

- 2026-12-12: After the PR opened: `UserInputFetchFn` returns the env var named by its key before prompting, and `setup-fnox` no longer skips on no terminal first, so `FNOX_BWS_ACCESS_TOKEN=... bake setup-fnox` stores the token without a prompt, in CI too. Only the explicit key counts; `BWS_ACCESS_TOKEN` is not copied.
