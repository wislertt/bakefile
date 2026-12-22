# Deploy events (DORA)

A bakebook that lists `RootDeployEventsSpace` and `UnitDeployEventsSpace` pushes a JSON event per deploy and check to the `bake-data` branch on `origin`, in CI and locally, and `bake deploy-report` turns a month of them into DORA tables. `bake mc sync` wires the zerv flow's workflows for it, and `bake check-regressed-in` checks a fix's `Regressed-in:` trailer. A verify run fakes the CI and points `origin` at a local bare repo, so nothing reaches GitHub or PyPI.

## Sub-features

- `de-adopt` puts `RootDeployEventsSpace` and `UnitDeployEventsSpace` in leetcode-py's bases. Then `bake mc sync` writes `deploy-report.yml` and `regressed-in.yml`, gives the deploy jobs of `ci.yml` and `cd.yml` `contents: write`, leaves `security.yml` unchanged, and `bake lint` passes after it. No `record-deploy-events.yml` and no `upload-deploy-event` step.
- `de-capture` makes `bake deploy` push a `deployed` event and `bake check-deploy` a `check-failed` or `check-passed` one, with `source` `github-actions` under the fake CI, `ci` under `CI=true` alone and `local` otherwise. Under `-n` and under `--dry-run`, nothing is pushed.
- `de-pending` covers a refused local push: the event waits in `.git/bake/deploy-events/` and the next deploy or check pushes it.
- `de-report` covers `bake deploy-report [--month YYYY-MM] [--prune]`, which reports known events, a failed-then-fixed release included, and pushes only with `--prune`.
- `de-older-format` covers events of a format bake no longer reads (a lower `schema`, or no `unit`): every reader skips them with one warning, `--prune` deletes them at any age, and a truncated copy goes only by the age git gives it.
- `de-regressed-in` covers `bake check-regressed-in`, which accepts a trailer naming a tag on origin and refuses the rest.
- `de-units` covers `bake check-deploy-units`, which fails outside a MetaBakebook run and points at `bake foreach`. The monorepo case is in `monorepo.md`.

## How to get to it (user POV)

- `class MyBakebook(RootDeployEventsSpace, UnitDeployEventsSpace, ...)` in `bakefile.py`, then `bake mc sync`.
- `bake deploy`, `bake check-deploy`, `bake deploy-report --month <YYYY-MM>`, `bake check-regressed-in` (`PR_TITLE`, `PR_NUMBER`, `PR_BODY`), `bake check-deploy-units`.

## Driving it with the sandbox shell

Preconditions:

- The release sweep in `SKILL.md` passed in `$RUN/leetcode-py`. Its `prepare` moved the dev group from `bakefile[lib]>=0.0.113` to the wheel, and `setup-dev -f` and `update -f` did the upgrade. Commit that state in the clone (`git -C "$RUN/leetcode-py" commit -qam "chore: upgrade bakefile"`, with a local `user.name` and `user.email` set in the clone) so the DORA diff stands alone.
- **Bare origin.** `git clone -q --bare "$RUN/leetcode-py" "$RUN/origin.git"`, then `git -C "$RUN/leetcode-py" remote set-url origin "$RUN/origin.git"`. Both `git remote get-url origin` and `git remote get-url --push origin` print `$RUN/origin.git`, and `git config --get-regexp 'pushurl|insteadof'` prints nothing. Move later commits and tags to it with `git -C "$RUN/origin.git" fetch -q "$RUN/leetcode-py" 'refs/heads/*:refs/heads/*' 'refs/tags/*:refs/tags/*'`, never `git push`.
- **Guard.** Before every command that reads or writes origin, run `test "$(git remote get-url origin)" = "$RUN/origin.git"` and stop when it fails. These are `bake deploy` and `bake check-deploy` in every form, since each pushes its event to `bake-data` on origin, in CI or not. They are also `bake deploy-report`, and `bake check-regressed-in`, which lists origin's tags with `git ls-remote`.
- **Upload stub.** Add `RootDeployEventsSpace` and `UnitDeployEventsSpace` (from `bakelib`) to `MyBakebook`'s bases, add `Step` and `Steps` to its `from bake import` line, and add these overrides to the class. The `# noqa: ARG002` keeps leetcode-py's ruff from failing the unused arguments. The check-deploy stub passes only 9.0.1, so 9.0.0's check still asks pypi.org and fails. Keep `dist/` empty and never run `bake build` or `bake bd`. With no wheel, an unstubbed upload stops before `uv publish`.

    ```python
    def _upload_dist(self, registry: str, token: str | None, *, check: bool) -> None:  # noqa: ARG002
        console.echo("STUB upload")


    def _wait_for_registry(self, registry: str, version: str | None) -> None:  # noqa: ARG002
        console.echo("STUB wait")


    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if version != "9.0.1":
            return steps
        return steps.replace("registry-has-version", run=lambda: console.echo("STUB check"))
    ```

