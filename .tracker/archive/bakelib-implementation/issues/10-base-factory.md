# 10: BaseFactory and LocalMarkdownTrackerFactory

Status: wontfix

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Factory slots](../../bakelib-restructure/issues/10-factory-slots.md), [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md), [Factory bakebook](../../bakelib-restructure/issues/06-factory.md). Prior prototype (evidence only, never merged): branch `prototype/factory-slots`.

**What to build:** a repo composes a factory from `BaseFactory` and one tracker variant, and gets the agent steering files rendered and kept in sync.

- [x] New top-level `factories` package: `base` (`BaseFactory`) and `tracker` (`LocalMarkdownTrackerFactory`), both on `BaseSpace`, independent of GitHub Actions
- [x] `BaseFactory` checks at load that each required slot (v1: tracker) is filled exactly once, failing on zero or two with the slot and classes named
- [x] `LocalMarkdownTrackerFactory` renders `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md`, the `AGENTS.md` Agent skills section, and the `.claude/CLAUDE.md` to `AGENTS.md` symlink; templates start with the variant name
- [x] Repo-specific parts of those files are editable blocks
- [x] Composes as `class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory)`
- [x] Expected files and block-name snapshots; CLI-seam tests for the slot check
- [x] bakefile's own steering files are taken over and match what it has today, apart from the header
- [x] Both exported; glossary (**Factory** suffix, **factory slot**, **factory task**) and ADR 0010 match; docs-site page and README

## Comments

- 2026-11-28: Layout: `factories/base/factory.py` (`BaseFactory`, `REQUIRED_SLOTS`), `factories/tracker/local_markdown.py`, templates `factories/tracker/managed/local-markdown-{agents,domain,issue-tracker,triage-labels}.md`. A variant declares its slot with `factory_slot: ClassVar[str] = "tracker"`; only classes declaring it in their own `__dict__` count, so a subclass of a variant fills the slot once.
- 2026-11-28: The slot check runs in `BaseFactory.__init__`, not `model_post_init`: pydantic wraps `model_post_init` per class (private attributes), so a variant listed before `BaseFactory` skipped it. `DvcSpace.model_post_init` may have the same gap; not checked here.
- 2026-11-28: For ticket 11: `BaseFactory` alone cannot be constructed, and `TemplateSuite` renders each template through the class that declares it (`case.space(bake_manage_content=True)`). If `BaseFactory` declares `GLOSSARY.md`, the suite needs a way round the slot check (for example a test variant, or rendering through a composed class). `docs/agents/domain.md` is `local-markdown-domain.md` with one editable block `read_first`; add the shared-language note to its fixed text.
- 2026-11-28: The `.claude/CLAUDE.md` link is made in `_run_managed_sync` (so `mc sync`, `setup-dev`, `post-update`), relative `../AGENTS.md`; a non-link file there fails with exit 2 unless `--force`. `bake lint` does not check the link.
- 2026-11-29: Moved out of this spec by the maintainer: factories are a big feature and get their own spec. The code (a723b38) is reverted on the integration branch; bakefile's own steering files are hand-written again. Scope, where it goes and the lessons learned are in [backlog/factory.md](../../../backlog/factory.md).
