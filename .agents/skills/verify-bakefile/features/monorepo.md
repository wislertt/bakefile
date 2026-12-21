# Monorepo

A root `bakefile.py` whose bakebook is a `MetaBakebook` runs a declared command once in each SubBakebook with `bake foreach`, each in its own `bake` process, and reports each one's result. `bake` run in a SubBakebook's folder or below finds that SubBakebook's `bakefile.py`. With `RootDeployEventsSpace` at the root and `UnitDeployEventsSpace` in each SubBakebook, each SubBakebook records its own Deploy unit, and the root knows them all (ADR 0027, "Deploy units" in `docs/site/bakelib/meta-bakebook.mdx`).

## Sub-features

- `mono-foreach` checks that `bake foreach <cmd>` runs each SubBakebook once, overlapping globs included.
- `mono-failure` checks that a failing SubBakebook is reported by path and exit code, the run exits non-zero, and `--no-fail-fast` still runs the others.
- `mono-discovery` checks that `bake <task>` from `packages/<p>/src` runs `packages/<p>/bakefile.py`.
- `mono-mc` checks that `bake foreach mc` runs `bake mc sync` per SubBakebook, and a non-root bakebook writes no repo-level file.
- `mono-units` checks that `bake foreach check-deploy-units` passes when the root declares each unit and fails the SubBakebook whose unit it does not.
- `mono-events` checks that `bake foreach deploy` under a fake CI writes one event per unit, recorded and reported per unit.

## How to get to it (user POV)

- `MetaBakebook(sub_bakebooks=[...], foreach_commands={...})` in the root `bakefile.py`.
- `bake foreach [-c N] [--no-fail-fast] [--include <glob>] <cmd>`, `bake foreach check-deploy-units`, `bake -C packages/<p> <task>`.

## Driving it with the sandbox shell

Preconditions:

- `scripts/prepare "$RUN"` ran. Drive in a fresh shell with `. "$RUN/env.sh"`.
- **Build the monorepo** at `$RUN/mono`, `git init -q -b main`, with a local `user.name` and `user.email`:
    - `pyproject.toml`: project `mono`, `requires-python = ">=3.12"`, `[tool.uv] package = false`, then `uv add --dev "bakefile[lib] @ $(cat "$RUN/wheel.txt")"` and `uv sync`.
    - `.gitignore`: `.venv/`, `__pycache__/`, `deploy-events/`.
    - Root `bakefile.py` holds `class Root(GitHubActionsSpace, RootDeployEventsSpace, MetaBakebook): ...` and `bakebook = Root(sub_bakebooks=["packages/*", "packages/a"], foreach_commands={"hello": ForeachCommand(), "check-deploy-units": ForeachCommand(), "deploy": ForeachCommand(), "mc": ForeachCommand(args=["sync"])})`. The overlapping `packages/a` entry checks "once per unit".
    - `packages/a/bakefile.py` and `packages/b/bakefile.py`, each `class Unit(GitHubActionsSpace, UnitDeployEventsSpace, BaseDeployableSpace)` with `bake_manage_content = True`, a `@command() hello` that echoes `hello from <p>` and raises `typer.Exit(3)` when `os.environ.get("FAIL") == "<p>"`, and a `_get_deploy_steps(self, **options)` that adds `{"fake-deploy": Step(lambda: self.ctx.run("echo deployed <p>"))}` to `super()`'s steps. No upload exists, so a deploy here reaches nothing.
    - `mkdir -p packages/a/src packages/b/src`, commit, then `git clone -q --bare "$RUN/mono" "$RUN/mono-origin.git"` and `git -C "$RUN/mono" remote add origin "$RUN/mono-origin.git"`. Move commits and tags with `git -C "$RUN/mono-origin.git" fetch -q "$RUN/mono" 'refs/heads/*:refs/heads/*' 'refs/tags/*:refs/tags/*'`, never `git push`.
