# 05: SonarQube Cloud by secretless analysis

Status: resolved

**What to build:** The Python Space's Sonar CI step gets its token from SonarQube Cloud's auth action by OIDC before the scan, and declares `id-token: write` instead of `SONAR_TOKEN`. Action versions are pinned by SHA.

**Blocked by:** 01, 03

- [x] No rendered workflow mentions `SONAR_TOKEN`
- [x] The no-Sonar variant gets no OIDC permission from Sonar
- [x] Snapshots updated for every Python Space variant
- [x] bakefile's own CI runs Sonar analysis by OIDC on the PR

## Comments

- 2026-12-12: The CI box stays unticked: it can only be checked once the integration branch is pushed and its PR runs. bakefile's own `test.yml`, `ci.yml` and `cd.yml` are regenerated with the auth step and `id-token: write`. The scan now passes `sonar.organization` and `sonar.projectKey` from the auth action's outputs, as the action's README shows, so a repo no longer needs them in `sonar-project.properties`.
- 2026-12-12: Ticked: in the PR CI run 48929807987, `sonarqube-auth` and the scan passed (`EXECUTION SUCCESS`) with no `SONAR_TOKEN`.
