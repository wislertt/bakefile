# Deploy jobs for every Registry, not only PyPI

Status: ready-for-agent

Written on 2026-12-13 from a review of zerv's `bakelib_next` package, which generates every zerv deploy job with a per-Registry table on top of bakelib's private deploy-job code. This spec moves that design into bakelib, with three changes to it. It extends ADR 0026 (generated deploy jobs in the top-level workflow) and does not contradict it: crates still uploads from a reusable workflow, which bakelib now writes instead of the repo.

## Problem Statement

bakelib generates a Library's deploy jobs into `ci.yml` and `cd.yml` from `_get_deploy_jobs()`, but the template assumes every Registry works like PyPI:

- every deploy job downloads the merged `dist/`;
- every deploy job is granted `id-token: write` and nothing else;
- `bake deploy` gets no `--version`;
- no job has an auth step or a token;
- crates is rejected outright, so a RustLibSpace user must write the crates job by hand in a section's block;
- deploys in one workflow cannot be ordered, and none can be a dry run;
- the `build` job only exists in a workflow that deploys.

zerv deploys to TestPyPI, PyPI, crates.io and a GitHub release, so none of this fits it. It worked around this with `bakelib_next`: its own `DeployJob` (with a `ty: ignore` on `_get_deploy_jobs()`), its own Space, and imports of bakelib's private modules (`_deploy_jobs`, `_job_text`, `_sections_of`). Any bakefile release can break it, and every other Rust Library would have to copy it.

## Solution

- Each Space that brings a Registry also brings how that Registry's deploy job looks: what it downloads, which token permissions it needs, whether `bake deploy` gets a version, any auth step and token, and whether the upload runs inline or in its own reusable workflow. PythonLibSpace brings pypi and test-pypi; RustLibSpace brings crates.
- A deploy job can run after other deploys in the same workflow, and can be a dry run.
- A project can ask for the `build` job on every ci run, even with no deploy job in it.
- zerv drops `bakelib_next`'s deploy-job generator and its `ZervFlowGitHubActionsSpace`, and lists its deploys with bakelib's own `DeployJob`.

## User Stories

