# Factory: notes for a later spec

Status: needs-triage

Moved out of the [bakelib restructure](../bakelib-implementation/spec.md) on 2026-11-29: factories are a big feature and get their own spec. The first build (ticket 10 of that spec) is reverted; its code is commit `a723b38` on `refactor/bakelib-restructure`, as evidence for the next attempt. The [shared glossary](factory-shared-glossary.md) builds on it.

## What it was

A repo composes a Factory by listing `BaseFactory` and one variant per factory slot as bases: `class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory)`. `BaseFactory` checks at load that each required slot (v1: tracker) is filled exactly once. `LocalMarkdownTrackerFactory` renders the agent steering files: `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md`, the `AGENTS.md` Agent skills section, and the `.claude/CLAUDE.md` link to `AGENTS.md`. Original requirements: user stories 84 to 89 and the Factory decisions in the bakelib restructure spec; the decision tickets are [Factory slots](../bakelib-restructure/issues/10-factory-slots.md) and [Factory bakebook](../bakelib-restructure/issues/06-factory.md).

## Where it goes when it comes back

- Code: a top-level `src/bakelib/factories/` package beside `spaces` and `bakebooks`: `base/factory.py` (`BaseFactory`, `REQUIRED_SLOTS`) and one folder per slot, `tracker/local_markdown.py` in v1.
- Templates: `src/bakelib/factories/tracker/managed/local-markdown-{agents,domain,issue-tracker,triage-labels}.md`, with expected files under `tests/unit/bakelib/managed_content/expected/bakelib/factories/`.
- Tests: `tests/unit/bakelib/factories/`, and the `tests/README.md` tree.
- Exports: `BaseFactory` and `LocalMarkdownTrackerFactory` from `bakelib`, listed in `tests/unit/bakelib/test_init.py`.
- Docs: `docs/site/bakelib/factories.mdx` (and `docs.json`), the line in `docs/site/bakelib/spaces.mdx`, the root `README.md` bakelib line.
- bakefile's own `bakefile.py`: add both bases, then `mc sync --force` takes over the hand-written steering files and adds their `bake.lock` entries.
- Naming is already decided and kept: the `Factory` suffix in ADR 0010 and the Factory, Factory slot and Factory task terms in `GLOSSARY.md`.

## Lessons learned

- Run the slot check in `BaseFactory.__init__`, not `model_post_init`: pydantic wraps `model_post_init` per class, so a variant listed before `BaseFactory` skipped it. `DvcSpace.model_post_init` may have the same gap.
- A variant declares its slot with `factory_slot: ClassVar[str]`, counted only from a class's own `__dict__`, so a subclass of a variant fills the slot once.
- `BaseFactory` alone cannot be constructed, so template tests render through the class that declares each template; anything `BaseFactory` declares itself needs a test variant or a composed class.
- The `.claude/CLAUDE.md` link is made in `_run_managed_sync` (relative `../AGENTS.md`); a non-link file there fails with exit 2 unless `--force`, and `bake lint` does not check the link.
- Taking over the existing steering files changed nothing but the managed header; repo-specific parts became editable blocks.
