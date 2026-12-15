# NodeLibSpace: publish a Library to npm from bakelib

Status: ready-for-agent

Ports zerv's `bakelib_next` staging package (about 700 lines: `NodeLibSpace`, `NpmPublisher`, the Verdaccio Test registry and an npm branch of the registry lookup) into bakelib. Zerv built it to mirror bakelib's layout so the port is close to a copy, and its own spec said to port it after the first real npm release. That condition is met: every item of zerv's "bakelib_next to port" checklist is ticked and zerv has shipped real npm releases. Decisions here were settled in a grilling session on 2026-12-15.

## Problem Statement

A project that ships a Library to npm with bakelib has no Space for it. bakelib deploys to PyPI, TestPyPI, crates.io and GitHub releases, but npm publishing lives only in zerv's `bakelib_next`, outside bakefile's lint, type checks and tests, and built on bakelib's private helpers, so each bakefile bump can break it. Any other repo that wants npm publishing has to copy zerv's code.

## Solution

bakelib gains `NodeLibSpace`, a `BaseLibSpace` for npm. A downstream Space names its packages per Publish phase and packs them, and bakelib does the rest:

- `bake deploy --registry npm` uploads every Publish phase in order by trusted publishing, skipping what npm already has, and waits until npm serves a phase before the next.
- `bake deploy --registry local-npm` runs a Rehearsal on a throwaway Verdaccio container: start it, publish, then install from it and run the package; the container is removed even after a failed step.
- `bake check-deploy --registry npm` confirms every package is on npm at the version, polling through npm's publish lag.
- Generated CI and CD deploy jobs work for both registries; the npm upload is a reusable workflow so CI and CD share one upload job; npm trusted publishing checks the calling workflow, so each caller needs its own trusted-publisher entry.

Zerv then bumps bakefile, imports `NodeLibSpace` from bakelib and deletes `bakelib_next`.

## User Stories

1. As a Library maintainer, I want a `NodeLibSpace` in bakelib, so that I can publish to npm without copying zerv's code.
2. As a Library maintainer, I want to declare my packages as Publish phases, so that dependents are published only after what they depend on.
3. As a Library maintainer, I want `bake deploy --registry npm` to skip packages npm already has, so that a re-run after a partial failure finishes the release instead of failing.
4. As a Library maintainer, I want each Publish phase to wait until npm serves every package of the phase before, so that the next phase never points at a version users cannot install yet.
5. As a Library maintainer, I want a phase that npm never serves within the wait budget to fail before the next phase, so that a broken release stops early with a clear message.
6. As a Library maintainer, I want a publish that npm refuses for a version it then serves to count as a skip, so that a re-run racing npm's lag does not fail.
7. As a Library maintainer, I want a failed `npm view` lookup to fail the upload, not read as absent, so that a network error never triggers a duplicate publish.
8. As a Library maintainer, I want a prerelease version published under the `pre-release` dist-tag and a release under `latest`, so that users installing by default never get a prerelease.
9. As a Library maintainer, I want a `latest` publish refused on a pull request run, so that a PR can never move what users install by default.
10. As a Library maintainer, I want a version with `+` build metadata refused before packing, so that two builds never collide on one npm version.
11. As a Library maintainer, I want an npm CLI older than 11.5.1 refused before packing, also in a dry run, so that trusted publishing never fails halfway through.
12. As a Library maintainer, I want a real npm upload outside GitHub Actions refused with a hint to pass `--dry-run`, so that I learn why it cannot work locally.
13. As a Library maintainer, I want `bake deploy --registry npm --dry-run` to print every publish in phase order and upload nothing, so that I can review a release.
14. As a Library maintainer, I want `bake deploy --registry local-npm` to run a Rehearsal on a throwaway Verdaccio, so that packaging breaks show in CI before the real upload.
15. As a Library maintainer, I want the Rehearsal to install from the Test registry and run my package through a hook I implement, so that it proves the package works once installed.
16. As a Library maintainer, I want the Verdaccio container removed after a failed step, so that a CI runner or my machine is never left with a stray container.
17. As a Library maintainer, I want `deploy --registry local-npm --dry-run` to start no container and print the publishes, so that a dry run stays side-effect free.
18. As a Library maintainer, I want a pull request to rehearse a `latest` publish on Verdaccio, so that the release path is tested before it reaches the default branch.
19. As a Library maintainer, I want `bake check-deploy --registry npm` to report each package `Present`, `Missing` or `Lookup failed`, so that I see exactly what is wrong.
20. As a Library maintainer, I want check-deploy to poll what is missing or failed every 10 s for up to 600 s, so that npm's publish lag does not fail a good release.
21. As a Library maintainer, I want check-deploy to name packages without packing anything, so that it runs without the build artifacts.
22. As a Library maintainer, I want check-deploy to look up the semver version npm publishes, so that it never checks a PEP 440 version.
23. As a Library maintainer, I want generated CI and CD deploy jobs for `npm` and `local-npm`, so that I declare them like any other Registry.
24. As a Library maintainer, I want the npm upload generated as a reusable workflow with `id-token: write`, so that CI and CD share one upload job, with one trusted-publisher entry per calling workflow.
25. As a Library maintainer, I want the deploy jobs to download the per-target build artifacts, so that platform packages get their binaries.
26. As a Library maintainer, I want `bake -n deploy --registry local-npm` to list the Rehearsal steps in order and run nothing, so that I can see the plan.
27. As zerv's maintainer, I want to keep zerv's publisher self-test (a partial upload, then a full one, then a second full one that must skip everything) by extending bakelib's local-npm steps, so that zerv still proves idempotency without every downstream repo paying for it.
28. As zerv's maintainer, I want zerv to import `NodeLibSpace` from bakelib and delete `bakelib_next`, so that zerv carries no generic code.
29. As a bakefile developer, I want the ported code to pass bakefile's lint, including complexipy, and carry no docstrings, so that it meets this repo's standards.
30. As a bakefile developer, I want the npm lookup to be a branch of `lookup_release`, so that every Registry lookup lives in one place.
31. As a bakefile developer, I want the GitHub event name read through `bake_settings`, so that no Space reads the environment directly.

