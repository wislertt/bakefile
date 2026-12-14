# `bake -n clean` lists nothing

Status: needs-triage

Raised by the 2026-12-14 retro. Two runs on `bake clean` hit it.

## Problem

- `bake -n clean` and `bake -n clean -a` print `git clean -fdX -n` and the exclude patterns, then no path. Under the global dry run, `ctx.run` fakes the `git clean -n` that finds the candidates and returns empty stdout, so `remove_git_clean_candidates` in `src/bakelib/bakebooks/misc/clean.py` gets no paths.
- So a dry run cannot show what clean would remove. Only a real run, or the e2e cells in `tests/e2e/bakelib/test_clean.py`, shows it.

## Proposal

- Run the `git clean -n` lookup for real under `-n`, since it only reads, then print each path clean would remove and whether the running venv would be kept or removed last. Decide first whether a read-only command may run under `bake -n`, which today only prints.
