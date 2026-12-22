# No check catches a test that reaches bakefile's real `origin`

Label: Automated checks
Seen: 2026-12-22

An early version of a test in `tests/integration/fixtures/bakelib/test_data_branch.py` ran in the wrong folder and probably read the real remote. It was fixed before its commit.
