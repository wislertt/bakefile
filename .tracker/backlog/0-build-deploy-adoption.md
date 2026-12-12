# Adoption: `build`, `deploy` and `bd` replace `publish`; `test` becomes stepped

Status: needs-triage

Raised on 2026-12-06 after zerv 0.8.48 went out as a partial release. Written as the seed of the adoption spec on 2026-12-09 by the stepped-commands map (since retired and deleted; its decisions for this spec are all below). One spec carries both the publishing flow and `test`, on the developer's call of 2026-12-09. Promote with `/grill-with-docs`, then `/to-spec`, only after the developer has tried the stepped command mechanism on a real bakebook: the mechanism comes first.

This file is self-contained. The map, its tickets, its research notes and the prototype branch `prototype/stepped-commands` are gone; what this spec needs from them is copied here.

## Problem

- `bake publish` (`BaseLibSpace.publish`, `src/bakelib/spaces/lib/space.py:88`) always runs clean `dist/`, version bump, build and upload in one go. There is no way to build without uploading, or to upload what an earlier job built.
- zerv builds one wheel per Rust target in an 8-leg matrix, and each leg runs its own `bake publish --target <t>`. Each leg uploads as soon as it finishes, so PyPI shows the release with only some platforms' wheels for several minutes. For 0.8.48 the musllinux wheels came first (about 08:41) and the rest by 08:47. In that window uv picks the new version and fails on macOS, Windows and glibc Linux, because it does not fall back to an older version that has a wheel. bakefile's own CI failed for this reason on the v0.0.97 release run, and any user installing `bakefile[lib]` then would have hit the same error.
- The standard fix is to build in parallel and upload once: the matrix legs build and upload `dist/` as workflow artifacts, then one job downloads them all and uploads them together. Today that job cannot use `bake publish`, since it would wipe the prebuilt `dist/` and build again.

## What ships today

- `BaseLibSpace.publish(registry, token, version)` (`src/bakelib/spaces/lib/space.py:88`): picks a `Publisher` (`src/bakelib/spaces/lib/publisher.py:30`), caches the token in the vault, then `_pre_publish_setup`, `_version_bump_context(version)`, `publisher._build_for_publish`, `_execute_publish`, `_handle_publish_result`. Overridden in `src/bakelib/spaces/python/lib.py:20` and `src/bakelib/spaces/rust/lib.py:20`; publishers `PyPIPublisher` (`python/pypi.py:15`) and `CratesPublisher` (`rust/crates.py:15`). "File already exists" counts as success, so a re-run is safe.
- `BaseServiceUtils` (`src/bakelib/bakebooks/misc/service.py:11`): stubs for `build`, `deploy`, `assert-deploy` (help "Verify deployment succeeded and is healthy", l.22-24) and `destroy`, plus a plain `bd` that calls `build` then `deploy`. Documented at `src/bake/bakebook/README.md:458`.
- `BaseVersionedServiceSpace` (`src/bakelib/spaces/misc/service.py:7`): `build --version`, `deploy --version`, and `bd --version`, which resolves the version once (`_determine_new_version`) and passes it to both.
- `test` is a plain `@command` on the base (`src/bakelib/spaces/base/_core.py:29`, with `test-integration` and `test-all` beside it). The Python Space adds `--durations` (`src/bakelib/spaces/python/space.py:255`); the Node Space overrides it (`src/bakelib/spaces/node/space.py:149`).
- The managed `src/bakelib/spaces/github_actions/managed/publish.yml` is one `publish` job per call (inputs `version`, `registry`, `python_version`, `allow_fail`).

## Decided

### Scope

