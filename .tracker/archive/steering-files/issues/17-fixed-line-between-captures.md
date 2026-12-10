# 17: A template needs a line that is not blank between two captures

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), Where a managed file may be edited (story 77).

## What to build

A template fails to load when only blank text separates two captures (an Editable block or a bakefile value). Today `_check_parts` in `src/bakelib/managed_content/engine.py` refuses only text that is exactly empty, so a blank line passes, and an edit that holds a blank line can then be read into the neighbouring block. The PoC of ticket 16 found this in every workflow template once its comments were removed (see its `## Answer`, "Failures and what would replace the comment"). With the check, an `(editable)` comment is no longer a convention: it is one way to meet a rule the engine checks, and a template author who removes a needed one is told which two blocks touch.

Text that repeats inside a block (the block holds the same line as the fixed text after it) stays a read-time error, as today.

## Acceptance criteria

- [x] Main seam: a template whose two captures have only whitespace between them fails at load, and the message names both captures, as the message for empty text does today.
- [x] The check covers a block after a block, a block after a bakefile value, and a bakefile value after a block.
- [x] Two captures on one line pass when a character that is not whitespace sits between them.
- [x] Every shipped template loads unchanged. A template that fails gets the fixed text it lacks, and the change is listed in Comments.
- [x] "Rules for templates" in `docs/site/bakelib/managed-content.mdx` states the rule, and that an `(editable)` comment is the usual fixed line where a file has no content of bake's own between two blocks.

## Comments

- No shipped template needed fixed text added: all 59 cases of `tests/unit/bakelib/managed_content/test_templates.py` load unchanged with the check on.
- The message for whitespace reads `needs fixed text that is not blank between it and the <capture> before it`. The message for empty text is unchanged.
- The check is by whitespace alone, so it also refuses an inline block at the end of a line followed by a block on the next line, although that split is not ambiguous. No shipped template has that layout.
