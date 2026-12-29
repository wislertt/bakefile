# Monorepo

A root `bakefile.py` whose bakebook is a `MetaBakebook` runs a declared command once in each SubBakebook with `bake foreach`, each in its own `bake` process, and reports each one's result. `bake` run in a SubBakebook's folder or below finds that SubBakebook's `bakefile.py`. With `RootDeployEventsSpace` at the root and `UnitDeployEventsSpace` in each SubBakebook, each SubBakebook records its own Deploy unit, and the root knows them all (ADR 0027, "Deploy units" in `docs/site/bakelib/meta-bakebook.mdx`).

## Sub-features

- `mono-foreach` checks that `bake foreach <cmd>` runs each SubBakebook once, overlapping globs included.
- `mono-failure` checks that a failing SubBakebook is reported by path and exit code, the run exits non-zero, and `--no-fail-fast` still runs the others.
- `mono-update` checks that `bake foreach update`, declared with `-f`, runs only the project steps in each SubBakebook.
- `mono-filters` checks that `--include` and `--exclude` take a SubBakebook's short name (its last path segment), and that an ambiguous one fails before any SubBakebook starts.
- `mono-plan` checks that `--plan` alone keeps a foreach command's default arguments, and that any other argument replaces them.
- `mono-discovery` checks that `bake <task>` from `packages/<p>/src` runs `packages/<p>/bakefile.py`.
- `mono-mc` checks that `bake foreach mc` runs `bake mc sync` per SubBakebook, and a non-root bakebook writes no repo-level file.
- `mono-units` checks that `bake foreach check-deploy-units` passes when the root declares each unit and fails the SubBakebook whose unit it does not.
- `mono-events` checks that `bake foreach deploy` under a fake CI writes one event per unit, recorded and reported per unit.
- `mono-workspace` checks that setting up or updating one member of a uv workspace, or its root, keeps every member installed in the one shared `.venv`.
- `mono-clean` checks that the root's `bake clean` leaves every SubBakebook's folder alone, and what goes and stays in an ignored folder.

## How to get to it (user POV)

- `MetaBakebook(sub_bakebooks=[...], foreach_commands={...})` in the root `bakefile.py`.
- `bake foreach [-c N] [--no-fail-fast] [--include <glob or short name>] [--exclude <glob or short name>] <cmd>`, `bake foreach -v <cmd> --plan`, `bake clean` at the root or in a SubBakebook, `bake foreach check-deploy-units`, `bake -C packages/<p> <task>`.

## Driving it with the sandbox shell

Preconditions:

- `scripts/prepare "$RUN"` ran. Drive in a fresh shell with `. "$RUN/env.sh"`.
- **Build the monorepo** at `$RUN/mono`, `git init -q -b main`, with a local `user.name` and `user.email`:
    - `pyproject.toml`: project `mono`, `requires-python = ">=3.12"`, `[tool.uv] package = false`, then `uv add --dev "bakefile[lib] @ $(cat "$RUN/wheel.txt")"` and `uv sync`.
    - `.gitignore`: `.venv/`, `__pycache__/`.
    - Root `bakefile.py` holds `class Root(GitHubActionsSpace, RootDeployEventsSpace, MetaBakebook): ...` and `bakebook = Root(sub_bakebooks=["packages/*", "packages/a"], foreach_commands={"hello": ForeachCommand(), "check-deploy-units": ForeachCommand(), "deploy": ForeachCommand(), "mc": ForeachCommand(args=["sync"])})`. The overlapping `packages/a` entry checks "once per unit".
    - `packages/a/bakefile.py` and `packages/b/bakefile.py`, each `class Unit(GitHubActionsSpace, UnitDeployEventsSpace, BaseDeployableSpace)` with `bake_manage_content = True`, a `@command() hello` that echoes `hello from <p>` and raises `typer.Exit(3)` when `os.environ.get("FAIL") == "<p>"`, and a `_get_deploy_steps(self, **options)` that returns `super()._get_deploy_steps(**options).add({"fake-deploy": Step(lambda: self.ctx.run("echo deployed <p>"))})`. No upload exists, so a deploy here reaches nothing.
    - `mkdir -p packages/a/src packages/b/src`, commit, then `git clone -q --bare "$RUN/mono" "$RUN/mono-origin.git"` and `git -C "$RUN/mono" remote add origin "$RUN/mono-origin.git"`. Move commits and tags with `git -C "$RUN/mono-origin.git" fetch -q "$RUN/mono" 'refs/heads/*:refs/heads/*' 'refs/tags/*:refs/tags/*'`, never `git push`.
