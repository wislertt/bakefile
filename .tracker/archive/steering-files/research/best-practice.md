# Steering files: what primary sources say

Researched 2026-12-08. Findings are tagged [guidance] (documented), [empirical] or [convention].

## Summary

1. AGENTS.md is plain Markdown with no required fields: agent-facing build, test and convention detail, a complement to the human README.
2. Vendors agree on what belongs: exact commands, non-default conventions, gotchas. Not what the agent can read from the code.
3. Size targets differ: Anthropic under 200 lines per CLAUDE.md, Cursor under 500 lines per rule, Codex a 32 KiB cap. agents.md gives none.
4. Imports organize but do not save context. Path-scoped rules, nested files and skills do, because they load on demand.
5. Procedures belong in on-demand files (skills, docs), facts in the always-loaded file.
6. Rules with zero exceptions belong in hooks, linters or CI, not in prose.
7. The best controlled study found context files did not significantly raise task success and raised cost about 20%.
8. LLM-generated files mostly repeat existing docs. They helped only when the repo had no other docs.
9. No primary source says which of CONTRIBUTING.md and AGENTS.md should point to the other. The evidence favors agent files holding only what README and docs lack.
10. Staleness: vendors say review periodically. Anthropic ships an audit command. In practice files grow and rarely shrink.

## 1. AGENTS.md open format

