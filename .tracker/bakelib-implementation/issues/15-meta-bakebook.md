# 15: MetaBakebook and bake foreach

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Orchestrator Space](../../bakelib-restructure/issues/07-orchestrator-space.md).

**What to build:** a monorepo root declares its child bakefiles and runs any command across them with `bake foreach`, each child in its own `bake` process.

- [ ] `MetaBakebook` in `bakebooks/meta`, usable alone or mixed into a root Space; never imports children; a child may itself be a MetaBakebook
- [ ] Children declared as paths or globs, each with optional environment variables
- [ ] `bake foreach [flags] <command> [args]`: `--include`/`--exclude` (repeatable globs on child paths), `-j N`, `--keep-going`; flags end at the first plain word, no `--`; the rest is forwarded
- [ ] Runs through the existing `CliTaskRunner`s; parallel by default, `-j 1` sequential, subclass can set the default; ADR 0005 unchanged
- [ ] A child missing the command fails like any failure; without `--keep-going` the run stops on first failure
- [ ] CLI-seam tests for flag parsing and forwarding with runners mocked
- [ ] One integration fixture test: a root and two child bakefiles, real runs covering parallel, `-j 1`, include/exclude, per-child env vars and a failing child
- [ ] Exported; glossary (**MetaBakebook**) and ADR 0010 exception match; docs-site page, README
