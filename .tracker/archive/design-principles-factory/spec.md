# A managed design principles doc with `DesignPrinciplesFactory`

Status: ready-for-agent

Promoted on 2026-12-22 from the backlog item `design-principles-factory`, raised on 2026-12-15 while grilling the `github-settings` spec. Approved on 2026-12-23. Built by one ticket in `issues/`.

## Problem Statement

The same design rules keep answering questions in different areas, such as "a Space declares, one Space writes", and no doc holds them. Each grilling works them out again, or misses them. `CODING_STANDARDS.md` is the wrong home: it says how to write code and is read at Implement and Automated review, after the shape of a change is chosen.

## Solution

An optional bakelib Factory class, `DesignPrinciplesFactory`, writes `docs/reference/design-principles.md`: a short doc of the repo's cross-cutting design rules, read before a change is shaped. bake writes the header and the layout. The rules sit in an Editable block. bakefile adds the class to its own bakebook and seeds the doc.

## Decisions (maintainer)

From 2026-12-15:

1. **General-purpose and opt-in.** The class is not part of `BaseFactory` and is on by default for no one.
2. **Two layers.** A rule for one area stays in a "Principles" section of that area's README. The doc states this in one fixed sentence and lists no area docs, since `AGENTS.md` already points to each.
3. **A lint step** fails when a README with a `## Principles` heading has no pointer in `AGENTS.md`. A repo without the class gets no such check.
4. **Steering.** The class adds the `AGENTS.md` pointer, a Steering map row and a "Which home for which content" row. The doc has a size budget in characters.

From 2026-12-22:

5. **An optional add-on, not a required slot.**
6. **bake manages the header and layout.** The rules are in an Editable block.
7. **In and out.** A rule moves into the doc once two areas need it, and each retro prunes it.
8. **bakefile is the only repo that gets it at first.**

## Proposals (approved with the spec)

- **P1. A free-standing class on `FactoryPart`, as `ZervFlowFactory` is.** It sets no `factory_slot`, and `REQUIRED_SLOTS` does not change. Reason: this optional part already works this way, so no new mechanism is needed. The Slots section of `src/bakelib/factories/README.md` gets one sentence on optional parts.
- **P2. A budget of 6,000 characters**, bake's text included, as `principles_char_limit` on the class. Reason: Factory principle 9 makes each budget a class setting. The number equals the `AGENTS.md` budget and is half that of `CODING_STANDARDS.md`. The seeded doc should take about half of it.
- **P3. One lint step, `design-principles`, checks both the budget and decision 3.** Reason: `check_steering` takes exactly two limits, and a step of the class's own leaves it and `BaseFactory` alone.
- **P4. Rename `_get_tracker_steering_rows()` to `_get_steering_rows()`, with no alias.** A class that still defines the old name fails when it is defined, with an error that names the new one. Reason: a part that is not a tracker now adds a row, and one seam for all parts beats two that do the same. It is a documented seam, so this is a breaking change for a repo that overrides it. One downstream use was found in the vault on 2026-12-22: `bakelib_next/src/bakelib_next/glossary.py` in `wislertt/e2e-data-platform-in-a-box`, which must follow the rename when it takes the release.
- **P5. Two new Template hooks in `docs/agents/steering.md`**, `homes` and `retro_prune`, filled by `_get_content_homes()` and `_get_retro_prune_steps()`. Reason: the content list and the Prune step are fixed text today, so an optional part cannot reach them.
- **P6. The retro reads the whole doc every time.** It cuts a rule that is stale, that a lint step or test now enforces, or that `CODING_STANDARDS.md` or an ADR already says, and moves a rule back to its area's README when only one area still uses it. It moves an area rule in when a second area needs it. The maintainer approves each edit, as in the rest of the retro. Reason: the doc is small, and nobody reports a rule that is merely unused (Factory principle 10).
- **P7. No new debrief label.** "Human correction" and "Stale steering" route to the doc, as they do to `docs/adr/`. Reason: a design rule usually shows up as a maintainer's correction.
- **P8. Each rule names the areas it holds in.** Reason: that shows it passed the two-area test, and it gives the retro something to check.

## Implementation Decisions

### The pattern

