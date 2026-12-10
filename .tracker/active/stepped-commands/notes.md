# Notes: the seeds this map grew from

Moved here on 2026-12-08 from two backlog notes, `stepped-command-decorator.md` and `stepped-publish.md`, which were then deleted. The text is theirs, kept as the starting point; the map's decisions and tickets overrule it where they differ.

## The decorator

Raised on 2026-12-05 during the 0.0.95 beta.

### Problem

A stepped command today copies ten options (`fast`, `slow`, `tier`, `all_tiers`, `include`, `exclude`, `plan`, `fail_fast`, `concurrency`, `verbose`) into its signature and passes each one on to `run_stepped`. `lint`, `setup-dev` and `update` each repeat the block, and only the `fail_fast` default differs. A user's own stepped command (the `ship` example in the stepped commands docs) carries the same ten parameters, which is the learning-curve cost a task-runner comparison flagged for repos that only want one custom command.

### Proposal

A decorator next to `@command` that adds the shared options and calls `run_stepped`. The decorated method returns `Steps` and delegates to an overridable `_get_<name>_steps`:

```python
class MyBakebook(PythonLibSpace):
    @stepped_command(help="Cut a release", fail_fast=True)
    def release(self, version: params.PublishVersionOption = None) -> Steps[Step]:
        return self._get_release_steps(version)

    def _get_release_steps(self, version: str | None) -> Steps[Step]:
        return Steps(
            {
                "build": Step(partial(self._build, version), tier="fast"),
                "smoke-test": Step(self._smoke_test, tier="slow", after="build"),
                "publish": Step(partial(self._publish, version), tier="slow", after="smoke-test"),
            },
            tiers=("fast", "slow"),
            default_tier="slow",
        )


class Child(MyBakebook):
    def _get_release_steps(self, version: str | None) -> Steps[Step]:
        return (
            super()
            ._get_release_steps(version)
            .add({"notify": Step(self._notify, tier="slow", after="publish")})
        )
```

- The wrapper sets `__signature__` to the method's own parameters plus the shared ones, so typer shows both and the help matches today's.
- Per-command defaults (`fail_fast=`) are decorator arguments.
- The decorated method builds steps only and runs nothing: `--plan` calls it.
- The `params` options stay exported, so a hand-written stepped command keeps working.

### Why the builder stays a separate method

Building steps inline in the decorated method breaks inheritance:

- `super().release(version)` in a child calls the parent's wrapper, which runs the parent's steps and returns `None` instead of the `Steps` to extend.
- A child override without the decorator still registers as a command (bake finds command metadata up the MRO) but has no stepped options and runs nothing; with it, the child repeats `help=` and `fail_fast=`.

Inline steps are fine only in a final class nobody inherits from.

### Open questions

1. Name: `@stepped_command` or `@command(stepped=True)`. Leaning to a separate decorator, since the method returns `Steps` instead of doing the work.
2. Move `lint`, `setup-dev` and `update` onto it in the same change. `setup-dev` and `update` do work around the run (the stepped-command announcement, the platform filter, `then=`), so the decorator needs `before=`/`then=` hooks or those two keep calling `run_stepped` by hand.
3. Guard: fail at bakebook load when a child overrides a stepped command without the decorator, naming the `_get_<name>_steps` seam to override instead.
4. Check that a plain `Steps` with no tiers or checkpoints needs nothing beyond names and functions, so the simplest command stays short.
5. Docs: the bakebook README and the stepped commands page get the decorator form as the main example.

### Related ideas from the task-runner comparison (2026-12-05)

None of these is decided.

- **`--plan` hint for batch splits.** A non-parallel step inside a checkpoint splits its parallel batch, and bake says nothing (the docs say so). A `--plan` line such as "`gen-docs` splits `check` into 2 batches" would be cheap and teach the model.
- **`bake --explain <cmd>`.** Show which Spaces contribute a command, its steps and its overrides, in MRO order. With several mixed Spaces nothing shows today who added or changed what; `--plan` covers steps only.
- **Say what stepped commands are not.** No up-to-date checks or caching (make mtimes, go-task `sources`/`generates`, turbo and nx hashing): every selected step runs. They are lifecycle orchestration, not a build system; the docs could say so outright.
- **Shared state between parallel steps.** Steps pass no values, so shared state lives on `self`; two parallel steps touching `self` can race. Worth a docs line at least.

