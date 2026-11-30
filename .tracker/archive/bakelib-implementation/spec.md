# Spec: bakelib restructure

Status: ready-for-agent

Map: [map.md](../bakelib-restructure/map.md). Decisions: [issues/](../bakelib-restructure/issues/) 01 to 12. Where this spec and a decision ticket disagree, the later comment on the ticket wins; flag the conflict instead of guessing.

## Problem Statement

bakelib, the library of prebuilt Spaces, grew one class at a time and its names and layout no longer say what things are. As a bakefile user:

- I cannot tell from a class name what kind of thing it is. `GitHubActionsTools`, `SubmodulesUtils`, `ServiceSpaceMixin` and `DevEnvMixin` follow four different conventions, and "Tools" means nothing in the glossary.
- I cannot take only what I want. `GitHubActionsTools` bundles workflow linting, Renovate and a trivy `security.yml`, so repos that run org security workflows or no Renovate detach files.
- Some classes I depend on are private. zerv imports `BaseLibSpace` from a non-public module.
- `BaseSpace` has rough edges every repo works around: an empty `test` stub to satisfy `assert-setup-dev`, a version that raises unless a stack Space overrides it, missing tools that only print, exclude entries that silently match nothing, and a near-identical `.pre-commit-config.yaml` copied by hand into 11 repos.
- When two language Spaces both read a version, the first in the MRO wins silently.
- The zerv flow (`ci.yml`, `cd.yml`, `semantic-pull-request.yml`, `.releaserc.mjs`) is hand-written in 7 repos, and stack jobs are wired into `ci.yml` by overriding `_get_managed_files`.
- The workflow templates fail jactionlint pedantic.
- Common needs have no Space: Node projects, Mintlify docs, a local trivy scan, running a command across child bakefiles in a monorepo, and the agent steering files (`docs/agents/*.md`, the `AGENTS.md` skills section, the `GLOSSARY.md` shared language) that the factory pipeline needs and that repos copy by hand today.
- There is no room in the layout for the Spaces coming later (Terraform, Docker, cloud providers, Helm, more factory slots, a second CI host).

## Solution

One restructure of bakelib, landed on the integration branch `refactor/bakelib-restructure` as 14 slices and released once as a patch release.

- Every reusable Bakebook is one of four kinds, named by suffix (ADR 0010): **Space** (`...Space`, built on `BaseSpace`), **Utils** (`...Utils`, one capability on `Bakebook`), **Vars** (`...Vars`, fields only), **Env Bakebook** (`...EnvBakebook`). **Factory** (`...Factory`) is the one named sub-kind of Space. `MetaBakebook` is a recorded exception. The `Base` prefix marks a class that does not work on its own.
- The package is grouped by kind (`spaces`, `factories`, `bakebooks`), then by topic, with each topic's templates beside it. Renames break immediately, with no aliases.
- `BaseSpace` keeps every command and gets fixed: tests are declared absent by exclusion only, missing tools fail, version defaults to git through zerv, version sources must agree, and it manages `.pre-commit-config.yaml`.
- `GitHubActionsTools` splits into `GitHubActionsSpace`, `RenovateSpace` and `SecurityGitHubActionsSpace`; `ZervFlowGitHubActionsSpace` owns the zerv flow, and stack Spaces plug jobs into it by name.
- New: `TrivySpace`, `MintlifySpace`, `BaseNodeSpace` with `BunSpace` and `NpmSpace`, `BaseFactory` with `LocalMarkdownTrackerFactory` and a rendered shared glossary, and `MetaBakebook` with `bake foreach`.

## User Stories

### Naming and imports

