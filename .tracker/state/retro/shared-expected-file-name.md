# Two Spaces that render one `from_text` file share one `.expected` name

Label: Automated checks
Seen: 2026-12-20 (`dora/debriefs/2026-12-20-05-implement.md`)

`TemplateSuite` in `src/bakelib/managed_content/testing.py` names a `ManagedFile.from_text` file's expected file by its template alone, so two Spaces that render one file (such as `deploy-crates.yml`) with different text write the same `.expected` file, and `bake update-expected` lets the last one win.
