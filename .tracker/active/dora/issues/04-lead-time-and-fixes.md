# 04: Lead time and fixes in production events

Status: ready-for-agent

**Blocked by:** 02 (the event and its record step).

## What to build

A production `deployed` event carries `range_start`, `fixes` and one `changes` entry per first-parent commit since the last production deploy of its Env, each with its PR number, first-commit time and source, as the spec's "Fixes and lead time" section says. Lead time for each change ends at the `deployed` event's time, written before `settle` runs (spec Decision 5). Non-production events keep `lead_time_source: none` and fetch nothing.

The storage branch is read with plain `git fetch` and `git show` (the deploy job holds `contents: read`), not through ticket 01's helper.

## Files

- `src/bakelib/spaces/deploy_events/changes.py` (new): range start, trailers, first-commit times.
- `src/bakelib/spaces/deploy_events/space.py`: the record step fills the fields for production events.
- `tests/unit/bakelib/spaces/deploy_events/test_changes.py` (new), `tests/integration/fixtures/bakelib/test_deploy_event_changes.py` (new).

## Acceptance criteria

- [ ] Range start is the sha of the newest production `deployed` event of the same Env on the storage branch that is an ancestor of HEAD; else the previous `v*` tag before HEAD; else HEAD alone; `range_start` stores it.
- [ ] An event on the branch whose sha is not an ancestor (a rewritten history) is passed over.
- [ ] An absent storage branch falls back to the tag without an error.
- [ ] `fixes` lists every `Regressed-in` value of the commits in the range; a line that is not a trailer is not read. Each message is read with git's own parser, `git interpret-trailers --parse --no-divider`, after GitHub's appended co-author block is cut: the message is cut at the last line that is exactly `---------` when only blank lines and `Co-authored-by:` lines follow it (the same parse as ticket 03's check).
- [ ] A squash message laid out as the PR body ending in a `Regressed-in: vX.Y.Z` paragraph, a blank line, `---------`, a blank line, then `Co-authored-by:` lines yields that `Regressed-in` value in `fixes`.
- [ ] A merge commit's change takes its first commit from the second parent; a squash commit with `(#N)` fetches `refs/pull/N/head`, and a sub-PR's squash commit inside it is followed one level deeper; otherwise the oldest commit's author date; each change records its source.
- [ ] A shallow clone gives `lead_time_source: none` and no times.
- [ ] A git failure in any of this writes the event with `lead_time_source: none` and returns Warn (ticket 02's path).

## Tests

- Integration: a squash commit whose message has the body ending in a `Regressed-in` paragraph, then `---------`, then `Co-authored-by` lines, is read into `fixes`; a body with no such block still reads; a `---------` line that is followed by other text is not cut.
- Integration: temp repos with a local bare `origin` holding `refs/pull/N/head` refs, an integration branch with a sub-PR, squash and merge commits with trailers, a storage branch written with plain git in the fixture, and a shallow clone.
- Unit: every line with `ctx.run` mocked.

## Further Notes

- Observed in the real squash merge `15aa13eb` (2026-12-19): GitHub appends co-authors after the body as a blank line, `---------`, a blank line, then `Co-authored-by:` lines, so `git log --format=%(trailers)` returns no `Regressed-in` for it.