- **Guard.** Before every command that reads or writes origin, run `test "$(git -C "$RUN/mono" remote get-url origin)" = "$RUN/mono-origin.git"` and stop when it fails. These are `bake foreach deploy`, since under the fake CI each `deployed` event lists and fetches `bake-data` from origin, `bake record-deploy-events`, `bake deploy-report`, and `bake check-regressed-in`, which lists origin's tags with `git ls-remote`.
- **Fake CI** is the one in `deploy-events.md`, with `GITHUB_REPOSITORY=octo/mono`, run in a subshell per command only.

Steps, from `$RUN/mono`:

- **Once per unit.** `bake foreach -c 1 hello` exits `0` and prints one `hello from a` and one `hello from b`, then `2 passed`.
- **Failure.** `FAIL=a bake foreach -c 1 --no-fail-fast hello` exits `1`. `packages/b` still runs and passes, and the summary reads `1 passed, 1 failed` with `✗ packages/a (exit 3)`. `FAIL=a bake foreach -c 1 hello`, which fails fast, exits `1` with `0 passed, 1 failed, 1 skipped`.
- **Discovery.** From `packages/b/src`, `bake hello` prints `hello from b`, and `bake --help` shows `Using: .../packages/b/bakefile.py`. From `$RUN/mono`, `bake --help` lists `foreach` and the root's commands.
- **Managed content.** `bake foreach -c 1 mc` exits `0`. Each SubBakebook prints "managed content up to date", after "bake.lock: written" when it wrote its lock, and `git status --short` shows no new file under `packages/` apart from ignored ones.
- **Units.** `bake foreach check-deploy-units` exits `0`, and each SubBakebook prints "The root bakebook declares this bakebook's Deploy units: packages/<p>". `bake check-deploy-units` at the root or in `packages/a` exits `1` pointing at `bake foreach`. Then, in the root list, replace `"packages/*"` with `SubBakebook("packages/b", deploy_units=["bee"])` (imported from `bakelib`), keeping `"packages/a"`. A second entry for `packages/b` beside the glob would fail the run before any SubBakebook starts, since the two entries differ in `deploy_units`. `bake foreach check-deploy-units` then fails `packages/b` with "Deploy unit 'packages/b' is not declared by the root bakebook ... (it declares: bee)". Restore the file.
- **Regressed-in.** Tag `v1.0.0` and fetch tags into the bare repo. Guard before each run. With `PR_TITLE="fix: x" PR_NUMBER=7`, `PR_BODY=$'Fix.\n\nRegressed-in: packages/a@v1.0.0' bake check-regressed-in` passes; a bare `v1.0.0` fails naming `packages/a, packages/b`; `packages/c@v1.0.0` fails as not a Deploy unit.
- **Per-unit events.** Guard. With the fake CI and `GITHUB_RUN_ID=201`, run `bake foreach -c 1 deploy`. Each SubBakebook runs `fake-deploy` then `record-event`, and writes one file in its own `packages/<p>/deploy-events/`, `unit` `packages/<p>`, `env` `default`. Copy both into the root's `deploy-events/`, guard, then `bake record-deploy-events --run-id 201` from the root prints "Recorded 2 deploy events on bake-data", and `git -C "$RUN/mono-origin.git" ls-tree -r --name-only bake-data` lists `deploys/packages/a/default/...` and `deploys/packages/b/default/...`. Guard, then `bake deploy-report --month "$(date -u +%Y-%m)"` prints a "Repo total" table, one table per unit (`packages/a / default`, `packages/b / default`), and "Deploys per Env" with a Deploy unit column.

## Gotchas

- Each SubBakebook writes `deploy-events/` in its own folder, while `record-deploy-events` reads the folder where it runs. In CI the artifacts merge them, and here you copy them to the root by hand.
- `bake foreach` runs only declared commands. An undeclared one exits `2` before any SubBakebook starts.
- A SubBakebook with no inline header runs on the root's `.venv` through uv's project search; a `.venv` in a SubBakebook folder changes which environment it uses.
- Outside the run folder's cache, every SubBakebook prints uv's "bakefile-* script environments" warning. It comes from the caller's uv cache, not a failure.