- **Guard.** Before every command that reads or writes origin, run `test "$(git -C "$RUN/mono" remote get-url origin)" = "$RUN/mono-origin.git"` and stop when it fails. These are `bake foreach deploy`, since each `deployed` event is pushed to `bake-data` on origin, `bake deploy-report`, and `bake check-regressed-in`, which lists origin's tags with `git ls-remote`.
- **Fake CI** is the one in `deploy-events.md`, with `GITHUB_REPOSITORY=octo/mono`, run in a subshell per command only.

Steps, from `$RUN/mono`:

- **Once per unit.** `bake foreach -c 1 hello` exits `0` and prints one `hello from a` and one `hello from b`, then `2 passed`.
- **Failure.** `FAIL=a bake foreach -c 1 --no-fail-fast hello` exits `1`. `packages/b` still runs and passes, and the summary reads `1 passed, 1 failed` with `✗ packages/a (exit 3)`. `FAIL=a bake foreach -c 1 hello`, which fails fast, exits `1` with `0 passed, 1 failed, 1 skipped`, then lists `✗ packages/a (exit 3)` and `- packages/b (not started)`.
- **Update, project steps only.** Add `"update": ForeachCommand(args=["-f"], verbose=True)` to `foreach_commands`, and run `bake setup-dev` at the root, which installs `actions-up`. `bake foreach -v -c 1 update` exits `0` and ends with `2 passed`. Each SubBakebook's header reads `$ bake -C packages/<p> update -f -v`, and no `mise-upgrade`, `uv-python-upgrade`, `uv-tool-upgrade` or `brew` row follows. Driven on 2026-12-24 over two `PythonSpace` SubBakebooks, each with its own `pyproject.toml`, `uv.lock` and an outdated `jq` in `mise.toml`: `uv-upgrade` and `apply-migrations` ran and `jq` stayed at its version, while plain `bake -C packages/a update` upgraded it. Undo the edit.
- **Filters.** Copy `packages/a/bakefile.py` to `apps/a/`, add `"apps/a"` to `sub_bakebooks`, and set `"mc": ForeachCommand(args=["sync"], sub_bakebooks=["packages/*"])`. Keep these edits for the next step.
    - `bake foreach -c 1 --include b hello` exits `0` and runs `packages/b` alone; with `--exclude b` it runs `packages/a` and `apps/a`.
    - `bake foreach --include a hello` exits `1` with "Filter 'a' matches several SubBakebooks: packages/a, apps/a. Use the full path", and `--include apps/a` runs that one.
    - `bake foreach --include a mc` exits `1` with "Filter 'a' also matches a SubBakebook this command does not cover: apps/a", and `--include nope hello` exits `1` with "matches no SubBakebook".
