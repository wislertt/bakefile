# 07: The remaining Templates, and the no-comment assertion

Status: resolved

**What to build:** Everything else bake ships loses its `(editable)` comments, and a test keeps it that way. `with:` of the trivy-action step becomes fixed text, with `trivy_scan_with` holding only the inputs. `gitleaks_env` with `gitleaks_steps`, `extends` with `repo` in `renovate.json5`, and `oxfmt.config.ts` take the layouts recorded in ticket 01. `.gitignore` and the last block of `.pre-commit-config.yaml` each keep one plain comment line with ticket 01's wording, and the gitignore code finds the cached stack section by the new line. The generated options blocks of the git hooks carry no comment.

The template suite then asserts that no rendered case contains an `(editable)` comment.

**Blocked by:** 01, 06 (06 only because both rewrite the same expected files)

**Status:** resolved

- [x] No shipped Template, generated git hook entry or generated zerv section contains an `(editable)` comment
- [x] The template suite fails when a rendered case contains one
- [x] The trivy Template hook still inserts inputs inside the block
- [x] `oxfmt.config.ts` is unchanged by oxfmt after a sync, with empty and with filled blocks
- [x] The gitignore stack section is found and refreshed with the new plain line
- [x] Lines another tool appends to `.gitignore` still land in its block
- [x] Every case passes the template suite, oxfmt and jactionlint, with its `.expected` file regenerated
- [x] The managed-content page drops every sentence that names an `(editable)` comment in these files

## Comments

- **Developer decision after ticket 01 (overrides the spec): the trivy block is renamed.** The Editable block `trivy_scan_with` is now `trivy_scan_inputs`; the Template hook inside it keeps the name `trivy_scan_with`, so company Spaces keep working. Reason: an edit stored under the old name starts with its own `with:` line and wrote `with:` twice with no note. With the new name it is dropped with the existing dropped-content note, which `test_trivy_inputs_stored_under_the_block_name_with_the_with_line_are_dropped_with_a_note` checks. The managed-content page names the hook as the one exception to "a hook inside a block has the block's name". The upgrade note (ticket 09) lists this rename.
- **The assertion is a method of the suite, called by bakelib's own test.** `TemplateSuite.assert_no_editable_comment(case, project_dir)` fails with the line number and the line; `test_template_renders_no_editable_comment` in `test_templates.py` runs it for every case. It is not part of `assert_clean_and_stable`, since a Template author outside bakelib may still write such a comment.
- **Layouts are those of ticket 01's answer**, with no change: trivy (`with:` fixed, `name:` as the step's last key), gitleaks (`gitleaks_env` above `GITHUB_TOKEN`), renovate (`$schema` between `extends` and `repo`), oxfmt (one `repo` block with default `ignorePatterns: [],`; `ignore` is gone), the two plain lines.
- **oxfmt with empty and filled blocks** is `test_oxfmt_config_with_an_edited_block_is_kept_and_passes_oxfmt` in `test_templates.py` (the block emptied, and the block with a pattern and one more option). A list spread over several lines was not run.
- **Gitignore.** `utils/gitignore.py` finds the cached stack section by `# Your own entries go below` only; the code for the older `# (editable)` line and its test are removed. The banner experiment of ticket 01 (find the section by the `# Lines from bakefile.py` line, so the upgrade sync needs no refetch) is not used: this ticket says the section is found by the new plain line. A note for ticket 09 is in the notes directory (`notes-07.md`): the upgrade sync refetches the section unless the maintainer first changes that one line by hand, which is what was done for this repo's own `.gitignore`.
- **The repo's own Managed files** were synced. `oxfmt.config.ts` lost its stored `ignore` edit with the note, and the `"**/managed/"` pattern was put back by hand in `repo`.
- **Docs.** The drawn-view example on the page is now `.github/renovate.json5` (two blocks, one empty), since `oxfmt.config.ts` has one block. The paragraph on what happens to a file that still has an `(editable)` comment its Template left out (under "Authoring templates"), ADR 0009 and ADR 0011 are left to ticket 09.
