# Factory: what a repo needs, what repeats, what a Space would own (research, 2026-11-28)

Answers [06: Factory](../issues/06-factory.md). Sources are local checkouts under `~/vault/repos/wislertt/`; course material is summarised, not quoted.

## 1. What a repo needs to take part in a factory

From the course (`cohort-005-project/course/software-factories-for-real-engineers/07-*`, `08-*`) and its end state:

- **Task definitions**: one `.github/workflows/agent-<task>.yml` per task (explore, implement, implement-spec, review), triggered by a label on an issue or PR (07/03, 07/05). Each installs the project's own toolchain (Node, `npm ci`, DB migrate and seed), so the workflow is stack-specific.
- **Run code**: `.sandcastle/agent-workflows/<task>/` (TypeScript plus prompts, about 630 lines) on the `@ai-hero/sandcastle` npm package; `shared/common.ts` is the one place that picks harness and model (07/04).
- **Runner image**: `.sandcastle/Dockerfile` (Node base, git, gh, Claude Code), built with sandcastle's own `docker build-image` (comment in the Dockerfile).
- **Secrets**: `CLAUDE_CODE_OAUTH_TOKEN` and a fine-grained `FACTORY_PAT`, set by hand in GitHub settings, because the built-in token cannot trigger further workflows (07/03).
- **Labels**: `agent:implement|review|explore|implement-spec|in-progress|queued|blocked` and `needs-a-human`, created with `gh label create --force` (07/05); the workflows also recreate the status labels themselves. Wayfinder adds `wayfinder:map`; `scripts/seed-wayfinder-issues.sh` is a course checkpoint loader, not repo setup.
- **Tracker config for the skills**: `docs/agents/issue-tracker.md`, `triage-labels.md`, `domain.md`, written by the `setup-matt-pocock-skills` skill.
- Part two (08/01, 08/02) moves orchestrator and runner off GitHub Actions; the `software-factory` skill is vocabulary only and installs nothing.

Finding: **none of the user's own repos runs a factory today.** `.sandcastle/` and `agent-*.yml` exist only in Matt's two course repos, and their `.sandcastle/` files are byte-identical course scaffolding (`ai-coding-crash-course/.sandcastle/` vs `cohort-005-project/.sandcastle/`). The user's tracker is local `.tracker/` markdown, with GitHub Issues only on request (`agent-home/wiki/00-gtd/01-action-support/agent-home/1-raw/tracker-config.md`, decisions 4, 7, 8). agent-home's `GLOSSARY.md` ("Harness") reserves "Factory" for the idea-to-merge pipeline.

## 2. What repeats across the user's repos

| File                                           | Repos                                | Shared vs specific                                                                                                                               |
| ---------------------------------------------- | ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `docs/agents/triage-labels.md`                 | bakefile, dotfiles, agent-home       | identical                                                                                                                                        |
| `docs/agents/issue-tracker.md` (local variant) | same three                           | identical except the repo slug (2 lines); agent-home also differs in one branch-policy bullet                                                    |
| `docs/agents/domain.md`                        | same three                           | identical in bakefile and dotfiles; agent-home rewrites the "where to read" list (GLOSSARY-MAP)                                                  |
| `AGENTS.md` `## Agent skills` section          | bakefile, dotfiles, agent-home       | same three subsections; differs by slug, one domain line, one agent-home-only paragraph. Rest of `AGENTS.md` is fully repo-specific              |
| `.claude/CLAUDE.md` -> `../AGENTS.md` symlink  | bakefile, dotfiles, agent-home, zerv | identical (the steering-file process in `agent-home/wiki/02-wealth/repo-steering-file-process.md` prescribes it)                                 |
| `.agents/skills/`, `.claude/skills/`           | per repo                             | all repo-specific; shared skills are installed globally under `~/.agents/skills` by the skills CLI (`~/.agents/.skill-lock.json`), so tool-owned |
| `.sandcastle/*`                                | course repos only                    | not in the user's repos                                                                                                                          |

Mapping onto managed content (ADR 0006, 0007):

- Repo slug: a **bakefile value** (from a Bakebook setting or the git remote; inference).
- agent-home's branch-policy bullet, domain "where to read" list, and the extra Agent skills paragraph: **editable blocks**.
- `AGENTS.md`: a template that is mostly one editable block (repo body) plus the fixed Agent skills section, which ADR 0006 allows.
- Tracker kind (local vs GitHub): a Space setting choosing between two templates; the GitHub variant (course repos' `docs/agents/issue-tracker.md`) shares almost no text with the local one.
- The symlink is not a rendered file: a `_setup_project` step plus a `_lint_fast` check (inference: the engine writes files, not links).
- Caveats: the three repos hold these files without a header, so taking them over needs `mc sync --force` (ADR 0009 removed adoption); re-running `setup-matt-pocock-skills` would then show as drift. Mintlify repos also need `docs/.mintignore` excluding `agents/` and `adr/` (tracker-config decision 5; bakefile has none yet).

## 3. Candidate commands

| Command                                                      | Fit                                                | Why                                                                                                                                                                        |
| ------------------------------------------------------------ | -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Run a factory task locally                                   | standalone (sandcastle, `npx tsx .sandcastle/...`) | Node-only, and sandcastle already owns it; a bake wrapper adds nothing                                                                                                     |
| Build the runner image                                       | standalone (`sandcastle docker build-image`)       | same                                                                                                                                                                       |
| Create tracker labels                                        | Space command, only for GitHub-tracker repos       | idempotent `gh label create --force` from a list in the Space; outward-facing, so explicit and never inside `setup-dev`. No current personal repo needs it (local tracker) |
| Check agent files (symlink resolves, `docs/agents/` present) | `_lint_fast` hook                                  | cheap, offline                                                                                                                                                             |
| Seed wayfinder issues                                        | nothing                                            | course-only                                                                                                                                                                |

## 4. Recommendation

> Superseded: this answered "does any repo run a factory today". The ticket asks what a factory bakebook would look like once built; see the Answer in [06](../issues/06-factory.md).

- **Not a "factory" Space now.** Nothing factory-specific repeats in the user's repos; the runtime is stack-specific and owned by sandcastle.
- **One small Space for the agent steering files**: `docs/agents/*.md` as managed files, the `AGENTS.md` Agent skills section, the `CLAUDE.md` symlink step and lint check, a tracker-kind setting, and a `tracker-labels` command for the GitHub variant. Suggested name **`AgentDocsSpace`** (or `AgentSteeringSpace`). Avoid "Factory" (agent-home reserves it for the pipeline) and "Orchestrator" (collides with [07](../issues/07-orchestrator-space.md)).
- **Later, if a factory is built on GitHub Actions**: a `FactorySpace` child of the GitHub Actions Space, inserting `agent-*.yml` workflows through template hooks (ADR 0007), with the agent label list. It is a separate Space because it depends on the CI flow and a stack, while the agent docs do not (inference).
