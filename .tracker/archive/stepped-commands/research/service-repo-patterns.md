# Patterns from service repos

Surveyed on 2026-12-08 for the [stepped commands map](../map.md), from eight private repos that build on bakelib through a private Space layer (container images, a managed container platform, a Helm-deployed platform, Terraform and Terragrunt). Repo names, paths and line numbers are kept out of this public repo; the developer's private notes hold them.

None of these repos hand-writes `run_stepped`, `Steps` or `Step`. Their overrides are all on `_get_lint_steps`, `_get_setup_dev_steps` and `_get_update_steps`.

## The shapes

**A versioned container service**

- `build --version` is image build, then image push. Both are also commands of their own. In CI the build already pushes, so the push part does nothing there.
- `deploy --version` is one release command, under cloud impersonation.
- `bd --version` resolves the version once (a git-derived version when none is given) and passes the same value to `build` and `deploy`. A test pins this down.
- `assert-deploy` runs the end-to-end tests.
- The private layer adds `--version` itself on top of `BaseServiceUtils`. Nobody uses `BaseVersionedServiceSpace`.
- The image build runs inside the version bump (the version is written into `pyproject.toml`, then restored). Setting the version also sets the image tag in memory.
- Without `--version`, `build` computes a version while `deploy` uses the `latest` tag: the two disagree.

**A Helm-deployed platform that is also a library**

- `deploy` is thirteen parts in one method body: read the version off the built image when none is given ("the built image is the version authority"), publish the wheel (locally yes, in CI no, behind a `--publish/--no-publish` flag), check a credential, get cluster credentials, update chart dependencies, render a values file, resolve the image digest, upgrade the release pinned to that digest, wait for rollouts in parallel, assert the running digest, sync a folder of jobs, print a warning.
- Impersonation and the version context wrap parts four to twelve, and restore in a `finally`.
- Values flow between parts: the digest to the upgrade and to the assert, the values file path to the upgrade, the sync's result to the final warning.
- The build writes the version into the image as a label, and a later `deploy` in another process reads it back.
- The last part also exists as a command of its own, for the development loop.
- `destroy` uninstalls, with a `--purge` flag, and asks nothing.

**Infrastructure with a saved plan**

- `build` is clean, init, plan. `deploy` is apply. `init`, `plan`, `show`, `validate`, `apply` and `unlock` are each a command too.
- `plan` writes a plan file that `show`, `validate` and `apply` read. A missing file fails with a line that names the command to run first.
- `validate` is itself four parts, with a hook for a child to add a fifth.
- The multi-module variant runs everything with a parallelism cap, and its `apply` reads its own output for markers that need a human.

## How CI calls them

- Services: `bake build`, `bake deploy`, `bake assert-deploy` as three lines of one job, per service and per Env, in a matrix. `bd` is never called in CI.
- Infrastructure: never `build` or `deploy`. The workflow runs `init`, `plan`, `validate`, `show` as separate steps, then `apply` only when a lock was won. `validate` and `show` sit between what `build` and `deploy` do, and `clean` is left out.
- Libraries: one `bake publish --registry R --version V` job per registry (up to four), each rebuilding.
- No bake job passes an artifact to another job. What connects them is the registry (an image by tag) or the saved plan uploaded as a workflow artifact.
- Locks are outside bake: a per-Env lock job before, an unlock job that always runs after, and a workflow concurrency queue.

## What the design must serve

- **Composition**: `bd` from `build` and `deploy` with one shared, resolved value. `build` from smaller commands. A `deploy` that calls `publish`. `assert-deploy` that is another command's work.
- **The parts are wanted alone**: CI calls them one by one, the development loop wants the last part of a long deploy, and one flag exists only to skip a part.
- **Fan-out** over Envs and services lives in CI matrices, not in bake. The one in-bake fan-out (a root command running `bd` per child and Env, in order) was removed.
- **A context across parts**: impersonation and the version bump, both restored in a `finally`. The version bump edits `pyproject.toml`, so two bumping parts must not overlap.
- **Values across parts**: version to image tag, image digest, a rendered file's path, a plan file, one part's result used in the final message.
- **Parts that depend on where they run**: skipped in CI, only in CI, only when no version was given.
- **Destructive parts**: apply, destroy, a forced sync. No prompt exists anywhere; safety comes from the saved plan, CI environments, labels and locks. The only interactive step is a login in setup-dev.
- **A dry run** is checked inside helpers, part by part.
