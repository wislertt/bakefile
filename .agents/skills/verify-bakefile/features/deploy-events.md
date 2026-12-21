# Deploy events (DORA)

A bakebook that lists `RootDeployEventsSpace` and `UnitDeployEventsSpace` writes a JSON event per deploy and check in CI, `bake record-deploy-events` commits them to the `bake-data` branch on `origin`, and `bake deploy-report` turns a month of them into DORA tables. `bake mc sync` wires the zerv flow's workflows for it, and `bake check-regressed-in` checks a fix's `Regressed-in:` trailer. A verify run fakes the CI and points `origin` at a local bare repo, so nothing reaches GitHub or PyPI.

## Sub-features

- `de-adopt` puts `RootDeployEventsSpace` and `UnitDeployEventsSpace` in leetcode-py's bases. Then `bake mc sync` writes `record-deploy-events.yml`, `deploy-report.yml` and `regressed-in.yml` and adds the `upload-deploy-event` step to the deploy jobs of `ci.yml` and `cd.yml`, and `bake lint` passes after it.
- `de-capture` makes `bake deploy` write a `deployed` event and `bake check-deploy` a `check-failed` or `check-passed` one, only under a CI context. Outside CI, under `-n` and under `--dry-run`, nothing is written.
- `de-record` covers `bake record-deploy-events [--run-id]`, which commits `deploy-events/` to `bake-data` on origin in one commit and refuses a bad file or a foreign run.
- `de-report` covers `bake deploy-report [--month YYYY-MM]`, which reports known events, a failed-then-fixed release included.
- `de-regressed-in` covers `bake check-regressed-in`, which accepts a trailer naming a tag on origin and refuses the rest.
- `de-units` covers `bake check-deploy-units`, which fails outside a MetaBakebook run and points at `bake foreach`. The monorepo case is in `monorepo.md`.

## How to get to it (user POV)

- `class MyBakebook(RootDeployEventsSpace, UnitDeployEventsSpace, ...)` in `bakefile.py`, then `bake mc sync`.
- `bake deploy`, `bake check-deploy`, `bake record-deploy-events --run-id <id>`, `bake deploy-report --month <YYYY-MM>`, `bake check-regressed-in` (`PR_TITLE`, `PR_NUMBER`, `PR_BODY`), `bake check-deploy-units`.

## Driving it with the sandbox shell

Preconditions:

- The release sweep in `SKILL.md` passed in `$RUN/leetcode-py`. Its `prepare` moved the dev group from `bakefile[lib]>=0.0.113` to the wheel, and `setup-dev -f` and `update -f` did the upgrade. Commit that state in the clone (`git -C "$RUN/leetcode-py" commit -qam "chore: upgrade bakefile"`, with a local `user.name` and `user.email` set in the clone) so the DORA diff stands alone.
- **Bare origin.** `git clone -q --bare "$RUN/leetcode-py" "$RUN/origin.git"`, then `git -C "$RUN/leetcode-py" remote set-url origin "$RUN/origin.git"`. Both `git remote get-url origin` and `git remote get-url --push origin` print `$RUN/origin.git`, and `git config --get-regexp 'pushurl|insteadof'` prints nothing. Move later commits and tags to it with `git -C "$RUN/origin.git" fetch -q "$RUN/leetcode-py" 'refs/heads/*:refs/heads/*' 'refs/tags/*:refs/tags/*'`, never `git push`.
- **Guard.** Before every command that reads or writes origin, run `test "$(git remote get-url origin)" = "$RUN/origin.git"` and stop when it fails. These are `bake deploy` and `bake check-deploy` in every form, since under the fake CI a `deployed` event lists and fetches `bake-data` from origin. They are also `bake record-deploy-events`, `bake deploy-report`, and `bake check-regressed-in`, which lists origin's tags with `git ls-remote`.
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

