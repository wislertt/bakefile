# Secrets from one source: OIDC first, Bitwarden otherwise

Status: ready-for-agent

Grilled on 2026-12-12 from the backlog item of the same name, which this spec absorbs.

## Problem Statement

Every repo I maintain (bakefile, zerv, leetcode-py, and soon e2e-data-platform-in-a-box) keeps its tokens as GitHub secrets set by hand. Nothing records which secrets a repo needs, where each value comes from, or when it was last rotated, and rotating one token means pasting it into every repo that uses it.

setup-dev makes this worse for everyone else. It asks every developer for the Bitwarden access token, even a contributor who can never have one. In CI the prompt has no answer, and the run only fails later when a task first reads a secret. A contributor should be able to clone, run setup-dev, lint and test without being asked for anything.

## Solution

- Use OIDC wherever the issuer offers it, so most CI credentials are minted per run and never stored. Codecov and SonarQube Cloud move to OIDC in this spec. PyPI moves with the build-deploy spec.
- Every value that must still be stored lives in Bitwarden Secrets Manager. A repo's `fnox.toml` lists those values by name. The one credential needed to read them is the **Seed secret**, and both local runs and CI read through the same fnox path.
- setup-dev stops asking for the seed secret. It checks whether one is available, reports what it found, and names the command that stores it. That command is `bake setup-fnox`, and it is the only place that asks.
- A missing seed secret never fails setup-dev, lint or tests. It fails only a task that reads a secret, with a message that says how to fix it.
- This "check and report in setup-dev, act in its own command" shape becomes a general kind of setup-dev step, the **Opt-in step**, for any step whose action needs access only some developers have.

## User Stories

1. As a contributor, I want setup-dev to finish without asking me for a Bitwarden token, so that I can start working on a repo I have no secrets for.
2. As a contributor, I want setup-dev to tell me, in one line, that secrets are not set up and which command a maintainer would run, so that I know it is expected and not an error.
3. As a contributor, I want lint and tests to pass without any seed secret, so that my pull request is judged on the code, not on access I don't have.
4. As a maintainer on a new Mac, I want one command, `bake setup-fnox`, that asks for my seed secret and stores it encrypted, so that I set it up once per machine.
5. As a maintainer, I want `bake setup-fnox` to need no setup-dev rerun afterwards, so that storing the seed secret is the whole fix.
6. As a maintainer who already has the seed secret cached, I want setup-dev to report it as available, so that I can see my machine is ready.
7. As a maintainer, I want a seed secret set in my environment to count as available and to win over the cached one, so that a one-off override or a CI job just works.
8. As a CI job, I want setup-dev to never prompt and never fail on a missing seed secret, so that a job without secrets runs to the end.
9. As a CI job that reads secrets, I want the seed secret from one GitHub secret, `FNOX_BWS_ACCESS_TOKEN`, set at job level, so that only the jobs that need values can reach them.
10. As a maintainer running `publish` or `bake secret get` without a seed secret, I want an error that names the missing seed secret and `bake setup-fnox`, so that I can fix it in one step.
11. As a maintainer, I want `bake check-setup-dev` to report a missing seed secret rather than fail on it, so that the check matches setup-dev.
12. As a maintainer running `bake -n setup-dev`, I want the seed-secret row to show what it would report and ask nothing, so that a dry run stays read-only.
13. As a Space author, I want to mark any setup-dev step as an Opt-in step with a check and a command that performs it, so that I can add access-dependent setup without failing contributors.
14. As a Space author, I want an Opt-in step to keep its name, phase and tier like any other setup-dev step, so that projects can add, replace or drop it by name as they do today.
15. As a developer reading setup-dev output, I want an Opt-in step's row to say whether its access is present and what to run if not, so that the report is actionable.
16. As a developer, I want an Opt-in step with missing access to leave the setup-dev tally passing, so that a red result always means something is broken.
17. As a maintainer, I want `fnox_seed_secrets` to replace `fnox_bootstrap_secrets` in one breaking change, so that the code uses the glossary's word.
18. As a maintainer, I want the setup-dev step's name to say seed secret too, so that output, code and docs agree.
19. As a maintainer of a Python repo, I want Codecov uploads by OIDC, so that `CODECOV_TOKEN` can be deleted from GitHub.
20. As a maintainer of a Python repo, I want SonarQube Cloud analysis by OIDC (secretless analysis), so that `SONAR_TOKEN` can be deleted from GitHub.
21. As a maintainer, I want the managed workflows to grant `id-token: write` only to the jobs whose CI steps need it, so that OIDC works without widening every job's permissions.
22. As a maintainer, I want callers of the shared test workflow to grant the permissions its steps declare, so that OIDC works through the reusable workflow.
23. As a maintainer of a repo with Sonar turned off, I want no OIDC permission added for Sonar, so that dropping a CI step drops what it needs.
24. As a maintainer, I want the shared test workflow to declare no Codecov or Sonar secret once both use OIDC, so that a leftover GitHub secret is visibly unused.
25. As a maintainer, I want `bws` installed by `FnoxSpace` alongside fnox and age, so that the Bitwarden provider works locally and in CI with no extra step.
26. As a maintainer, I want my `fnox.toml` to use one provider per Bitwarden project (`bw-ci`, `bw-personal`), so that it is clear which values CI can read.
27. As a maintainer of e2e, I want a documented job-level pattern for passing the seed secret to a job, so that I wire it the same way in every repo.
28. As a maintainer of a gated GitHub Environment, I want the docs to say an Environment secret of the same name holds a separate token, so that the approval gate still guards the values.
29. As a maintainer, I want the docs to state "OIDC where offered, Bitwarden otherwise", so that a new secret starts from the right question.
30. As a maintainer, I want the docs to say a Bitwarden value is the plain secret and metadata goes in the secret's note, so that fnox can export values straight into env vars.
31. As a maintainer, I want the Bitwarden projects, machine accounts and token expiries I must create listed in one place, so that I can set up Bitwarden by hand once.
32. As a dotfiles maintainer, I want dotfiles and agent-home updated to the renamed ClassVar in the same change, so that no repo I own breaks on upgrade.
33. As a maintainer adding a secret, I want a rule for which project it goes in (does anything other than CI need it?), so that a leak of CI's token never reaches my personal values.
34. As a maintainer, I want every Bitwarden secret named `sc-{env}-{issuer}-{scope}-{kind}`, so that I can find every reference with one search, tell a real value from a dummy by its name, and keep one secret per credential however many repos use it.