1. As a Rust Library maintainer, I want `DeployJob("cd", "crates")` to render a working crates deploy, so that I write no crates job by hand.
2. As a Rust Library maintainer, I want the crates upload to run in a generated reusable workflow `deploy-crates.yml`, called from `ci.yml` and `cd.yml`, so that both run one copy of the steps and crates.io trusted publishing accepts it.
3. As a Rust Library maintainer, I want the crates job to get the crates.io auth step and pass its token to `bake deploy`, so that the upload uses trusted publishing with no stored secret.
4. As a Rust Library maintainer, I want the crates job to skip downloading `dist/`, so that a job that packs from source does not wait for the build.
5. As a Rust Library maintainer, I want the crates job to pass the semver version to `bake deploy --version`, so that `cargo publish` gets the version zerv-versioning computed.
6. As a Library maintainer, I want whether a deploy job passes a version, and in which format, to come from the Registry's Publisher, so that the CI job and `bake deploy` cannot disagree.
7. As a Python Library maintainer, I want my generated pypi and test-pypi jobs to stay as they are, apart from the documented changes, so that the upgrade needs no new trusted-publisher registration.
8. As a Library maintainer, I want each deploy job granted only the token permissions its Registry needs, each with a reason comment, so that `contents: write` is not handed to a job that uploads by OIDC.
9. As a Library maintainer, I want a dry-run deploy job to be granted no write permission, so that a check job cannot upload.
10. As a Library maintainer, I want `DeployJob(..., dry_run=True)` to render `bake deploy --dry-run` with no auth step and no token, so that CI can check a Registry upload on a pull request.
11. As a Library maintainer, I want `DeployJob(..., after=("pypi",))` to make the job need `deploy-pypi`, so that one Registry uploads only after another succeeded.
12. As a Library maintainer, I want sync to fail naming the job when `after` names a Registry the workflow does not deploy to earlier, so that a typo does not render a job that waits forever.
13. As a Library maintainer, I want sync to fail when a deploy job that runs in a reusable workflow has `allow_fail`, so that I learn GitHub rejects `continue-on-error` on a job that calls a workflow.
14. As a Library maintainer, I want sync to fail naming the Registry when a `DeployJob` names one no Space brings, with the Registries it does know, so that I can fix the name or add the Space.
15. As a Library maintainer, I want the `build` job left out of a workflow whose deploy jobs all skip `dist/`, so that a crates-only workflow does not build wheels nobody downloads.
16. As a Library maintainer, I want a ClassVar that renders the `build` job on every ci run, so that every pull request proves all targets build even when no deploy runs.
17. As a Library maintainer, I want the `build` job gated by the same `when` as its deploys only when the build exists for those deploys, so that an always-on build is never skipped.
18. As a Library maintainer, I want deploy jobs with identical steps to share one YAML anchor and one pin block, and jobs with different steps to get their own, so that a pin bump stays one edit per distinct step list.
19. As a Library maintainer, I want each distinct step list to keep its own editable block for extra steps, so that I can add a step to one kind of deploy without touching the others.
20. As a Library maintainer, I want the generated reusable deploy workflow to take `version` and `dry_run` inputs and skip its auth step on a dry run, so that the same file serves a real deploy and a check.
21. As a Library maintainer, I want the generated reusable deploy workflow listed in `bake.lock` like every managed file, with editable runner, timeout and extra-steps blocks, so that I can tune it and sync keeps my edits.
22. As a Library maintainer, I want the publishing jobs to set up mise with its cache off, so that a job that uploads to a Registry never restores a cache an earlier run wrote.
23. As a Library maintainer, I want a Space I write to add a Registry's deploy job by extending one method, so that a custom Registry needs no copy of the generator.
24. As a Library maintainer, I want two Spaces that bring the same Registry to resolve by the MRO, as every other `_get_*` hook does, so that my own Space can override a bakelib default.
25. As a zerv maintainer, I want to delete `bakelib_next`'s deploy-job generator and its Space, and keep only what is zerv's own, so that a bakefile upgrade cannot break zerv's CI through a private import.
26. As a zerv maintainer, I want zerv's rendered `ci.yml`, `cd.yml` and `deploy-crates.yml` unchanged by the move, apart from differences the docs list, so that no trusted publisher needs re-registering.
27. As a reader of the docs, I want the managed-content page to describe the per-Registry deploy job, `after`, `dry_run` and the always-on build, so that I can set them up without reading the code.
28. As an upgrading user, I want the upgrade notes to say what changed in the rendered jobs, so that a diff in my workflows after sync is expected.

## Implementation Decisions

