# CONTRIBUTING.md and coding standards: what primary sources say

Researched 2026-12-08. Builds on `best-practice.md` beside this file and does not repeat what it establishes about AGENTS.md. Findings are tagged [guidance] (documented), [empirical] or [convention] (read in a real repo). Repo files were read raw from the default branch on the research date. Sizes are bytes of the raw file.

## Summary

1. No primary source gives a required section list for CONTRIBUTING.md. The guides agree on a core: how to report a bug, how to propose a change, how to set up and run tests, how a pull request is judged.
2. In large well-run repos the root CONTRIBUTING.md is a short router (0.5 to 3 KB) to a developer guide. Only mid-size single-team repos (ruff, uv, helm) keep one long file.
3. Code of conduct, security reporting and support each have their own file that GitHub surfaces on its own. CONTRIBUTING links to them.
4. Release procedure placement is split. ruff, uv and ty keep it in CONTRIBUTING.md. Django, pydantic, Rust, Kubernetes and CPython keep it in a separate maintainer document.
5. CI internals are never in the root CONTRIBUTING.md of any repo read here, except as "CI runs X, here is how to run it locally".
6. A coding standards file holds judgement calls. Google states the test: a rule must be worth asking every engineer to remember it, and enforcement is automated wherever possible.
7. Good standards give the reason with the rule, and often a good and bad pair. Project-level files run 4 to 15 KB.
8. Every agent file read here that names CONTRIBUTING.md points to it. No CONTRIBUTING.md restates an agent file. Several add an AI policy section.
9. Most repos with a developed agent file put their judgement rules in AGENTS.md itself (uv, ruff, Home Assistant, pydantic-ai), in files of 4 to 21 KB. A separate `CODING_STANDARDS.md` read at review time is the mattpocock/skills convention, not a common one.
10. Comment rules across Google, PEP 8, the kernel and rustc agree on "why, not what". Only a few comment and prose rules are mechanical: commented-out code, TODO format, banned characters, word lists.
11. Shared standards across repos are kept in three ways: one org-wide guide per language (Google), shared tool config packages (Vale, commitlint), and GitHub's org `.github` defaults, which cover community health files only.

## 1. What belongs in CONTRIBUTING.md

### Guidance

