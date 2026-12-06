# `Bakebook` stays on pydantic-settings `BaseSettings`

`Bakebook` extends pydantic-settings `BaseSettings`, so every `bake <command>` imports pydantic_settings: a `bakefile.py` defines a `Bakebook` subclass, and a subclass needs its base at class definition, so no lazy import can avoid it. We keep it. Loading fields from env vars and `.env` in a documented priority order is user API, and so are the `SettingsConfigDict` keys and `settings_customise_sources`, which bakelib's `EnvBakebook` overrides. The cost is about 40 to 50ms warm on top of pydantic, typer and rich (measured 2026-12-06 with `-X importtime`, and 0.09s against 0.13s wall time, median of 7). An earlier estimate of 180 to 300ms counted pydantic itself, which stays either way because `Bakebook` remains a pydantic model.

## Considered Options

- **Rebase `Bakebook` on pydantic `BaseModel` with its own env loading**: rejected. A non-breaking version means reimplementing pydantic-settings (every `SettingsConfigDict` key, settings sources, nested and JSON field parsing, secrets dirs), and any subset breaks users who rely on the rest.

## Consequences

- What still cuts the cost: the launcher ([ADR 0018](0018-launcher-outside-the-bake-package.md)) keeps pydantic_settings out of the first process, and `bakefile` commands that never load `bakefile.py` can avoid importing `Bakebook`.
