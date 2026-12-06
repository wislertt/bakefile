# Bakebook settings without pydantic_settings

Status: needs-triage

Moved out of the [startup spec](../startup/spec.md) on 2026-12-06 (option 4 in [its notes](../startup/notes.md)).

pydantic_settings costs 180 to 300ms of `import bake`, and imports `asyncio` at the top of its main module, so it cannot be trimmed while `Bakebook` extends `BaseSettings`. Once the startup spec lands, this is the largest remaining cost in the re-invoked process.

Loading Bakebook fields from env vars and `.env`, with a documented priority order, is user API (Bakebook README, the settings page of the docs site), and bakelib's environ bakebook builds on it. So dropping it outright is breaking.

Decided in the grilling session: reimplement the documented behaviour (env vars, `.env`, the priority order, the `model_config` keys bakelib uses) on plain pydantic `BaseModel`, not breaking, with an ADR. First a spike that measures what it saves after the startup spec's launcher, lazy imports and deferrals land, then decide whether to build it.
