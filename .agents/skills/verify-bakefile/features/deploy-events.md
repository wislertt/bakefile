# Deploy events (DORA)

A bakebook that lists `DeployEventsSpace` writes a JSON event per deploy and check in CI, `bake record-deploy-events` commits them to the `bake-data` branch on `origin`, and `bake deploy-report` turns a month of them into DORA tables. `bake mc sync` wires the zerv flow's workflows for it, and `bake check-regressed-in` checks a fix's `Regressed-in:` trailer. A verify run fakes the CI and points `origin` at a local bare repo, so nothing reaches GitHub or PyPI.

## Sub-features

- `de-adopt`: `DeployEventsSpace` in leetcode-py's bases, then `bake mc sync` writes `record-deploy-events.yml`, `deploy-report.yml` and `regressed-in.yml` and adds the `upload-deploy-event` step to the deploy jobs of `ci.yml` and `cd.yml`; `bake lint` passes after it.
- `de-capture`: `bake deploy` writes a `deployed` event and `bake check-deploy` a `check-failed` or `check-passed` one, only under a CI context; outside CI, under `-n` and under `--dry-run` nothing is written.
- `de-record`: `bake record-deploy-events [--run-id]` commits `deploy-events/` to `bake-data` on origin in one commit, and refuses a bad file or a foreign run.
- `de-report`: `bake deploy-report [--month YYYY-MM]` reports known events, a failed-then-fixed release included.
- `de-regressed-in`: `bake check-regressed-in` accepts a trailer naming a tag on origin and refuses the rest.
- `de-units`: `bake check-deploy-units` fails outside a MetaBakebook run and points at `bake foreach` (the monorepo case is in `monorepo.md`).

## How to get to it (user POV)

- `class MyBakebook(DeployEventsSpace, ...)` in `bakefile.py`, then `bake mc sync`.
- `bake deploy`, `bake check-deploy`, `bake record-deploy-events --run-id <id>`, `bake deploy-report --month <YYYY-MM>`, `bake check-regressed-in` (`PR_TITLE`, `PR_NUMBER`, `PR_BODY`), `bake check-deploy-units`.

## Driving it with the sandbox shell

Preconditions:

- The release sweep in `SKILL.md` passed in `$RUN/leetcode-py`: `prepare` moved its dev group from `bakefile[lib]>=0.0.113` to the wheel, and `setup-dev -f` and `update -f` did the upgrade. Commit that state in the clone (`git -C "$RUN/leetcode-py" commit -qam "chore: upgrade bakefile"`, with a local `user.name` and `user.email` set in the clone) so the DORA diff stands alone.
- **Bare origin.** `git clone -q --bare "$RUN/leetcode-py" "$RUN/origin.git"`, then `git -C "$RUN/leetcode-py" remote set-url origin "$RUN/origin.git"`. Both `git remote get-url origin` and `git remote get-url --push origin` print `$RUN/origin.git`, and `git config --get-regexp 'pushurl|insteadof'` prints nothing. Move later commits and tags to it with `git -C "$RUN/origin.git" fetch -q "$RUN/leetcode-py" 'refs/heads/*:refs/heads/*' 'refs/tags/*:refs/tags/*'`, never `git push`.
- **Guard.** Before every command that can push (`record-deploy-events`, `deploy-report`, `deploy`, `check-deploy`), run `test "$(git remote get-url origin)" = "$RUN/origin.git"` and stop when it fails.
- **Upload stub.** Add `DeployEventsSpace` (from `bakelib`) to `MyBakebook`'s bases, and in the class override `_upload_dist(self, registry, token, *, check)` and `_wait_for_registry(self, registry, version)` with bodies that only `console.echo("STUB upload")` and `console.echo("STUB wait")`. Leave `dist/` empty and never run `bake build` or `bake bd`: with no wheel, an unstubbed upload stops before `uv publish`.
- **Fake CI.** Write `$RUN/gh-fake.sh` with these exports and source it only in the commands that need CI: `GITHUB_ACTIONS=true`, `GITHUB_REPOSITORY=wislertt/leetcode-py`, `GITHUB_REF=refs/heads/main`, `GITHUB_EVENT_NAME=push`, `GITHUB_RUN_ATTEMPT=1`, `GITHUB_SERVER_URL=https://github.com`, `WORKFLOW_RUN_EVENT=push`, `WORKFLOW_RUN_HEAD_BRANCH=main`, `UV_PUBLISH_URL=http://127.0.0.1:9/`, and `unset GITHUB_TOKEN GH_TOKEN UV_PUBLISH_TOKEN GITHUB_STEP_SUMMARY`. Set `GITHUB_RUN_ID` per run on the command line.

Steps:

