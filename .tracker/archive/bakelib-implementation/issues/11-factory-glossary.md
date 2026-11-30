# 11: Factory glossary: shared language rendered from code

Status: wontfix

Blocked by: 10

Spec: [bakelib restructure](../spec.md). Decided in: [Shared glossary terms from Spaces](../../bakelib-restructure/issues/11-shared-glossary-terms.md).

**What to build:** a Factory renders a "Shared language" section into each managed `GLOSSARY.md` from code, the repo keeps its own terms in an editable block, and a multi-context repo gets one glossary per context plus a map.

- [x] Frozen dataclasses `GlossaryTerm(name, definition, avoid)`, `GlossaryTopic(name, terms)` with `with_term` (replace same-named else append) and `without_term`, `GlossaryContext(name, path, description, topics)`
- [x] Hooks on `BaseFactory`: `_get_glossary_topics()` (catalogue; `BaseFactory` gives the Factory topic, subclasses extend through `super()`) and `_get_glossary_contexts()` (default one root context at `GLOSSARY.md` with every catalogue topic, read at call time)
- [x] Each context is a managed file: header, title and description, editable `terms` block, then placed topics under "Shared language" as one re-rendered `bakefile.*` value; the heading has a one-line comment naming the two update routes (override in `bakefile.py`, or upstream)
- [x] A hand edit of the shared section is reverted on sync and shown as drift by `bake lint`
- [x] `GLOSSARY-MAP.md` rendered only with two or more contexts, with an editable Relationships block, and removed when back to one
- [x] Two contexts at one path raise at load; unplaced topics are fine
- [x] The Factory topic's term wording follows the upstream glossary format; `docs/agents/domain.md` (ticket 10) tells agents where repo terms go
- [x] Expected files for one and two contexts; CLI-seam tests for override, map appear/disappear, duplicate path
- [x] bakefile's own `GLOSSARY.md` is taken over with `mc sync --force` and its terms pasted into the `terms` block
- [x] Glossary (**Shared language**, **Glossary context**, **Glossary topic**), docs-site page, README

## Comments

- 2026-11-28: Code in `factories/base/glossary.py` (dataclasses, `FACTORY_TOPIC`, rendering) and `factories/base/factory.py` (hooks, duplicate-path check in `__init__`). Templates `factories/base/managed/glossary.md` (template hooks `intro` and `shared`, editable block `terms`) and `glossary-map.md` (editable block `relationships`). Bakefile values are global and one template serves every context, so each context's entry inserts `{{ bakefile.glossary_<index>_intro }}` and `{{ bakefile.glossary_<index>_shared }}`. The glossary dataclasses are exported from `bakelib.factories`, not top-level `bakelib` (the spec keeps machinery in its package).
- 2026-11-28: The default root context is titled `Glossary` with no description; bakefile's `bakefile.py` overrides `_get_glossary_contexts()` for its own title and description.
- 2026-11-28: `BaseFactory` declares `factory_slot: ClassVar[str] = ""`, so `TemplateSuite(space_attrs={BaseFactory: {"factory_slot": "tracker"}})` renders `BaseFactory`'s templates alone. `TemplateSuite` names a case `<template>@<Space>@<path, / as ->` when one Space writes a template at several paths.
- 2026-11-28: bakefile's repo terms still define **Factory**, which the shared Factory topic also defines (no shadow check, by decision). Dropping or rewording the repo entry is left to the maintainer.
- 2026-11-29: Moved out of this spec by the maintainer; the code (0d938eb, relock 75d76bd) is reverted on the integration branch. The scope, where it goes and the lessons learned are in [backlog/factory-shared-glossary.md](../../../backlog/factory-shared-glossary.md).
