# 01: Sync reports content in a dropped editable block

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "Editable blocks" (removing or converting a block must not lose content silently).

## What to build

Prefactor. When a managed template removes an editable block, or turns it into managed text, and the repo's copy of that block holds text, `bake mc sync` names the file and the block and prints the text it is dropping, so the maintainer can move it. Today's behaviour is checked first: if sync already reports this, the ticket adds the test and closes.

## Acceptance criteria

- [x] Main seam: a temp project whose managed file has text in a block the template no longer declares; `mc sync` output names the file, the block and the text. An empty dropped block produces no report.
- [x] A second `mc sync` changes nothing and reports nothing.
- [x] Live: on a `bakebook2` or scratch repo, the report shows at default verbosity. Output in Comments.

## Comments

Before: sync already named the file and block ("is no longer in the template, its content is dropped (git diff shows it)", and "is now inline, its content is dropped"), but not the text, and it reported an emptied block too. Now `_carry_over` in `src/bakelib/managed_content/engine.py` prints the dropped text indented under the note and skips blank blocks. Tests in `TestEditableUpgrade` (`tests/unit/bakelib/spaces/base/test_managed_content.py`).

Live, scratch repo in `/tmp` with a `BaseSpace` whose `ManagedFile.from_text` template drops block `notes` under `DEMO_V2=1`, after filling the block and `bake mc lock`:

```
--- sync v2
! demo.yml: editable block 'notes' is no longer in the template, its content is dropped; move it if you need it:
    owner: platform team
    runbook: docs/runbook.md
✓ demo.yml: written
--- sync v2 again
✓ managed content up to date
```
