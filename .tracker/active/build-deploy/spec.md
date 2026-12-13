# `build`, `deploy` and `bd` replace `publish`; deploy jobs upload by trusted publishing

Status: ready-for-agent

Grilled on 2026-12-12 from the backlog item `0-build-deploy-adoption.md`, which this spec absorbs. `test` was split out to `.tracker/backlog/stepped-test.md`. The decision to generate deploy jobs into the top-level workflows is ADR 0026.

## Problem Statement

`bake publish` cleans `dist/`, bumps the version, builds and uploads in one go. There is no way to build without uploading, or to upload what an earlier job built. zerv builds one wheel per Rust target in an 8-leg matrix and each leg uploads as soon as it finishes, so PyPI shows a release with only some platforms' wheels for minutes. For zerv 0.8.48, uv picked the new version in that window and failed on macOS, Windows and glibc Linux, and bakefile's own CI failed on the v0.0.97 release run for the same reason. Each registry's job also rebuilds: zerv builds all 8 wheels twice per release.

Every Library repo (bakefile, leetcode-py, zerv) keeps `PYPI_API_TOKEN`, `TEST_PYPI_API_TOKEN` and, for zerv, `CARGO_TOKEN` as GitHub secrets, and each developer's Mac caches tokens in the keyring, even on `bake -n publish`. PyPI's trusted publishing could replace all of them, but it does not work from a reusable workflow, and the managed `publish.yml` is one.

A missing token silently turns the upload into a registry dry run, and `bake -n` does not stop the token being cached. Library and Service projects also use different words and classes for the same idea: a Service builds and deploys, a Library publishes.

## Solution

- One vocabulary for every Deployable: `build`, `deploy`, `bd` (both) and `check-deploy`, all stepped commands. `publish` stays as a deprecated alias of `bd` until a Migration's expiry.
- A Library builds once per run and every Registry uploads the same files. zerv's matrix legs only build; one deploy job per Registry uploads everything together, so a release is never partial.
- Uploads use trusted publishing. bakelib generates the deploy jobs into `ci.yml` and `cd.yml` from one template, one job per Registry the project lists, and no repo hand-writes them. No Registry token is stored in GitHub or on a Mac.
- `bake -n` only prints. `bake deploy --dry-run` runs the Registry tool's own check without uploading.
- `check-deploy` checks that a release landed. For a Library that means the Registry has the version, with every file `dist/` holds.

## User Stories

