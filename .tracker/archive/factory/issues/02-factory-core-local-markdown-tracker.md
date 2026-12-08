# 02: Factory core with the local-markdown ticket tracker

Status: resolved
Blocked by: 01

Spec: [../spec.md](../spec.md), "Composing a Factory", "Steering files", "Factory core" and "`AGENTS.md` shape".

## What to build

A repo lists `BaseFactory` and `LocalMarkdownTrackerFactory` as bases and gets a Factory. `BaseFactory` checks at load that the ticket tracker slot is filled exactly once, in any base order, and a subclass of a variant fills it once. `bake mc sync` writes `docs/agents/issue-tracker.md` and `docs/agents/triage-labels.md` (from the variant), `docs/agents/domain.md` in today's single-context wording (ticket 05 rewrites it), `AGENTS.md` (managed header, one editable `body` block with a short default stub, then the Agent skills section: Issue tracker and Triage labels paragraphs from the variant, Domain docs from `BaseFactory`), and the `.claude/CLAUDE.md` link to `AGENTS.md`. The repo slug is a bakefile value.

Port the core and variant from `a723b38` (applies unchanged per the prototype), register the exports in bakelib's lazy export table (ADR 0022), fix the two stale test lines (`pre-commit` moved to `PreCommitSpace`; `bake_manage_content` is a `ClassVar`), and write the templates from bakefile's current hand-written `docs/agents/*.md` and `AGENTS.md`, not `a723b38`'s stale ones. Add the Factories docs page, its navigation entry, the Spaces page line and the root `README.md` bakelib line.

## Acceptance criteria

- [x] Main seam (composed Factory bakebook, `mc sync` in a temp project): every file written with the expected content, the link made, a second sync changes nothing, a `--force` takeover of an existing `AGENTS.md` keeps its text in `body`.
- [x] Slot check: no tracker and two trackers each fail at load naming the slot (and both variants for two); passes with bases in either order and with a subclass of the variant.
- [x] `bake lint` reports a hand edit to a managed part of a steering file.
- [x] Template suite: an expected file and block-name snapshot for each new template.
- [x] `test_init.py` lists the new exports; a lazy-import check keeps `bakelib.factories` unimported at startup.
- [x] Live: a scratch repo with a `bakefile.py` on both bases; `bake mc sync`, then a second `bake mc sync` reports up to date and `git status` is clean. `bakebook2` with no tracker and with two trackers each print the slot error at default verbosity. Output in Comments.
- [x] Perf: `bake bench-startup` help scenario, trunk first; fail above 5% regression. Numbers in Comments.

## Comments

### Implementation (factory-02)