- **Fake CI.** Write `$RUN/gh-fake.sh` with these exports: `GITHUB_ACTIONS=true`, `GITHUB_REPOSITORY=wislertt/leetcode-py`, `GITHUB_REF=refs/heads/main`, `GITHUB_EVENT_NAME=push`, `GITHUB_RUN_ATTEMPT=1`, `GITHUB_SERVER_URL=https://github.com`, `WORKFLOW_RUN_EVENT=push`, `WORKFLOW_RUN_HEAD_BRANCH=main`, `UV_PUBLISH_URL=http://127.0.0.1:9/`, and `unset GITHUB_TOKEN GH_TOKEN UV_PUBLISH_TOKEN GITHUB_STEP_SUMMARY`. Run each command that needs CI in a subshell that sources it, such as `( . "$RUN/gh-fake.sh"; GITHUB_RUN_ID=101 bake deploy --registry pypi --version 9.0.0 )`, so the exports end with that command. Set `GITHUB_RUN_ID` per run on the command line.

Steps:

- **Adopt.** Run `bake mc sync`, then `bake lint`. Exit codes `0`. `git status --short` shows the three new workflows, changed `ci.yml`, `cd.yml` and `bake.lock`, and `bake lint` leaves the tree as `mc sync` left it. Commit it in the clone and fetch it into the bare repo.
- **No CI, no event.** Guard, then run `bake deploy --registry pypi --version 9.0.0` without the fake CI. Exit code `0`, `STUB upload` printed, `record-event` skipped ("events are recorded only in CI"), no `deploy-events/` folder. `CI=true bake deploy --registry pypi --version 9.0.0` warns that no CI context records the event, and writes none. Under the fake CI, `bake -n deploy --registry pypi --version 9.0.0` and `bake deploy --registry pypi --version 9.0.0 --dry-run` write none either. With no wheel in `dist/`, the `--dry-run` run builds one in its `build-if-needed` step. Run `rm -rf dist` right after it, or that 9.0.0 wheel fails the 9.0.1 deploy's `dist-has-version` step.
- **Release that fails.** Guard. With the fake CI and `GITHUB_RUN_ID=101`, run `bake deploy --registry pypi --version 9.0.0`, then `bake check-deploy --registry pypi --version 9.0.0`. The deploy passes with `STUB upload` and writes one `deployed` file in `deploy-events/`. check-deploy sends one read-only GET to pypi.org, fails (leetcode-py has no 9.0.0) and writes one `check-failed` file. Read the `deployed` file. It holds `repo`, `run_id` `101`, `unit` `default`, `env` `pypi`, `production` `true`, `version` `9.0.0`, and `sha` the clone's `HEAD`.
- **Record.** Guard, then run `bake -n record-deploy-events --run-id 101`. It prints "Would record 2 deploy events on bake-data", and the bare repo is unchanged. Then `bake record-deploy-events --run-id 101` prints "Recorded 2 deploy events on bake-data", and `git -C "$RUN/origin.git" ls-tree -r --name-only bake-data` lists `deploys/default/pypi/...-9.0.0-deployed-101.json` and the `check-failed` one. A second run prints "bake-data already holds the 2 deploy events". Copy the `deployed` file to `$RUN/recorded-deployed.json`, then empty `deploy-events/`.
- **Refusals.** Guard before each, and empty `deploy-events/` before each and after the last. Each one exits `1` and prints "Recorded none of the deploy events."
    - `--run-id abc` prints "Refused --run-id 'abc': not a valid number" and names no file.
    - `--run-id 999`, with `$RUN/recorded-deployed.json` copied back, refuses that file because its run_id `101` is not run 999.
    - A file with `"repo"` edited to another repo, recorded under the fake CI, is refused by its local path.
    - A file whose `time` is a day ahead is refused by its local path, as later than now.
    - A symlink is refused by its local path.
    - A file over 64 KiB is refused by its local path.
    - `$RUN/recorded-deployed.json` copied back with its `sha` changed is refused as "bake-data already holds another event at it". The line names the storage path `deploys/default/pypi/...-9.0.0-deployed-101.json`, not the local file.
    - Two local copies of one event, one with its `sha` changed, refuse the second copy: "Refused <second copy>: <first copy> is another event at deploys/default/pypi/...".
