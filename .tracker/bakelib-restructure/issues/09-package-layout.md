# 09: Package layout

Type: grilling

Status: open

Blocked by: 02, 03, 04, 05, 06, 07, 08, 10

## Question

Where does every module, Space and template live in the new bakelib?

To decide:

- Grouping for Spaces (one subpackage per Space, with its templates and Migrations next to it?) and for non-Space packages (`managed_content`, `migration`, `environ`, `publisher`, `refreshable_cache`, `utils`): grouped, not flat.
- Package name: `bakelib.space` or `bakelib.spaces`.
- Where the future Spaces from tickets 05, 06 and 07 go.
- Constraint: room for a second CI host (GitLab CI and the like) as a sibling of the GitHub Actions Spaces, without building it.
- A home for per-Space extensible objects (`ManagedFile`, `Migration`, factory tasks).
- `FactorySpace` on top of slot Spaces (orchestrator, runner image, tracker kind, secrets), and the agent steering files Space as its parent.
- Which names `bakelib` exports at the top level.
- Homes for the non-Space kinds from [Split GitHubActionsTools](03-split-github-actions.md) (Utils, Vars, Env Bakebook), and a new name for the plain-function package now called `bakelib.utils`, since Utils now names a kind of Bakebook.

## Comments

- 2026-11-28: from [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md): place `TrivySpace`, `MintlifySpace`, `BaseNodeSpace`/`BunSpace`/`NpmSpace` and `FactorySpace` (with its slot variants, per [Factory slots](10-factory-slots.md)); leave room for Terraform, Docker, cloud-provider Spaces and Helm without building them. No separate steering files Space.
- 2026-11-28: from [Orchestrator Space](07-orchestrator-space.md): place `MetaBakebook` (a Utils by behaviour, named as an ADR 0010 exception) among the non-Space kinds; the future Terraform Space builds on it.
- 2026-11-28: from [Factory slots](10-factory-slots.md): the layout needs a home for `BaseFactory` and its `<Variant><Slot>Factory` variants (one per slot variant, more over time), plus the factory task object, and room for `_get_factory_task_setup_steps()` on `BaseSpace`.
