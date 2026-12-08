<!-- managed by bakefile; edit only the parts marked "editable" -->

# Contributing

## Read first

- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `GLOSSARY-MAP.md` and the glossaries it lists before naming something new.
- Read `docs/adr/` before changing a decision already made.

## Setup and checks

- Set up the repo: `bake setup-dev`.
- Quick check: `bake lint`.
- Slow check: `bake lint --slow`, then `bake test`.
- Update tools and dependencies: `bake update`.
- Every other command: `bake --help`.

## Workflow

- Releases are cut from the `main` branch.
- CI runs these checks on a pull request: `test`, `lint`.
- CI gives each pull request a version with zerv.
- A push to `main` runs CD: semantic-release cuts the next `vX.Y.Z` tag and a GitHub release when one is due.

## Tickets

Work is tracked as markdown files under `.tracker/`, committed to git. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.

## More to read

<!-- (editable) this repo's own docs: architecture, tests, maintainer procedures -->

- Architecture and load flow: [docs/reference/architecture.md](./docs/reference/architecture.md).
- `bake lint --all-tiers` (`-a`) runs every tier, as CI does, and so adds the locked-pins guard. `bake test-integration` runs the slow tests, and `bake test-e2e` the end-to-end tests (see [tests/README.md](./tests/README.md)). Targeted runs: `uv run pytest <path>::<test> -v`.
- Before writing tests, read [tests/README.md](./tests/README.md).
- Dependency bumps, with any small code changes they need, can go in any PR. Give a bump its own PR only when it needs large code changes.
- How a beta or a release candidate is published (maintainers): [docs/reference/releasing.md](./docs/reference/releasing.md).
- How to write a GitHub Actions cache step (maintainers): [docs/reference/ci-caching.md](./docs/reference/ci-caching.md).
