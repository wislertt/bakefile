# 11: Factory glossary: shared language rendered from code

Status: ready-for-agent

Blocked by: 10

Spec: [bakelib restructure](../spec.md). Decided in: [Shared glossary terms from Spaces](../../bakelib-restructure/issues/11-shared-glossary-terms.md).

**What to build:** a Factory renders a "Shared language" section into each managed `GLOSSARY.md` from code, the repo keeps its own terms in an editable block, and a multi-context repo gets one glossary per context plus a map.

- [ ] Frozen dataclasses `GlossaryTerm(name, definition, avoid)`, `GlossaryTopic(name, terms)` with `with_term` (replace same-named else append) and `without_term`, `GlossaryContext(name, path, description, topics)`
- [ ] Hooks on `BaseFactory`: `_get_glossary_topics()` (catalogue; `BaseFactory` gives the Factory topic, subclasses extend through `super()`) and `_get_glossary_contexts()` (default one root context at `GLOSSARY.md` with every catalogue topic, read at call time)
- [ ] Each context is a managed file: header, title and description, editable `terms` block, then placed topics under "Shared language" as one re-rendered `bakefile.*` value; the heading has a one-line comment naming the two update routes (override in `bakefile.py`, or upstream)
- [ ] A hand edit of the shared section is reverted on sync and shown as drift by `bake lint`
- [ ] `GLOSSARY-MAP.md` rendered only with two or more contexts, with an editable Relationships block, and removed when back to one
- [ ] Two contexts at one path raise at load; unplaced topics are fine
- [ ] The Factory topic's term wording follows the upstream glossary format; `docs/agents/domain.md` (ticket 10) tells agents where repo terms go
- [ ] Expected files for one and two contexts; CLI-seam tests for override, map appear/disappear, duplicate path
- [ ] bakefile's own `GLOSSARY.md` is taken over with `mc sync --force` and its terms pasted into the `terms` block
- [ ] Glossary (**Shared language**, **Glossary context**, **Glossary topic**), docs-site page, README
