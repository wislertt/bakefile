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

## Interim

bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"` so uv skips files uploaded in the last hour, which hides a dependency's partial release from CI. It does not protect users; only the upload-once change in the publishing repo does.
