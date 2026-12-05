# 09: Docs and release notes for root and non-root bakebooks

**What to build:** The docs and release notes explain root and non-root bakebooks, so a project knows which Spaces belong in which `bakefile.py` and a company Space author knows to split a root Space from a service Space (spec: Root and non-root bakebooks, Docs and release notes).

**Blocked by:** 07, 08

**Status:** resolved

- [x] A new ADR records the root and non-root bakebook rule (detection by `.git`, repo-root-only marker failing at load, repo-root managed files skipped), amending ADR 0015 and ADR 0016
- [x] Glossary gains Root bakebook and Non-root bakebook, and the managed file entry mentions where a file belongs
- [x] Managed content and Spaces docs describe what a non-root bakebook skips, which Spaces fail there, and the skip line
- [x] Release notes cover company Spaces that mix general and repo-root-only Spaces: split them into a root Space and a service Space
