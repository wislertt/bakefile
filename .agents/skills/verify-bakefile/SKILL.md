---
name: verify-bakefile
description: "Verify the bakefile wheel the way a user meets it. Builds it from the checkout, installs its bake, bakefile and bf as a uv tool, runs the e2e tests against it, then drives setup-dev, update, lint and test in a clean clone of leetcode-py. Use before a bakefile PR is called ready (touched features) and before the merge to main of a risky change (every feature)."
---

# Verify bakefile

The unit is the `bakefile` wheel that a merge to `main` publishes to PyPI: the `bake`, `bakefile` and `bf` entry points, and bakelib, which downstream repos import from their `bakefile.py`. This skill drives that wheel, never the checkout's `.venv`. The feature map is `features/README.md`; read it before driving.

## Artifact

- A wheel built from the checkout as it is (uncommitted changes included), stamped `0.0.0+checkout` so it cannot pass for the editable checkout (`0.0.0`).
- Installed with `uv tool install "bakefile[locked] @ <wheel>"`, the uv alternative `CONTRIBUTING.md` gives a user, into a run folder outside the checkout.
- The consumer is a fresh clone of `https://github.com/wislertt/leetcode-py`, a Project-level `PythonLibSpace` downstream with managed content, whose dev group then takes `bakefile[lib] @ <wheel>`.
- One helper does all three. Pick a run folder outside the checkout (`RUN`) and run, from the checkout:

```sh
.agents/skills/verify-bakefile/scripts/prepare "$RUN"
```

It prints `$RUN/env.sh`. It accepts only a folder outside the checkout that is new, empty or prepared from this checkout: the marker it writes there, `.verify-bakefile-run`, names the run folder and the checkout. A new folder needs an existing parent, and the path you give has no `..` and no newline. It refuses any other before it creates or changes anything. The e2e tests build the same wheel the same way (`build_bakefile` in `tests/utils/startup_e2e.py`).

## Launch

- Start each drive in a fresh shell: `. "$RUN/env.sh" && cd "$RUN/leetcode-py"`.
- `env.sh` points `HOME` and every `XDG_*` folder at `$RUN/home`, so mise, uv Python, uv tools and the pre-commit cache install into the run folder, and the user's own mise config and tools are neither read nor changed. It drops the caller's `MISE_*` variables, and the mise tool folders and cargo's `bin` from `PATH` (keeping the caller's `uv`, and its `uvx` when present, last), stops mise's config search at `$RUN`, drops the variables that move a tool's folder or settings out of `HOME` (`CARGO_*`, `RUSTUP_*`, `UV_*`, `NPM_*`, `BUN_*`, `PRE_COMMIT_*` and the others `scripts/prepare` lists), so `rustup` and the rest change only the run's copies, puts the wheel's `bake` first on `PATH` and the run's own mise shims next, trusts the clone's `.mise.toml`, and sets `BROWSER=/usr/bin/false` and `NO_COLOR=1`.
- `env.sh` passes on a `GITHUB_TOKEN` (or `GH_TOKEN`, as `GITHUB_TOKEN`) already set in the caller's environment, and no other credential. Never read a token from `gh`, the keychain or any secret store. With no token set, `update`'s `actions-up` step may hit GitHub's anonymous rate limit: record that as an environment limit, not a bakefile failure.
- Never run `env`, `printenv` or `set -x` in a sweep: they print token values. Evidence holds token names only, never values.
- Run `bake setup-dev` and `bake update` plain: their tools and project tiers stay inside `$RUN`. Their platform tier (`-s`, `-a`) runs `brew update`, `brew upgrade` and `brew cleanup`, which change the whole machine whatever `HOME` is. Run a platform tier only on a machine you may change.
- Two runs never share a run folder. Never drive the checkout or a clone you did not make.

## Doctor

Run before the first drive and after any failed one:

```sh
. "$RUN/env.sh" && cd "$RUN/leetcode-py" && command -v bake bakefile bf && bake --version
```

Pass only when every path is under `$RUN/built/built/bin/` and `bake --version` prints `bake 0.0.0+checkout from $RUN/leetcode-py/.venv/...`: the first process is the installed wheel, and the project's environment runs the same build. A path inside the checkout or a plain `0.0.0` means the checkout is being driven: stop.

## E2E first

- In the checkout, run `uv run pytest tests/e2e --ignore tests/e2e/examples -n auto`. It builds the wheel, installs it with `uv tool install` and runs the startup, bakelib, registry and run areas against it. Off Ubuntu the run is partial: on macOS about a third of the tests skip, since the full startup matrix runs only on Ubuntu (or with `STARTUP_E2E_FULL=1`) and one registry test needs cargo. The PR's CI `test-e2e` job on Ubuntu is the full check, so take the skipped areas' result from there.
- The examples area runs in the PR's CI `test-e2e` job (`bake test-e2e`, every area); take its result from there. It runs plain `bake setup-dev` and `bake update`, which install and upgrade the machine's own mise tools (no brew step), so run `test_python_package.py` locally only on a machine you may change. `test_clean_machine.py` needs only Docker and changes a container alone.
- Then read the coverage marks in `features/README.md` and drive only the sub-features marked `drive`.
- When a check you drove proves stable, move it into the e2e tests and mark it `e2e` in the map. There is no separate verify command.

