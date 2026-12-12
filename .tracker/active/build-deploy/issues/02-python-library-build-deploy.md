# 02: Python Library: `build`, `deploy` and `bd` replace `publish`

Status: ready-for-agent

**What to build:** A Python Library runs `bake build --version V` to build into `dist/`, then `bake deploy --registry R` to upload what is there, or `bake bd` for both; `bake publish` still works as a deprecated alias of `bd`. Token handling stays as today here; ticket 03 changes it. See the spec's "Versions" and "Build steps and the Registry upload".

**Blocked by:** 01

- [ ] `BaseLibSpace` derives from `BaseVersionedDeployableSpace`; its `deploy` takes `--registry` and `--token` and takes no `--version`
- [ ] `PythonLibSpace`'s build is named steps (clean `dist/`, `uv-build` inside the version bump context); `deploy` uploads `dist/` without rebuilding
- [ ] The build half of the `Publisher` classes is gone; the upload half is a small per-Registry class (command, "already exists" match, auth failure match)
- [ ] `deploy` on an empty `dist/` fails with "dist/ has no wheel. Run 'bake build' first."
- [ ] "File already exists" counts as success
- [ ] Each Library Space validates its own `--registry` values
- [ ] `publish` is a deprecated alias of `bd` with the same options, under a Migration with an expiry
- [ ] A zerv-shaped child overriding `_get_build_steps(version, target, **options)` swaps `uv-build` for its own step and adds a step for one target only, with no private method overridden
- [ ] Tests at the commands seam cover the above
- [ ] Docs describe `build`, `deploy`, `bd` and the `publish` deprecation for Libraries
