# `Bakebook` stays on pydantic-settings `BaseSettings`

`Bakebook` extends pydantic-settings `BaseSettings`, so every `bake <command>` that loads a `bakefile.py` imports pydantic_settings: a subclass needs its base at class definition. We keep it, because loading fields from env vars and `.env` in a documented priority order is user API, and so are the `SettingsConfigDict` keys and `settings_customise_sources`, which bakelib's `EnvBakebook` overrides.

## Considered Options

- **Rebase `Bakebook` on pydantic `BaseModel` with its own env loading**, to cut startup cost: rejected. A non-breaking version means reimplementing pydantic-settings, and any subset breaks users who rely on the rest.
