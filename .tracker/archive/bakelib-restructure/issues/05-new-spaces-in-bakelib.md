# 05: Which new Spaces bakelib will ship

Type: grilling

Status: resolved

Blocked by: None

## Question

Which Spaces not yet in bakelib should the layout plan for, and which stay in a company layer or in a single repo?

Candidates from the [repo survey](../research/repo-survey.md):

- `NodeSpace` (bun): resume-as-code and portfolio share a near-identical book; ai-coding-crash-course uses npm. Site extras (Vercel, Lighthouse perf) in the Space or in the repos?
- `TerraformSpace`, `TerragruntSpace`, `DockerSpace`, `TrivySpace`: today only in a private company layer.
- Cloud-provider specific (stay in a company layer?): cloud auth, private package registry publishing, container deploy, Helm, scheduled-DAG sync.
- An agent steering files Space (`docs/agents/*.md`, the `AGENTS.md` skills section) from [Factory](06-factory.md): name and scope.
- Smaller repeated patterns: mintlify docs commands (zerv, leetcode-py, bakefile), shell linting (dotfiles), markdown lint (xbrain, agent-home).

Constraint: bakelib is public and company code is not. Anything generic is written fresh, never copied. Whether even the generic ideas can go public is the user's or their lead's call.

Not decided here: the multi-project orchestrator ([Orchestrator Space](07-orchestrator-space.md)) and the factory Space's shape ([Factory bakebook](06-factory.md), already settled).

## Comments

- 2026-11-28: from [Library and service Space names](04-role-space-names.md): a Docker Space would build on `BaseVersionedServiceSpace` (`bd(version)` resolved once), and a Terraform Space on `BaseServiceUtils`.
- 2026-11-28: [Factory slots](10-factory-slots.md): `FactorySpace` becomes `BaseFactory`, and the v1 tracker variant is `LocalMarkdownTrackerFactory`, mixed in by inheritance. The `GitHubActionsFactorySpace` combination is not shipped; the orchestrator variant is `GitHubActionsOrchestratorFactory`.

## Answer

Resolved in a grilling session (2026-11-28). Nothing moves into bakelib now; this fixes the definition and the spec.

**Rule.** A Space belongs in bakelib when it wraps a generic tool or service and at least two repos would use it as written. A cloud provider counts as generic (a GCP Space could be public). Anything specific to one org (env pins, network checkers) or used by one repo stays out.

**Three tiers.**

| Tier                    | Spaces                                                                                                                                     |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| In the spec             | `TrivySpace`, `MintlifySpace`, `BaseNodeSpace` with `BunSpace` and `NpmSpace`, `FactorySpace` (v1)                                         |
| Room in the layout only | Terraform and Terragrunt, Docker, cloud-provider Spaces (auth, registry publishing, container deploy), Helm. Built only with the lead's OK |
| Out                     | Org-specific code; single-repo patterns (shell lint, markdown lint, the Node site extras: Vercel, Lighthouse, `serve`)                     |

**In the spec:**

- **`TrivySpace(BaseSpace)`**: trivy in mise, a `scan` command, kept out of `lint` (slow, needs the network). Independent of `SecurityGitHubActionsSpace`, which keeps running trivy in CI.
- **`MintlifySpace`**: the Mintlify CLI in mise (confirm the current package name, `mintlify` or `mint`, before fixing it), `docs` (dev server) and `docs-check` (broken links, in `lint`); docs directory is a field, default `docs/site` (bakefile, zerv and leetcode-py all use it). Owns no `docs.json`, no pages and no `.mintignore`: with the Mintlify root at `docs/site/`, `docs/agents/` and `docs/adr/` sit outside the site.
- **Node, explicit package manager**: lockfile detection is rejected because stray lockfiles happen. `BaseNodeSpace` owns node in mise, the Node gitignore, and runs `lint`, `test` and `build` through `package.json` scripts, so each repo keeps its own tooling. `BunSpace` and `NpmSpace` add install, update and their lockfile; pnpm and yarn come when a repo needs them. `lint` fails on another manager's lockfile. Fits resume-as-code, portfolio (bun) and ai-coding-crash-course (npm).
- **`FactorySpace`, steering files and factory combined**: one Space, not a separate steering files Space (replaces `AgentDocsSpace` from [Factory bakebook](06-factory.md)). Built on `BaseSpace` only, independent of GitHub Actions; a GitHub Actions variant (`GitHubActionsFactorySpace(FactorySpace, GitHubActionsSpace)` or a slot object) is one variant among many. Its slots follow the course's parts: ticket tracker, git host, runner, orchestrator, observability, harness and model, factory tasks. bakelib ships only the variants the user uses. **v1** is the tracker slot with one variant (local markdown, GitHub on request), rendering `docs/agents/{issue-tracker,triage-labels,domain}.md`, the `AGENTS.md` Agent skills section and the `.claude/CLAUDE.md` -> `AGENTS.md` symlink. v1 leaves `GLOSSARY.md` and ADRs to the repo.

**Graduated:** [Factory slots: how variants plug in](10-factory-slots.md) (prototype: inheritance vs slot objects, and whether `Factory` becomes a class suffix and sub-kind) and [Shared glossary terms from Spaces](11-shared-glossary-terms.md).

**Glossary:** **Factory** added to `GLOSSARY.md`. **Factory task** and **factory slot** wait for [Factory slots](10-factory-slots.md).
