# 09: Package layout

Type: grilling

Status: resolved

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

## Answer

Resolved in a grilling session (2026-11-28). Grouped by kind of reusable Bakebook, then by topic.

```
bakelib/
  __init__.py        # exports: every public reusable Bakebook, params, __version__, Migration, ManagedFile, suppress
  _params.py         # absorbs space/params.py
  spaces/
    base/            # BaseSpace (private modules by concern), Migration; managed/: gitignore, oxfmt, pre-commit-config
    python/          # PythonSpace, PythonLibSpace, PyPI publisher
    rust/            # RustSpace, RustLibSpace, crates publisher
    node/            # BaseNodeSpace, BunSpace, NpmSpace
    lib/             # BaseLibSpace, Publisher ABC
    github_actions/  # GitHubActionsSpace, SecurityGitHubActionsSpace, ZervFlowGitHubActionsSpace (+ catalog); managed/
    dvc/             # DvcSpace, MediaDvcSpace (Space module + report/remedy module)
    misc/            # FnoxSpace, SubmodulesSpace, RenovateSpace, TrivySpace, MintlifySpace, BaseVersionedServiceSpace; managed/
  factories/
    base/            # BaseFactory (exactly-once slot check), factory task object
    tracker/         # LocalMarkdownTrackerFactory, later GitHubIssuesTrackerFactory; managed/
  bakebooks/
    environ/         # BaseEnv, EnvBakebook, EnvBakebooks, Dev/Staging/ProdEnvBakebook, presets
    meta/            # MetaBakebook
    secret/          # SecretUtils
    misc/            # CleanUtils, CiVars, BaseServiceUtils
  managed_content/   # ManagedFile, engine
  refreshable_cache/
  utils/             # plain functions: suppress, Fetch, gitignore rendering, brew/mise helpers (private)
```

- **By kind first.** `spaces` (plural) holds Spaces, `factories` the `Factory` sub-kind (its own top-level package, as the one named sub-kind with its own suffix), `bakebooks` the other kinds (Utils, Vars, Env Bakebook, `MetaBakebook`). No umbrella for the machinery: `managed_content`, `refreshable_cache` and `utils` stay at the top level. `bakelib.publisher` dissolves (below).
- **Groups, not one package per Space.** Inside each kind, one subpackage per topic, always a package, holding its Spaces, its private modules and its templates in `managed/` (the engine loads `<package>/managed/<name>`). A group must carry real substance: small Spaces share `misc/` and move to their own group when they grow. Not `tools/`: the glossary rejects "Tools".
- **A class that spans two groups lives with the concept its name adds last**: `PythonLibSpace` in `python/`, `GitHubActionsOrchestratorFactory` in `factories/orchestrator/`, `ZervFlowGitHubActionsSpace` in `github_actions/`. No bakelib class combines a language with a CI host: stack Spaces name flow jobs and the repo composes the bases.
- **Extension points live with their consumer**: `Migration` in `spaces/base/`, the factory task object in `factories/base/`, `ManagedFile` in `managed_content`. All exported from `bakelib`.
- **`bakelib.utils` holds plain functions only**; no Utils-kind class lives there. Glossary _Avoid_ line on **Utils** amended to allow the lowercase package name.
- **Top-level exports**: every public reusable Bakebook (Space, Factory, Utils, Vars, Env Bakebook, `MetaBakebook`), plus `params`, `__version__`, `Migration`, `ManagedFile` and `suppress`. Machinery is imported from its package. `DvcSpace` and `CleanUtils` join the exports.
- **Factories**: one folder per factory slot (`tracker/`, later `orchestrator/`, `runner/` and so on); variants of a slot are modules in it. Templates in a slot's `managed/` start with the variant name (`local-markdown-issue-tracker.md`), since variants render the same target files.
- **Future Spaces** each get their own group when built, none in `misc/`: `spaces/terraform/` (on `MetaBakebook`), `spaces/docker/`, one group per cloud provider (`spaces/gcp/`), `spaces/helm/`. Nothing reserved now.
- **Second CI host**: a sibling group (`spaces/gitlab_ci/`) with its own lint Space, flow Space and job hook. Only `CiVars`' `ci` field is shared; no abstract CI base until a second host exists.
