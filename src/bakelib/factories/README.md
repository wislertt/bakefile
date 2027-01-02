# Factory design

The design the Factory code follows. Read it before changing a Factory or a file it manages. When the code and the design disagree, the code is wrong, or the design changes first on purpose.

The design is for bakelib maintainers. The guide for bake users is `docs/site/bakelib/factories.mdx`, which says what a repo gets and how to change it, without the reasons. Terms are defined in the Shared glossary (`docs/reference/SHARED-GLOSSARY.md`). The reasons for single decisions are in `docs/adr/`.

An item marked **(planned)** is agreed but not built yet. Remove the mark when its code lands.

## What a Factory is for

A Factory writes the Steering files of a repo and keeps them the same across every repo that uses it. A human and an agent then follow the same workflow, and Human review and Automated review judge against the same standards.

Studies of agent instruction files found that they grow and rarely shrink, and that generated text helps least when it repeats the repo's other docs. So the design keeps bake's own text short, gives each fact one home, and makes cutting text a routine step.

## Principles

1. **One job and one audience per file.** Each Steering file has one purpose and is for agents only, or for humans and agents. A file written for humans is still a Steering file once an agent is pointed to it.
2. **Each fact has one home.** A fact both humans and agents need lives in a file for both (`CONTRIBUTING.md`, `CODING_STANDARDS.md`, a glossary). Agent files point to it and never copy it. The one exception is the three check commands in `AGENTS.md`: every run needs them, so they sit in the pushed file as well as in `CONTRIBUTING.md`, which holds the rest.
3. **Every part has one owner.** A managed file is made of Managed blocks and Editable blocks:
    - A Managed block is **fixed** when its words are the same in every Factory repo. The template of the class that declares the file holds them.
    - A Managed block is **patterned** when a parent gives the structure and a child fills the detail: the template has a Template hook, and a seam method on a child class returns the text. The child is a slot variant or the repo's own bakebook class.
    - An Editable block holds what only the repo knows.
4. **A repo changes a file in two ways.** Free prose goes in an Editable block. A structured variation (a value, a row, a replaced paragraph) goes through the repo's bakebook class, by a setting or a seam. This is the seam rule under Library scope in `docs/reference/design-principles.md`.
5. **What depends on a slot comes from its variant.** `BaseFactory` writes nothing about a particular ticket tracker. It declares the seam with an empty default, and the variant fills it. The design follows the same split: `src/bakelib/factories/_docs/base-factory.md` names no path that belongs to a variant, and a file or folder is described in the file of the class that owns it.
6. **Only `AGENTS.md` is pushed.** Every other Steering file is pointed, and each pointer names the case that should reach the file ("before writing tests: ..."). Facts go in the pushed file and procedures in pointed files.
7. **A rule with no exceptions is a lint step, or a test when it is a fact about the code.** Prose is for judgement calls. Where a lint step already enforces a rule, the prose says only what an agent needs to pass the first time.
8. **Bake's text is short.** A new managed line needs a reason why a repo's other docs do not already say it, and in `AGENTS.md` a reason why a pointer is not enough.
9. **Files read often have a size budget.** The budget is in characters, because characters track tokens and line counts do not. Only `AGENTS.md`, `CODING_STANDARDS.md` and the doc of the optional `DesignPrinciplesFactory` have one. Each budget is a setting on the Factory class, so a repo's bakebook class can change it. An edit that takes a file over its budget fails `bake lint`, so it must cut text or move it to a pointed doc.
10. **Cutting text is a step of the retro.** Debriefs record friction, so they add text reliably and remove it by luck. A line that is only unused gets in no run's way, so no run reports it: the retro has to look for it. The steps are in `src/bakelib/factories/_docs/retro.md`.
11. **A file with no shared text is not managed.** A managed file that is one Editable block adds nothing. For such a file the Factory fixes only the path and the job, so that managed files can point to it and every kind of content has one home.

## Slots

A Factory slot is a part of the Factory that a variant class fills. `REQUIRED_SLOTS` in `core.py` lists them, and bakelib has one, the ticket tracker. A bakebook lists exactly one variant per slot in its bases, or it fails to start.

`BaseFactory` and every variant inherit `FactoryPart`, which holds the seams with empty defaults, so a variant's override wins in any base order. A part no repo must have, such as `DesignPrinciplesFactory` or `ZervFlowFactory`, inherits `FactoryPart` too, sets no `factory_slot` and is left out of `REQUIRED_SLOTS`.

| Slot           | Variant                       | Fills                                                                                                                                                                                                                                                          |
| -------------- | ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ticket tracker | `LocalMarkdownTrackerFactory` | its two docs, a `.gitkeep` in each folder of `KEPT_FOLDERS`, the tracker paragraphs in `AGENTS.md`, the Tickets part of `CONTRIBUTING.md`, the tracker rows and retro text in `docs/agents/steering.md`, where debriefs go in `docs/agents/debrief.md`, a lint |

## The files

Each class has the files it manages, then the files and folders it leaves to the repo, in a file of its own. The retro has its own file too:

- Read `src/bakelib/factories/_docs/base-factory.md` before changing a file `BaseFactory` manages.
- Read `src/bakelib/factories/_docs/tracker-factory.md` before changing a file the ticket tracker variant manages.
- Read `src/bakelib/factories/_docs/design-principles-factory.md` before changing `DesignPrinciplesFactory` or the file it manages.
- Read `src/bakelib/factories/_docs/retro.md` before changing the retro.

Each managed file's entry has the same fields. In a parts table, Owner is who writes the part, Kind is fixed, patterned or editable, and Filled by names the Template hook and its seam, or the Editable block.

A Factory takes over a hand-written file at a managed path (`docs/adr/0006-managed-files-and-bake-lock.md`). How managed content works is in `src/bakelib/managed_content/README.md`.

## Adding or changing a file

1. Write or change its entry first, in the file of the class that owns it: why managed, audience, load, budget, and one owner and kind for each part. A file with no shared text gets a row in the unmanaged table of its class.
2. Check it against the principles. The usual failures are a fact that already has a home, tracker text in `BaseFactory`, and a rule that should be a lint step.
3. Change the template and the seams. A patterned part gets a named Template hook and a seam on `FactoryPart` with an empty default.
4. Give the file a row in the Steering map (`BAKE_ROWS`, or the `_get_steering_rows()` of the variant or optional class that manages it).
5. Update the user guide, `docs/site/bakelib/factories.mdx`, with only what a bake user needs.
6. Run `tests/unit/bakelib/factories/test_design_doc.py`. It fails when the files, Editable blocks and Template hooks named in the parts tables differ from the code, and skips a row or a file heading marked "(planned)". It also fails when the "Which home for which content" list in `src/bakelib/factories/_docs/base-factory.md` differs from the one in the `steering.md` template.
