# 01: `GitHubSettingsSpace` writes declared labels and repository settings to `.github/settings.yml`

Status: ready-for-agent

**Blocked by:** None (can start immediately)

**What to build:** A repo maintainer lists `GitHubSettingsSpace` in a root bakebook and `bake mc sync` writes `.github/settings.yml`: a `repository:` section and a `labels:` section, each holding the settings or labels its Spaces declare (sorted, fixed text) above an editable block, and a `repo` catch-all block last. A Space author declares a label with `GitHubLabel` through `_get_github_labels()` and a setting with `GitHubRepositorySetting` through `_get_github_repository_settings()`, composing with `super()`; a bakebook drops or replaces one by filtering the `super()` list. Identical declarations collapse to one entry. Clash errors are ticket 02; zerv flow labels are ticket 03. See the spec's "Names", "Where the code lives", "Declaring" and "The managed file".

- [ ] `GitHubLabel` (`name`, `color`, `description`) and `GitHubRepositorySetting` (`key`, `value` as `bool`, `str` or `int`) are frozen dataclasses exported from `bakelib.spaces.base` and `bakelib`, placed beside `GitHook`.
- [ ] `GitHubLabel` raises at construction on an empty name, a colour that is not six hex digits (a leading `#` gets a message saying to drop it) and a description over 100 characters (seam 3).
- [ ] `BaseSpace` has `_get_github_labels()` and `_get_github_repository_settings()`, each returning an empty list, on a private mixin as `_get_git_hooks()` is.
- [ ] `GitHubSettingsSpace` builds on `BaseSpace` with `files_only` and `repo_root_only`, is exported from `bakelib.spaces.misc` and `bakelib`, and manages `.github/settings.yml` from the template `github-settings.yml`, with blocks `repository`, `labels`, `repo` and hooks `github_repository_settings`, `github_labels`.
- [ ] The bare Space writes YAML null for `repository:` and `labels:`, never an empty list.
- [ ] Declared labels are written as `- name:`, quoted six-digit `color:`, `description:`; declared settings and labels are sorted (labels by name, settings by key), independent of base order; identical declarations (label names compared case-insensitively) are written once.
- [ ] A dropped declaration disappears from the file; edits in the three blocks survive a second sync.
- [ ] Listing the Space with managed content off fails at load, as other files-only Spaces do; listing it in a non-root bakebook fails at load naming the git root.
- [ ] Without `GitHubSettingsSpace`, declarations change nothing and no load check is added.
- [ ] Seam 1 tests (sync on a temp project, file parsed as YAML) cover the above; seam 2 adds the template to `TemplateSuite` with an expected file for the bare Space and the block-name snapshot.
- [ ] Docs: the "GitHub settings" part of `docs/site/bakelib/managed-content.mdx` with items 1 to 4, item 5 for declaring, dropping and replacing, item 6 without the opt-in Space bullet, and item 7; its row in "What each Space manages"; `GitHubSettingsSpace` in the prebuilt Spaces list and the "root bakebook only" list of `docs/site/bakelib/spaces.mdx`.
- [ ] Glossary: **Declared label** and **Declared repository setting** added through `/domain-modeling`.
