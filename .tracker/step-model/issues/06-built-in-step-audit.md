# 06: Built-in step audit

Type: grilling

Status: resolved

Blocked by: 02, 03, 07

## Question

Give each built-in lint, setup-dev and update step its tier, `priority`, `parallel` and any lock, using the prototype's model and the shared-state research. Which steps are safe to mark `parallel=True`? Which tools-tier steps need a machine lock? Is the result safe enough to raise `--concurrency` above 1 by default, and for which commands?

## Answer

Settled with the user on 2026-12-02 in one grilling session, after reading every built-in step in `src/bakelib/spaces`, this repo's `bakefile.py`, the prototype branch's lint fields and the shared-state research.

### Rules the audit applied

- A step that writes files runs alone. A read-only check is `parallel=True`.
- A step whose tool fails or races on a concurrent run holds a machine lock: `brew`, `rustup`, `fnox`.
- A step that may prompt is `interactive=True`: `brew`, `fnox-bootstrap-secrets`.
- Parallel from the first release in all three commands, wherever it is safe.
- The stage is set only where it differs from the tier's default (the `PRE` and `POST` rows, and `action-pin-sources`).

### Order inside one priority (amends DAG step runner prototype)

Steps run in priority order, then dict order. Neighbours that are both parallel run together, up to `--concurrency`; an alone step is a barrier.

