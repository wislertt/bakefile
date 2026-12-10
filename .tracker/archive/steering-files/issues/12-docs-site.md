# 12: Docs site: Factories page and the "what goes where" guide

Status: resolved
Blocked by: 05, 06, 10

Spec: [../spec.md](../spec.md), bakefile adoption and docs (stories 65, 68, 69).

## What to build

The Factories page of the docs site is trimmed to what a bake user needs: what a Factory gives, how to set one up, how to change a file through an Editable block or the bakebook class, `ZervFlowFactory`, and the budgets and how to change them. It gains a "what goes where" guide for the user's own content, taken from the design doc's content table. The "trying a pre-release" instructions from this repo's old `CONTRIBUTING.md` move to the site. Design reasons stay in the design doc and are not repeated.

## Acceptance criteria

- [x] The page describes the files as they are after tickets 01 to 11.
- [x] The guide covers every row of the content table in user terms.
- [x] The pre-release instructions are on the site and gone from `CONTRIBUTING.md`.
- [x] No "(planned)" mark is left in the design doc, apart from the dated TODO on the `.claude/CLAUDE.md` link.
- [x] The docs build or link check the repo already runs passes.

## Comments

- Implemented on `steering-files/12`. `docs/site/bakelib/factories.mdx` went from 16,252 to 15,023 characters (2,444 to 1,943 words), in the order: setup, what you get, what goes where, changing a file, `ZervFlowFactory`, budgets and checks, the Shared glossary.
- The page names no file of this repo, so nothing in it depends on ticket 11, which was not merged when this was written.
- "(planned)" marks: the design doc had none left on an item. Three lines still contain the word and stay: the sentence that defines the mark, the retro's report line, and the note that the doc-versus-code test skips a marked row.
- The pre-release instructions are the "Trying one in a repo" list and the "Pre-release lower bounds" paragraph. Both moved to `docs/site/getting-started/installation.mdx` under "Trying a beta or release candidate". Their old heading is gone from `CONTRIBUTING.md`; ticket 11 moved the rest of it to `docs/reference/releasing.md`.
- Checks: `bake mc sync`, `bake lint`, `uv run pytest tests/unit/bakelib/factories -q` and `bake docs-check` (`mint broken-links`, the check `bake lint --slow` runs).
