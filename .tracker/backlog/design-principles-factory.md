# `DesignPrinciplesFactory`: an opt-in design-principles doc

Status: needs-triage

Raised on 2026-12-15, while grilling the `github-settings` spec: the user kept answering design questions with rules that recur across areas (a Space declares, one Space writes; no taste default in a base class), and no doc holds them.

## Decided (2026-12-15)

- A new bakelib Factory part, `DesignPrinciplesFactory`. It is general-purpose (any repo can add it to its bakebook), opt-in, not part of `BaseFactory`, and on by default for no one.
- It writes `docs/reference/design-principles.md`: a short cross-cutting doc of design rules seen in at least two areas, with a size budget in characters like `CODING_STANDARDS.md` (Factory principle 9). It is read before grilling, writing a spec, or choosing an approach for a feature or bug fix.
- Two layers, not one large doc: a rule specific to one area stays in a "Principles" section of that area's README, as `src/bakelib/factories/README.md` has. The managed doc states this convention.
- It adds the `AGENTS.md` pointer for that read case, a Steering map row, and a "Which home for which content" row (cross-cutting design rule versus area rule).
- It is not `CODING_STANDARDS.md`: that file is how to write code, read at Implement and Automated review; this doc is the shape of a change, read at grill and spec time.
- The doc is named for its content, the class for the file.
- The doc lists no area docs. It holds one fixed sentence: rules for one area are in the Principles section of that area's README, and `AGENTS.md` points to each. A list would be a second home for the `AGENTS.md` pointers (Factory principle 2).
- `DesignPrinciplesFactory` adds a lint step through `_get_lint_steps`, as `LocalMarkdownTrackerFactory` does (`src/bakelib/factories/tracker/local_markdown.py:57`): `bake lint` fails when a README with a `## Principles` heading has no `Read …` line in `AGENTS.md`. It reuses the `Read`-line parsing in `src/bakelib/factories/steering_check.py`. A repo without the part gets no such check.
- Folder meanings: `docs/reference/` is docs for internal contributors, `docs/agents/` docs for agents, `docs/site/` docs for users. The managed `docs/agents/steering.md` template (`src/bakelib/factories/managed/steering.md`) says `docs/reference/` is "How the system works now", which is narrower. Fixing that wording, and its copy in the "Which home for which content" list of `src/bakelib/factories/_docs/base-factory.md`, is part of this item.

## Seed for bakefile's own doc

bakefile adds `DesignPrinciplesFactory` to its bakebook and seeds the doc with:

- "Library scope", moved out of `CODING_STANDARDS.md`.
- A Space declares, one Space writes: git hooks (`docs/adr/0016-git-hooks-declared-hook-tool-is-a-space.md`), zerv flow jobs (`docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md`), GitHub labels (the `github-settings` work).
- On a clash between two declarations, fail and name both sides.
- An opinionated feature is opt-in; a base class ships no taste default.
- Test a managed-content feature by a sync into a temp project plus template tests.

## Work

Follow "Adding or changing a file" in `src/bakelib/factories/README.md`: an entry for the class and its file (a new `_docs/` file or a section, with why managed, audience, load, budget and a parts table), the template, the seams, the Steering map rows, the user guide `docs/site/bakelib/factories.mdx`, and `test_design_doc.py`.

## Open questions

- Is it a slot with variants, or a free-standing mixin outside `REQUIRED_SLOTS`? It has one variant and must stay optional, so a required slot does not fit as is; the README's Slots section and principle 5 may need a word on optional parts.
- The budget size in characters, and whether the setting sits on `DesignPrinciplesFactory`.
- How much of the doc is managed: only the header and the two-layer convention (fixed), with the rules in an Editable block, or something patterned.
- How the `AGENTS.md` pointer and the Steering rows reach the templates from an optional part: through existing seams on `FactoryPart` or new Template hooks.
- How the retro prunes it: whether Prune reads it every retro, what promotes an area rule to the cross-cutting doc (second area seen) and what demotes or cuts one, and which debrief labels route to it in the Steering map.
- Whether the `docs/reference/` wording fix lands on its own first, since it is a one-line template change independent of the new part.