- [guidance] Purpose: "a dedicated, predictable place" for agent context. README is "for humans"; AGENTS.md holds build steps, tests and conventions "that might clutter a README". [agents.md](https://agents.md/)
- [guidance] "Living documentation" with no required fields, stewarded by the Agentic AI Foundation (Linux Foundation). Popular sections: project overview, build and test commands, code style, testing, security, commit and PR guidelines. [agents.md](https://agents.md/)
- [guidance] Nesting: the nearest file to the edited file wins; user prompts override everything. [agents.md](https://agents.md/)
- Size guidance: not found. Relation to CONTRIBUTING.md: not found (the site does not mention it).

## 2. Anthropic: CLAUDE.md, rules, skills

- [guidance] Include only what Claude cannot work out from the code: exact test, typecheck and lint commands, misleading code, decisions not in the repo, anything corrected twice. [best practices](https://code.claude.com/docs/en/best-practices)
- [guidance] Exclude architecture and file layout descriptions ("Claude reads the repo itself"). `/doctor` trims directory layouts, dependency lists and architecture overviews, and keeps pitfalls, rationale and non-default conventions. [best practices](https://code.claude.com/docs/en/best-practices), [memory](https://code.claude.com/docs/en/memory)
- [guidance] Size: "target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce adherence." [memory](https://code.claude.com/docs/en/memory)
- [guidance] `@path` imports (max four hops) help organization "but don't reduce its context cost". [memory](https://code.claude.com/docs/en/memory)
- [guidance] `.claude/rules/*.md` with `paths` frontmatter load only when a matching file is read or edited. Subdirectory CLAUDE.md files load on demand. [memory](https://code.claude.com/docs/en/memory)
- [guidance] AGENTS.md is read directly when no CLAUDE.md exists at or above the working directory. With a CLAUDE.md that imports or symlinks to AGENTS.md, it is not read twice. [memory](https://code.claude.com/docs/en/memory)
- [guidance] Skills: descriptions are always in context, bodies load when used. Move a CLAUDE.md section to a skill when it "has grown into a procedure rather than a fact". Keep SKILL.md under 500 lines and push reference material to supporting files. [skills](https://code.claude.com/docs/en/skills)
- [guidance] Instruction files are context, not enforcement. Adding emphasis (IMPORTANT, caps) is discouraged; a rule that cannot bend belongs in a hook or deny rule. [best practices](https://code.claude.com/docs/en/best-practices)

## 3. Other vendors (distinct points only)

- [guidance] OpenAI Codex: concatenates files from root down to the working directory, later files override. Combined size is capped by `project_doc_max_bytes` (32 KiB default), after which files are dropped. [Codex AGENTS.md guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md) (developers.openai.com redirects here)
- [guidance] Cursor rules: four activation modes (always, agent-decided by description, glob, manual). "Keep rules under 500 lines", "Reference files instead of copying their contents", avoid copying style guides (use a linter) and avoid duplicating the codebase. [rules docs](https://docs.grok.com/build/agents-window/rules) (cursor.com/docs/context/rules redirects here; the page is branded Grok Build, so verify provenance before quoting)
- [guidance] GitHub Copilot: reads `.github/copilot-instructions.md`, `.github/instructions/*.instructions.md` with `applyTo` globs, nested AGENTS.md (nearest wins), or a root CLAUDE.md or GEMINI.md. Its generation prompt asks for at most 2 pages. [repository instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)
- [guidance] Copilot: instructions work best as "short, self-contained statements". Instructions that tell it to consult external resources (such as a style guide in another repo) may not work. [response customization](https://docs.github.com/en/copilot/concepts/prompting/response-customization)
- [guidance] Gemini CLI: concatenates global, workspace and just-in-time GEMINI.md files, supports `@file.md` imports, and `context.fileName` can be set to read AGENTS.md. [GEMINI.md docs](https://geminicli.com/docs/cli/gemini-md/)
- Disagreement: Cursor says reference files instead of copying; Copilot warns that pointing at external resources may fail.

## 4. Empirical evidence

- [empirical] Gloaguen et al. (ETH Zurich, v3): LLM-generated files changed success by -0.5 points (SWE-bench) and -2 points (their benchmark), not significant. Developer-written files: +2.4 points, not significant. Cost rose about 20% (significant). [arXiv 2602.11988](https://arxiv.org/abs/2602.11988)
- [empirical] Same paper: developer-written files significantly beat generated ones. With all other docs removed, generated files helped by 2.7%, so they mostly duplicate existing docs. Repository overviews did not help agents find files faster. Agents do follow the instructions (named tools get used), which is where the cost comes from. File length showed no clear effect. Limits: Python only, 12 repos with developer files. Authors recommend only instructions not already in the README. [arXiv 2602.11988v3](https://arxiv.org/html/2602.11988v3)
- [empirical] McMillan: across 1,650 Claude Code sessions, file size, instruction position, file architecture and cross-file conflicts had no detectable effect on adherence to one target instruction. Single-author preprint. [arXiv 2605.10039](https://arxiv.org/abs/2605.10039)
- [empirical] Chatlatanagulchai et al.: 2,303 context files in 1,925 repos. Median length 335 to 535 words. Most cover testing (75.9%) and architecture (68.1%); security (14.8%) is rare. Edits are mostly additions; deletions are minimal. [arXiv 2511.12884](https://arxiv.org/abs/2511.12884)
- Disagreement: Anthropic says longer files reduce adherence; two studies found no length effect on their measures. All agree that overviews and derivable content add cost without benefit.

## 5. CONTRIBUTING.md and duplication

- [guidance] GitHub: place it in `.github`, root or `docs` (that precedence). GitHub links it when someone opens an issue or PR. Suggested content: steps for good issues and PRs, links to docs, behavior expectations. [GitHub docs](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/setting-guidelines-for-repository-contributors)
- [guidance] Open Source Guides: CONTRIBUTING covers bug reports, feature suggestions, environment setup and running tests. "Link to your CONTRIBUTING file from your README." [opensource.guide](https://opensource.guide/starting-a-project/)
- Explicit guidance on which of CONTRIBUTING.md and AGENTS.md points to which: not found in any primary source.
- [convention] Some projects make AGENTS.md point at CONTRIBUTING.md as the source of truth without restating it (seen only in search snippets of vLLM and verl-omni docs, unverified).
- [empirical] Indirect support: content duplicated from existing docs adds cost and no success gain. [arXiv 2602.11988v3](https://arxiv.org/html/2602.11988v3)

## 6. Always-loaded versus on-demand, and staleness

- [guidance] Anthropic engineering: context is "a finite resource with diminishing marginal returns"; aim for "the smallest possible set of high-signal tokens". Claude Code is a hybrid: CLAUDE.md up front, files found just in time. [context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [guidance] Always-loaded: commands, conventions, gotchas. On demand: procedures (skills), area-specific rules (path-scoped rules, nested files). [best practices](https://code.claude.com/docs/en/best-practices), [memory](https://code.claude.com/docs/en/memory)
- [guidance] Staleness: review periodically for outdated or conflicting instructions; contradictions are resolved arbitrarily. `/doctor prompt-audit` flags references to files or commands that do not exist and files that contradict each other. [memory](https://code.claude.com/docs/en/memory)
- Ownership models (CODEOWNERS for agent files) and lint rules for agent files beyond Anthropic's audit: not found in a primary source.
