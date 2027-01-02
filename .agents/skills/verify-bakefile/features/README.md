# bakefile verification map

The features a bakefile release must not break, as a user meets them: the `bake`, `bakefile` and `bf` commands of the installed wheel, and the bakelib tasks a downstream `bakefile.py` runs. Read this index before driving, then use the matching feature file as the recipe.

## Baseline preconditions

- `scripts/prepare "$RUN"` has built the wheel, installed it as a uv tool and cloned leetcode-py onto it.
- Each drive starts in a fresh shell with `. "$RUN/env.sh" && cd "$RUN/leetcode-py"`.
- The Doctor in `SKILL.md` passes: `bake`, `bakefile` and `bf` resolve under `$RUN/built/built/bin/`, and `bake --version` prints `0.0.0+checkout` from the clone's `.venv`.
- Never drive the checkout's `.venv` or a clone this run did not make.

## Driving conventions

- Treat every command as literal; keep flags unchanged.
- Mutating steps run in the order setup-dev, update, lint, test, since each needs the state the one before leaves.
- A step's own output is hidden when it passes; add `-v` when a recipe reads it.

## Proof and skip reporting

- CLI proof is the command, stdout, stderr and exit code, in `$RUN/evidence/`.
- Mutation proof is a read-only second view: `git status --short`, `git diff --stat`, a file or folder the step made.
- Record the feature file and entry point with each artifact.
- Report an unreachable path with the command tried and the missing precondition. A step skipped on purpose (the brew steps, in the platform tier) is reported as skipped, never as verified.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph on the user-visible behaviour, then four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with the sandbox shell` (starting with `Preconditions:`), `Gotchas`.

## Coverage

`e2e` marks a sub-feature `bake test-e2e` covers against the built wheel (the test that covers it in brackets); `drive` marks one this skill drives by hand.

| Feature                                 | Sub-feature          | Mark                                                                     |
| --------------------------------------- | -------------------- | ------------------------------------------------------------------------ |
| [Run a task](./run-task.md)             | `task-project`       | e2e (`startup/test_project_level.py`, `startup/test_project_states.py`)  |
|                                         | `task-inline`        | e2e (`startup/test_inline.py`)                                           |
|                                         | `task-orphaned-env`  | drive                                                                    |
|                                         | `task-sync-restart`  | drive                                                                    |
|                                         | `task-selection`     | e2e (`startup/test_bakefile_selection.py`)                               |
|                                         | `task-exit-codes`    | e2e (`startup/test_exit_codes.py`)                                       |
|                                         | `task-nested`        | e2e (`startup/test_nested.py`)                                           |
|                                         | `task-version-pair`  | e2e (`startup/test_version_pairs.py`)                                    |
|                                         | `version`            | e2e (`startup/test_sandbox.py`)                                          |
|                                         | `task-downstream`    | drive                                                                    |
| [Run a command](./run.md)               | `run-ways`           | e2e (`run/test_run.py`)                                                  |
|                                         | `run-dry`            | e2e (`run/test_run.py`)                                                  |
|                                         | `run-stops`          | e2e (`run/test_run.py`, `run/test_run_stress.py`)                        |
|                                         | `run-window`         | drive                                                                    |
|                                         | `run-asks`           | drive                                                                    |
| [Manage bakefile.py](./bakefile-cli.md) | `bf-env`             | e2e (`startup/test_project_level.py`)                                    |
|                                         | `bf-which`           | drive                                                                    |
|                                         | `bf-lint`            | drive                                                                    |
|                                         | `bf-alias`           | e2e (`startup/test_project_states.py::test_bf_is_bakefile`, Ubuntu only) |
| [Set up a repo](./setup-dev.md)         | `setup-example`      | e2e (`examples/test_python_package.py`)                                  |
|                                         | `setup-clean`        | e2e (`examples/test_clean_machine.py`, needs Docker)                     |
|                                         | `setup-downstream`   | drive                                                                    |
|                                         | `setup-rust`         | drive                                                                    |
|                                         | `setup-release-age`  | drive                                                                    |
| [Update a repo](./update.md)            | `update-example`     | e2e (`examples/test_python_package.py`)                                  |
|                                         | `update-downstream`  | drive                                                                    |
|                                         | `update-tiers`       | drive                                                                    |
|                                         | `update-release-age` | drive                                                                    |
| [Lint](./lint.md)                       | `lint-example`       | e2e (`examples/test_python_package.py`, by `check-setup-dev`)            |
|                                         | `lint-downstream`    | drive                                                                    |
|                                         | `lint-fix-rerun`     | drive                                                                    |
|                                         | `lint-pre-commit`    | drive                                                                    |
|                                         | `lint-release-age`   | drive                                                                    |
| [Test](./test.md)                       | `test-example`       | e2e (`examples/test_python_package.py`, by `check-setup-dev`)            |
|                                         | `test-downstream`    | drive                                                                    |
|                                         | `test-quick`         | drive                                                                    |
| [Managed content](./managed-content.md) | `mc-check`           | drive                                                                    |
|                                         | `mc-refresh`         | drive                                                                    |
|                                         | `mc-dropped-block`   | drive                                                                    |
| [Clean](./clean.md)                     | `clean`, `clean-all` | e2e (`bakelib/test_clean.py`)                                            |
|                                         | `clean-folders`      | drive (with `mono-clean`)                                                |
| [Deploy](./deploy.md)                   | `deploy-auth`        | e2e (`registry/test_publish_auth.py`)                                    |
|                                         | `deploy-plan`        | drive                                                                    |
| [Deploy events](./deploy-events.md)     | `de-adopt`           | drive                                                                    |
|                                         | `de-capture`         | drive                                                                    |
|                                         | `de-pending`         | drive                                                                    |
|                                         | `de-report`          | drive                                                                    |
|                                         | `de-older-format`    | drive                                                                    |
|                                         | `de-timeouts`        | drive                                                                    |
|                                         | `de-regressed-in`    | drive                                                                    |
|                                         | `de-units`           | drive                                                                    |
| [Monorepo](./monorepo.md)               | `mono-foreach`       | drive                                                                    |
|                                         | `mono-failure`       | drive                                                                    |
|                                         | `mono-update`        | drive                                                                    |
|                                         | `mono-filters`       | drive                                                                    |
|                                         | `mono-plan`          | drive                                                                    |
|                                         | `mono-discovery`     | drive                                                                    |
|                                         | `mono-mc`            | drive                                                                    |
|                                         | `mono-units`         | drive                                                                    |
|                                         | `mono-events`        | drive                                                                    |
|                                         | `mono-workspace`     | drive                                                                    |
|                                         | `mono-clean`         | drive                                                                    |
| [Secrets](./secrets.md)                 | `secret-keyring`     | drive                                                                    |
|                                         | `secret-cache-mode`  | drive                                                                    |
|                                         | `secret-fnox`        | drive                                                                    |
|                                         | `secret-setup-fnox`  | drive                                                                    |
|                                         | `secret-fnox-memory` | drive                                                                    |
|                                         | `secret-errors`      | drive                                                                    |
|                                         | `secret-attacks`     | drive                                                                    |
|                                         | `secret-no-leak`     | drive                                                                    |