- **Adopt.** Run `bake mc sync`, then `bake lint`. Exit codes `0`; `git status --short` shows the three new workflows, changed `ci.yml`, `cd.yml` and `bake.lock`, and `bake lint` leaves the tree as `mc sync` left it. Commit it in the clone and fetch it into the bare repo.
- **No CI, no event.** Run `bake deploy --registry pypi --version 9.0.0` without the fake CI. Exit code `0`, `STUB upload` printed, `record-event` skipped ("events are recorded only in CI"), no `deploy-events/` folder. `CI=true bake deploy --registry pypi --version 9.0.0` warns that no CI context records the event, and writes none. `bake -n deploy ...` and `bake deploy --registry pypi --version 9.0.0 --dry-run` under the fake CI write none either.
- **Release that fails.** With the fake CI and `GITHUB_RUN_ID=101`: `bake deploy --registry pypi --version 9.0.0`, then `bake check-deploy --registry pypi --version 9.0.0`. The deploy passes with `STUB upload` and writes one `deployed` file in `deploy-events/`; check-deploy sends one read-only GET to pypi.org, fails (leetcode-py has no 9.0.0) and writes one `check-failed` file. Read the `deployed` file: `repo`, `run_id` `101`, `env` `pypi`, `production` `true`, `version` `9.0.0`, `sha` the clone's `HEAD`.
- **Record.** Guard, then `bake -n record-deploy-events --run-id 101`: "Would record 2 deploy events on bake-data", the bare repo unchanged. Then `bake record-deploy-events --run-id 101`: "Recorded 2 deploy events on bake-data"; `git -C "$RUN/origin.git" ls-tree -r --name-only bake-data` lists `deploys/<unit>/pypi/...-9.0.0-deployed-101.json` and the `check-failed` one. A second run prints "bake-data already holds the 2 deploy events". Then empty `deploy-events/`.
- **Refusals.** Each records none and exits `1`, naming the file: `--run-id 999` on a run-101 file; `--run-id abc`; a file with `"repo"` edited to another repo (under the fake CI); a file whose `time` is a day ahead; a symlink; a file over 64 KiB; a copy of a recorded file with one field changed ("already holds another event"). Empty `deploy-events/` after them.
- **Fix release.** Tag the deployed commit `v9.0.0` and fetch tags into the bare repo. Commit `git commit --allow-empty -m "fix: repair the 9.0.0 release" -m "Regressed-in: v9.0.0"` and fetch it into the bare repo. With the fake CI and `GITHUB_RUN_ID=102`: `bake deploy --registry pypi --version 9.0.1`. The `deployed` event's `fixes` holds `v9.0.0`, its `range_start` is the 9.0.0 commit, and `lead_time_source` is `git`. Guard, record with `--run-id 102`.
- **Report.** Guard, then `bake deploy-report --month "$(date -u +%Y-%m)"` without the fake CI. Exit code `0`; stdout starts with "Early figures" and holds one production table headed `<unit> / pypi` with "Deployment frequency" `2 deploys`, "Change fail rate" `50% (1 of 2)` and a "Failed deployment recovery time (median)" over `1 recovered release`, then "Deploys per Env". With `GITHUB_STEP_SUMMARY="$RUN/summary.md"` and the fake CI the same report goes to that file and not stdout. `--month 2026-13` exits `2` naming `--month`. The previous month (the default) reports no deploys.
- **Regressed-in.** `PR_TITLE="fix: x" PR_NUMBER=1 PR_BODY=$'Fix.\n\nRegressed-in: v9.0.0' bake check-regressed-in` passes and names the tag. `v9.9.9` fails as not on origin, `9.0.0` and `v9` fail as not a release tag, and a trailer outside the last paragraph fails. When `_get_deploy_units()` lists several units, a bare `vX.Y.Z` fails and names them: use `<unit>@v9.0.0`.
- **Units.** `bake check-deploy-units` exits `1` with "No root MetaBakebook started this bakebook ... bake foreach check-deploy-units".

## Gotchas

- Never push yourself: the bare repo takes commits by `fetch` from the clone. Only bake writes `bake-data`, and only after the guard passed.
- The fake CI is per command, never exported in the shell: `bake update` or `bake lint` under `GITHUB_ACTIONS=true` runs CI paths. Never set a real token value in it.
- leetcode-py's bakebook has its own `ci` field, which a `CI` variable sets; set `CI=true` only in the no-context check.
- Lead time reads `bake-data` from origin, so record each run before the next deploy, or the second deploy's range starts at the repo's first commit.
- `check-deploy` and the settle step contact pypi.org read-only; with no network they fail, which is an environment limit, not a product failure.
- What a real GitHub remote needs (the `workflow_run` record job, artifact download, the cron report, the pull-request `regressed-in` run) is out of reach here: report it as not driven.
