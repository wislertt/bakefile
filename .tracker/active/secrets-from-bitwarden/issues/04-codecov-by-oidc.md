# 04: Codecov uploads by OIDC

Status: ready-for-agent

**What to build:** The Python Space's Codecov CI step uploads with OIDC (`use_oidc`) and declares `id-token: write` instead of `CODECOV_TOKEN`, so the token can later be deleted from GitHub.

**Blocked by:** 03

- [ ] No rendered workflow mentions `CODECOV_TOKEN`
- [ ] The test job and its callers grant `id-token: write` when the Codecov step is selected
- [ ] Snapshots updated for every Python Space variant
- [ ] bakefile's own CI uploads coverage by OIDC on the PR