## Implementation Decisions

**Vocabulary.** **Seed secret** and **Opt-in step** are in the bakefile glossary. "Bootstrap secret" is the avoided term. There is no role concept (maintainer, contributor, CI): whether a step acts depends only on whether its access is available.

**Opt-in step (setup-dev).**

- A setup-dev step can be marked as an Opt-in step. It then carries three things:
    - a check that says whether its access is present;
    - the action to perform when it is;
    - the name of its own command.
- When setup-dev runs an Opt-in step, it runs only the check and reports. Access present: the row shows it as ready. Access missing: the row names the command. In both cases the step counts as passed in the tally.
- setup-dev never runs an Opt-in step's action.
- `check-setup-dev` reports in the same way and does not fail.
- On a dry run, the step shows what it would report and asks nothing.
- An Opt-in step keeps its name, phase and tier, so a project can add, replace or drop it by name.

**FnoxSpace.**

- The ClassVar is renamed from `fnox_bootstrap_secrets` to `fnox_seed_secrets`. It is a breaking change with no alias and no migration.
- The setup-dev step is renamed to match, and becomes an Opt-in step:
    - **Check**: every seed secret is available.
    - **Command**: `setup-fnox`.
- A seed secret is available when its env var is set or the age cache holds it. `FNOX_BWS_ACCESS_TOKEN`, then `BWS_ACCESS_TOKEN`, are the env vars fnox reads.
- The age-key step stays a normal setup-dev step, so contributors get an age key, which is harmless.
- `setup-fnox` is the only place that prompts for a seed secret. It keeps today's behaviour: skip what's cached, skip when there's no terminal, treat an empty paste as a decline, and an env value wins over a freshly stored one.
- `bws` joins `FnoxSpace`'s mise tools and required CLI tools.

**Reading a secret without a seed secret.** When a secret read fails because the seed secret is missing, the error names the missing seed secret and `bake setup-fnox`, not only the fnox auth failure. Lint, tests and setup-dev never read a secret.

**Users of the rename.** The rename is updated in the same change in:

- bakefile's own `bakefile.py`;
- dotfiles: its secrets and apply commands, plus their tests;
- agent-home's `bakefile.py`.

ADR-0003 keeps its wording, since an ADR records history.

**CI steps declare permissions.**

- A CI step already declares the secrets it needs. It gains a matching declaration for the GitHub token permissions it needs, such as `id-token: write`.
- The shared test and lint workflow grants the union of its selected steps' permissions on the job that runs them.
- The managed callers (`ci.yml`, `cd.yml`) grant the same permissions on the job that calls it.
- A dropped step drops its permission, just as it drops its secrets today.

