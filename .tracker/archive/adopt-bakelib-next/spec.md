# Spec: adopt bakelib_next

Status: ready-for-agent

Branch: `feat/adopt-bakelib-next`. One PR, one release. Tickets: [issues/](issues/) 01 to 15. Absorbs the former backlog notes `mintlify-docs-check-slow-lint` and `zerv-flow-self-reference` (deleted; see git history).

Prototype: the shared CI workflows were checked with a throwaway PoC on branch `prototype/shared-ci` (deleted once the work shipped) (`prototypes/shared_ci_poc.py`, rendered output in `prototypes/out/`), which rendered a Python repo, a Bun repo, a Python plus Bun repo and a Python repo without SonarQube through the real sync engine; `jactionlint` passed on all four.

## Problem Statement

Three downstream repos (zerv, portfolio, leetcode-py) each carry a staging package, `bakelib_next/`, holding bakelib changes they needed before a bakefile release ships them. Every workaround in them comes from one cause: bakelib makes repo- or stack-dependent decisions in fixed code or fixed text that a repo cannot reach.

- **A step is buried in a method.** To change one lint step, leetcode-py (Mintlify `docs-check`) and portfolio (Node scripts) skip a whole parent method with `super(bakelib.X, self)`. Node then re-copies `_fail_on_stray_lockfiles()`, and would silently lose any step bakelib adds later.
- **A value is a literal.** portfolio copies `_trivy_scan` to pass `--ignorefile`, and replaces Node lint because the script name `lint` is fixed and there is no typecheck step.
- **Template text is fixed.** zerv copies `ci.yml` and `cd.yml` to make `concurrency` editable, because a cancelled run strands the sandbox locks its lock tests seed.
- **The template source is fixed.** zerv writes an adapter subclass that imports private names (`_render_sections`, `SECTIONS_HOOK`, `WORKFLOW_PATHS`) to point the zerv flow Space at its copies.
- **Stacks are copies.** portfolio declares Node check jobs that call `test.yml` and `pre-commit.yml` it writes by hand, though they differ from the Python ones only in cache paths, cache key files and the install command.
- **Bugs.** `create-version-prefix-tags` pushes tags when no release was published; `mc sync --force` resets every editable block to its default when it takes over a hand-written file, so a takeover reset zerv's pins; `bakefile lint` gives `ty` no search path, so a standalone `bakefile.py` that imports a local package needs `ty: ignore`; CD versioning jobs have no `name:`.

Separately, managed content sits in `BaseSpace` behind the `bake_manage_content` flag. A project with the flag off still gets `bake mc lock` and `bake mc sync`, which can only fail, and a Space whose only job is writing files (the zerv flow Space) silently does nothing with the flag off.

## Solution

Fix each staging package's needs at the root, so the next downstream repo that adopts a Space does not need a staging package:

- Every repo- or stack-dependent part of a Space is a named seam a repo can reach without copying: steps by name, values as settings, varying text as editable blocks or template hooks, template sources replaceable, stacks plugging into shared templates. The rule is written down for Space authors.
- Managed content becomes its own Space, `ManagedContentSpace`, that a project lists in its class line. Bare `BaseSpace` has no managed content and no `mc` commands; Spaces that write files inherit it.
- Lint becomes a set of named **lint steps**, slow unless marked fast.
- `test.yml` and `pre-commit.yml` become one shared workflow each, filled by the stack Spaces a repo lists.
- Every shipped template follows one naming convention and makes its repo-dependent parts editable.
- The bugs are fixed.

After the release, zerv, portfolio and leetcode-py delete their `bakelib_next/` and import everything from bakelib.

## User Stories

### Downstream repos and staging packages

