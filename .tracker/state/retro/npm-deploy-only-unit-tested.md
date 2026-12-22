# Nothing runs an npm deploy beyond a fake npm

Label: Navigation
Seen: 2026-12-22
Seen: 2026-12-22

`NpmPublisher` has only unit tests with a fake npm: no file under `tests/integration/` or `tests/e2e/` runs an npm deploy, and `.agents/skills/verify-bakefile/features/` has no page for one, since the repo it drives is a Python package.