## Implementation Decisions

- **Placement.** `NodeLibSpace`, `NpmPublisher` and the Verdaccio helper go under bakelib's `spaces/node` package, mirroring zerv's `bakelib_next` paths. `NodeLibSpace` subclasses `BaseLibSpace`, and a downstream Space combines it with `BunSpace` or `NodeSpace`, as zerv's `NpmMixin(BunSpace, NodeLibSpace)` does. Export it from `bakelib` beside the other Spaces.
- **Registries.** `npm` and `local-npm` are the two registries `NpmPublisher` accepts. `NodeLibSpace` adds them to `get_publish_registries`, `get_publisher` and `_get_registry_jobs`.
- **Registry jobs.** `local-npm`: no extra permissions, `dist="by-target"`. `npm`: `id-token: write`, `dist="by-target"`, `reusable=True`. bakelib's `RegistryJob` and the deploy-job generator already support all three; no generator change is expected.
- **Downstream hooks.** Three methods a subclass implements, each failing through `_method_not_available` by default:
    - `_npm_packages()`: the package names per Publish phase, without packing.
    - `_npm_publish_phases(version)`: packs and returns the tarballs per Publish phase.
    - `_npm_rehearse(registry_url, version)`: installs from the Test registry and runs the package.
- **Deploy steps.** `npm`: `npm-version-check`, `npm-cli-check`, `npm-pack`, `npm-publish`. `local-npm` (not a dry run): the same first three, then `verdaccio-start`, `npm-publish`, `npm-rehearse`, inside a `verdaccio` context that removes the container at exit. A `local-npm` dry run starts no container and prints the publishes like npm's.
- **Scope: the publisher self-test stays in zerv.** bakelib does not port `npm-publish-partial` (3 uploads) or `npm-publish-again` (must skip everything). `Step` orders only by `after`, so a subclass cannot slot a step before bakelib's `npm-publish`. Give the local-npm steps the smallest seam that lets zerv add a step between `verdaccio-start` and `npm-publish` and one after `npm-publish`, for example building them in one overridable method. Pick the seam during implementation.
- **`NpmPublisher` is ported as is.** It subclasses `Publisher` but uses its own `publish_phases` (skip-if-present, wait until served) instead of `Publisher.upload`. `_upload_command` is effectively a stub and `_is_already_exists_error` always returns false. The `Publisher` ABC does not fit phased publishing; redesign it only when a second phased Registry appears.
- **Version rules.** `NpmPublisher.version_format` is `semver` and `needs_version` is true. The dist-tag is `pre-release` when the version has a prerelease part, else `latest`; it stays hard-coded. A version with `+` is refused. A `latest` version is refused for `npm` when the GitHub event is `pull_request`; `local-npm` is exempt.
- **GitHub event name.** Read it through `bake_settings`, not from the environment directly, as `bake_settings.github_actions` already is.
- **Lookup.** npm becomes a branch of `lookup_release`, querying `https://registry.npmjs.org/<package>/<version>` with a scoped name's `@` kept and its `/` encoded. It returns a release with no file hashes, as crates does.
- **Timing constants.** Poll every 10 s for at most 600 s, both for the phase wait and for check-deploy, since npm serves a new version minutes after it accepts the upload.
- **Verdaccio.** The image is pinned by digest, with no uplinks, anonymous publish, a free localhost port and a temp npmrc. Renovate keeps the digest current like other pins.
- **Standards.** Strip the docstrings, and the code must pass `bake lint` including complexipy. Replace the private imports zerv used (`_get_json`, `mark_step`) with whatever bakelib's own modules use.
- **Glossary.** Rehearsal and Publish phase are now terms in bakefile's glossary; use them in code names, help text and docs.
- **Docs.** Document `NodeLibSpace` in the site docs next to the other Library Spaces: the three hooks, the two registries, trusted-publisher setup and the dist-tag rule.
- **Zerv follow-up** (zerv's repo, after a bakefile release): bump bakefile, import `NodeLibSpace` from bakelib in its npm mixin, keep its self-test steps through the new seam, and delete `bakelib_next` with its ruff `known_first_party`/`extend_exclude` and `.gitignore` entries.

## Testing Decisions

- Test through one seam: the Space's commands (`deploy`, `check-deploy`, `-n` plans) on a test Space that implements the three hooks with small fake tarballs. Fake `npm` at `ctx.run` and the lookup at `lookup_release`. Assert on what is published, skipped, refused, printed and in what order, never on private helpers.
- Port zerv's `tests/unit/scripts/mixins/test_npm_publish.py` (`TestLocalNpmDeploy`, `TestNpmDeploy`, `TestNpmCheckDeploy`, about 35 tests), with zerv's packaging (platform packages, wheel binaries) replaced by the test Space. Drop the tests for the partial and publish-again steps, which stay in zerv; keep a unit test that a second full publish skips everything, since that is the idempotency guarantee.
- Prior art: `tests/unit/bakelib/spaces/lib/` (`FakeRegistry` in `conftest.py`, `test_check_deploy.py`, `test_lib.py`) for the registry fake and check-deploy polling; `tests/unit/bakelib/spaces/node/` for Node Spaces.
- Generated workflows: add `npm` and `local-npm` deploy jobs to the deploy-job snapshot tests under `tests/unit/bakelib/spaces/github_actions`, covering the reusable npm workflow and `id-token: write`.
- No test starts a real Docker container or reaches npm; the Verdaccio helper is faked at `ctx.run`. A real Rehearsal is verified by zerv's CI after the follow-up.

## Out of Scope

- Redesigning the `Publisher` ABC for phased publishing.
- A configurable dist-tag.
- Porting zerv's publisher self-test steps (`npm-publish-partial`, `npm-publish-again`).
- A Verdaccio service container in generated deploy jobs: the deploy step runs the container itself, so one command works locally and in CI.
- The zerv follow-up itself: it is zerv's change, done after a bakefile release.
- Package managers other than npm for publishing (`bun publish`, `pnpm publish`).

## Further Notes

- Source: `wislertt/zerv` `bakelib_next/` and its archived spec `.tracker/archive/npm-publish/spec.md`, section "bakelib_next to port", which lists each behaviour and the ticket that added it.
- Zerv pins `bakefile==0.0.113`; the port must keep working with zerv's current Space composition (`WheelMixin`, `NpmMixin`).
- **Zerv check (ticket 06).** A copy of zerv at `bc9152f`, with bakefile pointed at this branch by a `[tool.uv.sources]` path, passed its 81 mixin tests (40 in `test_npm_publish.py`) with `bakelib_next` deleted, and `bake mc sync` left `deploy-npm.yml` unchanged. The zerv follow-up needs, besides the bump and the `bakelib_next` removal above:
    - `scripts/mixins/npm.py`: import `NodeLibSpace` from `bakelib` and `Rehearsal` from `bakelib.spaces.node`; override `_add_rehearsal_steps` to add `npm-publish-partial` (after `verdaccio-start`) and `npm-publish-again` (after `npm-publish`), then `steps.extend("npm-publish", after="npm-publish-partial")` and `steps.extend("npm-rehearse", after="npm-publish-again")`. bakelib's `publish_phases` has no `limit`, so the partial step passes `[phase[:3] for phase in rehearsal.phases[:1]]`; slicing, not `phases[0]`, since `bake -n` packs nothing and `rehearsal.phases` is empty.
    - `tests/unit/scripts/mixins/test_npm_publish.py`: import `NPM_REGISTRY` from `bakelib.spaces.lib.registry` and `PULL_REQUEST_EVENT` from `bakelib.spaces.node.npm`; set `bake_settings.github_event_name` instead of the `GITHUB_EVENT_NAME` env var; patch `_sleep` in `bakelib.spaces.lib.registry` (every registry and npm retry waits through it) and `bakelib.spaces.node.verdaccio` instead of `time.sleep`, since bakelib binds `time.sleep` at import; check-deploy's retry line now starts `Not on npm yet: `, not `Retrying `.
    - `pyproject.toml`: drop `bakelib_next` from deptry's `known_first_party` and `extend_exclude`; `.gitignore`'s `repo` block drops `!bakelib_next/spaces/lib/`.
    - With this branch, `bake mc sync` also adds `beta/` to `branch_prefixes` of ci's `check-pre-release`, from the beta pre-release branches spec.
- **Trusted publisher entries.** Settled 2026-12-15 (user story 24 corrected): npm checks the calling workflow, so each package needs an entry per caller (`cd.yml`, and `ci.yml` when ci deploys to npm), as zerv's own setup has. The reusable workflow shares the upload, not the entry; the site docs say so.