1. As a bakefile user, I want every reusable Bakebook's suffix to tell me its kind (Space, Utils, Vars, Env Bakebook, Factory), so that I know what a class needs and adds before reading it.
2. As a bakefile user, I want a `Base` prefix to mean "incomplete on its own", so that I know when I must add something before the class works.
3. As a bakefile user, I want to import every public reusable Bakebook from `bakelib` directly, so that I never depend on a private module path.
4. As the zerv maintainer, I want `BaseLibSpace` exported from `bakelib`, so that zerv stops importing it from a private module.
5. As a bakefile user, I want `DvcSpace` and `CleanUtils` exported from `bakelib`, so that they are as reachable as the other Spaces.
6. As a bakefile user, I want `Migration`, `ManagedFile`, `suppress`, `params` and `__version__` exported from `bakelib`, so that the extension points sit beside the Spaces that use them.
7. As a downstream repo maintainer, I want renamed classes to fail at import rather than keep working through aliases, so that I see every place to fix at once and bakelib carries no compatibility code.
8. As a downstream repo maintainer, I want moved templates to need only a re-lock, so that a new template path does not lose my editable-block content (lock entries match by path, ADR 0006).
9. As a bakefile user, I want `SubmodulesUtils` renamed `SubmodulesSpace`, so that its name matches its kind.
10. As a bakefile user, I want `GitHubActionsEnvVars` renamed `CiVars`, so that a fields-only Bakebook is named as Vars.
11. As a bakefile user, I want `DevEnvMixin`, `StagingEnvMixin` and `ProdEnvMixin` renamed `DevEnvBakebook`, `StagingEnvBakebook` and `ProdEnvBakebook`, so that they follow the Env Bakebook suffix.
12. As a bakefile user, I want `CleanUtils` and `SecretUtils` to keep their names, so that existing Utils are not renamed for nothing.
13. As a bakefile user, I want bakelib to stop using `BakebookMixin`, so that its classes compose as plain `Bakebook` subclasses now that the pydantic private-attribute bug is patched in bake core.
14. As a bake user, I want `BakebookMixin` to remain in bake core, so that my own code that uses it keeps working.

### Layout

15. As a contributor, I want Spaces, Factories and the other kinds in separate top-level packages, so that I find a class by its kind first.
16. As a contributor, I want each topic's Spaces, private modules and templates in one subpackage, so that a Space and its `managed/` templates move together.
17. As a contributor, I want small Spaces to share a `misc` group until they grow, so that the layout does not fill with one-file packages.
18. As a contributor, I want a class that spans two topics to live with the concept its name adds last, so that `PythonLibSpace` is under Python and `ZervFlowGitHubActionsSpace` under GitHub Actions without debate.
19. As a contributor, I want `bakelib.publisher` dissolved into the lib, Python and Rust groups, so that each publisher sits next to the Space that uses it.
20. As a contributor, I want `bakelib.utils` to hold plain functions only, so that "Utils" as a class kind and the package name do not collide.
21. As a contributor, I want non-Space helpers (`Fetch`, gitignore rendering, brew and mise helpers, Space params) out of the Spaces package, so that the Spaces package holds Spaces.
22. As a contributor, I want `BaseSpace` to stay one public class with private modules split by concern (versioning, tools and setup, lint, Migrations, managed content, gitignore), so that the class is easy to navigate without changing how users inherit it.
23. As a contributor, I want the DVC Space split into a Space module and a report and remedy module, so that it follows the same pattern.
24. As a future contributor, I want a clear home for Terraform, Docker, cloud-provider, Helm and second-CI-host Spaces as sibling groups, so that adding them needs no layout change.
25. As a future contributor, I want one folder per factory slot, with variants as modules in it, so that adding a slot variant is adding one module.

### BaseSpace fixes

26. As a maintainer of a repo with no tests, I want to declare that by listing `test`, `test_all` and `test_integration` in `__exclude_command_methods__`, so that I write no empty `test` stub.
27. As a maintainer of a repo with no tests, I want `assert-setup-dev` to skip its test step when `test` is excluded, so that the check passes without a stub.
28. As a bakefile user, I want an exclude entry that matches no command method to fail at load, so that a typo (`test-all` for `test_all`) does not leave a command showing.
29. As a bakefile user, I want `assert-setup-dev` to report every missing tool and then exit non-zero, so that CI and setup checks catch a missing tool.
30. As a bakefile user, I want a tool found in an unexpected location to stay a warning, so that unusual but working setups do not fail.
31. As a maintainer of a repo with no version file, I want `version` to read git through zerv using the Space's version schema, so that `bake version` works in any git repo.
32. As a bakefile user, I want `version` to still raise outside a git repo, so that a missing version is never silently invented.
33. As a bakefile user, I want the git default to cope with no tags and a shallow CI clone, so that CI builds get a version.
34. As a maintainer of a multi-language repo, I want every version source a Space declares (Python's `pyproject.toml`, Rust's `Cargo.toml`) to be compared, so that a version mismatch fails instead of the first source winning.
35. As the zerv maintainer, I want the consistency check built in, so that zerv drops its own `_get_version` override.
36. As a bakefile user, I want git to be the fallback only when no source is declared, never a voter, so that tags do not fight with manifests.
37. As a bakefile user, I want `setup-dev` to keep upgrading platform tools while repo-level tools stay locked, and `update -f`/`-ff` to keep skipping upgrades, so that current behaviour holds.
38. As a bakefile user, I want `BaseSpace` to manage `.pre-commit-config.yaml` with pre-commit-hooks, gitleaks and the local `bake lint` hook, so that I stop copying it between repos.
39. As a bakefile user, I want each hook `rev` in the pre-commit config to be an editable block, so that Renovate bumps survive a sync.
40. As a bakefile user, I want a trailing editable block in the pre-commit config for repo hooks (`nb-to-py`, `typecheck`), so that repo-specific hooks are kept.
41. As a Space author, I want a hook method to add pre-commit hooks from my Space (DVC adds `dvc-push`), so that hooks travel with the Space that needs them, like gitignore templates.
42. As a bakefile user, I want `pre-commit install` to stay unconditional in `setup-dev`, so that hooks are always installed.

