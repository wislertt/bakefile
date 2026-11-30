# 06: Factory bakebook: what it would look like, and whether it is a Space

Type: research

Status: resolved

Blocked by: None

## Question

A factory bakebook is coming soon: a Bakebook that sets up and runs Matt Pocock's software factory (the automated idea-to-merge pipeline: tasks, runs, runners, orchestrator, ticket tracker) in a repo. If it existed, what would it look like, would it be a Space, and what must the restructured layout leave room for? (None exists today; the question is its shape, not whether repos have one.)

Look at:

- Files repeated across repos that could be managed content: `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md`, `GLOSSARY.md` scaffolding, `.agents/skills/`, `AGENTS.md` and the `.claude/CLAUDE.md` symlink.
- Candidate commands: run a factory task locally (implement, review), build the runner image (`.sandcastle/Dockerfile`), create tracker labels (`wayfinder:*`, triage labels).
- Sources: `~/vault/repos/wislertt/cohort-005-project` (`course/software-factories-for-real-engineers/07-*`, `08-*`, `.agents/skills/software-factory/`, `.sandcastle/`), `~/vault/repos/wislertt/ai-coding-crash-course/.sandcastle/`, `~/vault/repos/wislertt/agent-home` (`GLOSSARY.md` "Factory", `wiki/02-wealth/repo-steering-file-process.md`), and `docs/agents/` in bakefile and other repos.

## Answer

Research: [factory.md](../research/factory.md) (what a factory needs, from the course repos). Shape below is a design proposal built on it; inference unless sourced there.

**Yes, it is a Space** (`FactorySpace`): it plugs into the same hooks as every other Space and adds commands.

What it would own:

- **Managed files**: per task, the orchestrator wiring (`.github/workflows/agent-<task>.yml`, label-triggered) and the run code and prompt (`.sandcastle/agent-workflows/<task>/`, prompt as an editable block); the runner image (`.sandcastle/Dockerfile`); the agent steering files (`docs/agents/*.md`, the `AGENTS.md` skills section).
- **Tools**: sandcastle and its runtime (node or bun), gh.
- **Secrets**: the agent token and the factory PAT through the secrets Space (fnox), pushed to the orchestrator.
- **Commands**: run a task locally against a ticket (wrapping sandcastle so secrets and env come from bake), build the runner image, set up the orchestrator (labels, secrets; outward-facing, so explicit, never inside `setup-dev`), and an assert that labels and secrets exist.

Structural consequences for the layout:

1. **Factory tasks are a new extensible object**, like `ManagedFile` and `Migration`: a child Space adds a task through a hook (e.g. `_get_factory_tasks()`), and each task renders its own wiring and run code. The layout needs a home for such per-Space objects next to the Space.
2. **The factory sits on slot Spaces.** Matt's five slots map onto Spaces: orchestrator = the GitHub Actions Space (a sibling later, the same room the second CI host needs), runner = a Docker or sandcastle image, ticket tracker = a tracker kind (local markdown, GitHub Issues, later Jira), secrets = the secrets Space. `FactorySpace` builds on those rather than bundling them.
3. **Agent steering files split out** as their own small Space (`AgentDocsSpace`, name open), the factory's parent, since repos want them without a factory (bakefile, dotfiles and agent-home share them today, near-identical).
4. **Tasks are per stack**: a task's workflow installs the project's toolchain, so the language Space must contribute its setup steps to each task, the same plug-in problem as stack jobs in the zerv flow's `ci.yml` ([Zerv flow Space](08-zerv-flow-space.md)).

Naming: "task" already means a bake command (`CliTask`), so use **factory task**; "orchestrator" is the factory's term for what starts runs, so [Orchestrator Space](07-orchestrator-space.md) needs another name; "Factory" is reserved by agent-home's glossary for the pipeline, which matches `FactorySpace`.

## Comments

- 2026-11-28: revised by [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md): the steering files are part of `FactorySpace` (its v1), not a separate `AgentDocsSpace`; `FactorySpace` is independent of GitHub Actions, which is one orchestrator variant rather than the orchestrator. How slot variants plug in moved to [Factory slots](10-factory-slots.md).
- 2026-11-28: [Factory slots](10-factory-slots.md): slots are filled by inheriting one `...Factory` variant per slot; the core is `BaseFactory`.
