# 15: MetaBakebook and bake foreach

Status: resolved

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Orchestrator Space](../../bakelib-restructure/issues/07-orchestrator-space.md).

**What to build:** a monorepo root declares its child bakefiles and runs any command across them with `bake foreach`, each child in its own `bake` process.

- [x] `MetaBakebook` in `bakebooks/meta`, usable alone or mixed into a root Space; never imports children; a child may itself be a MetaBakebook
- [x] Children declared as paths or globs, each with optional environment variables
- [x] `bake foreach [flags] <command> [args]`: `--include`/`--exclude` (repeatable globs on child paths), `-j N`, `--keep-going`; flags end at the first plain word, no `--`; the rest is forwarded
- [x] Runs through the existing `CliTaskRunner`s; parallel by default, `-j 1` sequential, subclass can set the default; ADR 0005 unchanged
- [x] A child missing the command fails like any failure; without `--keep-going` the run stops on first failure
- [x] CLI-seam tests for flag parsing and forwarding with runners mocked
- [x] One integration fixture test: a root and two child bakefiles, real runs covering parallel, `-j 1`, include/exclude, per-child env vars and a failing child
- [x] Exported; glossary (**MetaBakebook**) and ADR 0010 exception match; docs-site page, README

## Comments

- 2026-11-28: Stop-on-first-failure needed a small bake core addition: `CliTaskRunner`, `ParallelCliTaskRunner` and `SequentialCliTaskRunner` take `fail_fast: bool = False` (no task starts after a failure; running ones finish; the summary counts skipped tasks). Runner defaults are unchanged.
- 2026-11-28: API: `MetaBakebook(meta_children=[...])` with entries `str` or `MetaChild(path, env={...})`, and the field `meta_jobs: int | None = None` (a subclass sets `1` for ordered layers, as the future Terraform Space will). Paths resolve from the root `bakefile.py` folder; a folder child runs `bake -C <folder>`, a `.py` path runs `bake -C <folder> -f <file>`. Both names are exported from `bakelib`; the module is `bakebooks/meta/bakebook.py`; the docs page is `docs/site/bakelib/meta-bakebook.mdx`.
- 2026-11-28: The integration test (`tests/integration/fixtures/bakelib/test_meta_bakebook.py`) takes about 70 s, since each nested `bake` start costs a few seconds.