Follow `BaseFactory` in `src/bakelib/factories/core.py`, which manages `CODING_STANDARDS.md` the same way: a `ManagedFile` with one Editable block, `take_over_hand_file(into=...)` for a hand-written file, and a `ClassVar` budget. The class goes in `src/bakelib/factories/design_principles.py` and is exported from `bakelib.factories` and `bakelib`.

### The template

`src/bakelib/factories/managed/design-principles.md`. The wording is a draft:

```markdown
# Design principles

The design rules that hold in more than one area of this repo. They shape a change before it is written. How to write the code is in `CODING_STANDARDS.md`.

- A rule enters once two areas need it. A rule for one area stays in the Principles section of that area's README, and `AGENTS.md` points to each.
- Each rule gives the rule, its reason and the areas it holds in.
- A rule a check can enforce becomes a lint step or a test instead.

## Rules

{% editable rules %}
Write each rule under a `###` heading: the rule, one line of reason, and the areas it holds in.
{% endeditable %}
```

### What the class fills

| Where                                      | Text                                                                                                                                             | Through                              |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------ |
| `AGENTS.md`, Read before                   | Read `docs/reference/design-principles.md` before grilling, writing a spec, or choosing an approach for a feature or bug fix.                    | `_get_agents_pointers()`, exists     |
| `docs/agents/steering.md`, Steering map    | Load: pointed. Read by: Explore. Edit when: Human correction, Stale steering.                                                                    | `_get_steering_rows()`, renamed (P4) |
| `docs/agents/steering.md`, Which home      | A design rule that holds in two or more areas: `docs/reference/design-principles.md`. A rule for one area: the Principles section of its README. | `_get_content_homes()`, new (P5)     |
| `docs/agents/steering.md`, Running a retro | The steps of P6, after Prune, and the doc's size before and after for the report.                                                                | `_get_retro_prune_steps()`, new (P5) |

The new seams sit on `FactoryPart`, return a dict from an id to one line, as `_get_agents_pointers()` does, and default to empty. The `homes` hook goes after the last item of the list, because `test_design_doc.py` compares the fixed items and stops at the first other line. With the class absent, `steering.md` is unchanged.

### The lint step

- Tier `fast`, at `pre-format`, wrapped in `_if_managed`, as the `tracker-layout` step of `LocalMarkdownTrackerFactory` is.
- It looks at the `README.md` files git tracks and ignores headings inside code fences.
- A pointer is what the `steering` step already counts as one: the README's path in backticks in `AGENTS.md`. It reuses `_doc_pointers` in `src/bakelib/factories/steering_check.py`. The backlog item named the "`Read`-line parsing" there, but `READ_LINE` in that file belongs to debriefs.
- Each message names the file and the fix, as the `steering` messages do.

### Docs

- The design first, by "Adding or changing a file" in `src/bakelib/factories/README.md`: a new `_docs/design-principles-factory.md` with why managed, audience, load, budget and a parts table, and a pointer to it from the README. Update principle 9, which says only two files have a budget, and the `_docs/` entries for `steering.md` and the retro.
- The user guide `docs/site/bakelib/factories.mdx`: how to add the class, the new file, the setting and the seams.

## Seed for bakefile's own doc

Checked against `main` at `30bcb33c`. The ticket that seeds the doc puts these in the `rules` block, in this wording or a tighter one.

1. **Library scope**, moved out of `CODING_STANDARDS.md` unchanged but for its last sentence. That sentence tells a review to check every change under `src/`, and a review does not read this doc. So `CODING_STANDARDS.md` keeps one line: "Review every change under `src/` against Library scope, and every change against Wrapped tools, both in `docs/reference/design-principles.md`." Factory principle 4 cites the section by file, so its path changes too. Areas: all of `src/`.
2. **A Space declares, one Space writes.** A Space states what it needs as data, and the one Space that owns the file or tool renders it, so swapping the tool changes one class. Areas:
    - Git hooks: `_get_git_hooks()`, written by the hook-tool Space (`docs/adr/0016-git-hooks-declared-hook-tool-is-a-space.md`).
    - Deploy jobs: `PythonLibSpace` declares them in `_get_deploy_jobs()`, and the zerv flow Space writes them.
    - GitHub labels: the zerv flow declares them in `_get_github_labels()`, and `GitHubSettingsSpace` writes them.
3. **When two declarations clash, fail and name both sides.** Picking one silently hides the loser. This is for declarations collected in a list. A seam that returns a dict by id is different: there a later class replaces an entry on purpose. Areas: GitHub labels, settings and rulesets (`_check_clashes`), zerv flow jobs and their labels, Factory slots (`_check_slots`), hook tools (`check_one_hook_tool`).
4. **An opinion is opt-in, in a class named for it.** A plain `<Tool>Space` holds what nearly every repo wants, and one way of working gets its own class. Areas: GitHub settings (`ZervFlowGitHubSettingsSpace` on top of `GitHubSettingsSpace`), git hook tools (`PreCommitSpace`, not `BaseSpace`), the Factory (`ZervFlowFactory`, not `BaseFactory`).

Changed from the backlog item:

- **Rule 2, evidence replaced.** The item cites `docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md` for zerv flow jobs. That ADR says the opposite for stack Spaces: they "declare no jobs". Deploy jobs do follow the rule, so they replace it.
- **Rule 3, narrowed** to list declarations: `_get_git_hooks()` returns a dict, and a repeated id there overrides with no error.
- **Rule 4, reworded.** The item says "a base class ships no taste default", and the code contradicts it: `BaseFactory` ships the comment and prose rules of `CODING_STANDARDS.md`. The new wording follows the maintainer's decision of 2026-12-21 on general and opinionated Spaces.
- **Dropped: "Test a managed-content feature by a sync into a temp project plus template tests."** It covers one area, so it fails the two-area test. It belongs with the testing docs, in `tests/_docs/managed-content.md`.
- **Dropped: "Before tracking state about a wrapped tool, run and time its own command."** The maintainer replaced it on 2026-12-19 with "use the tool's own command by default", and that rule is already in `CODING_STANDARDS.md` under "Wrapped tools". See "Taken as recommended", item 1.

## Testing Decisions

- **Template:** its `.expected` file, through `TemplateSuite` in `tests/unit/bakelib/managed_content/test_templates.py`.
- **Sync into a temp project**, in `tests/unit/bakelib/factories/test_design_principles.py`:
    - With the class: the doc, the pointer, the map row, the home row and the retro step are written, in any base order.
    - Without it: none of them appear, and `steering.md` is the same as before the change.
    - A second sync keeps an edited `rules` block, and a forced takeover of a hand-written doc keeps its text there.
    - The tracker's map rows and the class's row both appear, which covers the P4 rename.
- **Lint step:** it fails on a README with `## Principles` and no pointer, and on a doc over budget, naming the fix each time. It passes with the pointer present, with the heading only in a code fence, with the README untracked, and with a raised `principles_char_limit`.
- **Design doc:** `test_design_doc.py` reads the new `_docs/` file and composes the class into its `FactoryBakebook`, so the parts tables stay checked.
- **On bakefile itself:** add the class, run `bake mc sync`, then `bake lint --all-tiers` and `bake test`. The one README with a `## Principles` heading today, `src/bakelib/factories/README.md`, already has its pointer, so the new check passes without other edits.
- Unit tests cover every line of the class.

## Out of Scope

- Adding the class to any other repo. Each one opts in later.
- A Migration, or any automatic move of rules out of a repo's `CODING_STANDARDS.md`.
- Shipping rules of bake's own in the template: the managed text only describes the layout.
- A check that a rule really holds in two areas, or a lint of the rules' wording. The retro and the review judge both.
- New "Principles" sections in area READMEs.
- Any change to `REQUIRED_SLOTS` or to the slot check.

## Taken as recommended

The approval named no answer to these two questions, so the ticket takes the recommended one. The maintainer can still change either before the merge.

1. **Should "Wrapped tools" move from `CODING_STANDARDS.md` to the new doc, as Library scope does?** Recommended: yes. It decides the approach, before any code, and the mistake behind it was made in a brief. The review line that stays for Library scope would then name both sections, and still check Wrapped tools on every change, not only under `src/`.
2. **Is the breaking rename in P4 fine?** Recommended: yes, since the seam would otherwise carry a wrong name. One downstream repo needs a one-name edit. The alternative is a second seam beside it, which breaks nothing and leaves two seams for one table.
