# Adoption: `build`, `deploy` and `bd` replace `publish`; `test` becomes stepped

Status: needs-triage

Raised on 2026-12-06 after zerv 0.8.48 went out as a partial release. Written as the seed of the adoption spec on 2026-12-09 (ticket 08 of the [stepped-commands map](../active/stepped-commands/map.md)), from that map's decisions. One spec carries both the publishing flow and `test`, on the developer's call of 2026-12-09. Promote with `/grill-with-docs`, then `/to-spec`, only after the developer has tried the mechanism spec on a real bakebook: the mechanism comes first.

## Problem

- `bake publish` (`LibSpace.publish`) always runs clean `dist/`, version bump, build and upload in one go. There is no way to build without uploading, or to upload what an earlier job built.
- zerv builds one wheel per Rust target in an 8-leg matrix, and each leg runs its own `bake publish --target <t>`. Each leg uploads as soon as it finishes, so PyPI shows the release with only some platforms' wheels for several minutes. For 0.8.48 the musllinux wheels came first (about 08:41) and the rest by 08:47. In that window uv picks the new version and fails on macOS, Windows and glibc Linux, because it does not fall back to an older version that has a wheel. bakefile's own CI failed for this reason on the v0.0.97 release run, and any user installing `bakefile[lib]` then would have hit the same error.
- The standard fix is to build in parallel and upload once: the matrix legs build and upload `dist/` as workflow artifacts, then one job downloads them all and uploads them together. Today that job cannot use `bake publish`, since it would wipe the prebuilt `dist/` and build again.

## Decided

### Scope

