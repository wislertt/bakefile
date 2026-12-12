# 04: Codecov uploads by OIDC

Status: resolved

**What to build:** The Python Space's Codecov CI step uploads with OIDC (`use_oidc`) and declares `id-token: write` instead of `CODECOV_TOKEN`, so the token can later be deleted from GitHub.

**Blocked by:** 03

- [x] No rendered workflow mentions `CODECOV_TOKEN`
- [x] The test job and its callers grant `id-token: write` when the Codecov step is selected
- [x] Snapshots updated for every Python Space variant
- [ ] bakefile's own CI uploads coverage by OIDC on the PR

## Comments

- 2026-12-12: bakefile's own `.github/workflows/{ci,cd,test}.yml` are synced to upload by OIDC, but the branch is not pushed yet, so the last box waits for the PR's CI run.
