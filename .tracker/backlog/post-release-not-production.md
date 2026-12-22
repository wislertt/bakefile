# A PEP 440 post-release is not a production deploy

Status: needs-triage

Raised in the `dora` spec as a known gap; filed by the 2026-12-22 retro.

Stored versions are SemVer, and zerv renders `1.0.0.post1` as `1.0.0-post.1`, a SemVer pre-release. Production needs a version with no pre-release part, so `bake deploy-report` leaves that deploy out of the production figures.

The zerv flow releases from `main` at a clean tag, so it does not meet this; a repo that publishes post-releases does.

To settle: whether the fix is zerv's rendering or bakelib's production rule.