1. As a downstream repo maintainer, I want every change in my staging package to ship in bakelib, so that I can delete `bakelib_next/` after one bakefile bump.
2. As a downstream repo maintainer, I want to change one behaviour of a Space through a public seam, so that I never skip a parent method with `super(SomeBakelibClass, self)`.
3. As a downstream repo maintainer, I want a step bakelib adds later to reach me even if I changed another step, so that my override does not silently drop new checks.
4. As a downstream repo maintainer, I want to stage a template fix by replacing the template with my own text, so that I need no adapter subclass and no private imports.
5. As a downstream repo maintainer, I want a replaced zerv flow template to still get the flow's sections, so that my staged `ci.yml` behaves like the shipped one.
6. As a Space author, I want a written rule for what must be a seam, so that new Spaces do not cause the next staging package.

### Managed content as its own Space

7. As a project that does not want managed content, I want bare `BaseSpace` to have no `mc` commands, so that `bake --help` lists only commands that work.
8. As a project that does not want managed content, I want no gitignore or pre-commit config methods on my Space, so that `BaseSpace` holds only what I use.
9. As a project that wants managed content, I want to list `ManagedContentSpace` in my class line, so that turning it on is visible in `bakefile.py` and cannot differ between CI and my machine.
10. As a project using the zerv flow, GitHub Actions, security or Renovate Space, I want managed content on because I listed that Space, so that I cannot end up with a Space that silently writes nothing.
11. As a project that wants managed content but its own pre-commit config, I want to detach that one file, so that I do not need a separate class per file.
12. As a project upgrading bakefile, I want a clear error if my bakebook still sets `bake_manage_content`, telling me to list `ManagedContentSpace` instead, so that the old flag is not silently ignored.
13. As a project with managed content, I want the drift check to run before any formatter in `bake lint`, so that drift is reported against the files as committed.
14. As a project with managed content, I want `bake setup-dev` to sync before it cleans and `bake update` to sync with refresh, as today, so that the move to a separate Space changes no behaviour.
15. As a Space author, I want `BaseSpace` to offer named steps at fixed points in `setup-dev`, `update` and `lint`, so that a Space like `ManagedContentSpace` adds work at the right moment regardless of base order.
16. As a Space author, I want a type checker to flag a Space that declares managed files without inheriting `ManagedContentSpace`, so that the mistake shows before a run.

### Lint steps

17. As a project, I want each lint step to have a name and a tier, so that I can see and change what `bake lint` runs.
18. As a project, I want a step to be slow unless its Space marks it fast, so that a step's tier is a deliberate choice and commits stay quick.
19. As a project, I want plain `bake lint` (and the pre-commit hook) to run only fast steps and `bake lint --slow` to run all, as today.
20. As a project, I want to move a step to the slow tier by name, so that I can keep an expensive check out of every commit.
21. As a project, I want to drop a step by name, so that I can turn off a check that does not apply to me.
22. As a project, I want to add my own step, in the tier I choose, so that repo-specific checks run with the rest.
23. As a project, I want steps to run in base order, so that `BaseSpace` steps (migrations, drift, formatting) come before stack checks.
24. As a docs-heavy project, I want Mintlify `docs-check` in the slow tier, so that leetcode-py's 21-second link check does not run on every commit.
25. As a project relying on plain `bake lint` to check links, I want the release notes to say `docs-check` moved to `bake lint --slow`, so that I know CI still catches broken links.

### Settings

26. As a Node project, I want `bake lint` to run my `typecheck` script when `package.json` has one, so that type errors fail lint.
27. As a Node project with other script names, I want to set `lint_script` and `typecheck_script` (or set one to None to skip it), so that I do not override lint.
28. As a project using Trivy, I want `bake scan` to pass `--ignorefile .trivyignore.yaml` when that file exists, so that the YAML ignore form works.
29. As a project using Trivy with another ignore file name, I want to set `trivyignore_file`, so that I need no copy of `_trivy_scan`.
30. As a project whose release branch is not `main`, I want one `release_branch` setting, so that `releaserc.mjs`, the cd events and the zerv versioning jobs all agree.

### Templates

