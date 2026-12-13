# 01: Deploy jobs read each Registry's description from the Space that brings it

Status: ready-for-agent

**What to build:** The deploy-job generator stops assuming every Registry is PyPI. A new hook on the Space that owns deploy jobs returns, per Registry name, how its deploy job looks (token permissions with reasons, what it downloads, optional auth step, optional token, extra env, inline or reusable), extended with `super()`. PythonLibSpace adds pypi and test-pypi. Whether `bake deploy` gets `--version`, and its format, comes from the Registry's Publisher (`needs_version`, `version_format`). The generated deploy steps set up mise with its cache off. See the spec's Implementation Decisions.

**Blocked by:** None (can start immediately).

- [ ] A new frozen per-Registry description type exists, named after checking the glossary, with no version field
- [ ] PythonLibSpace brings pypi and test-pypi through the hook; the GitHub Actions Space holds no table of every Registry
- [ ] Two Spaces bringing the same Registry resolve by the MRO
- [ ] A `DeployJob` naming a Registry no Space brings fails sync, naming the Registry and listing the known ones
- [ ] The rendered pypi and test-pypi jobs are unchanged apart from the mise cache-off line (with a one-line reason comment)
- [ ] Existing deploy-job tests pass, updated only for the mise line
- [ ] Docs (managed-content page, Bakebook README) describe the hook; upgrade notes list the mise line
