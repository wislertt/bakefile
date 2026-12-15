# 03: Document picking an env for every sub-Bakebook

Status: ready-for-agent

**Blocked by:** 05

**What to build:** a user who wants every SubBakebook to run in one env finds out how from `bake foreach --help` and the MetaBakebook docs, with no new option (ADR 0027), and how declared `envs` skip SubBakebooks that do not offer it.

- [ ] `bake foreach --help` gets a line on picking one env for every SubBakebook through the inherited environment, for example `ENV=p bake foreach deploy`.
- [ ] The MetaBakebook docs get a short section: `ENV=p bake foreach deploy`; a shell loop over runs for several envs; declared `envs` and the `skipped (no Env …)` row, with an example where only some SubBakebooks offer an Env; a SubBakebook entry's `env_vars` wins over the inherited value; a SubBakebook's `.env` file does not override it; per-env fan-out and a graph between SubBakebooks are out, with a link to ADR 0027.
- [ ] The docs show `env_vars` everywhere and mention `env` as its deprecated alias.
- [ ] The help test for `bake foreach --help` covers the new line.
