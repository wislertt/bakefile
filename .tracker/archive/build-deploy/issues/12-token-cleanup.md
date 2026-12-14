# 12: Token cleanup

Status: resolved

**What to build:** No publish token is left stored anywhere once every repo releases by trusted publishing.

**Blocked by:** 09, 10, 11

- [x] The PyPI, TestPyPI and crates.io API tokens used by bakefile, leetcode-py and zerv are revoked on each site
- [x] `PYPI_API_TOKEN` and `TEST_PYPI_API_TOKEN` are deleted from bakefile's, leetcode-py's and zerv's GitHub secrets, and `CARGO_TOKEN` from zerv's
- [x] The local `publish-token-*` keyring entries are deleted on each Mac
- [x] crates.io's "trusted publishing only" is turned on for zerv
- [ ] The next release of each repo still succeeds

## Comments

2026-12-14: resolved with the last box open. The user revoked the tokens on PyPI, TestPyPI and crates.io. `PYPI_API_TOKEN` and `TEST_PYPI_API_TOKEN` were deleted from bakefile, leetcode-py and zerv, and `CARGO_TOKEN` from zerv (`ZERV_SANDBOX_REPO_TOKEN` kept); no environment secrets held any. The 9 `publish-token-*` entries for bakefile, leetcode-py-sdk, zerv and zerv-version were deleted from this Mac's keychain; the `publish-token-ar-*` Artifact Registry entries belong to other repos and stay. crates.io reports `trustpub_only: true` for zerv. The next release of each repo is not yet out; if one fails, it gets a new ticket. The planned `check-deploy` step in the generated deploy jobs will check those releases.