- [guidance] GitHub: the file "communicates how people should contribute to your project". GitHub links it when someone opens an issue or pull request, on the repo's `contribute` page, in a Contributing tab next to the README and in the sidebar. Suggested content: steps for good issues and pull requests, links to external docs, mailing lists or a code of conduct, and community expectations. [GitHub Docs: contributor guidelines](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/setting-guidelines-for-repository-contributors)
- [guidance] GitHub lists separate community health files, each with its own job: `CODE_OF_CONDUCT.md` ("standards for how to engage in a community"), `SECURITY.md` ("how to report a security vulnerability"), `SUPPORT.md` ("ways to get help"), issue and pull request templates, `FUNDING.yml`. [GitHub Docs: default community health files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)
- [guidance] Open Source Guides: CONTRIBUTING covers how to file a bug report, how to suggest a feature, and "how to set up your environment and run tests". It also states the types of contributions wanted, the roadmap or vision, and how to get in touch. Early on the file "can be simple". "Over time, you might add other frequently asked questions". The README answers a different set: what the project does, why it is useful, how to get started, where to get help. [starting-a-project source](https://github.com/github/opensource.guide/blob/main/_articles/starting-a-project.md)
- [guidance] Open Source Guides: "If you add tests, make sure to explain how they work in your CONTRIBUTING file." Outdated docs should be deleted or marked outdated. [best-practices source](https://github.com/github/opensource.guide/blob/main/_articles/best-practices.md)
- [guidance] CNCF template sections, in order: Ways to Contribute, Find an Issue, Ask for Help, Pull Request Lifecycle, Development Environment Setup, Sign Your Commits, Pull Request Checklist. [cncf/project-template](https://github.com/cncf/project-template/blob/main/CONTRIBUTING.md)
- [guidance] CNCF instructions: the goal is "to increase the number of successful contributors". Setup must let someone "get set up, build the code, test it, and submit a pull request successfully without having to ask any questions". Document tools such as linters "how they are used within the scope of your project", not a beginner's guide. The checklist says how a pull request is evaluated "and how to run those checks locally", and should also be the pull request template. Security reporting gets a link to its own process. [CNCF HowTo source](https://github.com/cncf/tag-contributor-strategy/blob/main/website/content/maintainers/templates/contributing.md)
- [guidance] The Good Docs Project template sections: Welcome, Overview, Ground rules, Community engagement, Share ideas, Before you start, Environment setup (with Troubleshoot), Best practices, Content style guide, Contribution workflow (fork and clone, report issues, issue management, commit messages, branch creation, pull requests, releases, text formats). Sections may be reordered, renamed and removed. Ground rules link to a Code of Conduct. Best practices link to a parent guide "instead of listing all the best practices". The style guide is an external link. Releases here means "release process and cadence" for contributors, not the maintainer steps. [template](https://gitlab.com/tgdp/templates/-/blob/main/contributing-guide/template_contributing-guide.md), [guide](https://gitlab.com/tgdp/templates/-/blob/main/contributing-guide/guide_contributing-guide.md)
- [guidance] Mozilla Science Lab: welcome, table of contents if the file is long, short links to resources, testing, environment details ("This might exist in the README.md depending on the project. If so, include a link."), how to submit changes, how to report a bug, style guide or coding conventions, code of conduct (inline or a separate linked file), recognition, who is involved. [Wrangling Web Contributions](https://mozillascience.github.io/working-open-workshop/contributing/)
- [guidance] Google's project template is minimal: CLA, community guidelines, code review by pull request. Google's org default is the same three sections in 1.1 KB. [google/new-project](https://github.com/google/new-project/blob/master/docs/contributing.md), [google/.github](https://github.com/google/.github/blob/master/CONTRIBUTING.md)
- Not found: opensource.google/documentation was not fetched. Statements about Google above rest on the two template files only.

### Where sources disagree

- Style rules. Mozilla and Good Docs list a style section inside CONTRIBUTING. Good Docs then says to link to a parent guide. Every large repo below links out. pydantic keeps test and docstring rules inside the contributing guide.
- Environment setup. CNCF puts it in CONTRIBUTING. Mozilla allows README with a link.
- Code of conduct. Mozilla allows it inline. GitHub gives it its own file and its own tab.

### What real repos do

| Repo                                                                                           | Root CONTRIBUTING                                           | Sections                                                                                                                                                                                                                                                                                  | Detail lives in                                                                                                      |
| ---------------------------------------------------------------------------------------------- | ----------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| [rust-lang/rust](https://github.com/rust-lang/rust/blob/HEAD/CONTRIBUTING.md)                  | 3.1 KB                                                      | subtrees and submodules, about the dev guide, LLM policy, getting help, bug reports                                                                                                                                                                                                       | [rustc-dev-guide](https://github.com/rust-lang/rustc-dev-guide/blob/HEAD/src/SUMMARY.md), std-dev-guide, Forge       |
| [python/cpython](https://github.com/python/cpython/blob/main/.github/CONTRIBUTING.rst)         | 2.3 KB, in `.github/`                                       | build status, thank you, guidelines, setting expectations, code of conduct                                                                                                                                                                                                                | [devguide](https://github.com/python/devguide/blob/main/index.rst)                                                   |
| [django/django](https://github.com/django/django/blob/main/CONTRIBUTING.rst)                   | 1.1 KB                                                      | kinds of contribution, "file a ticket first" warning, code of conduct                                                                                                                                                                                                                     | `docs/internals/contributing/`                                                                                       |
| [kubernetes/kubernetes](https://github.com/kubernetes/kubernetes/blob/master/CONTRIBUTING.md)  | 0.5 KB                                                      | link to the guide, sign the CLA                                                                                                                                                                                                                                                           | [kubernetes/community guide](https://github.com/kubernetes/community/tree/master/contributors/guide), about 18 files |
| [home-assistant/core](https://github.com/home-assistant/core/blob/dev/CONTRIBUTING.md)         | 1.7 KB                                                      | five-step process, feature suggestions, issue tracker, AI policy                                                                                                                                                                                                                          | developers.home-assistant.io                                                                                         |
| [pydantic/pydantic](https://github.com/pydantic/pydantic/blob/main/docs/contributing.md)       | root file is a path stub to `docs/contributing.md`, 13.6 KB | issues, pull requests (prerequisites, setup, branch, writing tests, run tests and lint, build docs, commit and push with title rules), documentation style, debugging, badges, third-party tests                                                                                          | same file, published on the docs site                                                                                |
| [fastapi/fastapi](https://github.com/fastapi/fastapi/blob/master/docs/en/docs/contributing.md) | none at root; a 0.3 KB docs page                            | link to help page, link to the author's site for development                                                                                                                                                                                                                              | external site                                                                                                        |
| [astral-sh/uv](https://github.com/astral-sh/uv/blob/main/CONTRIBUTING.md)                      | 12.7 KB                                                     | finding ways to help, use of AI, setup, testing, formatting, linting, crate structure, Docker, profiling and benchmarking, documentation, macOS code signing, releases                                                                                                                    | same file; [STYLE.md](https://github.com/astral-sh/uv/blob/main/STYLE.md) for user-facing text                       |
| [astral-sh/ruff](https://github.com/astral-sh/ruff/blob/main/CONTRIBUTING.md)                  | 54 KB, 1,190 lines                                          | finding ways to help, use of AI (with local agent skills), the basics (prerequisites, development, project structure, worked examples, opening a PR), MkDocs, release process, ecosystem CI, upgrading Rust, updating Python version, benchmarking and profiling, `cargo dev`, subsystems | same file; ty has its own [CONTRIBUTING.md](https://github.com/astral-sh/ruff/blob/main/crates/ty/CONTRIBUTING.md)   |
| [helm/helm](https://github.com/helm/helm/blob/main/CONTRIBUTING.md)                            | 19.8 KB                                                     | security issue, sign your work, support channels, milestones, semantic versioning, issues, proposing an idea, how to contribute a patch, pull requests, the triager, labels                                                                                                               | same file                                                                                                            |
| [rails/rails](https://github.com/rails/rails/blob/main/CONTRIBUTING.md) (GitHub's own example) | 4.7 KB                                                      | one section                                                                                                                                                                                                                                                                               | Rails guides                                                                                                         |
| [mattpocock/skills](https://github.com/mattpocock/skills/blob/main/CONTRIBUTING.md)            | 1.6 KB                                                      | where each request goes (a routing table), issues written with AI                                                                                                                                                                                                                         | `SCOPE.md`                                                                                                           |

- [convention] A recent common section is an AI policy. ruff, uv, rust, Home Assistant, Kubernetes (guide) and mattpocock/skills each have one in or linked from CONTRIBUTING. Astral keeps the policy once in its org `.github` repo and links it from each repo. [astral-sh/.github AI_POLICY.md](https://github.com/astral-sh/.github/blob/main/AI_POLICY.md)

## 2. What belongs in a coding standards file

### What goes in, and what a tool should hold

- [guidance] Google: "Not everything should go into a style guide. There is a nonzero cost in asking all of the engineers in an organization to learn and adapt to any new rule". Rules expected to be self-evident are left out on purpose: the C++ guide has no rule against `goto` because people already avoid it. [SWE at Google ch. 8](https://abseil.io/resources/swe-book/html/ch08.html)
- [guidance] Google C++ guide states the same test: "The benefit of a style rule must be large enough to justify asking all of our engineers to remember it." [C++ guide, Goals](https://google.github.io/styleguide/cppguide.html#Goals)
- [guidance] Google: the measure of too many rules "is not the raw number of rules in play, but how many an engineer needs to remember". A formatter removes rules from that count. For some languages the guide defers formatting to a tool by name (gofmt, dartfmt). [SWE ch. 8, footnote 2 and formatting section](https://abseil.io/resources/swe-book/html/ch08.html)
- [guidance] Google: "we strongly prefer to automate enforcement with tooling". What stays for humans: rules that "explicitly call for human judgment", such as "Avoid complicated template metaprogramming" and "Composition is often more appropriate than inheritance". [SWE ch. 8](https://abseil.io/resources/swe-book/html/ch08.html)
- [guidance] Google separates rules ("musts") from guidance ("shoulds"). Guidance lives outside the style guide, in primers and short tips. [SWE ch. 8](https://abseil.io/resources/swe-book/html/ch08.html)
- [guidance] Go: run gofmt to fix "the majority of mechanical style issues"; "The rest of this document addresses non-mechanical style points." [Go Code Review Comments](https://go.dev/wiki/CodeReviewComments)
- [guidance] OpenAI Codex, on review rules in AGENTS.md: "Keep rules concise, explain the behavior to flag and any safe path or exception, and reserve formatting and lint checks for CI." [Codex AGENTS.md guide](https://developers.openai.com/codex/guides/agents-md)
- [guidance] Anthropic: a hook is "for a rule with zero exceptions", and "Prefer named exports" has plenty, so that one stays in prose. Keep the enforced set small: at forty hooks "most are probably preferences". [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- [convention] mattpocock/skills `retro`: a mechanical violation "(a fixed syntactic pattern, a banned API, an import shape, a file-location rule) gets a deterministic check, full stop". "Reserve `CODING_STANDARDS.md` for genuine judgement calls". The same skill asks whether AGENTS.md instructions "should be moved to coding standards (or automated checks) instead". [retro SKILL.md](https://github.com/mattpocock/skills/blob/main/skills/engineering/retro/SKILL.md)
- [convention] Home Assistant's style page opens by naming the tool: Ruff formats, CI checks every pull request, "we never merge submissions that diverge". The page then holds only what PEPs do not decide. [Style guidelines](https://github.com/home-assistant/developers.home-assistant/blob/master/docs/development_guidelines.md)
- [convention] rustc conventions put the tool first too: formatting is `./x fmt`, checked by `tidy`. The judgement part follows: prefer exhaustive matches, follow surrounding style, avoid duplicated sources of truth, use types to enforce invariants, write useful comments, how to structure a PR. [rustc-dev-guide conventions](https://github.com/rust-lang/rustc-dev-guide/blob/HEAD/src/conventions.md)
- Architecture and decision records: no source read here says in words that architecture stays out of a style guide. In practice every repo keeps them apart: rustc-dev-guide has separate chapters, Kubernetes has `contributors/devel/`, Django has separate internals pages. ruff is the exception and keeps a Subsystems section inside CONTRIBUTING.md.

### How rules are phrased

- [guidance] Google: "Most entries in Google's style guides include these considerations, laying out the pros and cons that were weighed during the process and giving the reasoning for the final ruling. Ideally, we prioritize this detailed reasoning and include it with every rule." The stated benefit is knowing when a rule should change. [SWE ch. 8](https://abseil.io/resources/swe-book/html/ch08.html)
- [convention] Google Python guide: language rules use four fixed subheadings, Definition, Pros, Cons, Decision, with `Yes:` and `No:` code pairs. [pyguide](https://google.github.io/styleguide/pyguide.html)
- [convention] PEP 8 and the Home Assistant page use short prose plus a bad and good pair. [PEP 8](https://peps.python.org/pep-0008/#comments), [HA style](https://github.com/home-assistant/developers.home-assistant/blob/master/docs/development_guidelines.md)
- [convention] uv `STYLE.md`: numbered one-line rules with the example inline ("Use "lockfile" not "lock file"."). No reasons given. [uv STYLE.md](https://github.com/astral-sh/uv/blob/main/STYLE.md)
- [convention] uv `AGENTS.md`: one line per rule starting with PREFER, AVOID, ALWAYS or NEVER, an inline example, sometimes a reason. [uv AGENTS.md](https://github.com/astral-sh/uv/blob/main/AGENTS.md)
- [guidance] GitHub Copilot: instructions work best as "short, self-contained statements". [response customization](https://docs.github.com/en/copilot/concepts/prompting/response-customization)
- Disagreement: Google wants the reasoning with every rule. uv and Kubernetes write bare one-liners. Anthropic and Codex ask for concise rules. No source measures which form agents or humans follow better.

### Length

| File                                                                                                                                      | Size                | Notes                                                                        |
| ----------------------------------------------------------------------------------------------------------------------------------------- | ------------------- | ---------------------------------------------------------------------------- |
| [Kubernetes coding conventions](https://github.com/kubernetes/community/blob/master/contributors/guide/coding-conventions.md)             | 5.0 KB              | mostly links to Go guides, plus naming, testing and directory rules          |
| [uv STYLE.md](https://github.com/astral-sh/uv/blob/main/STYLE.md)                                                                         | 5.4 KB              | user-facing text only                                                        |
| [Home Assistant style guidelines](https://github.com/home-assistant/developers.home-assistant/blob/master/docs/development_guidelines.md) | 4.3 KB              |                                                                              |
| [rustc coding conventions](https://github.com/rust-lang/rustc-dev-guide/blob/HEAD/src/conventions.md)                                     | 7.7 KB              |                                                                              |
| [Django coding style](https://github.com/django/django/blob/main/docs/internals/contributing/writing-code/coding-style.txt)               | 14.6 KB             | pre-commit checks, Python, imports, templates, views, models, settings, misc |
| [Google Python guide](https://google.github.io/styleguide/pyguide.html)                                                                   | about 90 KB of text | an org-wide language guide, a different kind of document                     |

- [convention] mattpocock/skills: add navigation pointers to docs folders "if the standards file gets more than 1,000 lines long". [retro SKILL.md](https://github.com/mattpocock/skills/blob/main/skills/engineering/retro/SKILL.md)
- [guidance] Copilot code review: limit an instruction file to "a maximum of about 1,000 lines". [Copilot custom instructions tutorial](https://docs.github.com/en/copilot/tutorials/use-custom-instructions)
- No source gives a character budget for a standards file.

## 3. How the two files relate to AGENTS.md

`best-practice.md` section 5 found no vendor guidance on direction. That still holds: agents.md does not mention CONTRIBUTING.md, and neither do the Claude Code memory page or the Codex guide. What is new here is what real repos do.

| Repo                                                                                    | Agent file                         | What it says about CONTRIBUTING and style                                                                                                                                                                                      |
| --------------------------------------------------------------------------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [pydantic/pydantic](https://github.com/pydantic/pydantic/blob/main/AGENTS.md)           | 129 bytes                          | The whole file: "Read and follow CONTRIBUTING.md, in particular the "Pull Requests", "Writing tests" and "Commit and push your changes" sections."                                                                             |
| [astral-sh/uv](https://github.com/astral-sh/uv/blob/main/AGENTS.md)                     | 3.7 KB                             | First line: "Read CONTRIBUTING.md for guidelines on how to run tools". Then about 35 one-line code and test rules. No separate code style file                                                                                 |
| [astral-sh/ruff](https://github.com/astral-sh/ruff/blob/main/AGENTS.md)                 | 21 KB; `CLAUDE.md` is `@AGENTS.md` | Links one CONTRIBUTING section (avoiding duplicate work). Holds PR conventions, review rules, writing for human readers, test commands, development guidelines. Points to skills under `.agents/skills` for specific workflows |
| [rust-lang/rust](https://github.com/rust-lang/rust/blob/HEAD/AGENTS.md)                 | 14.5 KB                            | Mostly LLM policy gates. Then "Start with CONTRIBUTING.md" and a routing list into dev guide chapters: build, tests, formatting, architecture, review                                                                          |
| [kubernetes/kubernetes](https://github.com/kubernetes/kubernetes/blob/master/AGENTS.md) | 1.9 KB                             | Constraints, contributor guidelines, commands, style. Tells the agent to refer the human to `CONTRIBUTING.md`                                                                                                                  |
| [python/cpython](https://github.com/python/cpython/blob/main/AGENTS.md)                 | 1.0 KB                             | Points to the devguide AI policy and repeats its five principles word for word                                                                                                                                                 |
| [home-assistant/core](https://github.com/home-assistant/core/blob/dev/AGENTS.md)        | 10.3 KB                            | Commit, PR, code review, commands, testing, workflows, good practices, AI policy. Review rule: "Do not comment on code style, formatting or linting issues." Does not point to CONTRIBUTING                                    |
| [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai/blob/main/AGENTS.md)     | 20 KB; `CLAUDE.md` is a path stub  | Self-contained, with a Coding Guidelines part                                                                                                                                                                                  |
| [mattpocock/skills](https://github.com/mattpocock/skills/blob/main/CLAUDE.md)           | 4.2 KB; `AGENTS.md` is a path stub | Repo rules and pointers to `.agents/` docs. No link to CONTRIBUTING, which is for outside reporters                                                                                                                            |
| django/django, fastapi/fastapi                                                          | no `AGENTS.md` at root             | Django has a Copilot instructions file that tells Copilot not to review. [source](https://github.com/django/django/blob/main/.github/copilot-instructions.md)                                                                  |

- [convention] Direction: agent file points to CONTRIBUTING (pydantic, uv, ruff, rust, Kubernetes). No CONTRIBUTING read here points to AGENTS.md for workflow. ruff's CONTRIBUTING tells humans how to install the repo's agent skills.
- [convention] Duplication exists and is small: CPython repeats five principles, Kubernetes repeats a few contributor rules, ruff and uv repeat tool commands.
- [convention] Where judgement rules live: in AGENTS.md itself for uv, ruff, Home Assistant, pydantic-ai and Kubernetes. Only mattpocock/skills keeps a separate `CODING_STANDARDS.md`, and says "this file is read during review, not implementation". Its `code-review` skill reads every standards file the repo has: "When `CODING_STANDARDS.md` or `CONTRIBUTING.md` exists, it must be on the list." No skill ships the file; `retro` proposes it the first time a judgement rule is found. [code-review SKILL.md](https://github.com/mattpocock/skills/blob/main/skills/engineering/code-review/SKILL.md), [retro docs](https://github.com/mattpocock/skills/blob/main/docs/engineering/retro.md). The local copy at `~/.claude/skills/code-review/SKILL.md` matches.
- [guidance] Vendors list code style as agent-file content: agents.md lists "Code style guidelines" among popular sections, Claude Code lists "coding standards" and "common workflows" for a project CLAUDE.md, and Copilot says to specify "coding standards and conventions". None says to link out to a style file. [agents.md](https://agents.md/), [Claude Code memory](https://code.claude.com/docs/en/memory), [Copilot repository instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)
- Disagreement: vendor pages suggest style rules in the agent file. Anthropic's own best practices, Codex's review guidance and the retro skill all push mechanical rules out to tooling and keep the pushed file small. The two fit together only if the agent file holds the few judgement rules needed while writing, and the rest is read at review.
- [guidance] Copilot warns that instructions "to refer to external resources" may not work. That is about resources outside the repo. Whether a pointer to a file in the same repo is followed reliably is not stated. [response customization](https://docs.github.com/en/copilot/concepts/prompting/response-customization)

## 4. Release process, CI internals and maintainer procedures

| Repo                          | Release procedure                                                                                                                                                        | CI internals                                                                                                                   |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| ruff                          | "Release Process" section in CONTRIBUTING.md                                                                                                                             | "Ecosystem CI" section in CONTRIBUTING.md: what CI runs and how to run it locally                                              |
| uv                            | "Releases" section in CONTRIBUTING.md, opens "Releases can only be performed by Astral team members."                                                                    | not in CONTRIBUTING.md beyond "CI benchmarks"                                                                                  |
| ty                            | "Releasing ty" section in its CONTRIBUTING.md                                                                                                                            | none                                                                                                                           |
| pydantic                      | [release/README.md](https://github.com/pydantic/pydantic/blob/main/release/README.md), opens "This should only apply to maintainers"                                     | none in the contributing guide                                                                                                 |
| Django                        | [docs/internals/howto-release-django.txt](https://github.com/django/django/blob/main/docs/internals/howto-release-django.txt), 33 KB                                     | not checked                                                                                                                    |
| Rust                          | [Forge: release process](https://github.com/rust-lang/rust-forge/blob/HEAD/src/release/process.md), a separate site for team procedures                                  | [rustc-dev-guide: Testing with CI](https://github.com/rust-lang/rustc-dev-guide/blob/HEAD/src/tests/ci.md), 24 KB, under Tests |
| CPython                       | [PEP 101](https://peps.python.org/pep-0101/) and the devguide [development cycle](https://github.com/python/devguide/blob/main/developer-workflow/development-cycle.rst) | devguide                                                                                                                       |
| Kubernetes                    | [kubernetes/sig-release](https://github.com/kubernetes/sig-release/blob/master/release-engineering/README.md) and kubernetes/release                                     | `contributors/devel/sig-testing/`                                                                                              |
| Home Assistant, FastAPI, helm | location not verified                                                                                                                                                    | not verified                                                                                                                   |

- [convention] Two patterns. Small core teams with one long CONTRIBUTING keep the release steps in it, marked maintainer-only. Projects with a developer guide put releases in a maintainer document or a separate repo.
- [convention] No repo read here uses a root `RELEASING.md` or `MAINTAINERS.md` (ruff, uv and pydantic return 404 for `RELEASING.md`). Those names are unverified as a convention.
- [convention] No repo read here keeps cache key conventions or workflow authoring rules in CONTRIBUTING.md. Home Assistant keeps three workflow rules in AGENTS.md ("GitHub Actions workflows": how to update the actions lock file). uv keeps two workflow security rules in AGENTS.md.
- [guidance] CNCF asks the contributing guide to answer only the contributor's release question: "When does a merged pull request end up in a release?" [CNCF HowTo source](https://github.com/cncf/tag-contributor-strategy/blob/main/website/content/maintainers/templates/contributing.md)

## 5. Length, structure and splitting

- [guidance] CNCF: "Splitting out developer documentation into separate documents, such as a Contributing Tutorial and Reviewing Guide prevent your Contributing Guide becoming overwhelming." The guide keeps a table of contents that links to the other contributor docs. [CNCF HowTo source](https://github.com/cncf/tag-contributor-strategy/blob/main/website/content/maintainers/templates/contributing.md)
- [guidance] Mozilla: add a table of contents "If your CONTRIBUTING.md file is long". [Wrangling Web Contributions](https://mozillascience.github.io/working-open-workshop/contributing/)
- [guidance] Open Source Guides: start simple, grow by adding frequently asked questions. [starting-a-project source](https://github.com/github/opensource.guide/blob/main/_articles/starting-a-project.md)
- [convention] Observed sizes: routers 0.5 to 3 KB (Kubernetes, Django, Home Assistant, CPython, Rust); single-file guides 12 to 20 KB (uv, pydantic, helm); ruff 54 KB.
- [convention] How projects split: by audience and task. Kubernetes has one file each for contributing, pull requests (41 KB), coding conventions, review guidelines, GitHub workflow, release notes, issue triage and more. Django splits into writing code, coding style, unit tests, submitting patches, working with Git, committing code, writing documentation, triaging. ruff split by product (ty has its own file). [kubernetes/community guide](https://github.com/kubernetes/community/tree/master/contributors/guide), [Django writing-code index](https://github.com/django/django/blob/main/docs/internals/contributing/writing-code/index.txt)
- No source gives a size at which to split. No study of CONTRIBUTING.md length against contributor or agent outcomes was found.

## 6. Comment rules and prose rules as shared standards

Asked for by `.tracker/active/steering-files/notes.md`.

### Code comments: what the style guides say

- [guidance] Google C++: "the best code is self-documenting". "Do not state the obvious. In particular, don't literally describe what code does, unless the behavior is nonobvious to a reader who understands C++ well. Instead, provide higher-level comments that describe why the code does what it does, or make the code self-describing." Comment "tricky, non-obvious, interesting, or important parts". [C++ guide, Comments](https://google.github.io/styleguide/cppguide.html#Comments)
- [guidance] Google Python: "never describe the code. Assume the person reading the code knows Python (though not what you're trying to do) better than you do." Comment tricky parts: "If you're going to have to explain it at the next code review, you should comment it now." [pyguide 3.8.5](https://google.github.io/styleguide/pyguide.html#385-block-and-inline-comments)
- [guidance] Google TODO format: `TODO` in caps, a parenthesized link to context (ideally a bug), a colon, an explanation, so it can be searched. [pyguide 3.12](https://google.github.io/styleguide/pyguide.html#312-todo-comments)
- [guidance] SWE at Google ch. 10 splits comments into API comments and implementation comments, with different readers. [SWE ch. 10](https://abseil.io/resources/swe-book/html/ch10.html)
- [guidance] PEP 8: "Comments that contradict the code are worse than no comments." "Use inline comments sparingly." They are "unnecessary and in fact distracting if they state the obvious" (`# Increment x` is bad, `# Compensate for border` is good). Public modules, functions, classes and methods get docstrings. [PEP 8, Comments](https://peps.python.org/pep-0008/#comments)
- [guidance] Linux kernel: "NEVER try to explain HOW your code works in a comment: it's much better to write the code so that the working is obvious". Avoid comments inside a function body; put them at the head, saying what it does "and possibly WHY". No boilerplate kernel-doc that repeats the signature. [coding-style, 8) Commenting](https://www.kernel.org/doc/html/latest/process/coding-style.html#commenting)
- [guidance] rustc: "Write comments that say why you have done a thing, not what you have done." [rustc-dev-guide conventions](https://github.com/rust-lang/rustc-dev-guide/blob/HEAD/src/conventions.md)
- [guidance] Go: doc comments on every exported name, full sentences that begin with the name of the thing. gofmt reformats doc comments. [Code Review Comments](https://go.dev/wiki/CodeReviewComments), [Go Doc Comments](https://go.dev/doc/comment)
- [guidance] Rust API Guidelines cover documentation comments only (crate docs, an example per item, errors, panics and safety sections). They say nothing about inline comments. [API Guidelines: Documentation](https://rust-lang.github.io/api-guidelines/documentation.html)
- Disagreement: the kernel says a comment tells WHAT, not HOW, and may say why. Google, PEP 8 and rustc say why, not what. They agree that a comment does not narrate the mechanics. The kernel and Go require a comment at the head of a function or on an exported name. `AGENTS.md` in this repo says agents write no docstrings at all, which is stricter than any guide read here.
- [convention] Agent files repeat the same rules, which suggests agents break them often: Kubernetes ("Comments explain "why", not "what""), Home Assistant (no comments that restate the next line, no section divider comments, never justify a change by what the code looked like before), uv and ruff (do not leak conversation or iteration history into comments or PR text; explain current behavior, not "preserve the existing behavior"). [k8s AGENTS.md](https://github.com/kubernetes/kubernetes/blob/master/AGENTS.md), [HA AGENTS.md](https://github.com/home-assistant/core/blob/dev/AGENTS.md), [uv AGENTS.md](https://github.com/astral-sh/uv/blob/main/AGENTS.md), [ruff AGENTS.md](https://github.com/astral-sh/ruff/blob/main/AGENTS.md)

### Comments: mechanical or judgement

| Rule                                                   | Tool                                                                                                                                          | Source                                                                                                                                                                                                                                         |
| ------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| No commented-out code                                  | ruff `ERA001`. Known problem: "Prone to false positives" on comments that look like code                                                      | [rule source](https://github.com/astral-sh/ruff/blob/main/crates/ruff_linter/src/rules/eradicate/rules/commented_out_code.rs)                                                                                                                  |
| TODO format: tag spelling, author, issue link, colon   | ruff `TD001` to `TD007`                                                                                                                       | [rule source](https://github.com/astral-sh/ruff/blob/main/crates/ruff_linter/src/rules/flake8_todos/rules/todos.rs)                                                                                                                            |
| No TODO, FIXME, XXX or HACK at all                     | ruff `FIX001` to `FIX004`. The docs warn the rule may not suit a project that uses TODOs as documentation                                     | [rule source](https://github.com/astral-sh/ruff/blob/main/crates/ruff_linter/src/rules/flake8_fixme/rules/todos.rs)                                                                                                                            |
| Confusable Unicode in strings, docstrings and comments | ruff `RUF001`, `RUF002`, `RUF003`. The table maps the en dash (U+2013) and the right single quote (U+2019). The em dash (U+2014) is not in it | [rule source](https://github.com/astral-sh/ruff/blob/main/crates/ruff_linter/src/rules/ruff/rules/ambiguous_unicode_character.rs), [table](https://github.com/astral-sh/ruff/blob/main/crates/ruff_linter/src/rules/ruff/rules/confusables.rs) |
| Docstring format                                       | ruff pydocstyle rules with a convention setting (unverified here, not fetched)                                                                |                                                                                                                                                                                                                                                |
| Comment is one line                                    | a small custom check could count consecutive comment lines; no ruff rule found                                                                |                                                                                                                                                                                                                                                |
| Comment says why, not what                             | judgement                                                                                                                                     |                                                                                                                                                                                                                                                |
| Comment is about our own code and should be a rename   | judgement                                                                                                                                     |                                                                                                                                                                                                                                                |
| Comment narrates the change or the session             | judgement; a word list catches some ("previously", "now we", "as requested")                                                                  |                                                                                                                                                                                                                                                |

### Prose: style guides and what linters enforce

- [guidance] Google developer documentation style guide: conversational tone, active voice, second person, sentence case headings, serial commas, a word list. The word list says avoid "leverage" when you mean use, and do not use "utilize" when you mean use. Em dashes are allowed, with no spaces around them. [highlights](https://developers.google.com/style/highlights), [word list](https://developers.google.com/style/word-list), [dashes](https://developers.google.com/style/dashes)
- [guidance] Microsoft Writing Style Guide: "Shorter is always better." Sentence-style capitalization. Em dashes are allowed but "don't overuse them". [top 10 tips](https://learn.microsoft.com/en-us/style-guide/top-10-tips-style-voice), [dashes](https://learn.microsoft.com/en-us/style-guide/punctuation/dashes-hyphens/emes)
- [guidance] uv: "Em-dashes are okay, but not recommended when using monospace fonts." [uv STYLE.md](https://github.com/astral-sh/uv/blob/main/STYLE.md)
- [convention] mattpocock/skills: "No em-dashes anywhere in this repo's prose", and "never do a blind character substitution": rewrite the sentence. [CLAUDE.md](https://github.com/mattpocock/skills/blob/main/CLAUDE.md)
- Disagreement: no published style guide bans the em dash. Google, Microsoft and uv allow it. The ban is a house rule in mattpocock/skills, in `unslop` and in this repo's owner rules. A Factory that ships it ships a house rule, not an industry rule.
- [guidance] Diataxis sorts documentation into four forms: tutorials, how-to guides, reference and explanation. It is about what kind of page to write, not sentence style, and nothing in it is a lint rule. [diataxis.fr](https://diataxis.fr/)
- [guidance] Conventional Commits 1.0.0 fixes the shape `<type>[optional scope]: <description>`, optional body and footers, and `!` or a `BREAKING CHANGE:` footer for breaking changes. Only `fix` and `feat` have defined meaning. The shape is fully mechanical. [spec](https://www.conventionalcommits.org/en/v1.0.0/)
- [guidance] commitlint checks commit messages against that shape and shares configuration as npm packages. [commitlint](https://github.com/conventional-changelog/commitlint)
- [guidance] Vale "doesn't ship opinions of its own". A style is a folder of YAML rules. It parses Markdown, AsciiDoc, reStructuredText and HTML, and skips code spans, URLs and fenced blocks before a rule runs. Rule types include a token list (`existence`) and a swap list (`substitution`). Packages for the Google and Microsoft guides sync with one config line. Neither package is maintained by Google or Microsoft. [Vale README](https://github.com/errata-ai/vale), [Google package](https://github.com/errata-ai/Google)
- [convention] A banned-character rule in Vale is five lines: `extends: existence`, `nonword: true`, and a regex token. The Google package's dash rule uses a token that matches whitespace, an em or en dash, then whitespace. A word list is a `substitution` rule with a `swap` map. [EmDash.yml](https://github.com/errata-ai/Google/blob/master/Google/EmDash.yml), [WordList.yml](https://github.com/errata-ai/Google/blob/master/Google/WordList.yml)
- [guidance] proselint ships fixed checks by name: hedging, cliches, corporate speak, jargon, repeated words, metadiscourse, typography and more, each switchable in config. [proselint README](https://github.com/amperser/proselint)
- [guidance] markdownlint has 53 built-in rules about Markdown structure: heading levels, a required heading structure (`MD043`), proper-name capitalization from a list (`MD044`). It has no built-in banned-word or banned-character rule, and supports custom rules. [markdownlint README](https://github.com/DavidAnson/markdownlint)
- Not verified: whether Vale can lint comments inside Python source, and whether any tool lints PR bodies or ticket text without custom glue.

### Local skills

Both are present at `~/.claude/skills/` (links into `~/.agents/skills/`). Both set `disable-model-invocation: true`, so only the user can start them.

`no-comments` (`SKILL.md`, with `references/comment-sicko.md`):

- A subagent deletes every comment in the diff except a keep-list: license headers; non-obvious behavior forced by an external dependency, platform, vendor or protocol; doc comments that define a public API contract; issue or RFC links for a constraint code cannot express; `prettier-ignore` and suppressions of faulty or style-only rules.
- A surprise in our own code is not a keep. The comment goes and the symbol is flagged for a rename, extraction or type.
- A constraint comment ("do not remove") is offered an encoding as a type, runtime check, test or lint, then deleted.
- Mechanical: almost none. Each keep or kill needs a reading of the code. A grep can find the scent words the skill names ("IMPORTANT", "do not remove", "fine for now") for review, not for a verdict.

`unslop` (`SKILL.md`, 29 numbered rules):

- Mechanical by character or word list: 7 (AI vocabulary list), 13 (no em or en dashes), 18 (no emojis), 19 (straight quotes), 20 (chatbot phrases), 26 (abstract metaphor noun list), 31 ("utilize", "leverage"), parts of 8 ("serves as", "boasts") and 23 ("in order to", "it is important to note that").
- Mechanical with a pattern, some false positives: 9 ("not just X, but Y"), 16 (bold label that restates its line), 17 (sentence case headings).
- Judgement: 3, 5, 10, 11, 12, 14, 15, 22, 24, 25, 27, 28, 29, 30, 32, 33 (for example one name per thing, no forced threes, name the mechanism, one idea per sentence, active voice).

### Where shared standards are kept

- [guidance] One guide per language for the whole organization, owned by a small group: "for each language's style guide, final decisions and approvals are made by the style guide's owners", the style arbiters. Projects get latitude only where the guide grants it. [SWE ch. 8](https://abseil.io/resources/swe-book/html/ch08.html)
- [guidance] GitHub org `.github` repo: a default community health file is used by every repo in the org that lacks its own. The supported list has CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, SUPPORT, FUNDING and templates. A style guide and an agent file are not on it. A repo with its own file gets none of the default: there is no merging. [GitHub Docs](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)
- [convention] Astral keeps `AI_POLICY.md`, `CODE_OF_CONDUCT.md` and `SECURITY.md` in its org `.github` repo. Each repo's CONTRIBUTING links the policy. Its prose rules (`STYLE.md`) are per repo. [astral-sh/.github](https://github.com/astral-sh/.github)
- [convention] Kubernetes: per-repo CONTRIBUTING files of a few lines point to one shared guide and one shared coding conventions page in kubernetes/community. [kubernetes/community guide](https://github.com/kubernetes/community/tree/master/contributors/guide)
- [convention] Tooling config as the shared part: Vale packages, commitlint shared configs, a ruff config. The rule text lives in the tool, the repo holds one line that selects it.
- No source describes a shared file with a managed part and a repo-owned part in the same file. That is the Factory's own design, without a precedent found here.

## Conclusions for the Factory

Read against `src/bakelib/factories/README.md` (principles 1 to 11 and "Which home for which content").

### Proposed sections: CONTRIBUTING.md

| #   | Section                          | Holds                                                                                                                                     | Kind                                                                     |
| --- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| 1   | What to read first               | Pointers with the case that reaches each: `CODING_STANDARDS.md` before writing code, `GLOSSARY-MAP.md` for words, `docs/adr/` for reasons | fixed (these paths are fixed in every Factory repo)                      |
| 2   | More to read                     | Architecture page, tests README, module READMEs, maintainer docs (release, CI)                                                            | editable                                                                 |
| 3   | Setup                            | The one command that makes a working checkout                                                                                             | patterned, from the Space                                                |
| 4   | Checks before committing         | Lint and test commands, the full-CI variant, a targeted test run                                                                          | patterned (already planned; same source as the `AGENTS.md` command line) |
| 5   | Workflow                         | Branch model, commit message format, pull request, review, merge, dependency bumps                                                        | editable; patterned if a Space fixes the commit format                   |
| 6   | Tickets                          | Where work is tracked and how to report a bug or propose a change                                                                         | patterned, from the ticket tracker variant                               |
| 7   | What a pull request is judged on | The checklist a reviewer and the Automated review apply                                                                                   | fixed if the Factory defines the review; else editable                   |
| 8   | AI use                           | Policy for agent-made contributions                                                                                                       | editable (absent in a private repo)                                      |

Sections 1, 3, 4 and 6 are the same structure in every Factory repo. Sections 2, 5 and 8 hold facts only the repo knows.

### Proposed sections: CODING_STANDARDS.md

| #   | Section                    | Holds                                                                                                 | Kind                                         |
| --- | -------------------------- | ----------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| 1   | Opening line               | Which tools hold the mechanical rules and the command that runs them; this file holds judgement calls | patterned, from the Space's lint steps       |
| 2   | The repo's judgement calls | Naming, types, design rules, testing, each as rule, reason, and a bad and good pair where one helps   | editable                                     |
| 3   | Comments                   | Why not what; the keep-list; our-code surprises get a rename                                          | fixed, a few lines (see below)               |
| 4   | Prose                      | The short list of judgement rules for docs, commits, PR bodies and tickets                            | fixed, a few lines, or a variant (see below) |
| 5   | Steering files             | The one line for reviews                                                                              | fixed (exists today)                         |

### Does not belong: CONTRIBUTING.md

| Content                                      | Better home                                                                                                                                                |
| -------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| What the project is, install, first use      | root `README.md`                                                                                                                                           |
| Style and design rules                       | `CODING_STANDARDS.md`                                                                                                                                      |
| How the system works                         | `docs/reference/` or a module README                                                                                                                       |
| Reasons for a decision                       | an ADR                                                                                                                                                     |
| Maintainer-only release steps                | a pointed maintainer doc (for example `docs/dev/releasing.md`), linked from section 2                                                                      |
| CI internals and workflow authoring rules    | a pointed doc beside the workflows or in `docs/reference/`; no-exception parts as a lint step; in a Factory repo, in the template that writes the workflow |
| Code of conduct, security reporting, support | `CODE_OF_CONDUCT.md`, `SECURITY.md`, `SUPPORT.md`                                                                                                          |
| Instructions for users trying a pre-release  | the docs site                                                                                                                                              |
| Agent-only procedures                        | `docs/agents/`                                                                                                                                             |

### Does not belong: CODING_STANDARDS.md

| Content                                                              | Better home                                            |
| -------------------------------------------------------------------- | ------------------------------------------------------ |
| Formatting, import order, anything a formatter fixes                 | tool config                                            |
| A rule with a fixed pattern (banned name, banned API, file location) | a lint step                                            |
| A rule nobody breaks                                                 | nowhere (Google's `goto` case)                         |
| How a subsystem behaves at run time                                  | `docs/reference/` or a module README                   |
| Why a rule exists at length, with options rejected                   | an ADR, one line of reason stays with the rule         |
| Commands and workflow steps                                          | `CONTRIBUTING.md`                                      |
| A list of pointers to reference docs                                 | `AGENTS.md` or `CONTRIBUTING.md` section 1 and 2, once |

### This repo's CONTRIBUTING.md (11.5 KB)

| Existing section                                                                   | Verdict                                                                                                                                                                                                                                                              |
| ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Workflow (6 bullets)                                                               | Fits. It is already sections 1, 2, 4 and part of 5                                                                                                                                                                                                                   |
| Betas and release candidates: branches, publishing, version scheme                 | Move to a maintainer release doc. This matches Django, pydantic, Rust and CPython. Keeping it follows ruff and uv, so it is a choice, not an error                                                                                                                   |
| Pre-release lower bounds; Trying one in a repo                                     | Move to the docs site: the reader is a bake user, not a contributor                                                                                                                                                                                                  |
| CI caching (about 8 KB: key pattern, three recipes, placement, naming, key points) | Move out. No repo read here keeps this in CONTRIBUTING. Candidates: a doc under `docs/reference/`, or the bakelib template and Space methods that write the cache steps, since `CODING_STANDARDS.md` already says CI cache paths and key files come from `BaseSpace` |
| "Use full commit SHA" and the key naming pattern                                   | Lint steps (principle 7)                                                                                                                                                                                                                                             |

Two pointers follow the move: "GitHub Actions caching: `CONTRIBUTING.md`" in `AGENTS.md` and in `CODING_STANDARDS.md`.

### This repo's CODING_STANDARDS.md (5.5 KB)

| Existing section                                                               | Verdict                                                                                                                               |
| ------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------- |
| Opening line (mechanical rules live in ruff and ty)                            | Fits. Matches Home Assistant and rustc                                                                                                |
| Naming: the variable is `bakebook`                                             | A fixed pattern. Candidate for a lint step                                                                                            |
| Types: `Field()` inside `Annotated`                                            | A fixed pattern. Candidate for a lint step                                                                                            |
| Docstrings: NumPy format                                                       | Tool config if ruff's docstring convention setting covers it (unverified)                                                             |
| Spaces: the seam rule                                                          | Fits. A judgement rule with a reason. The table is long for a rule; it could be a pointer to a reference page with the rule kept here |
| Environment variables: `BAKE_NAME` and `_BAKE_NAME` naming                     | Fits. The "one constant, only place the string appears" line is a fixed pattern, a lint candidate                                     |
| Environment variables: how `_prepare_subprocess_env` strips and sets variables | Move to a module README or `docs/reference/`: it describes how the system works                                                       |
| Testing: assert on captured stderr, with a bad and good pair                   | Fits, and is the best-phrased rule in the file. Check it has one home against `tests/README.md`                                       |
| Lint checks: reuse `report_problems` and `gitignored`                          | Fits                                                                                                                                  |
| Reference (five pointers)                                                      | Remove. `AGENTS.md` "Read before working" has the same list                                                                           |
| Steering files                                                                 | Fits (managed)                                                                                                                        |

### Comment and prose rules: lint, managed, or editable

(a) Lint check candidates:

- ruff `ERA001` for commented-out code, through the Python Space's ruff config.
- TODO format (`TD` rules) if the Factory wants tracked TODOs.
- Banned characters in Markdown: em dash, en dash, curly quotes, decorative emoji. A grep must skip code blocks, inline code and quoted text. Vale does that by parsing; a hand-written check has to do it itself.
- A short banned-word and phrase list in Markdown (the lists in `unslop` rules 7, 20, 23, 26, 31).
- Commit message shape, if a Space fixes Conventional Commits.
- ruff `RUF001` to `RUF003` already flag the en dash in Python strings, docstrings and comments, and do not flag the em dash.

(b) Shared managed section candidates (a few lines each, judgement only):

- Comments: say why, not what; the keep-list from Comment Sicko; a surprise in our own code gets a rename or a restructure; no comment that narrates the change or the session. The first rule is backed by Google, PEP 8, rustc and the kernel. The last is backed by the uv, ruff and Home Assistant agent files.
- Prose: one name per thing; name the mechanism or the number; one idea per sentence; active voice; write for a reader who has not seen the session. These are the `unslop` judgement rules with the widest backing in the Google and Microsoft guides.

(c) Repo editable:

- Docstring policy (this repo: agents write none; NumPy format).
- Terminology and proper names (uv's "lockfile", "Just uv").
- Extra banned words, and any exception to a shared rule.
- Whether the dash ban applies at all, since no published guide has it.

### Shared standards: slot, fixed text, or mixin

Fixed managed text in `BaseFactory`:

- For: every Factory repo and every review agent gets the same rules with no setup, which is the problem `notes.md` states. Google's model is one guide, not a choice of guides.
- For: the text is short and principle 8 keeps it short.
- Against: some rules are house rules (the dash ban, the word list). Principle 5 says what depends on a choice comes from a variant, and a repo that disagrees can only detach the whole file.
- Against: it spends the `CODING_STANDARDS.md` character budget in every repo before the repo writes a line.

A Factory slot with variants:

- For: prose style is a real choice (Google guide, Microsoft guide, a house style), the same way a ticket tracker is.
- Against: a slot is required and takes exactly one variant. Standards are additive: a repo may want the comment rules and not the prose rules, or both. Only one variant exists today, so the slot would add a required base class to every bakebook for no present choice.
- Against: the comment rules have near-universal backing and do not need a variant.

An opt-in mixin class:

- For: fits additive standards. One mixin per rule set (comments, prose) adds its managed lines through a seam and its lint steps through `_get_lint_steps()`, so text and check arrive together and leave together.
- For: this is how tool ecosystems share standards (a Vale package, a commitlint config): opt in by one line.
- Against: opt-in means a new Factory repo starts without the rules, and the maintainer's problem returns in every repo that forgets the mixin.
- Against: more classes in the bases list, and a hook in `CODING_STANDARDS.md` that is empty in repos without the mixin.

The sources fit a split better than any single option: comment rules as fixed text (universal), prose rules through a seam with an empty default that a mixin fills (house style), and the mechanical half of both as lint steps that carry no prose.

### Findings that question the current design

1. `CODING_STANDARDS.md` as a pointed file read "before writing code or reviewing a diff" has no precedent here. The repos with developed agent files put implementation-time judgement rules in the pushed file. The one source for a separate file reads it at review only. A file read before every code change costs like a pushed file, so either its budget should be set like one, or the pointer should narrow to review.
2. The home table sends every procedure to `CONTRIBUTING.md` ("A step of the workflow, a command to run", and `docs/reference/` "does not hold procedures"). Under that table the release procedure and the CI caching guide are correctly placed today. The sources say otherwise for maintainer-only procedures, so the table needs a row for them, and `CONTRIBUTING.md` likely needs a size budget or a rule that it routes.
3. Agent files point to CONTRIBUTING, and a contributing guide that carries test and PR rules can be the whole agent instruction (pydantic's 129 bytes). The planned duplicate command line in `AGENTS.md` matches what uv, ruff and Kubernetes do. No change needed there.

## Open questions the sources do not settle

- Does an agent follow a pointer to `CONTRIBUTING.md` or `CODING_STANDARDS.md` as reliably as text in the pushed file? Copilot's warning is about external resources. No study tests same-repo pointers.
- Rule plus reason plus example, or a bare one-liner: which do agents follow better, and which costs less per rule followed? Google argues for reasons on maintenance grounds, not adherence.
- What character budget fits a standards file? Observed project files are 4 to 15 KB. No source ties size to adherence for a pointed file.
- Should maintainer-only procedures be in the Steering map at all, or be reachable only from `CONTRIBUTING.md` section 2?
- Should the Factory manage `CODE_OF_CONDUCT.md`, `SECURITY.md` and pull request templates, given GitHub already offers org-level defaults for them? The org default is replaced whole by a repo file, so it cannot carry a managed part plus a repo part.
- Is a dash ban right for every Factory repo? Published guides allow the em dash.
- Vale as a dependency against a hand-written check: Vale parses Markdown and skips code, a grep does not. Whether Vale reads Python comments was not verified.
- Can comment rules be checked outside Python? ruff covers Python only. Factory repos on other stacks need another tool per stack or review only.
- Where do rules for PR bodies, commit bodies and tickets get enforced? No linter read here covers PR bodies or tickets without custom glue.
- Home Assistant, FastAPI and helm release doc locations, the opensource.google documentation pages, and ruff's docstring convention setting were not verified.