31. As a project, I want every template part that can reasonably differ between repos to be an editable block, so that I never copy a template to change one line.
32. As zerv, I want `concurrency` editable in ci and cd (and in security and semantic-pull-request), so that I can set `cancel-in-progress: false`.
33. As a project, I want `permissions` editable in every workflow, so that `publish.yml` can get `id-token: write` for trusted publishing.
34. As a project using a merge queue, I want the semantic-pull-request triggers editable, so that I can add `merge_group`.
35. As a project, I want the semantic-pull-request workflow named `semantic-pull-request`, not `ci`, so that it does not clash with `ci.yml` in the Actions UI.
36. As a project, I want an options block for every pre-commit hook and a top-level `exclude`, so that I can exclude snapshot or fixture files.
37. As a project using Renovate, I want `extends` editable, so that I can add a preset without a duplicate key.
38. As a project using Trivy in CI, I want the whole trivy `with:` block editable, so that I can change `exit-code` or `vuln-type`, not only add keys.
39. As a Space author, I want one naming convention for editable blocks and template hooks, so that names are predictable across templates.
40. As a project, I want every `uses:` pin block named the same way, so that pins are easy to find and edit.
41. As a project, I want a `jobs` block in every workflow and a `<job>_steps` block in every job, so that I can always add my own jobs and steps.
42. As a project whose stored block was renamed by this release, I want sync to note the dropped content and git diff to show it, so that I can restore it by hand.
43. As a Space author, I want the template rules (what must be editable, naming, comment markers) in the managed-content docs, linked from the coding standards and agent instructions, so that I find them when I write a template.

### Shared CI workflows

