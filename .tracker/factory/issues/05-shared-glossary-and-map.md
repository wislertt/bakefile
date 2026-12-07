# 05: Shared glossary and glossary map

Status: ready-for-agent
Blocked by: 04

Spec: [../spec.md](../spec.md), "Shared glossary" (stories and decisions); [ADR 0023](../../../docs/adr/0023-shared-glossary-in-its-own-file.md).

## What to build

`bake mc sync` writes the **Shared glossary** (`docs/reference/SHARED-GLOSSARY.md`, fully managed, header telling agents to add terms to the repo's own glossary) and `GLOSSARY-MAP.md` (managed: the Shared glossary entry with the same note, then an editable block for the repo's own contexts, defaulting to the root `GLOSSARY.md`). bake never reads or writes the repo's own glossary.

Terms come from `GlossaryTerm` and `GlossaryTopic` (exported from `bakelib.factories` only; `with_term` replaces or appends, `without_term` removes, both return a new topic) through an overridable topic hook on `BaseFactory`. Default topics: **Bakefile** (Bakebook, Space, Managed file, Editable block, intro pointing to the bakefile docs site) and **Factory** (Factory, Factory slot with Matt's slot list, Ticket tracker). A child adds topics through `super()`; dropping a topic is an override without `super()`. `docs/agents/domain.md` and the Domain docs paragraph are rewritten for the map layout.

bakefile adopts it: its glossary moves to `docs/reference/GLOSSARY.md`, the map's block lists it, pointers in `AGENTS.md` `body` and `CODING_STANDARDS.md` follow, and its entries for terms now in the Shared glossary are removed. No multi-context rendering, no collision lint, no `TemplateSuite` multi-path support.

## Acceptance criteria

- [ ] Main seam: default topics rendered; `with_term` replace and append; `without_term`; a child topic through `super()`; a topic dropped by override; the map's editable block survives a re-sync and a `--force` takeover of an existing map.
- [ ] Term definitions follow the glossary format (one or two sentences, `_Avoid_` line, no implementation details); wording reviewed by the operator.
- [ ] Template suite: expected files for the Shared glossary, the map and the updated `domain.md` and `AGENTS.md`.
- [ ] Live 1: on bakefile, `bake mc sync`; the Shared glossary and map appear, the moved glossary's text is unchanged apart from removed duplicates, and no term is defined twice. Diff in Comments.
- [ ] Live 2: hand-edit a shared term; `bake lint` reports drift; `bake mc sync` restores it.
- [ ] Live 3: a `bakebook2` adding one topic and dropping one term; the synced Shared glossary shows exactly that.
- [ ] Perf: `bake bench-startup` help scenario, trunk first; fail above 5% regression. Report `bake.lock` size before and after. Numbers in Comments.
- [ ] Factories docs page covers the Shared glossary.

## Comments
