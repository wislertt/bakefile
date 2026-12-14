# 08: Register bakefile's trusted publishers

Status: resolved

**What to build:** PyPI and TestPyPI accept trusted publishing from bakefile's `ci.yml` and `cd.yml`, so the deploy jobs from ticket 07 can upload with no token. One-time manual setup on each site.

**Blocked by:** None (can start immediately)

- [x] PyPI: a trusted publisher for `wislertt/bakefile`, workflow `cd.yml`
- [x] PyPI: a trusted publisher for `wislertt/bakefile`, workflow `ci.yml` (release candidates)
- [x] TestPyPI: a trusted publisher for `wislertt/bakefile`, workflow `cd.yml`
- [x] TestPyPI: a trusted publisher for `wislertt/bakefile`, workflow `ci.yml` (the `pre-release` label)
