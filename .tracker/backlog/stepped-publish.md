# Publish as a stepped command: build, upload and deploy as steps

Status: needs-triage

Raised on 2026-12-06 after zerv 0.8.48 went out as a partial release. A use case for [stepped-command-decorator.md](stepped-command-decorator.md).

## Problem

- `bake publish` (`LibSpace.publish`) always runs clean `dist/`, version bump, build and upload in one go. There is no way to build without uploading, or to upload what an earlier job built.
- zerv builds one wheel per Rust target in an 8-leg matrix, and each leg runs its own `bake publish --target <t>`. Each leg uploads as soon as it finishes, so PyPI shows the release with only some platforms' wheels for several minutes. For 0.8.48 the musllinux wheels came first (about 08:41) and the rest by 08:47. In that window uv picks the new version and fails on macOS, Windows and glibc Linux, because it does not fall back to an older version that has a wheel. bakefile's own CI failed for this reason on the v0.0.97 release run, and any user installing `bakefile[lib]` then would have hit the same error.
- The standard fix is to build in parallel and upload once: the matrix legs build and upload `dist/` as workflow artifacts, then one job downloads them all and uploads them together. Today that job cannot use `bake publish`, since it would wipe the prebuilt `dist/` and build again.

## Idea

Make publish a stepped command with steps such as `clean`, `build`, `upload` (and a `deploy` step for spaces that deploy), so a CI job selects only the steps it needs:

- matrix leg: `bake publish --include build --version <v> --target <t>`
- single upload job: `bake publish --include upload`

The version bump belongs to the build step only. Upload keeps today's handling of "File already exists" as success, so re-running a failed upload stays safe.

## Open questions

1. Steps via the `@stepped_command` decorator, or `run_stepped` by hand if the decorator is not ready.
2. Does deploy (for services, not libraries) share this command, or get its own stepped command with the same build step?
3. Can the managed `publish.yml` offer the matrix-then-upload shape, or does it stay single-job with the split left to repos like zerv?
4. zerv's custom `PyPIPublisher` (maturin build per target, sdist on one leg) must map onto the build step without overriding private methods.

## Use case: zerv on npm (blocked on this)

zerv plans to ship its CLI and a JS/TS API on npm as `zerv-version`, and that work waits for this change. Tracked in zerv's `.tracker/backlog/npm-publish.md`. The package itself is built in zerv's `.tracker/npm-and-library-api/` spec.

- Layout follows esbuild and biome: one scoped package per Rust target (`@wisl/zerv-<platform>-<arch>[-<libc>]`) (8, matching zerv's `build-bin.yml`), each holding only the `zerv` binary, plus the main `zerv-version` package that lists them as `optionalDependencies` and holds the JS wrapper.
- The partial-release problem is worse on npm. If `zerv-version` is live before all 8 platform packages, `npm i` fails on the missing platforms. So upload has an order inside it: every platform package first, the main package last.
- One version from the git tag for PyPI, crates.io and npm, all from the same `cd.yml` run. If any npm package fails to upload, the npm channel fails as a whole and is not retried silently.
- Upload must be safe to re-run: an npm version that is already published counts as success, the same as PyPI's "File already exists".
- npm trusted publishing (OIDC, with provenance), so no npm token is stored. The upload job needs `id-token: write`.
- The upload step needs a configurable registry, so the same step can rehearse against a throwaway Verdaccio registry (no TestPyPI exists for npm) before the real upload. That is the npm counterpart of zerv's TestPyPI upload. Auth differs: Verdaccio takes a local user or token, while npmjs.com uses OIDC.
- What this asks of the design: does an npm publisher plug into the same `build`/`upload` steps as the PyPI one (build makes the 8 platform packages and the main package as artifacts, upload pushes them in order)? Or does it need its own publisher with a different step set? Answer this with open questions 3 and 4.

## Interim

bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"` so uv skips files uploaded in the last hour, which hides a dependency's partial release from CI. It does not protect users; only the upload-once change in the publishing repo does.