The MetaBakebook, `bake foreach` and positioning ideas from the same comparison are in `.tracker/backlog/task-runner-comparison-ideas.md`.

## Adoption: publish as build and deploy

Raised on 2026-12-06 after zerv 0.8.48 went out as a partial release. This is the seed of the second spec; the map's last ticket turns it into `.tracker/backlog/build-deploy-adoption.md`.

### Problem

- `bake publish` (`LibSpace.publish`) always runs clean `dist/`, version bump, build and upload in one go. There is no way to build without uploading, or to upload what an earlier job built.
- zerv builds one wheel per Rust target in an 8-leg matrix, and each leg runs its own `bake publish --target <t>`. Each leg uploads as soon as it finishes, so PyPI shows the release with only some platforms' wheels for several minutes. For 0.8.48 the musllinux wheels came first (about 08:41) and the rest by 08:47. In that window uv picks the new version and fails on macOS, Windows and glibc Linux, because it does not fall back to an older version that has a wheel. bakefile's own CI failed for this reason on the v0.0.97 release run, and any user installing `bakefile[lib]` then would have hit the same error.
- The standard fix is to build in parallel and upload once: the matrix legs build and upload `dist/` as workflow artifacts, then one job downloads them all and uploads them together. Today that job cannot use `bake publish`, since it would wipe the prebuilt `dist/` and build again.

### Idea

Make publish a stepped command with steps such as `clean`, `build`, `upload` (and a `deploy` step for spaces that deploy), so a CI job selects only the steps it needs:

- matrix leg: `bake publish --include build --version <v> --target <t>`
- single upload job: `bake publish --include upload`

The version bump belongs to the build step only. Upload keeps today's handling of "File already exists" as success, so re-running a failed upload stays safe.

The map has since decided the names: `build`, `deploy` and `bd`, with `publish` a deprecated alias.

### Open questions

1. Steps via the `@stepped_command` decorator, or `run_stepped` by hand if the decorator is not ready.
2. Does deploy (for services, not libraries) share this command, or get its own stepped command with the same build step?
3. Can the managed `publish.yml` offer the matrix-then-upload shape, or does it stay single-job with the split left to repos like zerv?
4. zerv's custom `PyPIPublisher` (maturin build per target, sdist on one leg) must map onto the build step without overriding private methods.

### Use case: zerv on npm (blocked on this)

zerv plans to ship its CLI and a JS/TS API on npm as `zerv-version`, and that work waits for this change. Tracked in zerv's `.tracker/backlog/npm-publish.md`. The package itself is built in zerv's `.tracker/npm-and-library-api/` spec.

- Layout follows esbuild and biome: one scoped package per Rust target (`@wisl/zerv-<platform>-<arch>[-<libc>]`) (8, matching zerv's `build-bin.yml`), each holding only the `zerv` binary, plus the main `zerv-version` package that lists them as `optionalDependencies` and holds the JS wrapper.
- The partial-release problem is worse on npm. If `zerv-version` is live before all 8 platform packages, `npm i` fails on the missing platforms. So upload has an order inside it: every platform package first, the main package last.
- One version from the git tag for PyPI, crates.io and npm, all from the same `cd.yml` run. If any npm package fails to upload, the npm channel fails as a whole and is not retried silently.
- Upload must be safe to re-run: an npm version that is already published counts as success, the same as PyPI's "File already exists".
- npm trusted publishing (OIDC, with provenance), so no npm token is stored. The upload job needs `id-token: write`.
- The upload step needs a configurable registry, so the same step can rehearse against a throwaway Verdaccio registry (no TestPyPI exists for npm) before the real upload. That is the npm counterpart of zerv's TestPyPI upload. Auth differs: Verdaccio takes a local user or token, while npmjs.com uses OIDC.
- What this asks of the design: does an npm publisher plug into the same `build`/`upload` steps as the PyPI one (build makes the 8 platform packages and the main package as artifacts, upload pushes them in order)? Or does it need its own publisher with a different step set? Answer this with open questions 3 and 4.

### Interim

bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"` so uv skips files uploaded in the last hour, which hides a dependency's partial release from CI. It does not protect users; only the upload-once change in the publishing repo does.
