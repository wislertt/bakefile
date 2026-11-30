# Map: bakelib restructure

## Destination

A spec for the restructured bakelib, ready to hand off as implementation tickets: the package layout, every Space's new name and what it owns, which templates belong to which Space, and where future Spaces go (Node, Terraform, Docker, Trivy, an orchestrator, and a factory Space that starts with the agent steering files and grows slots and factory tasks), so the layout fits them before they are built.

## Notes

- Domain: bakelib, the library of prebuilt Spaces (`src/bakelib/`). Vocabulary in `GLOSSARY.md`, decisions in `docs/adr/`.
- Grilling tickets: call the Skill tool for "grilling" and "domain-modeling".
- Evidence on how the repos using bakelib use it: [repo survey](research/repo-survey.md). Read it before any ticket instead of re-surveying.
- This repo is public. Company repo details stay in the private agent-home wiki page `wiki/00-gtd/01-action-support/bakelib-restructure/1-raw/research/work-repo-survey.md`; write only generic patterns here, and never copy company code into bakelib.
- Renames break immediately: no deprecated aliases, keep maintenance minimal.
- Planning only: produce decisions, not code.

## Decisions so far

- [Baseline: naming, compatibility, BaseSpace split](issues/01-baseline-decisions.md): every Bakebook mixin is a Space with the `Space` suffix and no sub-kinds; renames break immediately; `BaseSpace` stays one public class split internally by concern; non-Space concepts leave `space/` into grouped packages.
- [Factory bakebook: what it would look like, and whether it is a Space](issues/06-factory.md): a `FactorySpace` built on slot Spaces (GitHub Actions as orchestrator, runner image, tracker kind, secrets), with factory tasks as a new extensible object and the agent steering files as its own parent Space.
- [Slim BaseSpace](issues/02-slim-basespace.md): nothing leaves BaseSpace; "no tests" is declared by exclusion alone, `assert-setup-dev` fails on missing tools, version defaults to git via zerv, and BaseSpace manages `.pre-commit-config.yaml`.
- [Split GitHubActionsTools](issues/03-split-github-actions.md): `GitHubActionsSpace`, `RenovateSpace` and `SecurityGitHubActionsSpace`, no bundle; jactionlint defaults to pedantic; four kinds of reusable Bakebook (Space on `BaseSpace`, Utils, Vars, Env Bakebook) and bakelib drops `BakebookMixin`.
- [Library and service Space names](issues/04-role-space-names.md): `Base` marks a class incomplete on its own; `BaseLibSpace` stays and goes public; service splits into `BaseServiceUtils` and `BaseVersionedServiceSpace` (`bd(version)`); version sources must agree by default through `_get_version_sources()`.
- [Which new Spaces bakelib will ship](issues/05-new-spaces-in-bakelib.md): nothing moves now; in the spec are `TrivySpace`, `MintlifySpace`, `BaseNodeSpace` with `BunSpace`/`NpmSpace`, and `FactorySpace` (v1: steering files via a local-markdown tracker slot, independent of GitHub Actions); Terraform, Docker, cloud-provider and Helm get layout room only.
- [Orchestrator Space: what it is and where it goes](issues/07-orchestrator-space.md): a bakelib `MetaBakebook` (Utils by behaviour, ADR 0010 name exception) runs `bake foreach [flags] <command>` across declared child bakefiles in separate processes, parallel by default; independent of `EnvBakebooks`; the future Terraform Space builds on it.
- [Zerv flow Space](issues/08-zerv-flow-space.md): `ZervFlowGitHubActionsSpace` owns `ci.yml`, `cd.yml`, `semantic-pull-request.yml` and `.releaserc.mjs`; stack Spaces add flow job names through `_get_github_actions_jobs()` on `BaseSpace`, and the flow's catalog inserts each job (one editable block) at a `space_jobs` template hook; v1 catalog is Python only.
- [Factory slots: how variants plug in](issues/10-factory-slots.md): one variant class per slot, mixed in by inheritance and checked exactly-once by `BaseFactory` (was `FactorySpace`); `Factory` becomes a named sub-kind and suffix (`LocalMarkdownTrackerFactory`), amending ADR 0010; language Spaces feed task setup through `_get_factory_task_setup_steps()`.
- [Package layout](issues/09-package-layout.md): by kind (`spaces`, `factories`, `bakebooks`), then one subpackage per topic with its templates, small Spaces in `misc/`; `bakelib.utils` keeps plain functions, `publisher` dissolves into the lib, Python and Rust groups; future Spaces and a second CI host get sibling groups.
- [Shared glossary terms from Spaces](issues/11-shared-glossary-terms.md): `BaseFactory` renders shared language from code into a tree of map, context (`GlossaryContext`, one managed `GLOSSARY.md` each), topic (`GlossaryTopic`) and term (`GlossaryTerm`); `_get_glossary_topics()` is the catalogue, `_get_glossary_contexts()` places topics per file; the shared section is a re-rendered value, changed through a `bakefile.py` override or upstream.
- [Implementation slicing](issues/12-implementation-slicing.md): 14 slices on the integration branch `refactor/bakelib-restructure`, merged into `main` once as a patch release; layout and renames first, then mostly parallel; docs ship with each slice; release gate is CI, real `bakebook2` runs, dogfooding and two downstream repos.

## Not yet specified

- Upgrade path for downstream repos: company repos are pinned at older versions and carry their own private Space layer, which will need renaming to the new conventions. Moving their hand-written zerv flow onto `ZervFlowGitHubActionsSpace` (org reusable workflow calls go in the `jobs` block) is part of it ([Zerv flow Space](issues/08-zerv-flow-space.md)). So is the one-time `mc sync --force` takeover of each existing `GLOSSARY.md` a Factory manages, with its terms pasted back into the editable block ([Shared glossary terms from Spaces](issues/11-shared-glossary-terms.md)).
- content-factory carries an old copy of the DVC Space; converging it back onto bakelib's.

## Out of scope

- Org-specific Spaces (env pins, network checkers) and single-repo patterns (shell lint, markdown lint, Node site extras): fail the bakelib rule from [Which new Spaces bakelib will ship](issues/05-new-spaces-in-bakelib.md).
- Building support for a second CI host (GitLab CI, Azure Pipelines, Bitbucket). None of the surveyed repos uses one. The layout must still leave room for it; that constraint lives in [Package layout](issues/09-package-layout.md).