**Codecov and Sonar by OIDC.**

- The Python Space's Codecov CI step uses OIDC and declares `id-token: write` instead of `CODECOV_TOKEN`.
- The Sonar CI step uses SonarQube Cloud secretless analysis and declares `id-token: write` instead of `SONAR_TOKEN`. Its auth action runs before the scan.
- The action versions are pinned by SHA, as they are today.

**Seed secret in CI.**

- The pattern is documented but not wired into any managed workflow until a repo needs it.
- The GitHub secret is `FNOX_BWS_ACCESS_TOKEN`, set as a job-level env on jobs that read secrets, never workflow-wide.
- A gated GitHub Environment uses an Environment secret of the same name, holding a token that can read only its own Bitwarden project.

**Bitwarden layout, documented and set up by hand.**

- **A project is a blast radius.** If a token leaks, the worst case is every value its machine account can read. Projects are split so that a leak of CI's token never reaches a value anything other than CI needs.
- **Project `personal`**: everything that is not CI-only. That covers local tools, publish tokens (used on the Macs and, until OIDC, in CI), and CI's own seed value.
- **Project `ci`**: values only CI uses, including dotfiles' dummy values. Today's `personal-dev` project is renamed to `ci`.
- **Machine account `personal`**: read, write on `personal` and `ci`. Used only on the Macs.
- **Machine account `ci`**: read on `ci` only. Used only in CI.
- **Third project and machine account**: spare, for a value that needs a smaller blast radius than `ci`, such as a gated Environment's (e2e's `p`).
- **Tokens**: every token has an expiry.
- **`fnox.toml`**: one provider per project (`bw-ci`, `bw-personal`). A repo needs CI's seed secret exactly when it references `bw-ci`.
- **Values**: a Bitwarden value is the plain secret. The note holds its purpose, its users and its rotation metadata.

**Bitwarden secret names.**

- The pattern is `sc-{env}-{issuer}-{scope}-{kind}`, lowercase kebab-case. Examples: `sc-p-pypi-bakefile-token`, `sc-p-zai-glm-api-key`, `sc-p-bws-ci-access-token`, `sc-d-zai-glm-api-key`.
- `sc-` marks a Bitwarden reference, so one search finds every use in code, docs and runbooks.
- `{env}` is always present and says what a leak costs:
    - `p`: a real value, such as a publish token, a paid API key or storage keys;
    - `d`: a dummy value, or a real one that works only on something disposable;
    - `n`: kept for e2e's `n` environment, if it ever needs its own value.
- The rest names the credential, not who uses it, so one credential is one secret however many repos read it. `{scope}` is whatever the issuer limits the token to (a PyPI project, a bucket, an account).
- The env var a repo reads stays the left-hand side of its `fnox.toml` entry (`ANTHROPIC_API_KEY`, `FNOX_BWS_ACCESS_TOKEN`); only the Bitwarden name follows the pattern.
- A dummy and its real value have different names (`sc-d-…`, `sc-p-…`), so dotfiles' `ci` fnox profile overrides each secret's name as well as the project.

**Docs.**

- The secrets page states the rule "OIDC where offered, Bitwarden otherwise" and the seed-secret flow (setup-dev reports, `setup-fnox` stores).
- It includes the per-project providers, the CI job pattern, the gated-Environment variant, the Bitwarden layout with its blast-radius rule, and the secret naming pattern.
- The Spaces page uses the new ClassVar name.

**Order of delivery.** Each part can ship on its own:

1. CI step permissions, then Codecov and Sonar by OIDC.
2. The seed secret rename.
3. The Opt-in step, and the seed-secret step as one, with the missing-seed error.
4. `bws`, the providers and the docs.

## Testing Decisions

- **What a good test checks.** A good test checks what a user sees: the rows and tally setup-dev prints, the rendered workflow files, the value or error a secret read returns. It doesn't check which private method ran.
- **Seam 1, a setup-dev run.** Run the stepped command as `test_setup_dev_stepped.py` and `test_fnox_space.py` do. Cover:
    - **Generic Opt-in step**: access present prints a ready row; access missing prints a row naming the command; the tally passes either way; the action never runs; a dry run asks nothing; a project can drop or replace the step by name.
    - **Seed-secret step**: available from env, available from cache, missing; no prompt in any case, including with a terminal attached.
    - **`check-setup-dev`**: reports a missing seed secret without failing.
    - **`setup-fnox`**: still prompts, stores, and keeps the existing skip and decline rules. Port the existing bootstrap tests under the new names.