- **Fake CI.** Write `$RUN/gh-fake.sh` with these exports: `GITHUB_ACTIONS=true`, `GITHUB_REPOSITORY=wislertt/leetcode-py`, `GITHUB_REF=refs/heads/main`, `GITHUB_EVENT_NAME=push`, `GITHUB_RUN_ATTEMPT=1`, `GITHUB_SERVER_URL=https://github.com`, `UV_PUBLISH_URL=http://127.0.0.1:9/`, and `unset GITHUB_TOKEN GH_TOKEN UV_PUBLISH_TOKEN GITHUB_STEP_SUMMARY`. Run each command that needs CI in a subshell that sources it, such as `( . "$RUN/gh-fake.sh"; GITHUB_RUN_ID=101 bake deploy --registry pypi --version 9.0.0 )`, so the exports end with that command. Set `GITHUB_RUN_ID` per run on the command line.

Steps:

- **Adopt.** Run `bake mc sync`, then `bake lint`. Exit codes `0`. `git status --short` shows the two new workflows, changed `ci.yml`, `cd.yml` and `bake.lock`, and `bake lint` leaves the tree as `mc sync` left it. Commit it in the clone and fetch it into the bare repo.
- **Dry runs.** Guard. Under the fake CI, `bake -n deploy --registry pypi --version 9.0.0` and `bake deploy --registry pypi --version 9.0.0 --dry-run` push nothing: `git -C "$RUN/origin.git" branch --list bake-data` prints nothing. With no wheel in `dist/`, the `--dry-run` run builds one in its `build-if-needed` step. Run `rm -rf dist` right after it, or that 9.0.0 wheel fails the 9.0.1 deploy's `dist-has-version` step.
- **Release that fails.** Guard. With the fake CI and `GITHUB_RUN_ID=101`, run `bake deploy --registry pypi --version 9.0.0`, then `bake check-deploy --registry pypi --version 9.0.0`. The deploy passes with `STUB upload`. check-deploy sends one read-only GET to pypi.org and fails (leetcode-py has no 9.0.0). `git -C "$RUN/origin.git" ls-tree -r --name-only bake-data` lists `deploys/default/pypi/...-9.0.0-deployed-101.json` and the `check-failed` one. Read the `deployed` file with `git -C "$RUN/origin.git" show bake-data:<path>`. It holds `repo` `wislertt/leetcode-py`, `run_id` `101`, `source` `github-actions`, `unit` `default`, `env` `pypi`, `production` `true`, `version` `9.0.0`, and `sha` the clone's `HEAD`. No `deploy-events/` folder exists in the clone.
- **Local and other CI.** Guard before each. Without the fake CI, `bake deploy --registry pypi --version 9.0.0` pushes one more `deployed` event with `source` `local`, `repo` from origin's URL, `ref` `refs/heads/main`, a UUID `run_id` and `from_pull_request` `false`. With only `CI=true`, the same deploy pushes one with `source` `ci` and the same git facts. With a tracked file edited (undo it after), a local deploy pushes `dirty` `true`, `sha` the clone's `HEAD`, and no `range_start`, `fixes` or `changes`.
- **Pending.** Guard. Write an executable `$RUN/origin.git/hooks/pre-receive` that exits `1`. A local `bake deploy --registry pypi --version 9.0.0` still exits `0`, warns "Kept 1 deploy event in .../.git/bake/deploy-events for the next deploy or check-deploy in this clone to push", and the file is there, untracked. Delete the hook, guard, then a local `bake check-deploy --registry pypi --version 9.0.0` pushes both events in one commit and empties that folder.
- **Fix release.** Tag the deployed commit `v9.0.0` and fetch tags into the bare repo. Commit `git commit --allow-empty -m "fix: repair the 9.0.0 release" -m "Regressed-in: v9.0.0"` and fetch it into the bare repo. Guard. With the fake CI and `GITHUB_RUN_ID=102`, run `bake deploy --registry pypi --version 9.0.1`. The `deployed` event on `bake-data` holds `fixes` `v9.0.0`, its `range_start` is the 9.0.0 commit, and `lead_time_source` is `git`.
- **Recovery.** Guard. With the fake CI and `GITHUB_RUN_ID=102`, run `bake check-deploy --registry pypi --version 9.0.1`. Its `registry-has-version` step prints `STUB check`, and `bake-data` gains one `check-passed` event.
- **Report.** Guard, then run `bake deploy-report --month "$(date -u +%Y-%m)"` without the fake CI. Exit code `0`. Stdout, piped, is plain text with no ANSI code; its first line is a `=` rule holding `Deploy report YYYY-MM: Early figures (can change until <date>)`, for the month given. It holds one production table headed `default / pypi  production` with "Deployment frequency" counting every 9.0.0 and 9.0.1 deploy above, local ones included, a "Change fail rate" of `33% (2 of 6)`, since the Pending step's local check-deploy fails 9.0.0 a second time, and a "Failed deployment recovery time (median)" over `2 recovered releases`, then "Deploy breakdown", whose `By source` line names only the sources that deployed. With `--format markdown`, stdout starts with `## Deploy report for YYYY-MM: Early figures (can change until <date>)` and holds `### default / pypi (production)`. The tip of `bake-data` on origin has not moved. Guard, then run the same command with `--prune`: every event above is recent and at its path, so it exits `0` and the tip still has not moved. With `GITHUB_STEP_SUMMARY="$RUN/summary.md"` and the fake CI, that file gets the Markdown report and stdout the styled one. `--month 2026-13` exits `2` naming `--month`. The previous month (the default) reports no deploys.
- **Older format.** Clone `bake-data` from the bare repo into `$RUN/seed`. Commit there with `GIT_COMMITTER_DATE=2025-01-01T00:00:00Z`: the `deployed-102` event with `unit` deleted from its JSON, at `deploys/pypi/` under its own name; the `deployed-101` event with `schema` `0`, as `deploys/default/pypi/29990101T000000Z-9.9.9-deployed-1.json`; the first 200 bytes of the `deployed-101` file as `deploys/pypi/cut-2025.json`; and `{"schema": 2}` as `deploys/pypi/newer.json`. Then commit, dated now, the `check-passed-102` event without `unit` at `deploys/pypi/` and the same 200 bytes as `deploys/pypi/cut-now.json`. Bring it back with `git -C "$RUN/origin.git" fetch -q "$RUN/seed" bake-data:bake-data`. Guard before each run. `bake deploy-report --month "$(date -u +%Y-%m)"` prints the figures of the Report step, warns once `skipped 3 deploy events of an older format this bake no longer reads`, and warns about `cut-2025.json`, `cut-now.json` and `newer.json` by name. Commit to the clone, fetch it into the bare repo and deploy 9.0.2 under the fake CI: it gives the same one-line warning for 1 event, and its `range_start` is the 9.0.1 commit. `bake -n deploy-report --prune` lists the three older events and `cut-2025.json`, each with its reason, under "Would delete 4 files", and the tip has not moved. `bake deploy-report --prune` deletes those four in one commit, and `cut-now.json` and `newer.json` stay.
- **Regressed-in.** Guard before each `check-regressed-in` run. First read the Deploy units with `uv run --no-sync python -c 'from bakefile import bakebook; print(sorted(bakebook._get_deploy_units()))'` in the clone. When it prints `['default']`, `PR_TITLE="fix: x" PR_NUMBER=1 PR_BODY=$'Fix.\n\nRegressed-in: v9.0.0' bake check-regressed-in` passes and names the tag. When it lists several units, a bare `v9.0.0` fails and names them, so use `default@v9.0.0` for the passing case. `v9.9.9` fails as not on origin, `9.0.0` and `v9` fail as not a release tag, and a trailer outside the last paragraph fails.
- **Units.** `bake check-deploy-units` exits `1` with "No root MetaBakebook started this bakebook ... bake foreach check-deploy-units".

