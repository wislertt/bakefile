# 05: The ci `build` job can run on every pull request

Status: resolved

**What to build:** A Library maintainer sets a new ClassVar to ask for the `build` job on every ci run, so every pull request proves all targets build even with no deploy. The default keeps today's behaviour (build only with the deploys that download `dist/`).

**Blocked by:** 01

- [x] With the ClassVar set, ci renders `build` with no deploy job, needing only zerv-versioning
- [x] An always-on build is never gated by a deploy's `when`
- [x] cd is unaffected by the ClassVar
- [x] With the default, rendered output is unchanged
- [x] Tests at the rendered-file seam for both values
- [x] Docs describe the ClassVar
