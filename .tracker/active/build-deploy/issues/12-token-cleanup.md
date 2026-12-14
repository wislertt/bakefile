# 12: Token cleanup

Status: ready-for-human

**What to build:** No publish token is left stored anywhere once every repo releases by trusted publishing.

**Blocked by:** 09, 10, 11

- [ ] The PyPI, TestPyPI and crates.io API tokens used by bakefile, leetcode-py and zerv are revoked on each site
- [ ] `PYPI_API_TOKEN` and `TEST_PYPI_API_TOKEN` are deleted from bakefile's, leetcode-py's and zerv's GitHub secrets, and `CARGO_TOKEN` from zerv's
- [ ] The local `publish-token-*` keyring entries are deleted on each Mac
- [ ] crates.io's "trusted publishing only" is turned on for zerv
- [ ] The next release of each repo still succeeds
