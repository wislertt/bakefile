# 12: Delete `SONAR_TOKEN` and `CODECOV_TOKEN` from GitHub

Status: ready-for-human

**What to build:** Once bakefile, zerv and leetcode-py run green CI with Codecov and Sonar by OIDC, delete the two now-unused repository secrets from each.

**Blocked by:** 04, 05, and each repo synced to a bakefile release containing them

- [ ] Both secrets are gone from bakefile, zerv and leetcode-py
- [ ] Each repo's next CI run still uploads coverage and runs Sonar analysis
