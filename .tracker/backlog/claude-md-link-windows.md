# `claude-md-link` on a Windows clone without symlinks

Status: needs-triage

Raised on 2026-12-22 from reading the code of 0.0.135; filed by the retro that day. Not reproduced.

On a Windows clone without symlinks, git checks `CLAUDE.md` out as a plain file, so the `claude-md-link` lint step (`_check_claude_md_link` in `src/bakelib/factories/core.py`) would fail there.

Reproduce it before any fix.