- **Seam 2, managed-content rendering.** Use the expected-file snapshots of the managed `test.yml`, `ci.yml` and `cd.yml` across the Python Space variants, including the no-Sonar one. Cover:
    - no `CODECOV_TOKEN` or `SONAR_TOKEN` anywhere;
    - `id-token: write` on the test job and on the calling jobs;
    - no OIDC permission when the steps that need it are dropped.
      Prior art is `test_templates.py` and its `expected/` files.
- **Seam 3, reading a secret through the fnox vault.** Follow `test_fnox_fetch_fn.py` and the vault tests in `test_fnox_space.py`. Cover:
    - a read with no seed secret raises an error naming the seed secret and `bake setup-fnox`;
    - an env value wins over the cache.
- **Targeted runs only** during work, per AGENTS.md. Run `bake lint --all-tiers` then `bake test` before a PR.

## Out of Scope

- **PyPI and TestPyPI by OIDC.** This moves to `0-build-deploy-adoption.md`, where the upload job sits in the top-level workflow, because PyPI doesn't support trusted publishing from a reusable workflow. `PYPI_API_TOKEN` and `TEST_PYPI_API_TOKEN` stay in GitHub until then and never move to Bitwarden.
- **Rotation, and writing CI's seed secret into each repo's GitHub.** This is in private dotfiles. That includes rotating the Bitwarden access tokens themselves.
- **The new-Mac flow in dotfiles** calling `bake setup-fnox` after setup-dev.
- **A lint check** on which secrets workflows reference, or on secrets the code reads without declaring them.
- **Wiring the seed secret into a managed workflow.** That waits for the first repo that reads Bitwarden in CI (e2e, P4). The same goes for moving e2e's `secrets.yaml` into its `fnox.toml` and deleting its secrets test.
- **`bitwarden/sm-action`.** It isn't used.

## Further Notes

- **Manual steps, yours.**
    - Before deploying part 1, an org admin enables secretless analysis in SonarQube Cloud.
    - After part 1 merges and the repos sync, delete `SONAR_TOKEN` and `CODECOV_TOKEN` from bakefile, zerv and leetcode-py.
    - Create the Bitwarden projects, machine accounts and expiries whenever convenient. Nothing in parts 1 to 4 depends on them.
- **Open: publish tokens on the Macs.** Local `bake publish` reads `publish-token-*` from each repo's cache, outside Bitwarden. Whether they move to `personal` as `sc-p-pypi-{project}-token` now, or with the build-deploy spec, is undecided.
- **Checked before renaming secrets, on 2026-12-12.**
    - fnox's `bitwarden-sm` provider resolves kebab-case names. It lists the project and matches the key exactly. A read of `sc-p-bws-ci-access-token` through fnox 1.52.0 returned the stored value.
    - Bitwarden doesn't need names to be unique, not even within a project. Names repeat across projects today (`DOTFILES_GLM_CODING_API_KEY` is in `personal` and `ci`). The fnox docs say that when a project holds the same name twice, fnox uses the first one `bws` returns. So check that a name is free before creating it.
    - An fnox profile can override a secret's name as well as a provider's project. Under `--profile ci`, an entry in `[profiles.ci.secrets]` read a different name from `ci`'s project. The profile's entry replaces the whole top-level entry, so it must name `provider` again. With `value` alone, the secret doesn't resolve.
- **Facts checked on 2026-12-12.**
    - Bitwarden's free tier allows 2 users, 3 projects and 3 machine accounts, with unlimited secrets.
    - Access tokens can only be created in the web app. Their expiry defaults to never. A revoked token's open session keeps working for up to an hour.
    - A leaked token lists every name and value its machine account can read.
    - fnox's `bitwarden-sm` provider can read and write, and needs `bws` on PATH.
    - Codecov OIDC and Sonar secretless analysis both work from reusable workflows. Sonar's binding is per repository, so forks get no token.
    - Renaming a project keeps its ID: `ci`, renamed from `personal-dev`, kept `ef862a13-db73-4555-b320-b50a00fe4d6f`.
    - Access token names need not be unique, so a rotated token keeps its name. A token is named by the secret naming pattern, scope being its machine account: `sc-p-bws-ci-access-token` and `sc-p-bws-personal-access-token`. Both are also stored in `personal` as secrets of the same name, with the expiry in the note.
