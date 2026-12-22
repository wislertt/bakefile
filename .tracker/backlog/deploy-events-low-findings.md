# Low review findings on deploy events

Status: needs-triage

Raised in the review of reading only the current deploy event format (2026-12-22) and in the `dora` spec's work. All low, none reproduced by the retro.

- An event saved as UTF-16 with a newer `schema` counts as corrupt, so `--prune` deletes it once it is old. It needs a hand-made file.
- A submodule or a non-UTF-8 file name breaks the lead-time range start (`src/bakelib/spaces/deploy_events/changes.py`, where it reads the storage branch's files).
- `test_a_change_to_the_event_fields_raises_the_schema` pins field names only, so a new allowed value of `kind`, `source` or `lead_time_source` does not ask for a `schema` bump.
- Docs: say how an Env that is a plain `str` behaves. The note that raised it gives no more detail.