### Library and service

43. As a library maintainer, I want `BaseLibSpace`, `PythonLibSpace` and `RustLibSpace` unchanged in role, so that publishing works as before.
44. As the zerv maintainer, I want to compose `RustSpace`, `PythonSpace` and `BaseLibSpace` and override the publisher, so that one package publishes to two registries without a multi-registry class.
45. As an infra maintainer with no artifact (Terraform), I want `BaseServiceUtils` on bare `Bakebook` with `service_name` and `build`, `deploy`, `assert-deploy`, `destroy` stubs and `bd`, so that I get service commands without `BaseSpace` or a version.
46. As a service maintainer with a versioned artifact (Docker), I want `BaseVersionedServiceSpace` whose `bd(version)` resolves the version once (zerv when not given) and passes it to `build` and `deploy`, so that both steps use the same version.
47. As a service maintainer whose artifact reads manifests, I want to wrap my own `build` in the version bump context, so that `bd` itself never writes manifests.
48. As a downstream repo maintainer, I want `ServiceSpaceMixin` and `BaseServiceSpace` removed with no alias, so that only the two new classes exist.

### GitHub Actions and Renovate

49. As a bakefile user, I want `GitHubActionsSpace` to own workflow linting (jactionlint, shellcheck), `actions-up` in `update`, `jactionlint_profile` and the `remove-actionlint` Migration, with no managed files, so that I can lint workflows I write myself.
50. As a bakefile user, I want `RenovateSpace` to own `.github/renovate.json5` only, so that I take Renovate without GitHub Actions workflows.
51. As a bakefile user, I want `SecurityGitHubActionsSpace` on `GitHubActionsSpace` to own `security.yml` with trivy and gitleaks jobs, so that I add it only when I want bakelib's security workflow.
52. As a company repo maintainer running org security workflows, I want to simply not take `SecurityGitHubActionsSpace`, so that I do not detach a duplicate `security.yml`.
53. As a bakefile user, I want no bundle of these three, so that each repo lists the bases it wants.
54. As a bakefile user, I want `jactionlint_profile` to default to `pedantic`, so that workflows are held to the strictest profile by default.
55. As a bakefile user, I want every bakelib workflow template to pass pedantic before the default flips, so that the new default does not fail my synced files.
56. As a bakefile user, I want runner labels fixed (`ubuntu-24.04`) inside the existing editable `runs-on` blocks, so that pedantic passes and Renovate can bump them.

### Zerv flow

