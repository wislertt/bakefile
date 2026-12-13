# 10: leetcode-py switches

Status: ready-for-human

**What to build:** leetcode-py releases through the generated deploy jobs by trusted publishing. The work happens in leetcode-py; this ticket tracks it.

**Blocked by:** 09

- [ ] leetcode-py's bakelib is bumped to the release from ticket 09 and synced; `publish.yml` is gone and the deploy jobs are rendered
- [ ] PyPI and TestPyPI trusted publishers are registered for leetcode-py's workflows that deploy
- [ ] Any `bake publish` or `bake assert-deploy` call in leetcode-py is replaced
- [ ] A real release succeeds by trusted publishing, and `check-deploy` passes against it