44. As a Node project on the zerv flow, I want managed `test.yml` and `pre-commit.yml`, so that I do not write them by hand.
45. As any project on the zerv flow, I want one shared `test.yml` and one shared `pre-commit.yml` filled from the stack Spaces I list, so that a new stack needs no new copy.
46. As a stack Space author, I want to describe my stack (install commands, cache paths, cache key files, CI steps, test matrix, test inputs) without knowing about CI, so that stack Spaces stay CI-agnostic.
47. As a project with two stacks (zerv: Rust and Python), I want their cache paths, cache key files and install commands combined in base order, so that one workflow installs both.
48. As a project, I want `setup-dev` and CI to use the same install commands, so that local and CI installs cannot drift.
49. As a Python project, I want the Python version matrix, the `.venv` PATH step, Codecov and SonarQube added by `PythonSpace`, so that the shared workflow keeps today's Python behaviour.
50. As a Python project without SonarQube, I want to drop the `sonarqube-scan` CI step by name and have its `SONAR_TOKEN` secret go with it, so that one override removes it everywhere (the workflow's secret declaration and the caller job in `ci.yml` and `cd.yml`).
51. As a Bun-only project, I want the caller `test` job to pass no secrets, so that it matches a `test.yml` that declares none.
52. As a project, I want the test cache key to include the matrix axes my stack declares, so that Python versions do not share a venv cache.
53. As a project on the zerv flow, I want `ZERV_FLOW` (versioning plus the shared checks, any stack) and `ZERV_FLOW_PYTHON_LIB` (plus `publish-pypi`), so that kinds name what they add, not a stack.
54. As a Python library project, I want `publish.yml` to install through the same install commands, so that a repo with conflicting extras can change them in one place.

### Zerv flow fixes

55. As a project on the zerv flow, I want `create-version-prefix-tags` to run only when semantic-release published a release, so that prefix tags never move without a release.
56. As a project on the zerv flow, I want every CD versioning job to have a `name:`, so that the Actions UI shows readable job names.
57. As zerv, I want my stored `concurrency` value to carry over, so that the block is named exactly `concurrency`.

### Takeover

58. As a project adopting a managed file I wrote by hand, I want bake to take it over without `--force` when it matches the template outside the editable blocks, keeping my block contents (pins, settings), so that takeover loses nothing.
59. As a project whose hand file differs outside the blocks, I want `--force` to still write the defaults, with git diff showing what was dropped, as today.

### bakefile lint

60. As a project with a standalone `bakefile.py` that imports a local package, I want `bakefile lint` to pass the bakefile's directory to `ty` as a search path, so that I need no `ty: ignore`.

## Implementation Decisions

### The seam rule

- `CODING_STANDARDS.md` gets a section: every repo- or stack-dependent part of a Space is a named seam a repo reaches without copying (named steps, class-attribute settings, editable blocks or template hooks, replaceable template sources, stack methods into shared templates). New Spaces are reviewed against it.

### `ManagedContentSpace`

- A Space built on `BaseSpace`, no `Base` prefix (it works on its own, ADR 0010). It holds: the `mc` command group (`lock`, `sync`), assembling and syncing managed content, `BaseSpace`'s three managed files (`.gitignore`, `oxfmt.config.ts`, `.pre-commit-config.yaml`), and the methods that only feed them (`_get_gitignore_templates`, `_get_gitignore_lines`, `_get_gitignore_upstream`, `_get_pre_commit_hooks`, the managed values).
- `_get_managed_files()` is defined on `ManagedContentSpace`, not `BaseSpace`. `GitHubActionsSpace` (so the security and zerv flow Spaces) and `RenovateSpace` inherit `ManagedContentSpace`. `DvcSpace` adds a pre-commit hook, so it inherits it too.
- `bake_manage_content` and `BAKE_MANAGE_CONTENT` are removed. For this release, a bakebook that still defines `bake_manage_content` fails at load with a message to list `ManagedContentSpace` instead.
- Bare `BaseSpace` still runs `oxfmt` in lint and `pre-commit install` in setup-dev; without `ManagedContentSpace` the repo owns those config files.
- One class for all three base files; a project that wants only some detaches the others. No per-file classes.
- Supersedes ADR 0006's "behind a `bake_manage_content` toggle, off by default in beta": managed content is off unless listed, permanently. Record in a new ADR.

### Named steps in `BaseSpace`

- `BaseSpace` defines named steps at fixed points that Spaces fill: in lint, a step before formatting (the drift check); in setup-dev, a step before cleaning (sync); in update, a sync-with-refresh step. Order is fixed by `BaseSpace`, not by base order, so `ManagedContentSpace` works wherever it sits in the class line.
- Named steps exist for setup-dev and update only at the spots `ManagedContentSpace` needs; general named steps there wait for a repo that needs one.

### Lint steps

- `_get_lint_steps()` returns an ordered mapping of step name to a step value holding its tier (`fast` or `slow`) and what it runs. Child Spaces extend it with `super()`; it runs in mapping order, which is base order.
- `_lint_fast` and `_lint_slow` are removed. `bake lint` runs fast steps, `bake lint --slow` runs all.
- The step value defaults to slow; a Space marks a step fast only when it is quick and needs no network. Existing steps keep their current tier (migrations checks, drift check, oxfmt, toml-sort, ruff, ty and the like stay fast; Rust clippy and `jactionlint --online` stay slow), except Mintlify `docs-check`, which becomes slow.
- A project moves a step by replacing it with a copy in the other tier, drops one with `del`, and adds one under a new name.
- Node: the stray-lockfile check, the lint script and the typecheck script are separate steps.

### Settings

- Node Spaces: `lint_script` (default `"lint"`) and `typecheck_script` (default `"typecheck"`) class attributes; each runs when set and present in `package.json`, `None` skips it.
- `TrivySpace`: `trivyignore_file` class attribute, default `".trivyignore.yaml"`; passed as `--ignorefile` when the file exists.
- `release_branch` class attribute, default `"main"`, fed as a bakefile value to `releaserc.mjs`, the cd events default and the zerv versioning jobs (`allowed_workflow_dispatch_branches` and any other place `main` is hard-coded). Lives on the Space that owns those templates.

### Replacing a template

- The public way to change a parent's template is to replace its entry in `_get_managed_files()` with `ManagedFile.from_text(...)`.
- The zerv flow Space stops inserting its sections inside `_get_managed_files()`; it inserts them where content is assembled, after `_get_managed_files()`, so a replaced `ci.yml` or `cd.yml` still gets its sections. A replaced zerv flow template is accepted, not rejected as already managed.

### Template conventions (all shipped templates)

- Workflow-level blocks: no prefix (`events`, `permissions`, `concurrency`).
- Job-level blocks: `<job id in snake case>_<thing>`, with the full job id (`trivy_scan_runs_on`).
- Every `uses:` pin: `pin_<job>_<owner>_<repo>`, the scheme zerv flow already generates.
- Catch-all blocks: `jobs` in every workflow, `<job>_steps` in every job, `repo` in non-workflow files.
- Template hooks: named after what goes in, not who inserts (`pre_commit_hooks`, not `space_hooks`); a hook inside a block has the block's name.
- Comment markers unchanged: `# (editable) pin` above a pin, `# (editable) <what>` above a multi-line block, trailing `# (editable)` on an inline block.
- New editable parts: `concurrency` and `permissions` in every workflow (the ci and cd `concurrency` block is named exactly `concurrency`, default unchanged); semantic-pull-request `events`, and its `name` becomes `semantic-pull-request`; an options block per pre-commit hook plus a top-level `exclude`; renovate `extends`; the whole trivy `with:` block.
- Renamed blocks get no migration: on sync, their stored content is dropped with a note and git diff shows it. Release notes list every rename.
- The rules live in "Rules for templates" in the bakelib managed-content docs page, linked from `CODING_STANDARDS.md` and `AGENTS.md`.

### Shared CI workflows

- One `test.yml` and one `pre-commit.yml` template for every stack, shipped with the zerv flow Space. `publish.yml` uses the same install mechanism.
- New methods on `BaseSpace`, extended with `super()` by stack Spaces (no CI knowledge in them): install commands (ordered; also used by `_setup_project`, so setup-dev and CI share them), CI cache paths, CI cache key files, CI steps, test matrix axes, test inputs.
- A CI step is named and carries its phase, its text, the workflows it goes in and the secrets it needs. Shape from the PoC, with secrets moved onto the step as decided after it:

    ```python
    @dataclass(frozen=True)
    class CiStep:
        phase: Literal["before_tools", "after_install", "after_test"]
        text: str
        workflows: frozenset[Literal["test", "pre-commit"]] = frozenset({"test", "pre-commit"})
        secrets: frozenset[str] = frozenset()
    ```

- The zerv flow Space's `_get_zerv_flow_jobs()` reads those methods and inserts into the `workflows` entries of `ZervFlowJobs`: install commands, cache paths, steps by phase, matrix axes, the `workflow_call` inputs and the secrets of the selected steps. Cache key files and the matrix part of the cache key are bakefile values. (The PoC showed `join(matrix.*)` fails `jactionlint`; the suffix is built from the declared axes.)
- The caller `test` job in ci and cd is built from the stack: it passes exactly the secrets the selected steps need, none for a stack with none. This is an exception to ADR 0011's fixed job text; record it in ADR 0011. Every other zerv flow job stays fixed text.
- A project changes stack parts through the stack methods (drop `sonarqube-scan` from the CI steps), not by editing inserted text in `_get_zerv_flow_jobs()`.
- `PythonSpace` supplies: `uv sync --all-extras --all-groups --frozen`, uv and ruff caches and `.venv`, `uv.lock`, the `python-version` matrix axis and inputs, `set-python-version` (before tools, test only), `setup-path` (after install), Codecov and SonarQube (after test, test only, with their secrets). `BunSpace` and `NpmSpace` supply their install command, caches and lockfiles. `RustSpace` supplies its own where it has them.
- Kinds: `ZERV_FLOW_PYTHON` is renamed `ZERV_FLOW` (versioning plus the shared test and pre-commit checks, any stack); `ZERV_FLOW_PYTHON_LIB` stays and adds `publish-pypi`. No downstream repo uses `ZERV_FLOW_PYTHON`.

### Zerv flow job fixes

- `cd-versioning.yml`: `create-version-prefix-tags` needs `[semantic-release, zerv-versioning]` and runs only if `new_release_published` is `'true'`. Port only this guard from zerv's copy; bakelib's pins are already newer.
- Every CD versioning job gets a `name:`.
- zerv's `$/` self-repository calls stay zerv-only (its `bakefile.py` rewrites them); no bakelib switch.

### Takeover

- `_block_contents`: a headerless file with no lock entry that matches the template outside its editable blocks is taken over with its block contents read from the file, without `--force`. A file that differs outside the blocks still errors, and with `--force` gets defaults. A file equal to the defaults is taken over as today.
- Narrows ADR 0009 ("no adoption of headerless files"); record it in ADR 0009.

### bakefile lint

- The `ty` run of `bakefile lint` passes the bakefile's directory as an extra search path.

### Docs and glossary

- Glossary terms in use: **Downstream repo**, **Staging package**, **Lint step**, **CI step**, **Takeover**, **Detached file** (no longer "taken over").
- The bakelib docs pages for Spaces, managed content and the zerv flow describe `ManagedContentSpace`, lint steps, the settings, the shared workflows and `ZERV_FLOW`.

## Testing Decisions

A good test drives a public command or the sync of a Space and checks what a user sees: the commands run (in order), the files written, the errors. It does not assert on private method calls or inserted template fragments.

Seams, all existing:

1. **Rendered managed files** (`TemplateSuite` expected files and `.blocks.expected` snapshots). Covers every template change: naming, new editable blocks, the shared `test.yml` and `pre-commit.yml` per stack Space (`@<Space>` expected files for Python, Bun, Npm, Rust and a combined case), the zerv flow sections on a replaced template, `release_branch`, the cd guard and job names. `jactionlint` runs on the rendered workflows as it does today. Block renames show as snapshot diffs that review accepts.
2. **Commands in dry-run** (a public Space command run under the mock context, asserting the recorded commands, as in the Mintlify, Node and Trivy tests). Covers lint steps (fast vs `--slow`, base order, moving and dropping a step by name, drift before `oxfmt`), the Node and Trivy settings, setup-dev sync before clean and the shared install commands.
3. **Sync on a temp project** (the managed content Space tests). Covers takeover with blocks kept, `--force` writing defaults, dropped renamed blocks noted, `ManagedContentSpace` present vs absent (`mc` group exists or not), and the error for a leftover `bake_manage_content`.
4. **`bakefile lint` CLI** for the `ty` search path.

Prior art: `tests/unit/bakelib/managed_content/test_templates.py`, `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`, `tests/unit/bakelib/spaces/base/test_managed_content.py` and `test_child_spaces.py`, and the dry-run tests in `tests/unit/bakelib/spaces/misc/test_mintlify.py`, `test_trivy.py` and `tests/unit/bakelib/spaces/node/test_node.py`.

## Out of Scope

- Publishing that is not in a staging package: exporting the publisher classes, build options, a multi-registry lib Space (zerv's own publishing code).
- zerv's `$/` self-repository calls in bakelib.
- A lock migration for renamed editable blocks.
- Named steps in setup-dev and update beyond the spots `ManagedContentSpace` needs.
- Per-file managed-content classes.
- Making managed content on by default.

## Further Notes

- After the release, each downstream repo: bump bakefile, import from bakelib, list `ManagedContentSpace` instead of setting `bake_manage_content`, delete `bakelib_next/` and its deptry, oxfmt and check-yaml exclusions, drop the `ty: ignore` (portfolio), run `bake mc sync` and review the diff for dropped renamed blocks (zerv's `concurrency` carries over), run `bake lint`, and check a CI run.
- Release notes must call out the breaking changes: `ManagedContentSpace` replaces the flag, `_lint_fast` and `_lint_slow` are gone, `ZERV_FLOW_PYTHON` is renamed, `docs-check` is slow, every renamed block, and the shared workflows replace the Python-only ones.
