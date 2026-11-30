# Factory shared glossary: notes for a later spec

Status: needs-triage

Moved out of the [bakelib restructure](../bakelib-implementation/spec.md) on 2026-11-29: the glossary needs its own design pass before it ships. It builds on [factory.md](factory.md), which was moved out the same day, so `BaseFactory` lands first. The first build (ticket 11 of that spec) is reverted; its code is commit `0d938eb` (with the relock `75d76bd`) on `refactor/bakelib-restructure`, as evidence for the next attempt.

## What it was

`BaseFactory` renders a "Shared language" section into each managed `GLOSSARY.md` from code, the repo keeps its own terms in an editable `terms` block, and a multi-context repo gets one glossary per context plus `GLOSSARY-MAP.md`. Original requirements: user stories 90 to 96 and the glossary decisions in the bakelib restructure spec; the decision ticket is [Shared glossary terms from Spaces](../bakelib-restructure/issues/11-shared-glossary-terms.md).

## Where it goes when it comes back

- Code: `src/bakelib/factories/base/` (a `glossary.py` beside `factory.py`; the hooks `_get_glossary_topics()` and `_get_glossary_contexts()` on `BaseFactory`).
- Templates: `src/bakelib/factories/base/managed/` (`glossary.md`, `glossary-map.md`), with expected files under `tests/unit/bakelib/managed_content/expected/bakelib/factories/base/managed/`.
- Agent steering: the "Where glossary terms go" section of `src/bakelib/factories/tracker/managed/local-markdown-domain.md`.
- Docs: `docs/site/bakelib/factories.mdx`, the root `README.md` bakelib line, `GLOSSARY.md` (Factories topic).
- Exports: the `Glossary*` dataclasses from `bakelib.factories` only, not top-level `bakelib` (maintainer decision, 2026-11-29).

## Lessons learned

- Repo terms and shared terms collide. bakefile's own `GLOSSARY.md` ended up defining **Factory** twice, once in the repo's terms and once in the shared section, because the spec chose no shadow check. Decide the rule first: shared wins and the repo entry goes, the repo entry overrides, or `bake lint` flags the duplicate.
- Taking over an existing hand-written `GLOSSARY.md` needs `mc sync --force` and puts the whole glossary into one editable block, so `bake.lock` stores every repo term as one large value and any term edit rewrites it. Consider a design where repo terms do not live in `bake.lock`.
- Bakefile values are global across a Space, and one template served every context, so per-context values were named `glossary_<index>_intro` and `glossary_<index>_shared` and built in two places. The managed content engine may want per-file values first.
- `TemplateSuite` had to learn one template written at several paths (`<template>@<Space>@<path>.expected`). That support was reverted with the rest; bring it back with the feature.
- `BaseFactory` alone cannot be constructed (slot check), so rendering its templates in tests needed a way round it (`factory_slot` ClassVar plus `space_attrs`).
- The terms **Shared language**, **Glossary context** and **Glossary topic** are still in `GLOSSARY.md` from the planning commit `5b7f46e`, describing a feature not yet built.