- **Fix release.** Tag the deployed commit `v9.0.0` and fetch tags into the bare repo. Commit `git commit --allow-empty -m "fix: repair the 9.0.0 release" -m "Regressed-in: v9.0.0"` and fetch it into the bare repo. Guard. With the fake CI and `GITHUB_RUN_ID=102`, run `bake deploy --registry pypi --version 9.0.1`. The `deployed` event's `fixes` holds `v9.0.0`, its `range_start` is the 9.0.0 commit, and `lead_time_source` is `git`. Guard, then record with `--run-id 102`: it prints "Recorded 1 deploy event on bake-data". Leave the `deployed` file in `deploy-events/`.
- **Recovery.** Guard. With the fake CI and `GITHUB_RUN_ID=102`, run `bake check-deploy --registry pypi --version 9.0.1`. Its `registry-has-version` step prints `STUB check`, and it writes one `check-passed` file. Guard, then record with `--run-id 102`. It prints "Recorded 1 deploy event on bake-data; it already held the other 1.", since the 9.0.1 `deployed` file is already on `bake-data`. Then empty `deploy-events/`.
- **Report.** Guard, then run `bake deploy-report --month "$(date -u +%Y-%m)"` without the fake CI. Exit code `0`. Stdout starts with `## Deploy report for YYYY-MM: Early figures`, for the month given. It holds one production table headed `### default / pypi (production)` with "Deployment frequency" `2 deploys`, "Change fail rate" `50% (1 of 2)` and a "Failed deployment recovery time (median)" over `1 recovered release`, then "Deploys per Env". With `GITHUB_STEP_SUMMARY="$RUN/summary.md"` and the fake CI, the same report goes to that file and not stdout. `--month 2026-13` exits `2` naming `--month`. The previous month (the default) reports no deploys.
- **Regressed-in.** Guard before each `check-regressed-in` run. First read the Deploy units with `uv run --no-sync python -c 'from bakefile import bakebook; print(sorted(bakebook._get_deploy_units()))'` in the clone. When it prints `['default']`, `PR_TITLE="fix: x" PR_NUMBER=1 PR_BODY=$'Fix.\n\nRegressed-in: v9.0.0' bake check-regressed-in` passes and names the tag. When it lists several units, a bare `v9.0.0` fails and names them, so use `default@v9.0.0` for the passing case. `v9.9.9` fails as not on origin, `9.0.0` and `v9` fail as not a release tag, and a trailer outside the last paragraph fails.
- **Units.** `bake check-deploy-units` exits `1` with "No root MetaBakebook started this bakebook ... bake foreach check-deploy-units".

## Gotchas

- Never push yourself. The bare repo takes commits by `fetch` from the clone. Only bake writes `bake-data`, and only after the guard passed.
- The fake CI lives in a subshell per command and is never exported in the shell. `bake update` or `bake lint` under `GITHUB_ACTIONS=true` runs CI paths. Never set a real token value in it.
- leetcode-py's bakebook has its own `ci` field, which a `CI` variable sets. Set `CI=true` only in the no-context check.
- Lead time reads `bake-data` from origin, so record each run before the next deploy. Otherwise the second deploy's range starts at the last `v*` tag before its commit, or holds `HEAD` alone when no tag precedes it.
- `check-deploy` and the settle step contact pypi.org read-only. With no network they fail, which is an environment limit, not a product failure.
- What a real GitHub remote needs (the `workflow_run` record job, artifact download, the cron report, the pull-request `regressed-in` run) is out of reach here. Report it as not driven.
