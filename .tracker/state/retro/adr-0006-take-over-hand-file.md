# ADR 0006 and the site docs disagree on `take_over_hand_file`

Label: Stale steering
Seen: 2026-12-23

ADR 0006 allows `take_over_hand_file()` only for files a Factory manages and rejects it for ignore files, but `docs/site/bakelib/managed-content.mdx` says any Space can opt a file in and does not name the ADR.

Fix: in `managed-content.mdx`, say "A Factory opts a file in with `ManagedFile.take_over_hand_file()` (ADR 0006 in `docs/adr/`)."