- **Plan keeps the defaults.** Add `"update": ForeachCommand(args=["-f"], verbose=True)`. `bake foreach -v -c 1 --include b update --plan` exits `0`, its header reads `$ bake -C packages/b update -f --plan -v`, and the plan selects the project tier alone. With `update -s --plan` the header has no `-f` and all three tiers are selected. Undo the edits with `git -C "${RUN:?}/mono" checkout bakefile.py` and `rm -rf "${RUN:?}/mono/apps"`.
- **Discovery.** From `packages/b/src`, `bake hello` prints `hello from b`, and `bake --help` shows `Using: .../packages/b/bakefile.py`. From `$RUN/mono`, `bake --help` lists `foreach` and the root's commands.
- **Managed content.** `bake foreach -c 1 mc` exits `0`. Each SubBakebook prints "managed content up to date", after a `bake.lock` row that says "written" when it wrote its lock, and `git status --short` shows no new file under `packages/` apart from ignored ones.
- **Units.** `bake foreach check-deploy-units` exits `0`, and each SubBakebook prints the row `✓ packages/<p>  declared by the root bakebook`. `bake check-deploy-units` at the root exits `2` with "No such command", since a root has no such command, and in `packages/a` it exits `1` pointing at `bake foreach`. Then, in the root list, replace `"packages/*"` with `SubBakebook("packages/b", deploy_units=["bee"])` (imported from `bakelib`), keeping `"packages/a"`. A second entry for `packages/b` beside the glob would fail the run before any SubBakebook starts, since the two entries differ in `deploy_units`. `bake foreach check-deploy-units` then fails `packages/b` with the row `✗ packages/b  not declared by the root bakebook ... (it declares: bee)`. Restore the file.
- **Regressed-in.** Tag `v1.0.0` and fetch tags into the bare repo. Guard before each run. With `PR_TITLE="fix: x" PR_NUMBER=7`, `PR_BODY=$'Fix.\n\nRegressed-in: packages/a@v1.0.0' bake check-regressed-in` passes; a bare `v1.0.0` fails naming `packages/a, packages/b`; `packages/c@v1.0.0` fails as not a Deploy unit.
- **Per-unit events.** Guard. With the fake CI and `GITHUB_RUN_ID=201`, run `bake foreach -c 1 deploy`. Each SubBakebook runs `fake-deploy` then `record-event`, and pushes one event, `unit` `packages/<p>`, `env` `default`: `git -C "$RUN/mono-origin.git" ls-tree -r --name-only bake-data` lists `deploys/packages/a/default/...` and `deploys/packages/b/default/...`. Guard, then `bake deploy-report --month "$(date -u +%Y-%m)"` prints a "Repo total" table, one table per unit (`packages/a / default`, `packages/b / default`), and "Deploy breakdown" with a Deploy unit column.
- **Shared uv workspace.** Build a second repo with `git init -q -b main "${RUN:?}/ws"`. Paths below are in it:
    - `pyproject.toml`: project `ws`, `requires-python = ">=3.12"`, `[tool.uv] package = false`, `[tool.uv.workspace] members = ["packages/*"]`. `.gitignore` as above.
    - `cd "${RUN:?}/ws" && uv init -q --lib --name svc-<p> packages/<p>` for `a` and `b`, each with a `bakefile.py` holding `bakebook = PythonSpace()`.
    - Root `bakefile.py`: `class Root(PythonSpace, MetaBakebook): ...` with `sub_bakebooks=["packages/*"]` and `foreach_commands={"setup-dev": ForeachCommand(args=["--no-tiers", "--include", "install-dependencies"]), "update": ForeachCommand(args=["--no-tiers", "--include", "uv-upgrade"])}`, which keeps the drive to the sync steps.
    - `cd "${RUN:?}/ws" && uv add --dev "bakefile[lib] @ $(cat "$RUN/wheel.txt")"`, `cd "${RUN:?}/ws" && uv sync`, and commit with `git -C "${RUN:?}/ws"`. `cd "${RUN:?}/ws" && uv pip list` shows no `svc-` package yet.

    Run these in order, the first two for the members and the last two for the root:
    - `cd "${RUN:?}/ws" && bake foreach -v -c 1 setup-dev`
    - `cd "${RUN:?}/ws" && bake foreach -v -c 1 update`
    - `cd "${RUN:?}/ws" && bake setup-dev --no-tiers --include install-dependencies`
    - `cd "${RUN:?}/ws" && bake update --no-tiers --include uv-upgrade`

    Each exits `0`, every `uv sync` line ends with `--all-packages` (a member's also has `--directory ../..`), and after each run `cd "${RUN:?}/ws" && uv pip list` shows both `svc-a` and `svc-b`. No `.venv` or `uv.lock` appears under `packages/`.

- **Clean.** Run it last, since it deletes the root's `.venv`. Paths below are in `$RUN/mono`. Append `*.log`, `.env`, `/data/`, `/node_modules/` and `/vendor/` to `.gitignore`, and add `"vendor/c"` to `sub_bakebooks`. Create `root.log`, `packages/a/a.log`, `data/junk`, `data/.env`, a git repository `data/clone`, `node_modules/.env`, `vendor/cache/x`, and `vendor/c/` with a copy of `packages/a/bakefile.py` and a `c.log`.
    - `cd "${RUN:?}/mono" && bake -n clean` lists what goes and stays, and deletes nothing.
    - `cd "${RUN:?}/mono" && bake clean` exits `0`. Gone: `root.log`, `data/junk`, `node_modules/` whole with its `.env`, `vendor/cache/`, `.venv`. Kept: `data/.env`, `data/clone/`, `packages/a/a.log`, all of `vendor/c/`.
    - After `cd "${RUN:?}/mono" && uv sync`, `cd "${RUN:?}/mono" && bake -C packages/a clean` removes `a.log`. `cd "${RUN:?}/mono" && bake -C vendor/c clean` exits `0`, deletes nothing and prints "git ignores bakefile.py".
    - `cd "${RUN:?}/mono" && bake clean -a` removes `data/.env` and `vendor/` whole, the source of `vendor/c` included, and still keeps `data/clone/`. Restore with `git -C "${RUN:?}/mono" checkout .`, `rm -rf "${RUN:?}/mono/data"` and `cd "${RUN:?}/mono" && uv sync`.

## Gotchas

- `bake foreach` runs only declared commands. An undeclared one exits `2` before any SubBakebook starts.
- A SubBakebook with no inline header runs on the root's `.venv` through uv's project search; a `.venv` in a SubBakebook folder changes which environment it uses.
- Under the fake CI, each SubBakebook's `record-event` warns that it has no pull request lookup, as in `deploy-events.md`, and `bake foreach deploy` still exits `0`.
- Outside the run folder's cache, every SubBakebook prints uv's "bakefile-* script environments" warning. It comes from the caller's uv cache, not a failure.
