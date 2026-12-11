# Versioning uses zerv's typed errors and fallback

Type: task
Status: resolved

## What to build

The zerv typed errors decisions in the spec, in `src/bakelib/spaces/base/_versioning.py`. zerv 0.8.49 is the first release with `zerv.ZervError` (`.kind`) and `zerv.flow(..., fallback_tag_version=...)`.

- `_git_flow` catches `zerv.ZervError` and checks `kind == "VcsNotFound"`, no message matching.
- `_untagged_flow` (with its `ty: ignore`), `_git()`, the `subprocess` import, `_NOT_A_GIT_REPO` and `_NO_REACHABLE_TAG` go, replaced by `fallback_tag_version="0.0.0"`.
- `pyproject.toml`: `zerv-version>=0.8.49`; `uv lock`.
- Tests: `tests/unit/bakelib/spaces/base/test_versioning.py` and `tests/unit/bakelib/spaces/misc/test_service.py` raise `zerv.ZervError` with a `kind`; the untagged fallback cases go.
- Docs: `docs/site/bakelib/spaces.mdx` (Version) and `src/bake/bakebook/README.md` stop promising a shallow clone counts from `0.0.0`; they say it fails with zerv's shallow clone error and to check out with `fetch-depth: 0`.
- Workflows: every checkout in `.github/workflows/` whose job computes a version gets `fetch-depth: 0`.

Breaking change: a shallow clone with no visible tag raises instead of returning `0.0.x`. Mark the commit `!` and draft the release-note line under `## Comments`.

## Acceptance criteria

- [ ] No message matching or untagged flow left in `_versioning.py`; tests pass against zerv 0.8.49 or later
- [ ] Docs and workflows updated as above
- [ ] Release-note line drafted

## Comments

- Release note: a shallow clone with no visible tag now fails with zerv's `ShallowRepository` error instead of counting from `0.0.0`; check out with `fetch-depth: 0` in CI.