- This replaces "the parallel steps of one priority run together, after that priority's alone steps".
- **Why:** under the old rule a child's appended alone step ran before the parent's parallel steps of the same stage. "Append after the parent" is the most common child pattern in setup-dev and update (this repo's `locked-pins` update step must follow `uv-upgrade`).
- `parallel` now never changes the order `--plan` shows; it only lets adjacent steps overlap.
- Cost: an alone step declared between two parallel ones splits the batch. A child fixes that with a priority.
- Lint is unaffected: every `FORMAT` step is alone and every `CHECK` step is parallel.

### Fail fast inside a parallel batch

When a step of a running batch fails under fail fast, the steps already running finish and no new step starts. Killing `uv sync` or `cargo update` halfway leaves a worse state, and the summary shows each step's real result.

### Lint

| Step                                               | Space           | Tier       | Stage        | Parallel |
| -------------------------------------------------- | --------------- | ---------- | ------------ | -------- |
| `expired-migrations`, `pending-migrations`         | base            | fast       | `PRE_FORMAT` | yes      |
| `managed-content-drift`                            | managed content | fast       | `PRE_FORMAT` | yes      |
| `oxfmt`, `toml-sort-mise`                          | base            | fast       | `FORMAT`     | no       |
| `bakefile-lint`                                    | base            | fast       | `FORMAT`     | no       |
| `toml-sort-pyproject`, `ruff-format`, `ruff-check` | Python          | fast       | `FORMAT`     | no       |
| `ty`, `deptry`                                     | Python          | fast       | `CHECK`      | yes      |
| `cargo-sort`, `cargo-fmt`                          | Rust            | fast       | `FORMAT`     | no       |
| `clippy`                                           | Rust            | slow       | `CHECK`      | yes      |
| `lint-script`                                      | Node            | fast       | `FORMAT`     | no       |
| `typecheck-script`                                 | Node            | fast       | `CHECK`      | yes      |
| `stray-lockfiles`                                  | Node            | fast       | `CHECK`      | yes      |
| `jactionlint`, `jactionlint-online`                | GitHub Actions  | fast, slow | `CHECK`      | yes      |
| `docs-check`                                       | Mintlify        | slow       | `CHECK`      | yes      |
| `dvc-check`                                        | DVC             | fast       | `CHECK`      | yes      |
| `locked-pins`                                      | this repo       | slow       | `CHECK`      | yes      |

- `bakefile-lint` is a writer: `bakefile lint` runs ruff format and `ruff check --fix` on `bakefile.py`.
- `lint-script` runs the repo's own `package.json` script, which may fix files (`eslint --fix`, `biome check --write`), so it is alone at `FORMAT`. A repo whose script is read-only replaces the step with `parallel=True`.
- `clippy` is safe (read-only on source, cargo waits on its build lock) but competes for CPU with `ty` in a mixed repo. Watch it.

### setup-dev

| Step                          | Space           | Tier     | Stage | Parallel | Machine lock | Interactive | Runs                                                                          |
| ----------------------------- | --------------- | -------- | ----- | -------- | ------------ | ----------- | ----------------------------------------------------------------------------- |
| `apply-migrations`            | base            | project  | `PRE` | no       |              |             | `_apply_migrations`                                                           |
| `managed-content-sync`        | managed content | project  | `PRE` | no       |              |             | `_sync_managed_content`                                                       |
| `brew`                        | base            | platform |       | no       | `brew`       | yes         | `brew update`, `upgrade`, `cleanup`, `list`, `leaves`                         |
| `mise`                        | base            | platform |       | no       | `brew`       |             | `brew install mise`                                                           |
| `mise-tools`                  | base            | tools    |       | no       |              |             | `mise use` per missing tool, then `mise install`, `doctor`, `list`, `upgrade` |
| `uv-python-upgrade`           | Python          | tools    |       | yes      |              |             | `uv python upgrade`                                                           |
| `rustup`                      | Rust            | tools    |       | yes      | `rustup`     |             | `rustup update` with its retries, then `rustup install stable`                |
| `submodules-sync`             | Submodules      | tools    |       | yes      |              |             | `git submodule update --init --recursive`                                     |
| `clean`                       | base            | project  |       | no       |              |             | the clean                                                                     |
| `pre-commit-install`          | base            | project  |       | yes      |              |             | `pre-commit install`                                                          |
| `bakefile-sync`               | base            | project  |       | yes      |              |             | `bakefile sync --frozen` if standalone                                        |
| `install-dependencies`        | base            | project  |       | yes      |              |             | `_get_install_commands()`                                                     |
| `fnox-age-key`                | fnox            | project  |       | no       | `fnox`       |             | `_ensure_age_key`                                                             |
| `fnox-bootstrap-secrets`      | fnox            | project  |       | no       |              | yes         | `_ensure_bootstrap_secrets`                                                   |
| `dvc-remote`                  | DVC             | project  |       | no       |              |             | ensure the remote, then probe it                                              |
| `pre-commit-install-pre-push` | DVC             | project  |       | no       |              |             | `pre-commit install --hook-type pre-push`                                     |

- `mise` takes the `brew` lock too: `brew install` fails on a concurrent brew run.
- `mise-tools` is one step and alone: `mise use` already installs, and it provides `uv` and `rustup` for the tools batch after it.
- `rustup` is parallel and holds a machine lock, the combination Lock terms said no known step had. It behaves as settled there: a waiting step keeps its concurrency slot.
- `fnox-age-key`: the key is at `~/.config/fnox/age.txt`, and "check it exists, then `age-keygen -o`" races when foreach sets up several fnox repos on a fresh machine. The check is inside the step, so the lock covers it.
- `fnox-bootstrap-secrets` needs nothing new for a run without a terminal: the env var named by the key (`FNOX_BWS_ACCESS_TOKEN` in bakefile, dotfiles and agent-home) wins over the store, `bake secret set KEY VALUE` stores a value, and with no terminal the step prints "Skipped" and continues.
- `dvc-remote` stays alone: it may need the environment `install-dependencies` built.

### update

| Step                        | Space           | Tier     | Stage         | Parallel | Machine lock | Interactive | Runs                                                     |
| --------------------------- | --------------- | -------- | ------------- | -------- | ------------ | ----------- | -------------------------------------------------------- |
| `managed-content-lock`      | managed content | project  | `PRE`         | no       |              |             | `_run_managed_lock`                                      |
| `brew`                      | base            | platform |               | no       | `brew`       | yes         | as in setup-dev                                          |
| `mise-upgrade`              | base            | tools    |               | no       |              |             | `mise upgrade`                                           |
| `rustup`                    | Rust            | tools    |               | no       | `rustup`     |             | `rustup update` with its retries                         |
| `uv-python-upgrade`         | base            | tools    |               | yes      |              |             | `uv python upgrade`                                      |
| `uv-tool-upgrade`           | base            | tools    |               | yes      |              |             | `uv tool upgrade --all`                                  |
| `action-pin-sources`        | GitHub Actions  | project  | `PROJECT - 5` | no       |              |             | `_bump_action_pin_sources`                               |
| `pre-commit-autoupdate`     | base            | project  |               | yes      |              |             | `pre-commit autoupdate`                                  |
| `bakefile-upgrade`          | base            | project  |               | yes      |              |             | `bakefile lock --upgrade`, `bakefile sync` if standalone |
| `uv-upgrade`                | Python          | project  |               | yes      |              |             | `uv lock --upgrade`, `uv sync --all-extras --all-groups` |
| `cargo-update`              | Rust            | project  |               | yes      |              |             | `cargo update`                                           |
| `rust-version-check`        | Rust            | project  |               | yes      |              |             | `check_rust_version_matches_stable`                      |
| `bun-update` / `npm-update` | Node            | project  |               | yes      |              |             | `bun update` / `npm update`                              |
| `submodules-update`         | Submodules      | project  |               | yes      |              |             | `git submodule update --init --recursive --remote`       |
| `actions-up`                | GitHub Actions  | project  |               | yes      |              |             | `actions-up --yes --min-age N`                           |
| `apply-migrations`          | base            | project  | `POST`        | no       |              |             | `_apply_migrations`                                      |
| `managed-content-refresh`   | managed content | project  | `POST`        | no       |              |             | sync with refresh                                        |

- **Behaviour change:** `rustup` moves from the project tier to the tools tier, the same name, tier and lock as in setup-dev. `bake update -ff` no longer updates the toolchain or writes `~/.rustup`, and `rust-version-check` then compares against the stable already installed. It keeps run-abc's "children run `update -ff`" free of machine-wide writes.
- `mise-upgrade` is alone because it can replace `uv` itself; the uv steps start after it. `rustup` in update is alone because `rust-version-check` reads the toolchain it installs. Both must sit before the two uv steps in dict order, or the barrier rule splits the tools batch; in a Rust repo `rustup` comes from a later Space, so it needs a priority below the default (`UpdateStage.TOOLS - 5`) or the uv steps one above. To settle when implementing.
- `action-pin-sources` is alone and before the batch: this repo's override runs pytest after a bump. Its priority keeps the project batch whole whatever the Space order.
- The project batch is safe because each step writes its own files (`.pre-commit-config.yaml`, `uv.lock` and `.venv`, `Cargo.lock`, the Node lockfile, submodule pointers, workflow files), and uv and cargo wait on their own locks.
- This repo's `_update_locked_pins` and `_update_examples` become two alone project steps in `bakefile.py`, appended after the batch.

### Naming

A convention for bakelib's built-in steps, written in the docs as advice and not enforced on a user's steps: a step is named for its tool or subject in kebab case; the same work has the same name in every command (`brew`, `rustup`, `uv-python-upgrade`, `apply-migrations`); a verb suffix appears only when one tool has several steps (`mise-tools`, `mise-upgrade`).

### Concurrency default

Unchanged from Command options models: `-c` defaults to `0` (auto) in lint, setup-dev and update. Every opt-in above was audited, so the default is safe for all three.

### Glossary

The Parallel step wording recorded in Lock terms changes with the ordering rule: a step marked safe to run at the same time as the parallel steps next to it in the same priority. Written into `GLOSSARY.md` with the implementation, as Lock terms set.

### Noticed, not part of this effort

`FnoxSpace`'s setup-dev step and `assert-setup-dev` look only at the vault, not the environment: with `FNOX_BWS_ACCESS_TOKEN` exported and nothing stored, fnox works but setup-dev prints "Skipped" and `assert-setup-dev` prints "not stored".