## Drive

Each feature file has the recipe. The release sweep, in order, in the clone:

```sh
bake setup-dev -v
bake update -v
bake lint
bake test
```

Then `git status --short` and `git diff --stat` in the clone: `update` may rewrite `uv.lock`, `bake.lock`, managed files and action pins, and `lint` must leave the tree as `update` left it. Drive the `bakefile` and `bf` recipes in `features/bakefile-cli.md` from the clone too.

After the release sweep, drive `features/deploy-events.md` in the same clone, whose first precondition commits the sweep's state. Drive `features/monorepo.md` in its own `$RUN/mono` and `$RUN/ws`. Both pages fake GitHub Actions and point `origin` at a local bare repo, so follow their safety preconditions to the letter. Drive `features/secrets.md` last, in its own `$RUN/secrets`, only through its own `env.sh`.

## Evidence

- Write each drive's command, exit code, stdout and stderr to `$RUN/evidence/<feature>-<step>.log`: `cmd > "$RUN/evidence/x.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/x.log"`.
- Keep the doctor output, `git status --short` and `git diff --stat` of the clone after each mutating step, and `bake --version`.
- Judge by side effects as well as exit codes: the files a step wrote, the venv it built, the hooks it installed.
- Copy `$RUN/evidence/` out of the run folder, to the session's scratch folder, before cleanup.

## Cleanup

- From the checkout, run `.agents/skills/verify-bakefile/scripts/cleanup "$RUN"`, never `rm -rf` by hand. Only bake's background deletion of orphaned script environments can outlive a command. It works in the run's own uv cache and ends by itself, so when the script fails on a folder that is not empty, run it again.
- Then check the evidence copy still exists.

## PR evidence

End the run with one bullet for the PR body's Evidence section, in this form and nothing more; a rerun replaces it, and it names no local path and no token count:

`- **Verification sweep** (verify-bakefile, <model>, at <short sha>): <N of M areas pass>. <Defects found, and where each was fixed, or "none">. <Environment limits, or nothing>.`

## Helpers

- `scripts/prepare <run-folder> [--no-clone]`: builds and installs the wheel, writes `env.sh`, clones leetcode-py onto the wheel. Shown under Artifact. `--no-clone` leaves the clone out, for a run of `features/secrets.md` alone.
- `scripts/prepare-secrets <run-folder>`: builds the sandbox of `features/secrets.md` in `$RUN/secrets`, afresh each time.
- `scripts/cleanup <run-folder>`: deletes the run folder. It deletes only a folder that holds this checkout's marker, so it refuses an empty or missing one too, and takes the same paths as `prepare`. Shown under Cleanup.
- `scripts/run-folder.sh`: the path and marker checks, sourced by both.

## Gates

- Touched features, before a PR is called ready: the features whose entry points the branch changes (`git diff main...HEAD`), driven as above.
- E2E in CI on every PR: the `test-e2e` job of `.github/workflows/test.yml` runs `bake test-e2e`, against the built wheel.
- Every feature, before the merge of a risky change, one that deletes data, pushes, handles secrets, or changes how bake installs, starts or restarts: every sub-feature marked `drive`, with the `e2e` marks taken from CI. Every merge to `main` can release to PyPI (semantic-release in `cd.yml`), so this full sweep runs before the merge the user approves. It runs on Opus. For any other change, the touched features are enough: a full sweep costs millions of tokens.
- A feature's map entry is updated inside the PR that changes the feature, through `maintain-verification-skill` (in agent-home's `.agents/skills/`).

## Wrong turns

When a step of this skill, its feature map or the skill that made it led you wrong, write each case as a line in the session's debrief, as the repo's debrief doc says:

- A step or map entry that was wrong or stale when run: **Stale steering**, naming the file, even when you fixed it in the same PR.
- A wrong verdict, a pass on a broken feature or a fail on a working one, found by this session or a later one: the fact starts `wrong verdict:`, under **Stale steering** when the fix is in the skill or map and under **Automated checks** when it is in the e2e tests. A wrong verdict is a wrong result, so the retro routes it at once.
- A drive step you did by hand that a helper or an e2e test could do: **Slow**.
- A mistake traced to `create-verification-skill` or `maintain-verification-skill`: the label of the fix it needs, with the fact naming that agent-home skill, so a retro in another repo routes it to agent-home.
