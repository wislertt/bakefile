# 08: Register bakefile's trusted publishers

Status: ready-for-human

**What to build:** PyPI and TestPyPI accept trusted publishing from bakefile's `ci.yml` and `cd.yml`, so the deploy jobs from ticket 07 can upload with no token. One-time manual setup on each site.

**Blocked by:** None (can start immediately)

- [ ] PyPI: a trusted publisher for `wislertt/bakefile`, workflow `cd.yml`
- [ ] PyPI: a trusted publisher for `wislertt/bakefile`, workflow `ci.yml` (release candidates)
- [ ] TestPyPI: a trusted publisher for `wislertt/bakefile`, workflow `cd.yml`
- [ ] TestPyPI: a trusted publisher for `wislertt/bakefile`, workflow `ci.yml` (the `pre-release` label)