- `build`, `deploy`, `bd` and `check-deploy` become stepped commands. `publish` is replaced by them and stays as a deprecated alias of `bd` until a Migration's expiry.
- `destroy`, `clean` and the single-step commands stay plain.
- `test` becomes a stepped command in the same spec. Nothing about its shape is decided; the questions are under Open.
- Upload by OIDC (trusted publishing) wherever the registry supports it: PyPI, TestPyPI, crates.io, npm. The upload job sits in the top-level workflow (`ci.yml`/`cd.yml`), not in a reusable one, because PyPI does not support trusted publishing from a reusable workflow ([pypi/warehouse#11096](https://github.com/pypi/warehouse/issues/11096)). `PYPI_API_TOKEN` and `TEST_PYPI_API_TOKEN` are deleted from GitHub when this lands. Decided in the `secrets-from-bitwarden.md` grilling on 2026-12-12.
- `--registry` and `--token` stay command-line options, one registry per run. A value the project fixes (the mixed project's one registry, `deploy_account`) stays a field of the bakebook (`Bakebook` is a pydantic `BaseSettings`, so fields already read env vars): the user picks an option per run, a project fixes a field.

### The commands

- **`bd` is only `build` and `deploy`**: `Steps.join(self.build(...), self.deploy(...))`. No third member command, no `bd --verify`, no special case in the join rule. bakelib ships no command of all three; a project that wants one writes the join itself (`Steps.join(self.bd(version), self.check_deploy())`). The stepped commands docs page can use that as its example of a joined command used as a member command.
- **`check-deploy` (today `assert-deploy`) is a stepped command of its own**, with the builder `_get_check_deploy_steps`. CI calls it by name, so the failing part is obvious in the workflow. A Space or a child adds a check by name; `--plan`, `--include` and `--exclude` work on the checks, and it can be a member command of a project's join.
- **The rename is a hard migration**: no aliases, no Migration, the release note lists it. Downstream repos whose CI calls `bake assert-deploy` fix their workflows in their own trackers. Places to change: `src/bakelib/bakebooks/misc/service.py:23-24`, `src/bake/bakebook/README.md:458`, `docs/site/bakelib/spaces.mdx`. New help: "Check that the deployment succeeded and is healthy" (no "Verify"). `check-setup-dev` has already landed under the mechanism spec.
- **Naming**: a check-X command holds command X's checks and runs after X; the suffix names the command it follows. "check" is a plain word, not a glossary term. Avoid assert (the retired prefix), verify (pstack's word for the agent-driven proof, not bake's) and validate.
- **Tiers**: bakelib's own `build`, `deploy` and `check-deploy` declare no tiers, so a project's join of them needs no `tiers=`. A Space that wants tiers on one of them uses the same list and default on all three.
- **`fail_fast`**: on for `build`, `deploy` and `bd`. Off for `check-deploy`, so every check reports. In a project's own join the joined command's setting decides.
- **Where a check goes is a guideline**, not something bake enforces: a check that the release landed (a rollout wait, the running digest) is a step in a late phase of `deploy`, so `bd` fails when the release did not land. A check that the deployed thing works (end-to-end tests, smoke requests) is a step of `check-deploy`. The author decides.

### Options

- **Options travel through the builders**: a Space's builder ends in `**options` and passes them to `super()`, and takes by name what it knows. The base's builders take only what they know and no `**options`, so a leftover (a typo like `registy=`) fails with Python's own `unexpected keyword argument`.
- **Signatures are never merged**: the Space that owns the option writes the command when it is the only one, otherwise the combining class does, and the default lives there. A Space that adds an option to `build` or `deploy` also overrides `bd` when the join should take it, and passes the option to that member in its body.
- **Values per Space**: one option name (`--registry`) shared by the Python Space (test-pypi, pypi), the Rust Space (crates) and a future npm Space (npmjs, Verdaccio). Each Space validates its own values and leaves its steps out for values it does not own, so the plan changes with the flag, as a per-target build already does.
- **ty**: a builder taking a new option by name over a relaying base draws `incompatible-method-override` (`object` is not assignable to `str`) and carries `# ty: ignore[incompatible-method-override]`. It does not hit a Space derived straight from the base, nor two Spaces that declare the same name (the zerv shape).
- zerv's `WheelMixin.publish` (zerv `scripts/mixins/wheel.py:164`) is the existing pattern for one signature with all registries; its `self._target = target` (l.181) is the instance state the builder arguments remove.

### Joins and shared work

- **A step name or a context name in two member commands is an error**, also with the same function. The rename is the rule: name each after what it serves (`version-tool` in `build` and `crate-version-tool` in `deploy`, `build-version` and `upload-version`).
- **Work that costs something twice guards itself**: the function remembers on `self` that it ran, returns at once the second time, and prints one line when it does ("already built in this run"). `bake deploy --registry crates` alone still builds the tool.
- **One context over a whole joined command is written by hand** in the joined command's body: `remove_context` the two, then `add_context("version", ..., phases=("build:package", "deploy:sync"))`.
- **A shared value** (the version) is resolved once in the joined command's body when that needs no step, and passed to both member commands. When it needs a step first (zerv's version bump calls zerv, so zerv must be built), `bd` passes the unresolved `--version` to each member and the computed value lives on `self`. Resolving in the body means `bd --plan` runs `git describe`.
- Parameters (`--version`, `--target`, `--registry`) reach steps through the builder's arguments, never instance state. A value one step makes for a later one lives on `self`, and a consumer run alone computes it itself when it is missing. Artifacts travel on disk or in a registry.

## What the prototype showed

The trials ran on the deleted branch `prototype/stepped-commands`; only these findings remain.

### A library with a per-target build (zerv's shape)

- The matrix split works across processes: `bake build --version V --target T` per leg, then `bake deploy --registry R` on the collected `dist/`. `--target` reaches the step through the builder (`partial(self._wheel, target)`).
- On an empty `dist/` the upload step fails with "dist/ has no wheel. Run 'bake build' first." Every consumer that needs an earlier command's output fails naming that command, and so does a context whose opening depends on a step.
- A version that exists only after a step ran needs nothing new: a context is created when it opens, after `version-tool` ran.
- The crate's second version bump is a context on the crate's `deploy` only.
- A step for one leg only (`sdist`, `libc-check`) is left out by the builder, so `--include sdist` on another target says "--include 'sdist' matches no step." The spec states this.
- `bd --registry crates` builds a wheel nobody uploads: CI would call `bake deploy --registry crates` alone.
- `bd` is one line: `join(self.build(version, target), self.deploy(version, registry))`.

### A container service that is also a library

- A base owns `build`, `deploy` and `bd`, their phases and the version bump. `Service`, `Wheel` and `Platform(Service, Wheel)` each add steps through `super()._get_build_steps(...)` and `super()._get_deploy_steps(...)`. `Platform` writes no build code: the wheel step and the image step both land in the base's `package` phase, inside one version bump.
- Phases from two Spaces merge into one order: `Wheel` adds `publish` before `release`, `Platform` adds `configure` before `release`, giving prepare, publish, configure, release, verify, sync, report.
- A child grows the parent's `deploy` without replacing it: new phases with `add_phase`, steps with `add`, the parent's `release` swapped with `replace`, impersonation widened with `replace_context("impersonation", phases=("configure", "sync"))`.
- The `--publish/--no-publish` flag goes away: CI runs `bake deploy --exclude 'wheel-*'`.
- The last part alone is `bake deploy --no-tiers --include sync-jobs`; both contexts open around it with no extra code.
- The digest, the values file path and the sync's result live on `self`; `bake deploy --no-tiers --include release` computes the digest and renders the values file itself.
- A `deploy` with no `--version` reads it off the built image's label, in another process, and fails with "No built image. Run 'bake build' first, or pass --version." when there is none. The simple service's `deploy` with no `--version` still releases `latest` while `build` computes a version (as the surveyed repos do); `Platform` fixes it by overriding one method.
- The platform's two version bumps are not the same work: `build`'s takes its value from git, `deploy`'s from the built image, over different phases. They stay two contexts.
- A step that does nothing in CI (`image-push`) is left out by the builder there.
- A step that only reports on another (`warning` after `sync-jobs`) says so when run alone ("no sync in this run: nothing to warn about").
- A phase with no step is not shown in the plan.

### Infrastructure with a saved plan

- Every part is a stepped command (`clean`, `init`, `plan`, `show`, `validate`, `apply`), the larger ones joins: `build` is `join(self.clean(), self.init(env), self.plan(env))`, `deploy` is `join(self.apply(env))` (a join of one member, so its phase reads `deploy:apply`), `bd` joins both, and `bd --review` puts `validate` and `show` between them.
- A part of a joined command is either a plain command whose method is a step, or a stepped command of one step (which can then be a member and gets `--plan`). Both stay.
- The saved plan travels on disk; `show`, `validate` and `apply` fail with "No saved plan for dev. Run 'bake plan --env dev' first." when it is missing.
- One member with tiers puts the `TIER` column on the whole joined plan. `validate` does not set `fail_fast`, but inside `bd` it runs under `bd`'s setting.

## Real shapes to serve

Surveyed on 2026-12-08. The service repos are private: their names stay out of this repo.

### Service repos (container images, a managed container platform, a Helm-deployed platform, Terraform and Terragrunt)

- None hand-writes `run_stepped`, `Steps` or `Step`; their overrides are on `_get_lint_steps`, `_get_setup_dev_steps` and `_get_update_steps`. Their private layer adds `--version` on top of `BaseServiceUtils`; nobody uses `BaseVersionedServiceSpace`.
- **Versioned container service**: `build --version` is image build then push (push does nothing in CI, where build already pushes). `deploy --version` is one release under cloud impersonation. `bd` resolves the version once and passes it to both (a test pins it). `assert-deploy` runs end-to-end tests. The image build runs inside the version bump (written into `pyproject.toml`, then restored).
- **Helm platform that is also a library**: `deploy` is thirteen parts: version off the built image's label ("the built image is the version authority"), publish the wheel (behind `--publish/--no-publish`), check a credential, cluster credentials, chart dependencies, render a values file, resolve the image digest, upgrade pinned to that digest, wait for rollouts in parallel, assert the running digest, sync a folder of jobs, print a warning. Impersonation and the version bump wrap parts four to twelve. The last part is also a command of its own. `destroy` uninstalls with `--purge` and asks nothing.
- **CI**: services run `bake build`, `bake deploy`, `bake assert-deploy` as three lines of one job, per service and Env, in a matrix; `bd` is never called in CI. Infrastructure runs `init`, `plan`, `validate`, `show`, then `apply` when a lock was won, never `build` or `deploy`. Libraries run one `bake publish --registry R --version V` job per registry, each rebuilding. No bake job passes an artifact to another; the registry (an image by tag) or a saved plan connects them. Locks and concurrency are outside bake.
- No prompts anywhere: safety comes from the saved plan, CI environments, labels and locks. A dry run is checked part by part inside helpers.

### zerv

- Bakebook: `WheelMixin`, `ZervTestMixin`, `CodegenMixin`, `ZervFlowMixin`, `CrateMixin`, `RootPythonLintMixin`, `RustSpace`, `PythonSpace`, `NpmMixin`, `BunSpace`, `BaseLibSpace`.
- Its own `PyPIPublisher` (`scripts/mixins/wheel.py:115-126`) builds with maturin and adds `maturin sdist` only on `x86_64-unknown-linux-gnu`. `bakelib_next/spaces/{python/pypi.py,rust/crates.py}` subclass bakelib's publishers only to make `_pre_publish_setup` dry-run aware.
- `WheelMixin.publish` (l.164-182) takes `--registry` (test-pypi, pypi, crates), `--token`, `--version`, `--target`, sets `self._target` and calls `super().publish`; the target is copied onto the publisher in `get_publisher` (l.150-162), which validates the union of both publishers' registries (l.160-162). `WheelMixin.build` (l.184-203) takes `--target`, no `--version`: remove `dist/`, build the wheel, extract the binary, return its path; it shadows `BunSpace.build`. `_pre_publish_setup` (l.208-223) and `_build_for_publish` are overridden, both private.
- `bake publish --registry pypi --target T --version V`, in order: (1) write the token to the keyring vault, also on a dry run; (2) `maturin develop` and a symlink into the venv, since the bump calls zerv; (3) remove `target/package` and `dist`; (4) remove `python/src/*.data`; (5) bump `Cargo.toml`, `pyproject.toml`, `package.json`; (6) `maturin build --release --strip --out ../dist/ [--target T]`; (7) Linux only: check the wheel's glibc or musl claim; (8) `maturin sdist`, one target only; (9) `uv publish` (no token means dry run, "already exists" warns); (10) restore the version files; (11) exit 1 on an auth or other error. For `--registry crates`, 2 to 4 still run, the build is a no-op and the upload is `cargo publish --allow-dirty`.
- Workflows: `publish-pypi.yml` is the 8-leg matrix, each leg building and uploading. `publish-crates.yml` is one job. `build-bin.yml` runs `bake version V` (nothing restores it), then `bake build --target T`, then uploads to the GitHub release. `cd.yml` has `publish-test-pypi` and `publish-pypi` as separate jobs, each rebuilding all 8 wheels; `publish-crates` needs `release-bin`. `ci.yml` runs test-pypi on a label and a crates dry run with an empty token.
- `test` (`scripts/mixins/testing.py:76-91`) is rust, then python (with `maturin develop`), then js (with `cargo build`); CI runs them as separate jobs.

### Other personal repos

- leetcode-py: `publish` as shipped, one `cd.yml` job per registry.
- portfolio: `test` is three gates; `verify` and `perf` start with `self.build()`, a preview server, then checks.
- resume-as-code: `build` overridden; `test` is `build()` then coverage.
- dotfiles: e2e runs `setup-fnox`, `secret set`, `setup-dev`, `check-setup-dev`, `apply` one by one.

### What the design must serve

- CI runs the parts, not the whole: per language, per target, per registry, per Env.
- Fan-out over targets and Envs lives in CI matrices, not in bake.
- Parts for one leg only (sdist, the Linux check), parts skipped or only run in CI.
- Order inside an upload: platform packages before the main one, a rehearsal before the real registry.
- Safe re-runs: "already exists" is success.
- A context across parts (impersonation, the version bump; two bumping parts must not overlap) and values across parts (version, image digest, a rendered file, binaries from 8 jobs collected in one folder).
- A dry run differs per part: some print, some have none.

## Open for this spec

- What `bake deploy` does without `--version`, given that `bake build` computes one. The service shape reads it off the image label; the general answer (a library whose version comes from a tag) is not settled.
- How the managed `publish.yml` offers build once, upload once: the matrix legs then one download-and-upload job. Or whether it stays single-job and leaves the split to repos like zerv. The direction from 2026-12-12 is under "CI workflow shape" below.
- How an npm publisher fits the `deploy` steps: platform packages before the main one, and a rehearsal registry. Does it plug into the same `build`/`deploy` steps as the PyPI one, or need its own step set?
- Whether `check-deploy` takes `--version`, and what the base's `check-deploy` returns when no Space fills it.
- How zerv's custom `PyPIPublisher` (maturin build per target, sdist on one leg) maps onto the build step without overriding private methods (`_pre_publish_setup`, `_build_for_publish`).
- Where the token step (vault write, also on a dry run) and the version bump sit across `build` and `deploy`, given the rename rule for shared contexts.
- `test`'s shape, none of it decided:
    - Do durations map onto tiers (`fast`/`slow`), onto a phase, or onto selection (`--include`/`--exclude`)?
    - Where do coverage and markers sit: phases of a stepped `test`, options of a plain one, or selection?
    - Does a Space add steps through `_get_test_steps` the way `lint` and `setup-dev` do? zerv's per-language `test` is the real case.
    - What happens to `test-integration` and `test-all`?
    - Does `bd`'s rule say anything about it (a `bdt` join, or nothing)?

### CI workflow shape (discussed on 2026-12-12)

From a chat after the `secrets-from-bitwarden` spec landed. [pypi/warehouse#11096](https://github.com/pypi/warehouse/issues/11096) has been open for years, so OIDC from a reusable workflow is not expected soon. The deploy job sits in `cd.yml` (and `ci.yml`) itself instead, which works today. OIDC waits on this spec, not on PyPI.

The developer's calls:

- **`build` and the deploy jobs sit together in the "Deployment without environment" section** of `cd.yml`, not in a section of their own.
- **The deploy job runs plain `bake deploy`**, after a `setup-path` step that puts `.venv/bin` on `$GITHUB_PATH`, as the managed `publish.yml` does today.
- **bakelib generates the deploy jobs from one template in Python**, one job per registry, so no repo hand-writes them. The rendered `cd.yml` still holds each job in full, since GitHub needs it there for OIDC.

Sketch of the deployment section (`bake build`, `bake deploy` and `build.yml` are not written yet):

```yaml
# ====================================================
# Deployment without environment
# ====================================================
build:
    needs: zerv-versioning
    uses: $/.github/workflows/build.yml # runs `bake build --version ...`, uploads dist/ as an artifact
    with:
        version: ${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}

deploy-pypi:
    needs: build
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
        contents: read
        id-token: write # trusted publishing; no PYPI_API_TOKEN
    steps:
        - name: checkout
          uses: actions/checkout@<pin>
        - name: setup-mise
          uses: jdx/mise-action@<pin>
        - name: install-dependencies
          run: uv sync --all-extras --all-groups --frozen
        - name: setup-path
          run: echo "$GITHUB_WORKSPACE/.venv/bin" >> "$GITHUB_PATH"
        - name: download-dist
          uses: actions/download-artifact@<pin>
          with:
              pattern: dist-*
              path: dist
              merge-multiple: true
        - name: deploy
          run: bake deploy --registry pypi # uv publish finds the OIDC token itself

deploy-test-pypi:
    needs: build
    # same steps, --registry test-pypi, continue-on-error: true
```

- `build` stays a reusable workflow: it needs no OIDC and no secret. For zerv it is the 8-leg matrix, each leg uploading `dist-<target>`; deploy runs once after every leg, which fixes the partial release.
- **Build once per run, every registry shares it.** `deploy-pypi` and `deploy-test-pypi` download the same `dist-*` artifacts, at the same version (`zerv-versioning`'s `pep440`), so TestPyPI gets the exact bytes PyPI gets. Today each `publish-*` job rebuilds; in zerv that is all 8 wheels twice. `ci.yml`'s TestPyPI upload is its own run with its own single build.
- The deploy job runs `bake deploy`, not `uv publish` alone, so "File already exists" still counts as success.
- **Generated from one template.** Today `zerv_flow_jobs/python-lib.yml` holds the `publish-pypi` job text, and `zerv_flow.py:192` reads it into the `deploy_without_env` section. bakefile's `publish-test-pypi` is hand-written under `# additional jobs` (hence `jobs.ci.deploy_without_env.shown = True` in `bakefile.py:124`). The idea: one `deploy-{{ registry }}` template, rendered per registry the project lists, for example:

```python
def _get_deploy_registries(self) -> dict[str, DeployOptions]:
    return {"pypi": DeployOptions(), "test-pypi": DeployOptions(allow_fail=True)}
```

That removes bakefile's hand-written test-PyPI job and the `shown = True` workaround.

Open, for the grilling:

- **Action pins across rendered jobs.** `_job_text.pin_blocks` names each `uses:` pin block after its job, so `deploy-pypi` and `deploy-test-pypi` get separate blocks (`pin_deploy_pypi_*`, `pin_deploy_test_pypi_*`). Do the rendered jobs share one pin?
- **TestPyPI in `ci.yml`.** The same template rendered into `ci.yml`. A trusted publisher names the exact workflow file, so TestPyPI needs a registration for `ci.yml` and one for `cd.yml`; PyPI one for `cd.yml`. One-time manual setup per package.
- **Rehearsal order.** Should `deploy-pypi` wait for `deploy-test-pypi` (`needs: [build, deploy-test-pypi]`), so the rehearsal runs first? TestPyPI is unreliable (`allow_fail: true` today), so PyPI would need `if: always() && needs.build.result == 'success'` to run when the rehearsal fails. The cost is a minute or two of release time.
- **crates.io.** Can zerv's crates job use the same template with `registry: crates`? crates.io trusted publishing is not checked yet.
- **The template's names and API**: `_get_deploy_registries`, `DeployOptions`, the template file name, and whether `allow_fail` becomes `continue-on-error` on the job or on the step.
- **Publish tokens until this lands.** The developer first wanted the PyPI tokens in Bitwarden, read through fnox with the seed secret, locally and in CI. `secrets-from-bitwarden`'s spec (Out of Scope, l.171) says they never move to Bitwarden and wait for OIDC; its Further Notes (l.184) leave the local tokens open. Options raised:
    - A. Bitwarden now for local and CI; CI's copy is dropped when this lands.
    - B. CI keeps the GitHub secrets until this lands; local tokens go to Bitwarden.
    - C. Same as B, done as the smallest step (local only), with nothing thrown away. The agent's pick.

    Either way local `bake deploy` still needs a token (OIDC does not reach a Mac), so `sc-p-pypi-{project}-token` and `sc-p-testpypi-{project}-token` in Bitwarden stay worth doing. Also open: `personal` and `ci`, or a third Bitwarden project for publish tokens (the free tier allows 3), and whether zerv and leetcode-py move in the same pass.

## Use case: zerv on npm (blocked on this)

zerv plans to ship its CLI and a JS/TS API on npm as `zerv-version`, and that work waits for this change. Tracked in zerv's `.tracker/backlog/npm-publish.md`. The package itself is built in zerv's `.tracker/npm-and-library-api/` spec.

- Layout follows esbuild and biome: one scoped package per Rust target (`@wisl/zerv-<platform>-<arch>[-<libc>]`) (8, matching zerv's `build-bin.yml`), each holding only the `zerv` binary, plus the main `zerv-version` package that lists them as `optionalDependencies` and holds the JS wrapper.
- build-bin uploads its binaries as workflow artifacts; one job collects them, makes the 8 platform packages and the main package, and packs all 9.
- The partial-release problem is worse on npm. If `zerv-version` is live before all 8 platform packages, `npm i` fails on the missing platforms. So upload has an order inside it: every platform package first, the main package last.
- One version from the git tag for PyPI, crates.io and npm, all from the same `cd.yml` run. If any npm package fails to upload, the npm channel fails as a whole and is not retried silently.
- Upload must be safe to re-run: an npm version that is already published counts as success, the same as PyPI's "File already exists".
- npm trusted publishing (OIDC, with provenance), so no npm token is stored. The upload job needs `id-token: write`. `bake -n publish` should read no secret and write nothing outside the repo.
- The upload step needs a configurable registry, so the same step can rehearse against a throwaway Verdaccio registry (no TestPyPI exists for npm), with an install and `zerv --version`, before the real upload. That is the npm counterpart of zerv's TestPyPI upload. Auth differs: Verdaccio takes a local user or token, while npmjs.com uses OIDC.

## Interim

bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"` (`tests/conftest.py:49`) so uv skips files uploaded in the last hour, which hides a dependency's partial release from CI. It does not protect users; only the upload-once change in the publishing repo does.
