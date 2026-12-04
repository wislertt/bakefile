# 03: Trivy ignorefile setting

**What to build:** A project using Trivy gets its YAML ignore file honoured by `bake scan` without copying the scan method (spec: Settings, user stories 28, 29).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `TrivySpace` has a `trivyignore_file` class attribute, default `.trivyignore.yaml`
- [x] `bake scan` passes `--ignorefile <file>` when the setting is set and the file exists, and nothing extra otherwise
- [x] Setting it to None never passes the flag
- [x] Dry-run tests cover: file present, file absent, custom name, None
- [x] Docs mention the setting

## Comments

- The file is checked relative to the working directory, as `BaseNodeSpace` does for `package.json`. `trivyignore_file` is a `ClassVar[str | None]`, like `jactionlint_profile`.
