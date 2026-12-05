# 09: Docs and release notes for root and sub bakebooks

**What to build:** The docs and release notes explain root and sub bakebooks, so a project knows which Spaces belong in which `bakefile.py` and a company Space author knows to split a root Space from a service Space (spec: Root and sub bakebooks, Docs and release notes).

**Blocked by:** 07, 08

**Status:** ready-for-agent

- [ ] A new ADR records the root and sub bakebook rule (detection by `.git`, repo-root-only marker failing at load, repo-root managed files skipped), amending ADR 0015 and ADR 0016
- [ ] Glossary gains Root bakebook and Sub bakebook, and the managed file entry mentions where a file belongs
- [ ] Managed content and Spaces docs describe what a sub bakebook skips, which Spaces fail there, and the skip line
- [ ] Release notes cover company Spaces that mix general and repo-root-only Spaces: split them into a root Space and a service Space
