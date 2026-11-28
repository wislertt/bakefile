# 05: Which new Spaces bakelib will ship

Type: grilling

Status: open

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
