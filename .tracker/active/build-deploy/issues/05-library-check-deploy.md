# 05: `check-deploy` for Libraries: `registry-has-version`

Status: ready-for-agent

**What to build:** `bake check-deploy --registry R --version V` checks that the release landed: the Registry has V, and, when `dist/` is there, every file in it with the same sha256. See the spec's "`check-deploy` for a Library".

**Blocked by:** 02

- [ ] `BaseLibSpace`'s `check-deploy` takes `--registry` and has one step, `registry-has-version`
- [ ] The Registry's file list for V (names and sha256) comes through one lookup that tests replace with a fake: PyPI and TestPyPI through the JSON API, crates.io through its API
- [ ] A missing version fails; a `dist/` file missing on the Registry fails naming it; a differing sha256 fails naming it; a Registry file not in `dist/` warns
- [ ] Without `dist/`, only the version is checked, and a line says so
- [ ] crates.io is always version only
- [ ] Tests at the Registry lookup seam cover each case without network access
- [ ] Docs describe the check
