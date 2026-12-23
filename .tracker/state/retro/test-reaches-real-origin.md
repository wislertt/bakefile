# Nothing catches a test that reaches the repo's real `origin`

Label: Automated checks
Seen: 2026-12-22

An early version of a test in `tests/integration/fixtures/bakelib/test_data_branch.py` ran in the wrong folder and probably read bakefile's real `origin`. It was fixed before the commit, and no check would have failed.
