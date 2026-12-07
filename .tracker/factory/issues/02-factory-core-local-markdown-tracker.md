# 02: Factory core with the local-markdown ticket tracker

Status: ready-for-agent
Blocked by: 01

Spec: [../spec.md](../spec.md), "Composing a Factory", "Steering files", "Factory core" and "`AGENTS.md` shape".

## What to build

A repo lists `BaseFactory` and `LocalMarkdownTrackerFactory` as bases and gets a Factory. `BaseFactory` checks at load that the ticket tracker slot is filled exactly once, in any base order, and a subclass of a variant fills it once. `bake mc sync` writes `docs/agents/issue-tracker.md` and `docs/agents/triage-labels.md` (from the variant), `docs/agents/domain.md` in today's single-context wording (ticket 05 rewrites it), `AGENTS.md` (managed header, one editable `body` block with a short default stub, then the Agent skills section: Issue tracker and Triage labels paragraphs from the variant, Domain docs from `BaseFactory`), and the `.claude/CLAUDE.md` link to `AGENTS.md`. The repo slug is a bakefile value.

Port the core and variant from `a723b38` (applies unchanged per the prototype), register the exports in bakelib's lazy export table (ADR 0022), fix the two stale test lines (`pre-commit` moved to `PreCommitSpace`; `bake_manage_content` is a `ClassVar`), and write the templates from bakefile's current hand-written `docs/agents/*.md` and `AGENTS.md`, not `a723b38`'s stale ones. Add the Factories docs page, its navigation entry, the Spaces page line and the root `README.md` bakelib line.

## Acceptance criteria

- [ ] Main seam (composed Factory bakebook, `mc sync` in a temp project): every file written with the expected content, the link made, a second sync changes nothing, a `--force` takeover of an existing `AGENTS.md` keeps its text in `body`.
- [ ] Slot check: no tracker and two trackers each fail at load naming the slot (and both variants for two); passes with bases in either order and with a subclass of the variant.
- [ ] `bake lint` reports a hand edit to a managed part of a steering file.
- [ ] Template suite: an expected file and block-name snapshot for each new template.
- [ ] `test_init.py` lists the new exports; a lazy-import check keeps `bakelib.factories` unimported at startup.
- [ ] Live: a scratch repo with a `bakefile.py` on both bases; `bake mc sync`, then a second `bake mc sync` reports up to date and `git status` is clean. `bakebook2` with no tracker and with two trackers each print the slot error at default verbosity. Output in Comments.
- [ ] Perf: `bake bench-startup` help scenario, trunk first; fail above 5% regression. Numbers in Comments.

## Comments
