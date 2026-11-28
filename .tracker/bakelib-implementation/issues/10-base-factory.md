# 10: BaseFactory and LocalMarkdownTrackerFactory

Status: ready-for-agent

Blocked by: 02

Spec: [bakelib restructure](../spec.md). Decided in: [Factory slots](../../bakelib-restructure/issues/10-factory-slots.md), [Which new Spaces bakelib will ship](../../bakelib-restructure/issues/05-new-spaces-in-bakelib.md), [Factory bakebook](../../bakelib-restructure/issues/06-factory.md). Prior prototype (evidence only, never merged): branch `prototype/factory-slots`.

**What to build:** a repo composes a factory from `BaseFactory` and one tracker variant, and gets the agent steering files rendered and kept in sync.

- [ ] New top-level `factories` package: `base` (`BaseFactory`) and `tracker` (`LocalMarkdownTrackerFactory`), both on `BaseSpace`, independent of GitHub Actions
- [ ] `BaseFactory` checks at load that each required slot (v1: tracker) is filled exactly once, failing on zero or two with the slot and classes named
- [ ] `LocalMarkdownTrackerFactory` renders `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md`, the `AGENTS.md` Agent skills section, and the `.claude/CLAUDE.md` to `AGENTS.md` symlink; templates start with the variant name
- [ ] Repo-specific parts of those files are editable blocks
- [ ] Composes as `class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory)`
- [ ] Expected files and block-name snapshots; CLI-seam tests for the slot check
- [ ] bakefile's own steering files are taken over and match what it has today, apart from the header
- [ ] Both exported; glossary (**Factory** suffix, **factory slot**, **factory task**) and ADR 0010 match; docs-site page and README