## Gotchas

- Never push yourself. The bare repo takes commits by `fetch` from the clone. Only bake writes `bake-data`, and only after the guard passed.
- The fake CI lives in a subshell per command and is never exported in the shell. `bake update` or `bake lint` under `GITHUB_ACTIONS=true` runs CI paths. Never set a real token value in it.
- leetcode-py's bakebook has its own `ci` field, which a `CI` variable sets. Set `CI=true` only in the other-CI check.
- Lead time reads `bake-data` from origin, so a deploy whose earlier events are still pending starts its range at the last `v*` tag before its commit, or holds `HEAD` alone when no tag precedes it.
- A production deploy under the fake CI looks up each shipped commit's pull request with `gh`. The sandbox has no `gh` login: `env.sh` drops the mise tool folders from `PATH` and points `HOME` at the run, and the fake CI unsets every token. So `record-event` warns `no pull request lookup (gh is not on the path)`, the deploy reads `1 warned` and exits `0`, its `changes` hold `source` `unlinked`, and the report shows lead time `n/a` with "Left out of lead time: ... not linked to a pull request". Expected, not a failure.
- With `gh` on the path but not logged in, the warning reads `no pull request lookup (gh is not logged in)` instead (not driven).
- A local deploy to the bare repo makes no lookup and does not warn.
- `check-deploy` and the settle step contact pypi.org read-only. With no network they fail, which is an environment limit, not a product failure.
- What a real GitHub remote needs (the push with the token `actions/checkout` persists, the rulesets the Settings app applies, the cron report, the pull-request `regressed-in` run, the pull request lookup through `gh` with a token) is out of reach here. Report it as not driven.