57. As a bakefile user, I want `ZervFlowGitHubActionsSpace` on `GitHubActionsSpace` to own `ci.yml`, `cd.yml`, `semantic-pull-request.yml` and `.releaserc.mjs` together, so that I adopt the zerv flow by adding one base.
58. As a stack Space author, I want to add flow job names through `_get_github_actions_jobs()` on `BaseSpace`, so that my Space offers jobs without knowing the flow exists.
59. As a Python user, I want `PythonSpace` to add `python-test` and `python-pre-commit`, and `PythonLibSpace` to add `pypi-publish`, so that the flow wires my jobs with no override.
60. As a bakefile user, I want to drop a flow job by subtracting its name in an override, so that I can opt out of one job.
61. As a bakefile user, I want the flow to insert each selected job at the `space_jobs` hook in catalog order, so that the rendered files do not depend on base order.
62. As a bakefile user, I want each inserted job to be one whole editable block, so that I can tune it and keep the tuning across syncs.
63. As a bakefile user, I want the flow to manage `test.yml`, `pre-commit.yml` and `publish.yml` only for the job names it receives, so that an app gets no `publish.yml`.
64. As a bakefile user, I want an unknown job name to raise when managed files are collected, so that a typo fails loudly.
65. As a bakefile user, I want my own jobs to stay in the editable `jobs` block, so that extra jobs (bakefile's `publish-test-pypi`) survive.
66. As a bakefile user, I want a repo without the flow to get no workflow files from job names, so that names alone have no effect.
67. As a Rust or Node user, I want an empty `space_jobs` until the catalog covers my stack, with my jobs written in the `jobs` block meanwhile, so that I can adopt the flow now.
68. As the bakefile maintainer, I want bakefile's own `bakefile.py` to drop its `_get_managed_files` override, so that bakefile dogfoods the flow.

### New Spaces

69. As a bakefile user, I want `TrivySpace` to install trivy through mise and add a `scan` command kept out of `lint`, so that I can scan locally without slowing lint or needing the network in it.
70. As a docs maintainer, I want `MintlifySpace` to install the Mintlify CLI through mise and add `docs` (dev server) and `docs-check` (broken links, run in `lint`), so that docs commands stop being copied between repos.
71. As a docs maintainer, I want the docs directory to be a field defaulting to `docs/site`, so that the common layout needs no config.
72. As a docs maintainer, I want `MintlifySpace` to manage no `docs.json`, pages or `.mintignore`, so that my site content stays mine.
73. As a Node user, I want `BaseNodeSpace` to own node in mise and the Node gitignore and to run `lint`, `test` and `build` through `package.json` scripts, so that my repo keeps its own JS tooling.
74. As a Node user, I want to pick my package manager explicitly with `BunSpace` or `NpmSpace`, which add install, update and their lockfile, so that a stray lockfile never changes behaviour.
75. As a Node user, I want `lint` to fail on another package manager's lockfile, so that stray lockfiles get noticed.
76. As a monorepo maintainer, I want `MetaBakebook` to declare child bakefiles as paths or globs, each with optional environment variables, so that the root controls what runs.
77. As a monorepo maintainer, I want `bake foreach [flags] <command> [args]` to run the command in each child's own `bake` process, so that I replace `*c` twin commands with one forwarder.
78. As a monorepo maintainer, I want `--include`/`--exclude` globs, `-j N` and `--keep-going`, with flags ending at the first plain word, so that I filter and pace runs without `--`.
79. As a monorepo maintainer, I want children to run in parallel by default and one at a time with `-j 1`, with a subclass able to set its own default, so that ordered layers (Terraform) can opt out of parallelism.
80. As a monorepo maintainer, I want a child that lacks the command to fail like any other failure, so that misconfigured children are not silently skipped.
81. As a monorepo maintainer, I want a child to be able to be a MetaBakebook itself, so that nesting works.
82. As a monorepo maintainer, I want `MetaBakebook` independent of `EnvBakebooks`, passing per-child variables that the child's own `EnvBakebooks` resolves, so that the two compose.
83. As a monorepo maintainer, I want to use `MetaBakebook` alone or mix it into a root Space, so that a root with its own commands also forwards.

### Factory

84. As a repo maintainer, I want `BaseFactory` on `BaseSpace` as the core of a factory, so that I set up the factory pipeline's repo files from bake.
85. As a repo maintainer, I want to fill each factory slot by listing one variant class as a base (`class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory)`), so that I compose a factory the way I compose Spaces.
86. As a repo maintainer, I want `BaseFactory` to fail when a required slot is filled zero times or more than once, so that two tracker variants never merge silently and a missing one fails before rendering.
87. As a repo maintainer, I want `LocalMarkdownTrackerFactory` to render `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md`, the `AGENTS.md` Agent skills section and the `.claude/CLAUDE.md` to `AGENTS.md` symlink, so that I stop copying the steering files.
88. As a repo maintainer, I want the factory independent of GitHub Actions, so that I can use the tracker slot without any CI Space.
89. As a variant author, I want variant names to read `<Variant><Slot>Factory` and variant templates to start with the variant name, so that variants of one slot render the same target files without clashing.
90. As a repo maintainer, I want `BaseFactory` to render a "Shared language" section into each managed `GLOSSARY.md` from code, so that repos stop copying shared definitions by hand.
91. As a repo maintainer, I want my own terms in an editable `terms` block above the shared section, so that domain-modeling writes there and my terms survive syncs.
92. As a repo maintainer, I want one root context at `GLOSSARY.md` holding every catalogue topic by default, so that a single-context repo needs no config.
93. As a repo maintainer, I want to declare several glossary contexts, each its own `GLOSSARY.md`, placing topics as I choose, so that a multi-context repo gets one glossary per context.
94. As a repo maintainer, I want `GLOSSARY-MAP.md` rendered only with two or more contexts and deleted when I go back to one, with an editable Relationships block, so that the map exists exactly when it is useful.
95. As a repo maintainer, I want two contexts at one path to fail at load, so that one file never has two owners.
96. As a repo maintainer, I want to change a shared term locally by overriding `_get_glossary_topics()` with `with_term` (or `without_term`), so that I can fix a definition today while it goes upstream.
97. As a company package author, I want a company Factory subclass to add or change topics through `super()`, so that org terms are shared across company repos.
98. As a repo maintainer, I want a hand edit of the shared section reverted on sync and reported as drift by `bake lint`, so that one definition per term holds everywhere.
99. As an agent working in a repo, I want the "Shared language" heading comment and `docs/agents/domain.md` to tell me where repo terms go and how shared terms change, so that I do not edit the shared section.

### Docs and release

100. As a bakefile user, I want each slice's glossary entry, docs-site Space page and bakebook README section updated in the same change, so that docs never lag the code.
101. As a bakefile user, I want the whole restructure in one patch release, so that I upgrade once.
102. As the bakefile maintainer, I want every new or renamed Space run for real with the `bakebook2` pattern before release, so that real UX is checked, not only mocks.
103. As the bakefile maintainer, I want zerv and one Node repo upgraded against the branch with their CI green before release, so that downstream breakage is found first.

## Implementation Decisions

### Kinds and names

- Four kinds of reusable Bakebook (ADR 0010): Space on `BaseSpace`, Utils on `Bakebook`, Vars on `Bakebook` (fields only, no commands or hooks), Env Bakebook. Anything else ends in `Bakebook`. "Env" in a name means deployment environment only.
- `Factory` is a named sub-kind of Space: built on `BaseSpace`, suffix `Factory`, either the factory core or one slot variant. ADR 0010 is amended for it. `MetaBakebook` is a Utils by behaviour, named as an ADR 0010 exception.
- `Base` prefix: the class gives structure (stubs, abstract methods, hooks) and does nothing useful until the user adds something. Applies across kinds: `BaseSpace`, `BaseEnv`, `BaseLibSpace`, `BaseServiceUtils`, `BaseVersionedServiceSpace`, `BaseNodeSpace`, `BaseFactory`.
- A Space managing GitHub Actions workflows ends in `GitHubActionsSpace`. No bakelib class combines a language with a CI host.
- Rename table (no aliases): `GitHubActionsTools` splits into `GitHubActionsSpace`, `RenovateSpace`, `SecurityGitHubActionsSpace`; `ZervGitHubActionsTools` becomes `ZervFlowGitHubActionsSpace`; `GitHubActionsEnvVars` becomes `CiVars`; `SubmodulesUtils` becomes `SubmodulesSpace`; `Dev/Staging/ProdEnvMixin` become `Dev/Staging/ProdEnvBakebook`; `ServiceSpaceMixin` and `BaseServiceSpace` are replaced by `BaseServiceUtils` and `BaseVersionedServiceSpace`. Unchanged: `CleanUtils`, `SecretUtils`, `EnvBakebook`, `EnvBakebooks`, `BaseLibSpace`, `PythonSpace`, `PythonLibSpace`, `RustSpace`, `RustLibSpace`, `FnoxSpace`, `DvcSpace`, `MediaDvcSpace`.

### Package layout

- Top level: `spaces`, `factories`, `bakebooks` (Utils, Vars, Env Bakebook, `MetaBakebook`), plus the machinery packages `managed_content`, `refreshable_cache`, `utils`, and the private params module (absorbing the Spaces' params module).
- `spaces` groups: `base` (`BaseSpace` split into private modules by concern, `Migration`, templates for gitignore, oxfmt and pre-commit config), `python` (with PyPI publisher), `rust` (with crates publisher), `node`, `lib` (`BaseLibSpace`, Publisher ABC), `github_actions` (lint, security and zerv flow Spaces plus the flow catalog), `dvc` (Space module and report/remedy module), `misc` (`FnoxSpace`, `SubmodulesSpace`, `RenovateSpace`, `TrivySpace`, `MintlifySpace`, `BaseVersionedServiceSpace`).
- `factories` groups: `base` (`BaseFactory`, exactly-once slot check, factory task object, glossary dataclasses) and one folder per slot (`tracker` in v1).
- `bakebooks` groups: `environ` (`BaseEnv`, Env Bakebooks, presets), `meta` (`MetaBakebook`), `secret` (`SecretUtils`), `misc` (`CleanUtils`, `CiVars`, `BaseServiceUtils`).
- `utils` holds plain functions only: `suppress`, `Fetch`, gitignore rendering, private brew and mise helpers. `bakelib.publisher` dissolves.
- Every group is a package; its templates sit in its `managed/` folder (the engine loads `<package>/managed/<name>`). Slot variant templates start with the variant name.
- Placement rules: a class spanning two groups lives with the concept its name adds last; extension points live with their consumer (`Migration` in `spaces/base`, factory task in `factories/base`, `ManagedFile` in `managed_content`); a small Space lives in `misc` until it carries real substance.
- Future groups, none reserved now: `spaces/terraform` (on `MetaBakebook` and `BaseServiceUtils`), `spaces/docker` (on `BaseVersionedServiceSpace`), one group per cloud provider, `spaces/helm`, a sibling CI-host group (its own lint Space, flow Space and job hook; only `CiVars.ci` shared, no abstract CI base).
- Top-level `bakelib` exports: every public reusable Bakebook of every kind, plus `params`, `__version__`, `Migration`, `ManagedFile`, `suppress`. Machinery is imported from its package.
- Template keys in `bake.lock` are provenance only; lock entries match by path (ADR 0006), so moves rewrite only `template =` lines on the next lock. The glossary's Avoid line on **Utils** is amended to allow the lowercase `utils` package.

### BaseSpace

- Nothing leaves `BaseSpace`: `test`, `test_integration`, `test_all`, `version` stay; oxfmt and bun stay; platform tool upgrades in `setup-dev` stay.
- Exclusion: an `__exclude_command_methods__` entry matching no method fails at load. `assert-setup-dev` skips its test step when `test` is excluded.
- `_assert_tools` collects every missing tool, reports them, then exits non-zero; unexpected location stays a warning.
- Version: `_get_version` reads declared sources through a cooperative hook `_get_version_sources()` (like `_get_mise_tools`); `PythonSpace` contributes `pyproject.toml`, `RustSpace` contributes `Cargo.toml`. All sources must agree, else fail. With no sources, fall back to git through zerv using `_version_schema`; raise outside a git repo. `_set_version` stays a no-op in `BaseSpace`. zerv's consistency override is removed downstream.
- Managed `.pre-commit-config.yaml`: pre-commit-hooks (trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files), gitleaks, local `bake lint`; each `rev` an editable block; a trailing editable block for repo hooks. Spaces contribute hooks through a cooperative hook method (DVC adds `dvc-push`). `pre-commit install` stays unconditional.
- New cooperative hooks on `BaseSpace`: `_get_version_sources()`, the pre-commit hook method, `_get_github_actions_jobs() -> set[str]` (empty default). `_get_factory_task_setup_steps()` is decided but not built: it waits for the orchestrator slot.

### Service

- `BaseServiceUtils(Bakebook)`: `service_name`; `build`, `deploy`, `assert-deploy`, `destroy` stubs; `bd()` runs build then deploy.
- `BaseVersionedServiceSpace(BaseServiceUtils, BaseSpace)`: `build(version)`, `deploy(version)`, `bd(version)`; `bd` resolves the version once (zerv when not given) and passes it to both. `bd` never writes manifests. No language-plus-service classes.

### GitHub Actions

- `GitHubActionsSpace(BaseSpace, CiVars)`: jactionlint and shellcheck in `lint`, `actions-up` in `update`, `jactionlint_profile` defaulting to `"pedantic"`, the `remove-actionlint` Migration, no managed files.
- `RenovateSpace(BaseSpace)`: `.github/renovate.json5`.
- `SecurityGitHubActionsSpace(GitHubActionsSpace)`: `security.yml` with trivy and gitleaks jobs; no hook for reusable-workflow calls.
- Pedantic: every workflow template is fixed first (about 67 findings across 7 templates), then the default flips. Runner labels become fixed versions inside existing editable `runs-on` blocks. No managed `jactionlint.yaml`.

### Zerv flow

- `ZervFlowGitHubActionsSpace(GitHubActionsSpace)` owns `ci.yml`, `cd.yml`, `semantic-pull-request.yml`, `.releaserc.mjs`.
- A catalog maps each flow job name to its `ci.yml` job, its `cd.yml` job and the reusable workflow files it needs. The catalog is the only place zerv wiring lives (`zerv-versioning` outputs, the pre-release label check).
- `space_jobs` in `ci.yml` and `cd.yml` becomes a template hook. The flow inserts selected jobs there in catalog order through `insert()` (ADR 0007); each inserted job is one whole editable block (`job_python_test`, `job_python_pre_commit`, `job_pypi_publish`). The repo's own jobs stay in the editable `jobs` block.
- An unknown name raises in `_get_managed_files`. Reusable workflow files are managed only for received names.
- v1 catalog: `python-test`, `python-pre-commit` (from `PythonSpace`), `pypi-publish` (from `PythonLibSpace`). Rust and Node join when a repo of theirs moves onto the flow.
- This is a domain-specific hook applied by the file's owner, not the generic `_get_managed_inserts()` ADR 0007 rejected.

### New Spaces

- `TrivySpace(BaseSpace)`: trivy in mise, `scan` command, not in `lint`. Independent of `SecurityGitHubActionsSpace`.
- `MintlifySpace(BaseSpace)`: Mintlify CLI in mise (confirm current package name, `mintlify` or `mint`, before fixing it), `docs` and `docs-check` (in `lint`), docs directory field defaulting to `docs/site`; manages no site content.
- `BaseNodeSpace(BaseSpace)`: node in mise, Node gitignore, `lint`, `test`, `build` through `package.json` scripts; `lint` fails on a lockfile of a package manager other than the one mixed in. `BunSpace` and `NpmSpace` add install, update and their lockfile. No lockfile detection; pnpm and yarn later.
- `MetaBakebook`: declared children (paths, globs, optional env vars per child); one command `foreach` with loop flags `--include`, `--exclude` (repeatable globs on child paths), `-j N`, `--keep-going`, ending at the first plain word; the rest is forwarded to the child. Each child runs in its own `bake` process through the existing `CliTaskRunner`s; ADR 0005 stands. Parallel by default; a subclass can set its default. A missing command fails that child. Never imports children.

### Factory

- `BaseFactory(BaseSpace)` checks at load that each required slot is filled exactly once (v1 requires the tracker slot). Variants plug in by inheritance, one class per variant, no pre-built combinations. Slot objects as fields were rejected (no commands, silent missing `GitHubActionsSpace`).
- `LocalMarkdownTrackerFactory` (v1, the only shipped variant) renders the three `docs/agents/*.md` files, the `AGENTS.md` Agent skills section and the `.claude/CLAUDE.md` symlink. GitHub Issues is mentioned as "on request" in the rendered text, not a second variant.
- Future variants named in decisions, not built: `GitHubIssuesTrackerFactory`, `GitHubActionsOrchestratorFactory(GitHubActionsSpace, ...)` in an `orchestrator` slot folder. Slots follow the course's parts: ticket tracker, git host, runner, orchestrator, observability, harness and model, factory tasks.
- Glossary, owned by `BaseFactory` only. Frozen dataclasses: `GlossaryTerm(name, definition, avoid)`; `GlossaryTopic(name, terms)` with `with_term` (replace same-named else append) and `without_term`; `GlossaryContext(name, path, description, topics)`. The map has no class.
- Hooks on `BaseFactory`: `_get_glossary_topics() -> dict[str, GlossaryTopic]` (catalogue; `BaseFactory` gives the Factory topic, subclasses extend through `super()`), `_get_glossary_contexts() -> dict[str, GlossaryContext]` (placement; default one root context at `GLOSSARY.md` holding every catalogue topic, read at call time).
- Each context is a managed file: header, title and description from Python, editable `terms` block, then placed topics under "Shared language" as one re-rendered `bakefile.*` value. The heading carries a one-line comment naming the two update routes (override in `bakefile.py`, or upstream). `GLOSSARY-MAP.md` is rendered only for two or more contexts, with an editable Relationships block, and removed when it goes. Two contexts at one path raise at load; unplaced topics are fine; no shadow check of repo terms against shared ones.
- Wording of the Factory topic's terms is spec-time content work for slice 10, following the upstream glossary format.

### Delivery

- 14 slices on `refactor/bakelib-restructure`: 1 layout and pure renames (first); then in parallel 2 service split, 3 git version default, 5 BaseSpace fixes, 6 managed pre-commit config, 7 pedantic templates then default flip, 9 `BaseFactory` with `LocalMarkdownTrackerFactory`, 11 `TrivySpace`, 12 `MintlifySpace`, 13 Node Spaces, 14 `MetaBakebook`; 4 version-source check after 3; 8 zerv flow after 7; 10 factory glossary after 9.
- Docs ship with each slice (glossary entry, docs-site Space page, bakebook README section); slice 1 renames every existing mention.
- The branch merges into `main` once, as a patch release. `main` takes only unrelated urgent fixes, merged into the branch when they land.
- Implementation tickets are a separate effort, `.tracker/bakelib-implementation/`, one per slice, created when asked.

## Testing Decisions

- A good test drives behaviour a user sees: compose a Bakebook from bakelib bases the way a `bakefile.py` would, run a command or `mc sync`, and assert on exit code, output and written files. No assertions on private module layout, MRO details or internal call order.
- **Seam 1, composed Bakebook through the bake CLI** (primary, every slice): define a test Bakebook from the public bases, invoke commands through the CLI test helpers with subprocesses mocked. Covers the exclude check, `assert-setup-dev`, version sources and git fallback (mocked zerv output for no repo, no tags, shallow clone), `bd(version)`, the exactly-once slot check, flow job selection and unknown names, Node lockfile check, `scan`, `docs-check` in `lint`, `foreach` flag parsing and forwarding. Prior art: the base Space, child Space, DVC, fnox, GitHub and lib tests under the bakelib Space unit tests.
- **Seam 2, `TemplateSuite`**: every new or moved template gets an expected file and a block-name snapshot, regenerated with `BAKE_UPDATE_EXPECTED=1` and reviewed. Child-Space variations get `<template>@<Space>.expected` (each zerv flow job combination that matters, the pre-commit config with DVC's hook, glossary with one and two contexts). The suite's `unused` list empties once the flow manages `test.yml`, `pre-commit.yml` and `publish.yml`. Block-name snapshots guard bake.lock keys across moves. Prior art: the managed content template test.
- **Seam 3, public import surface**: the bakelib init test asserts the new export list and that old names are gone. Prior art: the existing init test.
- **Seam 4, one integration fixture test for `MetaBakebook`**: a temp folder with a root and two child bakefiles, `bake foreach` run for real, checking parallel and `-j 1` runs, include/exclude, per-child env vars and a failing child. The only slice needing real subprocesses. Prior art: bakelib tests under the integration fixtures folder.
- Pedantic slice: assert that every workflow template's rendered output passes jactionlint pedantic, through the same template cases.
- Existing tests move with their modules to mirror the new layout; slice 1 must change no behaviour, so its test diff is moves and renames only.
- Manual release gate (not automated): branch CI green; every new or renamed Space run with the `bakebook2` pattern; bakefile's own `bakefile.py` on the new classes (zerv flow, Factory, managed pre-commit config and `GLOSSARY.md`); zerv and one Node repo upgraded through a git dependency with green CI. Company repos are not in the gate.
- During development run targeted tests; the developer runs the full suite before committing.

## Out of Scope

- Factories: `BaseFactory`, `LocalMarkdownTrackerFactory` and the `factories` package (user stories 84 to 89, the Factory decisions under Implementation Decisions, ticket 10): moved to a later spec on 2026-11-29. See [backlog/factory.md](../../backlog/factory.md).
- The shared glossary rendered by `BaseFactory` (user stories 90 to 96, the glossary decisions under Implementation Decisions, ticket 11): moved to a later spec on 2026-11-29. See [backlog/factory-shared-glossary.md](../../backlog/factory-shared-glossary.md).
- Building Terraform, Terragrunt, Docker, cloud-provider or Helm Spaces (layout room only, and only with the lead's OK).
- Org-specific Spaces (env pins, network checkers) and single-repo patterns (shell lint, markdown lint, Vercel, Lighthouse, `serve`).
- A second CI host (GitLab CI, Azure Pipelines, Bitbucket) and any abstract CI base.
- Factory slots beyond the tracker, a GitHub Issues tracker variant, factory tasks, runner image, orchestrator setup commands and `_get_factory_task_setup_steps()`.
- Rust and Node entries in the zerv flow catalog.
- pnpm and yarn Spaces.
- A skip flag for missing commands in `foreach`; any change to bake core (flag-on-command or address syntax).
- Deprecated aliases or any compatibility layer for renamed classes.
- The upgrade path for downstream repos: renaming company private Space layers, moving hand-written zerv flows onto `ZervFlowGitHubActionsSpace`, the one-time `mc sync --force` takeover of existing headerless `GLOSSARY.md` files, and converging content-factory's old DVC Space copy.
- Copying any company code into bakelib; this repo is public.

## Further Notes

- Decision tickets carry the evidence and rejected alternatives; each implementation ticket should link to the ones its slice cites.
- Two throwaway prototypes informed this (zerv flow jobs, factory slots), on local branches that are never merged. Treat them as evidence, not code to port.
- Confirm the Mintlify CLI package name before slice 12 fixes it.
- Mid-branch, `main` merges in only urgent unrelated fixes; resolve conflicts against the new layout.