- **A per-Registry deploy job description.** A new frozen type, named for the domain (the agent checks the glossary; `RegistryJob` is zerv's name), holds what the job needs from its Registry: the token permissions (each with a reason), what it downloads (`dist/` merged, one folder per target, or nothing), an optional auth step, an optional token expression passed as `BAKE_PUBLISH_TOKEN`, extra env, and whether the upload runs in its own reusable workflow. It has no version field (see the next decision).
- **The version comes from the Publisher.** Whether `bake deploy` gets `--version`, and its format, comes from the Registry's Publisher (`needs_version` and `version_format`), the same ClassVars `bake deploy` reads. zerv's table repeated them.
- **Spaces bring their Registries.** A new hook on the Space that owns deploy jobs returns a mapping from Registry name to its description and is extended with `super()`. PythonLibSpace adds pypi and test-pypi (trusted publishing, merged `dist/`, inline). RustLibSpace adds crates (trusted publishing, no `dist/`, crates.io auth step and token, reusable). The GitHub Actions Space does not hold a table of every Registry. `UNGENERATED_REGISTRIES` goes away.
- **`DeployJob` gains `after` and `dry_run`.** Both default to empty or false, so existing `DeployJob(...)` calls are unchanged. `after` holds Registry names in the same workflow.
- **One step builder.** The inline deploy job and the reusable deploy workflow build their steps with one function. zerv has two near-copies (the inline `_steps` and `deploy_workflow`), and that duplication does not move over. What differs between them (how the version, the dry run and the auth skip are passed) is an input to the one builder.
- **The `build` job.** It renders when at least one deploy job in the workflow downloads `dist/`, or, in ci, when a new ClassVar asks for it on every run (values: with the deploys, the default; or always). It is gated by `when` only when it exists for its deploys and all of them have a `when`.
- **Anchors and editable blocks.** Deploy jobs whose step lists are identical share one anchor. Each distinct step list gets its own anchor name, editable block and pin blocks. A project with only pypi and test-pypi keeps today's single `deploy-steps` anchor and `deploy_steps` block names.
- **Validation at sync,** each a `ManagedContentError` naming the `DeployJob`: an unknown Registry; a Registry listed twice in one workflow; `after` naming a Registry not deployed earlier in the workflow; `allow_fail` on a reusable deploy; `when` outside ci or without the pre-release job; a workflow that builds or passes a version with no zerv-versioning job; a Registry name that is not lowercase with dashes.
- **Permissions.** `contents: read` is added unless the Registry grants `contents` itself. A dry-run job drops every write grant.
- **mise cache off** in the generated deploy steps, with a one-line reason comment.
- **Reusable deploy workflow.** `deploy-<registry>.yml` is a managed file the GitHub Actions Space adds when a workflow deploys to a Registry that uploads from a reusable workflow. It carries the same "the caller grants the permissions" header and ignore that zerv's has.
- **GitHub release is not in this spec.** zerv's `GitHubReleaseSpace` stays in zerv for now and keeps working, because it extends the same new hook. Making it a Publisher is a later spec.
- **Docs.** The deploy-job section of the managed-content page and the Bakebook README cover the new hook, `after`, `dry_run` and the always-on build, and the upgrade notes list the rendered-job changes.

## Testing Decisions

- **One seam: the rendered managed files of a Space.** Tests build a Space class with `_get_deploy_jobs()` (and, where needed, the new Registry hook), render `ci.yml`, `cd.yml` and any `deploy-<registry>.yml`, and assert on the rendered YAML or on the `ManagedContentError` sync raises. No test calls the generator's functions directly.
- A good test asserts what a reader of the workflow would check: which jobs exist, what each needs, its `if`, its permissions, the `bake deploy` line, whether it downloads `dist/`, and the error message's key words. It does not assert on helper return values or on whole-file snapshots where a few lines say it.
- Prior art: the deploy-job tests in the zerv flow tests (the Python library kind building once and deploying to pypi from cd, and the Spaces with several `DeployJob`s and `when`s). zerv's own `bakelib_next` behaviour is the reference for crates, `after`, `dry_run` and the always-on build.
- Existing deploy-job tests must keep passing unchanged, except where a documented rendered change (such as the mise cache line) updates the expected text.
- Covered cases include: crates alone (no `build`, a reusable workflow and a caller job); crates with `after` a pypi deploy; a dry-run crates deploy in ci with no write grant and no auth; pypi and test-pypi sharing one anchor; pypi plus crates rendering separate step lists; the always-on build with no deploys; and each validation error.
- Targeted runs during work, then `bake lint --all-tiers`, `bake test` and `bake test-integration` before the PR.

## Out of Scope

- A GitHub release Publisher, and moving zerv's `GitHubReleaseSpace` into bakelib.
- Letting Spaces add jobs to `security.yml` (such as RustSpace adding cargo-audit).
- MintlifySpace adding `docs/.last-update` to `.gitignore`.
- zerv's self-repo pin rewrite (`_call_self_repo`), which is zerv's own.
- Changing zerv or leetcode-py. Their upgrade is a follow-up after this lands in a release.
- Registries other than pypi, test-pypi and crates.

## Further Notes

- zerv's working implementation is at `bakelib_next/deploy_jobs.py`, `bakelib_next/space.py` and `bakelib_next/github_release.py` in wislertt/zerv on branch `upgrade-bakefile-0.0.111`, with its rendered `ci.yml`, `cd.yml` and `deploy-crates.yml` as the expected output.
- This builds on the Publisher ClassVars `version_format` and `needs_version` from the downstream-upgrade fixes, so it starts after that work merges to `develop`.
