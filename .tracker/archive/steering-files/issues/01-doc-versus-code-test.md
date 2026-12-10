# 01: Doc-versus-code test

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), Checks and folders (stories 57, 58).

## What to build

Prefactor. A test reads the part tables of the Factory design doc (`src/bakelib/factories/README.md`) and compares them with what a composed Factory bakebook declares: the managed file paths, the Editable block names and the Template hook names. A difference fails the test and names the item and the side it is missing from. An item the doc marks "(planned)" is skipped, so the doc can lead the code. Every later ticket proves itself by removing its marks and keeping this test green.

## Acceptance criteria

- [x] The test passes on the doc and code as they are today.
- [x] Renaming an Editable block or a Template hook in a template, or removing a managed file, fails the test with a message that names the item.
- [x] A row or bullet marked "(planned)" is not compared.
- [x] The doc's step 6 of "Adding or changing a file" loses its "(planned)" mark.

## Comments

- 2026-12-08: built as `tests/unit/bakelib/factories/test_design_doc.py` on `design_doc_differences` (`tests/utils/design_doc.py`). Only parts tables and file headings carry compared items, so a bullet is never compared, marked or not. A planned name is skipped on both sides: its row does not fail the test before or after its code lands. A managed file the doc does not name fails the test too, so a ticket that adds a file adds its entry (or a planned heading) first.
- `bake lint` in a git worktree failed its `steering` step on a `.git/` path in `tests/README.md`, because `.git` is a file there, and the pre-commit hook blocked the commit. One sentence of `tests/README.md` was reworded to drop the path, as the step asks. Not part of this ticket's scope.
