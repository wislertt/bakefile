# 03: Tokens and dry runs

Status: resolved

**What to build:** `bake deploy` with no token uploads by trusted publishing in CI and fails at once elsewhere; `bake -n deploy` only prints; `bake deploy --dry-run` runs the Registry tool's own check without a token. No publish token is cached anywhere. See the spec's "Tokens, dry runs and uploads".

**Blocked by:** 02

- [x] Without a token, a PyPI or TestPyPI `deploy` runs `uv publish --trusted-publishing always`
- [x] Outside GitHub Actions, `deploy` with no token fails before the upload with "No token: deploy runs from CI by trusted publishing, or pass --token."
- [x] `--token` and `BAKE_PUBLISH_TOKEN` still upload with a token
- [x] `bake -n deploy` prints the commands, reads no secret, writes nothing to the vault and uploads nothing, with or without `--token`
- [x] `bake deploy --dry-run` (long form only) builds as needed and runs `uv publish --dry-run` with no token; with `-n` as well, only printing happens
- [x] A missing token no longer means a registry dry run
- [x] The `publish-token-*` vault cache, `SecretUtils` on `BaseLibSpace` and the retry on an auth failure are removed
- [x] Tests at the commands seam cover the above
- [x] Docs describe trusted publishing, `--token`, `--dry-run` and `-n` for `deploy`