- `build`, `deploy`, `bd` and `check-deploy` become stepped commands. `publish` is replaced by them and stays as a deprecated alias of `bd` until a Migration's expiry.
- `destroy`, `clean` and the single-step commands stay plain.
- `test` becomes a stepped command in the same spec. Today it is a plain `@command` on the base (`src/bakelib/spaces/base/_core.py:29`), and the Python Space adds a `durations` option (`src/bakelib/spaces/python/space.py:211`). Nothing about its shape is decided; the questions are under Open.
- `--registry` and `--token` stay command-line options, one registry per run. A value the project fixes (the mixed project's one registry, `deploy_account`) stays a field of the bakebook: the user picks an option per run, a project fixes a field.

### The commands

- **`bd` is only `build` and `deploy`**: `Steps.join(self.build(...), self.deploy(...))`. No third member command, no special case in the join rule. bakelib ships no command of all three; a project that wants one writes the join itself (`Steps.join(self.bd(version), self.check_deploy())`), as `ship` does in the trial `_join.py` on the prototype branch.
- **`check-deploy` (today `assert-deploy`) is a stepped command of its own**, with the builder `_get_check_deploy_steps`. CI calls it by name, so the failing part is obvious in the workflow. `--plan`, `--include` and `--exclude` work on the checks, and it can be a member command of a project's join. The rename is a hard migration: no aliases, no Migration, the release note lists it. (`check-setup-dev` renames with it, but that rename rides the mechanism spec.)
- **Tiers**: bakelib's own `build`, `deploy` and `check-deploy` declare no tiers, so a project's join of them needs no `tiers=`. A Space that wants tiers on one of them uses the same list and default on all three.
- **`fail_fast`**: on for `build`, `deploy` and `bd`. Off for `check-deploy`, so every check reports. In a project's own join the joined command's setting decides.
- **Where a check goes is a guideline**, not something bake enforces: a check that the release landed (a rollout wait, the running digest) is a step in a late phase of `deploy`, so `bd` fails when the release did not land. A check that the deployed thing works (end-to-end tests, smoke requests) is a step of `check-deploy`. The author decides.
- **Options travel through the builders**: a Space's builder passes on what it does not know (`**options` to `super()`) and takes by name what it knows; the base takes only what it knows, so a leftover fails with Python's own error. Signatures are never merged: the Space that owns the option writes the command when it is the only one, otherwise the combining class does, and the default lives there. A Space that adds an option to `build` or `deploy` also overrides `bd` when the join should take it.

### What the prototype showed for build and deploy

The trials live on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/`: `_shape_library.py` (the 8-leg matrix), `_shape_service.py` (the base owning one `build` and one `deploy` for a project that is a library and a service), `_join.py` (a joined command used as a member) and `_options.py` (the relay). Findings that bear on this spec:

- A library's `build` and `deploy` work across a matrix, in separate processes: `bake build --version V --target T` per leg, then `bake deploy --registry R` on the collected `dist/`. `--target` reaches the step through the builder, no instance state. On an empty `dist/` the upload step fails with "dist/ has no wheel. Run 'bake build' first."
- One `build` and one `deploy` carry a wheel and an image for a project that is a library and a service at once. A base owns the commands, their phases and the version bump, and each Space adds steps through `super()`; the `Platform` class writes no build code at all. Phases from two Spaces merge into one order.
- The `--publish/--no-publish` flag goes away: CI runs `bake deploy --exclude 'wheel-*'`.
- A `deploy` with no `--version` can read it off what `build` left (the image label); the context fails with "No built image. Run 'bake build' first, or pass --version." when there is none.
- `bd --registry crates` builds a wheel nobody uploads: CI would call `bake deploy --registry crates` alone.
- A version bump shared by `build` and `deploy` stays two contexts under `bd` (named apart, written twice): a step or context name in two member commands is an error, and the rename is the rule. Work that costs something twice guards itself on `self` and says so when it returns early.

## Open for this spec

- What `bake deploy` does without `--version`, given that `bake build` computes one. The service shape reads it off the image label; the general answer (a library whose version comes from a tag) is not settled.
- How the managed `publish.yml` offers build once, upload once: the matrix legs then one download-and-upload job.
- How an npm publisher fits the `deploy` steps: platform packages before the main one, and a rehearsal registry.
- Whether `check-deploy` takes `--version`, and what the base's `check-deploy` returns when no Space fills it.
- How zerv's custom `PyPIPublisher` (maturin build per target, sdist on one leg) maps onto the build step without overriding private methods.
- `test`'s shape, none of it decided:
    - Do durations map onto tiers (`fast`/`slow`), onto a phase, or onto selection (`--include`/`--exclude`)?
    - Where do coverage and markers sit: phases of a stepped `test`, options of a plain one, or selection?
    - Does a Space add steps through `_get_test_steps` the way `lint` and `setup-dev` do?
    - Does `bd`'s rule say anything about it (a `bdt` join, or nothing)?

## Use case: zerv on npm (blocked on this)

zerv plans to ship its CLI and a JS/TS API on npm as `zerv-version`, and that work waits for this change. Tracked in zerv's `.tracker/backlog/npm-publish.md`. The package itself is built in zerv's `.tracker/npm-and-library-api/` spec.

- Layout follows esbuild and biome: one scoped package per Rust target (`@wisl/zerv-<platform>-<arch>[-<libc>]`) (8, matching zerv's `build-bin.yml`), each holding only the `zerv` binary, plus the main `zerv-version` package that lists them as `optionalDependencies` and holds the JS wrapper.
- The partial-release problem is worse on npm. If `zerv-version` is live before all 8 platform packages, `npm i` fails on the missing platforms. So upload has an order inside it: every platform package first, the main package last.
- One version from the git tag for PyPI, crates.io and npm, all from the same `cd.yml` run. If any npm package fails to upload, the npm channel fails as a whole and is not retried silently.
- Upload must be safe to re-run: an npm version that is already published counts as success, the same as PyPI's "File already exists".
- npm trusted publishing (OIDC, with provenance), so no npm token is stored. The upload job needs `id-token: write`.
- The upload step needs a configurable registry, so the same step can rehearse against a throwaway Verdaccio registry (no TestPyPI exists for npm) before the real upload. That is the npm counterpart of zerv's TestPyPI upload. Auth differs: Verdaccio takes a local user or token, while npmjs.com uses OIDC.
- What this asks of the design: does an npm publisher plug into the same `build`/`deploy` steps as the PyPI one (build makes the 8 platform packages and the main package as artifacts, deploy pushes them in order)? Or does it need its own publisher with a different step set?

## Interim

bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"` so uv skips files uploaded in the last hour, which hides a dependency's partial release from CI. It does not protect users; only the upload-once change in the publishing repo does.
