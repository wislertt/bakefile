# 05: SonarQube Cloud by secretless analysis

Status: ready-for-agent

**What to build:** The Python Space's Sonar CI step gets its token from SonarQube Cloud's auth action by OIDC before the scan, and declares `id-token: write` instead of `SONAR_TOKEN`. Action versions are pinned by SHA.

**Blocked by:** 01, 03

- [ ] No rendered workflow mentions `SONAR_TOKEN`
- [ ] The no-Sonar variant gets no OIDC permission from Sonar
- [ ] Snapshots updated for every Python Space variant
- [ ] bakefile's own CI runs Sonar analysis by OIDC on the PR
