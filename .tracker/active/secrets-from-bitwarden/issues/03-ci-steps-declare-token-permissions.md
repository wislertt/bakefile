# 03: CI steps declare token permissions

Status: resolved

**What to build:** A CI step can declare the GitHub token permissions it needs (such as `id-token: write`), the way it declares secrets today. The shared test and lint workflow grants the union of its selected steps' permissions on the job that runs them, and the managed callers (`ci.yml`, `cd.yml`) grant the same permissions on the job that calls it. Dropping a step drops its permission. No real step declares one yet.

**Blocked by:** None (can start immediately)

- [x] A step that declares `id-token: write` renders that permission on the shared workflow's job and on the calling jobs in `ci.yml` and `cd.yml`
- [x] With that step dropped, no such permission is rendered
- [x] Rendered workflows for steps that declare no permission are unchanged
- [x] Covered by managed-content snapshot tests
