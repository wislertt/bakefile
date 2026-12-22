# Nothing drives a real npm deploy

Label: Automated checks
Seen: 2026-12-22
Seen: 2026-12-22

`NpmPublisher` has only unit tests with a fake npm: nothing under `tests/integration/` or `tests/e2e/` runs an npm deploy.

verify-bakefile has no page for one either, since leetcode-py, the repo it drives, is a Python package.
