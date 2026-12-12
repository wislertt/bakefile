# 01: Enable SonarQube Cloud secretless analysis

Status: resolved

**What to build:** In SonarQube Cloud, an org admin turns on secretless analysis and binds bakefile's project (and zerv's and leetcode-py's) to its GitHub repository, so a CI job can get a short-lived Sonar token by OIDC instead of `SONAR_TOKEN`. See the spec's Further Notes.

**Blocked by:** None (can start immediately)

- [x] Secretless analysis is enabled for the org
- [x] bakefile, zerv and leetcode-py's Sonar projects are bound to their GitHub repositories
