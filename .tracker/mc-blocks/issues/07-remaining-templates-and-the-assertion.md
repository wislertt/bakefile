# 07: The remaining Templates, and the no-comment assertion

**What to build:** Everything else bake ships loses its `(editable)` comments, and a test keeps it that way. `with:` of the trivy-action step becomes fixed text, with `trivy_scan_with` holding only the inputs. `gitleaks_env` with `gitleaks_steps`, `extends` with `repo` in `renovate.json5`, and `oxfmt.config.ts` take the layouts recorded in ticket 01. `.gitignore` and the last block of `.pre-commit-config.yaml` each keep one plain comment line with ticket 01's wording, and the gitignore code finds the cached stack section by the new line. The generated options blocks of the git hooks carry no comment.

The template suite then asserts that no rendered case contains an `(editable)` comment.

**Blocked by:** 01, 06 (06 only because both rewrite the same expected files)

**Status:** ready-for-agent

- [ ] No shipped Template, generated git hook entry or generated zerv section contains an `(editable)` comment
- [ ] The template suite fails when a rendered case contains one
- [ ] The trivy Template hook still inserts inputs inside the block
- [ ] `oxfmt.config.ts` is unchanged by oxfmt after a sync, with empty and with filled blocks
- [ ] The gitignore stack section is found and refreshed with the new plain line
- [ ] Lines another tool appends to `.gitignore` still land in its block
- [ ] Every case passes the template suite, oxfmt and jactionlint, with its `.expected` file regenerated
- [ ] The managed-content page drops every sentence that names an `(editable)` comment in these files