- `src/bakelib/factories/`: `core.py` (`BaseFactory`, `BaseTicketTrackerFactory`, slot check, `.claude/CLAUDE.md` link), `managed/agents.md`, `managed/domain.md`; `tracker/local_markdown.py` (`LocalMarkdownTrackerFactory`) with `tracker/managed/local-markdown-{issue-tracker,triage-labels}.md`. `BaseFactory` and `LocalMarkdownTrackerFactory` are in bakelib's lazy export table; `BaseTicketTrackerFactory` only in `bakelib.factories`.
- Tests: `tests/unit/bakelib/factories/test_slots.py` (full `bake` CLI load), `tests/unit/bakelib/factories/test_factory.py` (main seam: CliRunner on the bakebook's app with `mc sync` in a temp project), template suite cases through `LocalMarkdownFactory` in `test_templates.py`, engine tests in `test_managed_content.py::TestTakeover`, `test_init.py`, and `bakelib.factories` added to `UNUSED_BY_COMMON_SPACES` in `tests/integration/startup/test_bakelib_import_budget.py`.
- Docs: `docs/site/bakelib/factories.mdx` (nav entry after `bakelib/node`), the Spaces page line, the root `README.md` bakelib line, `managed-content.mdx` ("Files without the header" and a new "Taking a hand file over into a block"), ADR 0009 amendment.

### Decisions

- **`--force` takeover (generic engine change, ADR 0009 amended 2026-12-07).** Two parts. (1) Reading a headerless file, `(editable)` marker lines (`#`, `//` or `<!--` comment starting `(editable)`, on their own line) are optional, together with the blank lines below them (or above, when the marker sits right on its block); a file whose blocks only a marker separates is refused (lazy and greedy reads must agree). So a hand steering file whose fixed text matches is taken over without `--force`, gaining only the header and markers. (2) `ManagedFile.take_over_into(block)`: on `--force`, a headerless file that does not read under the template keeps its text in that block, up to the first fixed line the template writes after the block (`## Agent skills` for `AGENTS.md`), instead of the defaults; this also applies when `bake.lock` already has an entry. Only `BaseFactory`'s `AGENTS.md` uses it. Why: the requirement is story 16 for any existing `AGENTS.md` (a dotfiles or agent-home `AGENTS.md` will not match the Agent skills text exactly), and (1) alone covers only matching files. Unlike ADR 0006's adopt block, it is opt-in per file in code, needs `--force`, and drops the hand copy of the bake-written part, so ADR 0009's reasons for removing adoption do not apply. Maintainer may want to review this ADR amendment.
- **Slot check** in a `BaseFactory._check_bakebook()` override raising `BakebookError` (one line at default verbosity, also on `--help`; the template suite stubs `_check_bakebook`, so `BaseFactory` alone renders there). Slot id and wording: `"ticket tracker"`.
- **Order independence of the protocol**: the two Agent skills hooks (`_get_issue_tracker_skill()`, `_get_triage_labels_skill()`, default `None`) live on a private `_FactoryPart(BaseSpace)` below both `BaseFactory` and `BaseTicketTrackerFactory`, so a variant's override wins in any base order. `BaseFactory` builds `AGENTS.md` itself and inserts the variant's paragraphs at the `ticket_tracker` template hook. The template suite renders `AGENTS.md` twice: through `BaseFactory` alone (no tracker paragraphs) and through the test Space `LocalMarkdownFactory` (`agents.md@LocalMarkdownFactory.expected`).
- `BaseFactory` sets `files_only` and `repo_root_only`, so a Factory with managed content off, or in a non-root bakebook, fails at load; the link step therefore needs no non-root guard.
- Templates are bakefile's current hand files: `issue-tracker.md` keeps the `.tracker/.scratch/<effort>/` paragraph and the backlog bullet; the GitHub-on-request title, sentence and `## GitHub` section are left for ticket 04's variant. Blocks: `body` (AGENTS.md), `read_first` + `repo` (domain), `conventions` + `repo` (issue tracker), `labels` (the whole table, so oxfmt realigning columns after a label edit is not drift) + `repo` (triage labels). Every non-AGENTS file ends in the `repo` catch-all.
- **Repo slug**: no ticket-02 template names the repo (all three `wislertt/bakefile` mentions are GitHub-on-request text), so no slug value is added; ticket 04 adds `github_issues_repo`.
- **Windows**: link creation failing with `OSError` prints a warning instead of failing sync; the link tests skip on `win32`.
- The variant's Triage labels paragraph says "Default vocabulary (...)"; a repo that edits the `labels` block overrides `_get_triage_labels_skill()` to match.

### Tests

`uv run pytest tests/unit -n auto`: 4794 passed, 1 skipped, 3 xfailed (71 s). `uv run pytest tests/integration/startup/test_bakelib_import_budget.py tests/integration/startup/test_lazy_imports.py`: 32 passed, 2 skipped. `bake lint` passes.

### Live

Scratch git repo `/tmp/bf02-live`, `bakefile.py` with `class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory)`, `bake_manage_content = True`:

```
$ bake mc sync
✓ .gitignore: written
✓ AGENTS.md: written
✓ docs/agents/domain.md: written
✓ docs/agents/issue-tracker.md: written
✓ docs/agents/triage-labels.md: written
✓ oxfmt.config.ts: written
✓ .claude/CLAUDE.md: linked to AGENTS.md
$ git add -A && git commit -m sync
$ bake mc sync
✓ managed content up to date
$ git status --short
(clean)
$ ls -l .claude/CLAUDE.md
.claude/CLAUDE.md -> ../AGENTS.md
```

`bakebook2` (TEMP, removed after):

```
$ bake -b bakebook2 mc sync          # class Trybook(BaseFactory)
BakebookError: Trybook: the ticket tracker slot is empty; list one ticket tracker variant in its bases, such as LocalMarkdownTrackerFactory
Searched in: /private/tmp/bf02-live
exit=1
$ bake -b bakebook2 --help           # class Trybook(LocalMarkdownTrackerFactory, JiraTrackerFactory, BaseFactory)
BakebookError: Trybook: the ticket tracker slot is filled more than once, by LocalMarkdownTrackerFactory and JiraTrackerFactory; keep exactly one of them in its bases
Searched in: /private/tmp/bf02-live
exit=1
```

Takeover with bakefile's own hand files copied into the scratch repo:

```
$ cp <bakefile>/AGENTS.md . && bake mc sync --force
! AGENTS.md: taken over, its text kept in editable block 'body'
✓ AGENTS.md: written
$ diff <bakefile>/AGENTS.md AGENTS.md
+ header, blank, "<!-- (editable) this repo's own instructions, down to "Agent skills" -->", blank
~ line 45: the Issue tracker paragraph loses "; GitHub Issues on `wislertt/bakefile` only when I ask for it" (GitHub variant is ticket 04)
$ rm bake.lock; cp <bakefile>/docs/agents/{triage-labels,domain}.md docs/agents/ && bake mc sync
! docs/agents/domain.md: taken over, its editable blocks kept
! docs/agents/triage-labels.md: taken over, its editable blocks kept
$ diff ...   # only the header and the (editable) marker lines added
```

### Perf

`bake bench-startup -s help -a ref:factory -b checkout -n 15` (trunk `307e6a0e` is build A; load average 2.64 at start):

```
phase (ms)                      |    ref-307e6a0eeaa2 |            checkout
                                |  median   p10   p90 |  median   p10   p90
total                           |     529   321   646 |     430   365   637
```

Median total 529 ms trunk, 430 ms branch: no regression (noise dominates; the help fixture never imports `bakelib.factories`).

### Operator decision: takeover is Factory-only (factory-decisions)

- The takeover changes above apply only to files a Factory manages. A `ManagedFile` opts in with `take_over_hand_file(into=None)` (replaces `take_over_into(block)`): it makes `(editable)` marker lines optional when reading a headerless file, and with `into` keeps a non-matching file's text in that block on `--force`. Every `BaseFactory` and tracker variant template sets it (`into="body"` for `AGENTS.md`, `into="repo"` for `GLOSSARY-MAP.md`). Every other Space behaves as on `main`: ADR 0009 amendment reverted, `managed-content.mdx` takeover wording reverted, Factory takeover documented on `factories.mdx` and in ADR 0024.
- Tests: the engine-level takeover tests in `test_managed_content.py::TestTakeover` are removed (the Factory seam in `test_factory.py::TestTakeOver`, `TestGitHubOnRequest` and `TestGlossaryMap` covers the same behaviour); `test_headerless_file_without_its_marker_lines_exits_2` shows a non-Factory Space still refuses a headerless file without its markers.
- Dogfood: scratch copy of `main`'s `AGENTS.md` and `docs/agents/{domain,issue-tracker,triage-labels}.md` with `MyBakebook(LocalMarkdownWithGitHubTrackerFactory, BaseFactory)`, `github_issues_repo = "wislertt/bakefile"`. Plain `bake mc sync` refuses `AGENTS.md` and `domain.md` (their fixed text predates ticket 05's Domain docs rewrite); `bake mc sync --force` diff: `AGENTS.md` +7 -1 (header, `body` and `repo` marker lines; the one changed line is ticket 05's Domain docs paragraph), `docs/agents/issue-tracker.md` +10 -0 and `docs/agents/triage-labels.md` +6 -0 (header and marker lines only, taken over with blocks kept), `docs/agents/domain.md` +18 -22 (ticket 05's template rewrite, written with default blocks).
