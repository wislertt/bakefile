# 12: Delete `SONAR_TOKEN` and `CODECOV_TOKEN` from GitHub

Status: resolved

**What to build:** Once bakefile, zerv and leetcode-py run green CI with Codecov and Sonar by OIDC, delete the two now-unused repository secrets from each.

**Blocked by:** 04, 05, and each repo synced to a bakefile release containing them

- [x] Both secrets are gone from bakefile, zerv and leetcode-py
- [x] Each repo's next CI run still uploads coverage and runs Sonar analysis

## Comments

- 2026-12-12: Both secrets are deleted from bakefile, zerv and leetcode-py (`gh secret list` in each). The SonarQube Cloud user token `github-actions` is revoked, and each repo's Codecov upload token is regenerated.
- 2026-12-12: zerv and leetcode-py are synced to bakefile 0.0.107 on branch `chore/upgrade-bakefile-0.0.107` in each. Until those land, their `main` CI fails the Sonar step. The second box waits on the CI of those changes.
- 2026-12-12: With no token, coverage uploads and Sonar analysis pass everywhere: `codecov/patch` and SonarCloud Code Analysis on zerv (72 checks passed) and leetcode-py (14 passed) before they merged, and bakefile's CI on the bakefile 0.0.107 change. Resolved.
