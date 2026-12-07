# Drop the zerv workarounds in the versioning space

Status: needs-triage

Raised on 2026-12-06. Waits on the zerv release that ships tickets 02, 03 and 09 of zerv's `.tracker/archive/npm-and-library-api/` spec.

## Work

- In `_git_flow`, replace the message matching (`"Not in a git repository"`) with `except zerv.ZervError as e` and a check on `e.kind == "VcsNotFound"`. The `NoTagsFound` branch goes away with the next point.
- Raise the `zerv-version` lower bound to that release.
- Replace `_untagged_flow` (including its `ty: ignore` on `source="none"`), the `_git()` helper, the `subprocess` import and the `_NO_REACHABLE_TAG` constant with `zerv.flow(..., fallback_tag_version="0.0.0")`. zerv's equivalence test promises the same versions.
- Behaviour change: on a shallow clone with no visible tag, users get a `ShallowRepository` error instead of today's silently wrong `0.0.x`. Mention it in the release notes, and check that bakefile's own workflows check out with `fetch-depth: 0`.
- Tests: `test_versioning.py` and `test_service.py` mock `zerv.flow` with `RuntimeError` text. Switch them to `zerv.ZervError` with a `kind`, and drop the cases for the untagged fallback.
- Docs: `docs/site/bakelib/spaces.mdx` (Version) and the bakebook README promise that a shallow CI clone counts from `0.0.0`. Change both.

Full list with context: zerv's `.tracker/archive/npm-and-library-api/spec.md`, section "Follow-up in bakefile".
