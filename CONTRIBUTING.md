<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# Contributing

## Read first

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff to one.
- Read `docs/agents/pstack/comment-sicko.md` and `docs/agents/pstack/unslop.md` before reviewing a diff.
- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.
- Read `docs/adr/` before changing a decision already made.

## Setup and checks

- Install [mise](https://mise.jdx.dev/installing-mise.html), then the `bake` CLI: `mise trust` and `mise install` when the repo's mise config lists bakefile, else `mise use -g uv 'pipx:bakefile[extras=locked]'`. The alternative is `uv tool install "bakefile[locked]"`. [Set up a fresh clone](https://bakefile.wisl.dev/getting-started/installation#set-up-a-fresh-clone) has the details.
- Set up the repo: `bake setup-dev`, which needs only mise. `-s` also updates the machine's own packages (macOS only for now), and `-f` runs only the project steps, once the tools are installed.
- Quick automated checks (before you commit): `bake lint`.
- Automated checks (before you open a pull request): `bake test`. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
- Integration tests (before you open a pull request): `bake test-integration`.
- Update tools and dependencies: `bake update`.
- Every other command: `bake --help`.

## Workflow

- Releases are cut from the `main` branch.
- CI runs these checks on a pull request: `test`, `lint`, `semantic-pull-request`.
- CI gives each pull request a version with zerv.
- On a pull request from a fork, CI skips the generated jobs that deploy or write, such as `tag-pre-release`. A skipped job there is not a failure.
- A push to `main` runs CD: semantic-release cuts the next `vX.Y.Z` tag and a GitHub release when one is due.

## Tickets

A contribution needs no ticket. The maintainer's specs and tickets are in a private repo. Read `docs/agents/issue-tracker.md` before reading or writing one.

## More to read

- Architecture and load flow: [docs/reference/architecture.md](./docs/reference/architecture.md).
- `bake lint --all-tiers` (`-a`) adds the locked-pins guard. `bake test-e2e` runs the end-to-end tests; [tests/README.md](./tests/README.md) says which suite a test belongs in. Targeted runs: `uv run pytest <path>::<test> -v`.
- A tool the repo needs goes in `.mise.toml` when mise can install it. List one it cannot install here, with what needs it: Docker, for the clean-machine test of `bake test-e2e`; a C compiler, for `complexipy` on Linux on Arm.
- Before writing tests, read [tests/README.md](./tests/README.md).
- Unit tests cover every line, and only their coverage is uploaded, so a `codecov/patch` failure means a missing unit test. Each `test` job has a `report` job that uploads it right after, and Codecov posts its result once the Linux and Windows ones are in. To see a change's coverage before CI does, run `bake test --tier unit` and open `htmlcov/`: plain `bake test` measures none.
- After changing a managed template, run `bake update-expected`. It rewrites the `.expected` snapshots and runs `bake mc sync`, in place of `BAKE_UPDATE_EXPECTED=1` by hand.
- To show what a change does to a command's output (`--help`, `--plan`, `-n`), run `bake cli-diff <ref> -- <args>`.
- `bake lint` fails when it had to fix a file. Commit the fixed file with your change, `bake.lock` included after an edit to a managed file, and run it again until it passes.
- To run CI's full OS matrix on a pushed branch before its pull request, run `gh workflow run ci.yml --ref <branch>`. It tags and uploads nothing.
- Dependency bumps, with any small code changes they need, can go in any PR. Give a bump its own PR only when it needs large code changes.
- How a beta or a release candidate is published (maintainers): [docs/reference/releasing.md](./docs/reference/releasing.md).
- Read one CI job's log as soon as that job ends with `gh api --allow-escape-sequences repos/wislertt/bakefile/actions/jobs/<job-id>/logs > <file>`, then grep the file. `gh run view --log --job <job-id>` prints nothing until the whole run ends.
- How to write a GitHub Actions cache step (maintainers): [docs/reference/ci-caching.md](./docs/reference/ci-caching.md).