1. As a Library maintainer, I want `bake build --version V` to build the files without uploading, so that CI can build in one job and upload in another.
2. As a Library maintainer, I want `bake deploy --registry R` to upload whatever is in `dist/`, so that several build legs can feed one upload.
3. As a Library maintainer, I want `bake deploy` on an empty `dist/` to fail with "Run 'bake build' first", so that I know which command I skipped.
4. As a Library maintainer, I want `bake bd --registry R --version V` to build and upload in one command, so that a local release stays one line.
5. As a Library maintainer with an existing `bake publish` in scripts, I want `publish` to keep working as an alias of `bd` with a deprecation warning, so that I can migrate on my own schedule.
6. As a zerv maintainer, I want each matrix leg to run `bake build --version V --target T`, so that the 8 wheels build in parallel.
7. As a zerv maintainer, I want one deploy job to upload all 8 wheels and the sdist after every leg finished, so that PyPI never shows a partial release.
8. As a user installing a Library during a release, I want the new version to appear with all its platform wheels at once, so that my install does not fail on a missing wheel.
9. As a Library maintainer, I want PyPI and TestPyPI to receive the same bytes from one build, so that TestPyPI tells me something true about the PyPI upload.
10. As a Library maintainer, I want the deploy jobs to upload by trusted publishing, so that no Registry token is stored in GitHub.
11. As a Library maintainer, I want `PYPI_API_TOKEN`, `TEST_PYPI_API_TOKEN` and `CARGO_TOKEN` gone when this lands, so that there is nothing to rotate or leak.
12. As a developer on a Mac, I want no publish token on my machine, so that a stolen laptop cannot publish.
13. As a developer, I want `bake deploy` outside CI with no token to fail at once with "No token: deploy runs from CI by trusted publishing, or pass --token.", so that I know why it stopped and what to do.
14. As a maintainer doing a rare one-off (a new crate's first upload), I want `--token` and `BAKE_PUBLISH_TOKEN` to still work, so that I can use a token I create and revoke right after.
15. As a developer, I want `bake -n deploy` to print the commands only, read no secret and write nothing to the vault, so that a Dry run has no side effects.
16. As a developer, I want `bake deploy --dry-run` to build and run `uv publish --dry-run` or `cargo publish --dry-run` without a token, so that I can check an upload without making one.
17. As a zerv maintainer, I want CI's crates check to be `bake deploy --registry crates --dry-run`, so that it no longer depends on an empty token meaning a dry run.
18. As a developer passing both `-n` and `--dry-run`, I want `-n` to win and only print, so that the stronger "do nothing" always holds.
19. As a Library maintainer, I want `deploy` to treat "File already exists" as success, so that a re-run of a half-failed release is safe.
20. As a Library maintainer, I want to list my deploy jobs in Python (`_get_deploy_jobs()`), so that adding TestPyPI or a release candidate is one line, not a hand-written job.
21. As a Library maintainer, I want the default to be one `cd` deploy to PyPI, so that a new Library gets today's behaviour with no code.
22. As bakefile's maintainer, I want the TestPyPI job on the `pre-release` label and the PyPI release-candidate job in `ci.yml` rendered from the same template, so that the hand-written jobs and the `shown = True` workaround go away.
23. As a Library maintainer, I want `deploy-pypi` and `deploy-test-pypi` to run in parallel, so that a flaky TestPyPI never delays a release.
24. As a Library maintainer, I want an `allow_fail` deploy job to show red but not fail the workflow, so that I see TestPyPI's trouble without it blocking anything.
25. As a Library maintainer, I want one pin per action across the generated deploy jobs, so that a pin bump is one edit.
26. As a Library maintainer, I want a workflow with deploy jobs to get exactly one `build` job, so that every deploy job in it shares one build.
27. As a Library maintainer, I want a managed `build.yml` that runs `bake build --version V` and uploads `dist/` as an artifact, so that I do not hand-write the build workflow.
28. As a zerv maintainer, I want to list my build legs in Python (`_get_build_targets()`), so that the managed `build.yml` runs my 8-leg matrix without detaching it.
29. As a Rust Library maintainer, I want `bake build --target T` to add the Rust target itself, so that the workflow needs no `rustup target add` step and a local build works the same way.
30. As a Rust Library maintainer, I want `RustSpace` to fill `build.yml`'s install hook with the toolchain fix and the cargo cache, so that my build workflow has no Rust text of its own.
31. As a maintainer of a Windows build leg, I want the managed setup-path to handle `.venv/Scripts`, so that `bake` is on the path on every OS.
32. As a Library maintainer, I want the managed `publish.yml` deleted on the next sync, so that no stale workflow lingers.
33. As a Library maintainer who edited `publish.yml`, I want sync to keep my edited copy as a hand file with a note, so that my changes are not lost silently.
34. As a Rust Library maintainer, I want `RustLibSpace`'s `deploy` to take `--version` and bump the version files around `cargo publish`, so that the crate uploads at the right version, since cargo packs from source.
35. As a zerv maintainer, I want zerv's crates upload to stay in its reusable workflow and switch to trusted publishing there, so that crates.io needs no template change.
36. As a Space author, I want `build`, `deploy` and `check-deploy` to be stepped commands with builders (`_get_build_steps` and so on), so that I add, replace or exclude steps by name.
37. As a zerv maintainer, I want to swap `uv-build` for `maturin-build` and add `sdist` and `libc-check` for the matching target by overriding `_get_build_steps`, so that I override no private method.
38. As a Space author, I want a builder to pass options it does not know on to `super()` and fail on a typo with Python's own error, so that options compose across Spaces.
39. As a Space author, I want each Space to validate its own `--registry` values and leave its steps out for values it does not own, so that the plan changes with the flag.
40. As a Service maintainer, I want `BaseDeployableSpace` with `build`, `deploy`, `bd` and `check-deploy` that take no version, so that an unversioned Service fits.
41. As a Service maintainer, I want `BaseVersionedDeployableSpace` with `build --version` and `bd --version` that resolves the version once, so that both members use the same version.
42. As a Service maintainer subclassing `BaseServiceUtils`, I want it renamed to `BaseDeployableSpace`, listed in the release note, so that bakelib carries no alias or Migration for it.
43. As a Service maintainer, I want `assert-deploy` renamed to `check-deploy`, listed in the release note, so that the name follows the check-X rule.
44. As a Deployable maintainer, I want `check-deploy` with no checks to print "No checks for this project." and pass, so that CI can call it unconditionally.
45. As a versioned Deployable maintainer, I want `check-deploy --version V`, defaulting to the version `build` resolves from git, so that I check the release I just made.
46. As a Library maintainer, I want `check-deploy --registry R --version V` to fail when the Registry does not have V, so that a release that did not land is caught.
47. As a Library maintainer, I want `check-deploy` to compare the Registry's files and sha256 against `dist/` when `dist/` is there, so that a missing or different file fails by name.
48. As a Library maintainer, I want a file on the Registry that is not in `dist/` to be a warning, so that an sdist from an earlier re-run does not fail the check.
49. As a Library maintainer, I want `check-deploy` without `dist/` to check the version only and say so, so that I know how much it checked.
50. As a crates.io maintainer, I want `check-deploy --registry crates` to check the version only, so that it does not pretend to compare a file cargo packs at upload time.
51. As the repo owner, I want a ticket listing the trusted publishers to register before each repo switches, so that I do the one-time manual setup in order.
52. As the repo owner, I want bakefile to switch first, then leetcode-py, then zerv, each after a real release succeeded, so that a mistake hits one repo.
53. As the repo owner, I want a final cleanup ticket (revoke tokens on each site, delete the GitHub secrets, delete the local keyring entries, turn on crates.io's "trusted publishing only" for zerv), so that nothing stored is left behind.
54. As a future reader of `cd.yml`, I want an ADR explaining why deploy jobs are generated in full instead of calling a reusable workflow, so that I do not "fix" it back.
55. As a zerv maintainer planning npm, I want `build`/`deploy` with phases and per-Space `--registry` values, so that the npm Space I build in `bakelib_next` fits without changes to bakelib.

## Implementation Decisions

### Vocabulary

- The glossary already holds the terms: Deployable (a Library or a Service), Library (deployed to a Registry), Service (runs in an Env), Registry (library registries only, not a Service's image registry), Test registry (TestPyPI, a local Verdaccio), and Dry run (`bake -n`, not `deploy --dry-run`).
- One verb for both kinds: `deploy`. "Publish" survives only in the deprecated alias.

### Classes

```text
BaseDeployableSpace          build, deploy, bd, check-deploy (no --version)
BaseVersionedDeployableSpace build --version, bd --version (resolved once), check-deploy --version, the version bump
└── BaseLibSpace             deploy --registry --token, check-deploy --registry
    ├── PythonLibSpace       registries test-pypi, pypi
    └── RustLibSpace         registry crates; deploy also takes --version
```

- The first two are siblings on a private base that declares the commands, so neither's builders have to take the other's arguments.

- No class has "Service" in its name. A Service project uses one of the first two directly.
- `BaseServiceUtils` is renamed to `BaseDeployableSpace` and `BaseVersionedServiceSpace` to `BaseVersionedDeployableSpace` as hard migrations: no alias, no Migration, the release note lists them.
- `publish` is a deprecated alias of `bd` with the same options, until a Migration's expiry.
- `assert-deploy` is renamed to `check-deploy` as a hard migration: no alias, no Migration, the release note lists it. New help: "Check that the deployment succeeded and is healthy".
- `destroy`, `clean` and single-step commands stay plain.

### The commands

- `bd` is only `build` and `deploy`: `Steps.join(self.build(...), self.deploy(...))`. No `check-deploy` in it, no `--verify`. A project wanting all three writes the join itself.
- `check-deploy` is its own stepped command (`_get_check_deploy_steps`); CI calls it by name. With no steps it prints "No checks for this project." and passes. On `BaseVersionedDeployableSpace` it takes `--version`; without it the version is resolved the way `build` resolves it.
- Naming: a check-X command holds X's checks and runs after X. Avoid assert, verify and validate.
- Tiers: bakelib's `build`, `deploy` and `check-deploy` declare none. A Space that adds tiers uses the same list and default on all three.
- `fail_fast` is on for `build`, `deploy` and `bd`, off for `check-deploy`. In a project's join, the joined command's setting decides.
- Where a check goes is a guideline: "the release landed" (rollout wait, running digest) is a late step of `deploy`; "the deployed thing works" is a step of `check-deploy`.

### Options and joins

- Options travel through the builders: a Space's builder ends in `**options` and passes them to `super()`; the base's builders take only what they know, so a typo fails with `unexpected keyword argument`.
- Signatures are never merged: the Space that owns an option writes the command when it is the only one, otherwise the combining class does. A Space that adds an option to `build` or `deploy` also overrides `bd` when the join should take it.
- `--registry` is one option name shared by the Library Spaces; each validates its own values and leaves its steps out for values it does not own.
- ty: `SteppedOptions` is closed (PEP 728), so a command taking a new option by name needs no ignore. The bakelib builders add only optional parameters over their parent's, so none carries an ignore. A builder that takes a new option by name over one that relays `**options: object`, as a project's maturin build does over `PythonLibSpace`, still carries `# ty: ignore[incompatible-method-override]`.
- A step or context name in two member commands is an error, even with the same function: name each after what it serves.
- Work that costs something twice guards itself on `self` and prints "already built in this run" the second time.
- One context over a whole join is written by hand in the joined command's body.
- A shared value is resolved once in the joined command's body when that needs no step; when it needs one (zerv's bump calls zerv), `bd` passes the unresolved `--version` to each member and the computed value lives on `self`.
- Parameters reach steps through the builder's arguments, never instance state. A value one step makes for a later one lives on `self`; a consumer run alone computes it when missing. Artifacts travel on disk or in a Registry.

### Versions

- A Library's `deploy` takes no `--version`: it uploads `dist/`, whose files carry the version. `bd --version` passes it to `build`.
- Exception: `RustLibSpace`'s `deploy` takes `--version` and bumps the version files around `cargo publish`, because cargo packs from source at upload time.
- A Library's `--version` stays optional, as `publish`'s is today.
- A Service's `deploy` without `--version` reads it off the built image's label (from the prototype); a simple Service may still release `latest`.

### Tokens, dry runs and uploads

- Without `-n` and without a token, `deploy` uploads by trusted publishing: `uv publish --trusted-publishing always` for PyPI and TestPyPI. Outside GitHub Actions it fails before the upload with "No token: deploy runs from CI by trusted publishing, or pass --token."
- `--token` and `BAKE_PUBLISH_TOKEN` stay for a one-off. The vault token cache (`publish-token-*`), `SecretUtils` on `BaseLibSpace` and the retry on an auth failure are removed.
- A missing token no longer means a registry dry run.
- `bake -n deploy` prints only: no secret read, no vault write, no upload, with or without `--token`.
- `bake deploy --dry-run` (long form only; `-n` is `--no-tiers` on stepped commands) builds as needed and runs the tool's own check: `uv publish --dry-run`, `cargo publish --dry-run`. It needs no token. With `-n` as well, `-n` wins.
- "File already exists" (and crates.io's "already exists") counts as success.

### Build steps and the Registry upload

- The `Publisher` classes' build half (`_build_for_publish`, `_pre_publish_setup`) becomes named steps of `_get_build_steps`: clean `dist/`, the version bump context, `uv-build`. zerv overrides `_get_build_steps(version, target, **options)` to swap `uv-build` for `maturin-build` and add `sdist` and `libc-check` only for the matching target.
- The upload half stays a small per-Registry class: the upload command, the "already exists" match, the auth failure match.
- `RustLibSpace`'s `build --target T` has a step that adds the Rust target. `RustSpace` is not a Deployable, so it gives the step through a helper, `_with_rust_target(steps, target)`, that a wheel Space's builder also calls.
- On an empty `dist/`, the upload step fails with "dist/ has no wheel. Run 'bake build' first." (from the prototype); every consumer of an earlier command's output fails naming that command.

### `check-deploy` for a Library

- One step, `registry-has-version`, asks the Registry for version V's files with their sha256 (PyPI and TestPyPI through the JSON API, crates.io through its API).
- With `dist/` present: a `dist/` file missing on the Registry fails naming it, a differing sha256 fails, a Registry file not in `dist/` warns.
- Without `dist/`: the version only, with a line saying so. crates.io is always version only.

### Generated CI

- `_get_deploy_jobs() -> list[DeployJob]`, with `DeployJob(workflow, registry, allow_fail=False, when=None)`. `workflow` is `ci` or `cd`; `when` is a small fixed set of conditions (the `pre-release` label, a release candidate), not free YAML. The default is one `cd` job to `pypi`. bakefile's own list:

```python
def _get_deploy_jobs(self) -> list[DeployJob]:
    return [
        DeployJob("cd", "pypi"),
        DeployJob("cd", "test-pypi", allow_fail=True),
        DeployJob("ci", "test-pypi", allow_fail=True, when="pre-release-label"),
        DeployJob("ci", "pypi", when="release-candidate"),
    ]
```

- One zerv flow job template, `deploy`, renders `deploy-{registry}` per `DeployJob` into the "Deployment without environment" section of its workflow, beside one `build` job that every deploy job in that workflow needs. The `publish-pypi` job of the Python Library flow is replaced.
- A deploy job: `id-token: write`, checkout, mise, install dependencies, setup-path, download the `dist-*` artifacts merged into `dist/`, then `bake deploy --registry R`. `allow_fail` becomes job-level `continue-on-error: true`.
- Deploy jobs in one workflow run in parallel after `build`; PyPI does not wait for TestPyPI.
- The rendered deploy jobs share one editable pin block per action, not one per job.
- The managed `build.yml` replaces the managed `publish.yml`, keeping its `install` template hook and editable blocks. It takes a `targets` input from `_get_build_targets() -> list[BuildTarget]` with `BuildTarget(os, target)`, rendered as a JSON matrix; the default is one leg on `ubuntu-latest` with no target. Each leg runs `bake build --version V` (plus `--target T` when set) and uploads `dist-<target>` or `dist-default`. Its setup-path handles Windows.
- `RustSpace` fills `build.yml`'s `install` hook with the Windows rustup fix and the cargo cache.
- `publish.yml` is no longer produced, so the next sync deletes it, or keeps an edited copy as a hand file with a note. The release note lists it as a hard migration.
- zerv's crates upload stays in its reusable `publish-crates.yml`, switched to `rust-lang/crates-io-auth-action`, because crates.io reads only the top-level workflow from the OIDC token.

### Rollout

- Order: bakefile, then leetcode-py, then zerv. Each repo's first trusted-publishing release succeeds before the next moves.
- Before each switch, a `ready-for-human` ticket: register trusted publishers (PyPI and TestPyPI for `ci.yml` and `cd.yml`; for zerv also crates.io for `cd.yml`).
- The last ticket, `ready-for-human`: revoke the PyPI, TestPyPI and crates.io tokens; delete the three GitHub secrets from each repo; delete the local `publish-token-*` keyring entries; turn on crates.io's "trusted publishing only" for zerv. The agent writes the checklist.
- Downstream repos whose CI calls `bake assert-deploy` or `bake publish` fix their workflows in their own trackers.

## Testing Decisions

- A good test drives a command or a render the way a user does and asserts what the user sees: the commands bake would run, the plan, the exit code and the messages, or the rendered file. It does not assert on private methods or step internals.
- **Seam 1, the Space's commands through the CLI, subprocess mocked.** A test bakebook made from the Space under test runs `build`, `deploy`, `bd`, `check-deploy` and `publish` with `--registry`, `--version`, `--target`, `--token`, `--dry-run`, `-n` and `--plan`. Covers the class tree, version handling (including Rust's `deploy --version`), trusted publishing versus `--token`, the "No token" failure outside CI, `--dry-run` versus `-n`, the empty-`dist/` failure, "already exists" as success, the aliases and their warnings, `check-deploy` with no checks, and zerv-shaped step overrides. Prior art: the stepped `setup-dev` and `update` tests, the Python Library and publisher tests.
- **Seam 2, the rendered workflow files.** Render `ci.yml`, `cd.yml` and `build.yml` from `_get_deploy_jobs()` and `_get_build_targets()` and compare with expected files: default and bakefile-shaped deploy lists, `when` conditions, `continue-on-error`, one shared pin per action, the single `build` job, the one-leg and 8-leg matrix, `RustSpace`'s install hook, and `publish.yml` no longer produced. Prior art: the zerv flow tests with their expected files.
- **Seam 3, the Registry lookup (new).** `registry-has-version` gets V's file list through one lookup that tests replace with a fake, so the comparison (missing file, sha256 mismatch, extra file warning, no `dist/`, crates version only) runs without network access.
- No new integration tests: nothing changes how bake finds, loads or runs a `bakefile.py`.

## Out of Scope

- `test` as a stepped command: `.tracker/backlog/stepped-test.md`.
- The npm Space, its tarball build, its upload order and the Verdaccio Test registry: built in zerv's `bakelib_next` first and ported later (zerv `.tracker/backlog/npm-publish.md`). This spec only provides the phases and per-Space `--registry` values it needs.
- Merging zerv's `build-bin.yml` into the shared build matrix: zerv's call.
- crates.io in the generated deploy template.
- Moving `ZERV_SANDBOX_REPO_TOKEN`: it stays a GitHub secret (OIDC cannot mint a token for another repo); its rotation is the private dotfiles' secret rotation work.
- Locks, concurrency and fan-out over Envs: they stay in CI.

## Further Notes

- Until this lands, CI keeps the GitHub secrets and nothing moves to Bitwarden; the developer no longer wants local publish tokens at all.
- bakefile's tests set `UV_EXCLUDE_NEWER="1 hour"`, which hides a dependency's partial release from CI only; the upload-once change is what protects users.
- crates.io trusted publishing was checked on 2026-12-12: it reads only the `workflow_ref` claim, the first publish must be manual (zerv's was), and the GitHub environment is optional. The "trusted publishing only" switch was seen in crates.io's code; its settings page is not checked.
- What the prototype on the deleted branch `prototype/stepped-commands` showed (a per-target Library, a container Service that is also a Library, infrastructure with a saved plan) is recorded in git history of the absorbed backlog item, and its decisions are above.
- The surveyed private Service repos run `bake build`, `bake deploy`, `bake assert-deploy` as three CI lines per Service and Env; their names stay out of this repo.
