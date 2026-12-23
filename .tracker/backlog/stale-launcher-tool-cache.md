# CI keeps an old `bake` launcher from a stale tool cache

Status: needs-triage

Raised on 2026-12-17 in agent-home; filed by the 2026-12-22 retro.

agent-home's `mise.toml` says `latest`, but its CD run 49963237584 on 2026-12-17 restored a tool cache from 2026-12-15 with launcher 0.0.111, so the fix in 0.0.123 did not reach CI. An edit to `mise.toml` got past it once. Other repos were not checked.

Proposal: CI uses a current launcher after a bakefile release, with no edit in each repo. Look first at what `jdx/mise-action` and mise offer (the cache key inputs, a mise lock file) before adding a step to the `lint.yml` template and the others that install tools with it.

Settle it together with the [`release-age-delay` spec](../archive/release-age-delay/spec.md), which sets how long a new release waits.
