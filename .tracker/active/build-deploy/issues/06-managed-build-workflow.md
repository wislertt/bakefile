# 06: Managed `build.yml` with a `targets` matrix

Status: ready-for-agent

**What to build:** A Library repo gets a managed `build.yml` that runs `bake build --version V` per leg and uploads `dist/` as an artifact. One leg by default; a project lists more with `_get_build_targets()`, so zerv's 8-leg matrix fits without detaching the file. It ships beside `publish.yml`, which ticket 07 removes. See the spec's "Generated CI".

**Blocked by:** 02

- [ ] `build.yml` takes a `version` and a `targets` input; the job's matrix comes from `targets` as JSON
- [ ] `_get_build_targets() -> list[BuildTarget]` with `BuildTarget(os, target)`; the default is one leg on `ubuntu-latest` with no target
- [ ] Each leg runs `bake build --version V`, adding `--target T` when set, and uploads `dist-<target>`, or `dist-default` with no target
- [ ] It keeps `publish.yml`'s `install` template hook and editable blocks (runner, timeout, pins, extra steps)
- [ ] setup-path adds `.venv/Scripts` on Windows and `.venv/bin` elsewhere
- [ ] `RustSpace` fills the `install` hook with the Windows rustup fix and the cargo cache
- [ ] Tests at the rendered-files seam cover the one-leg and the 8-leg matrix and `RustSpace`'s hook
- [ ] The managed-content docs describe `build.yml` and its input
