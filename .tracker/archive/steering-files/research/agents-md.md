# AGENTS.md content and structure: what primary sources say

Researched 2026-12-08. Builds on `best-practice.md` and `contributing-and-coding-standards.md` beside this file and does not repeat them. Findings are tagged [guidance], [empirical] or [convention] (read in a real repo, raw file, default branch, research date). Conclusions come first, evidence after.

## Conclusions for the Factory

The decisions already made hold up: one pushed file with case-naming pointers, a 6,000 character budget, a generated command line, lint steps for rules with no exceptions. Three details are questioned at the end of this part.

### Proposed sections for AGENTS.md

| #   | Section                                                                         | Kind                                   | Reason                                                                                         | Source (section below) |
| --- | ------------------------------------------------------------------------------- | -------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------- |
| 0   | Marker comment, one line                                                        | fixed                                  | Only Claude Code strips comments, so elsewhere it costs characters                             | 3                      |
| 1   | Title and what the repo is, one to three sentences                              | editable                               | The one overview line every run needs. No layout, no stack list                                | 1, 5                   |
| 2   | `## Commands`: the check to run, how to run one test, what not to run (3 to 6)  | patterned (the Space's Python source)  | A task runner's commands cannot be guessed, and `bake --help` costs 8,181 characters           | 4                      |
| 3   | `## Read before`: bake's pointers                                               | fixed, plus patterned from the tracker | Same in every Factory repo. `CODING_STANDARDS.md` and `docs/agents/steering.md` belong here    | 3                      |
| 4   | `## Read before`, continued: the repo's pointers                                | editable                               | Only the repo knows its docs. One list, so a lint step can check each line has a path and case | 3                      |
| 5   | `## Rules`: what applies to every task in this repo                             | editable                               | Judgement rules and gotchas that cost a fix run when missed                                    | 2, 5                   |
| 6   | `## Agent skills`: the facts skills expect in context, and the Retro notes duty | patterned (tracker) and fixed          | Skills say the tracker and labels "should have been provided to you"                           | 1                      |

- The order is by what a reader needs first. No source shows that position changes adherence (section 2). Fixed parts sit above the repo's rules so they are in the same place in every repo and survive a truncation.
- Parts 1, 4 and 5 are three Editable blocks where today there is one. A cheaper variant keeps one block and uses the structure below as its placeholder text.

### Inner structure of the editable part

```markdown
# <repo name>

<What it is, in one to three sentences. Include the fact a newcomer gets wrong.>

## Read before

- Read `<path>` before <case>.

## Rules

- <Do this>, <reason in a clause, only when the rule must stretch to cases it does not name>.
```

- **Pointer**: one line, `Read <path in backticks> before <an action on a thing>.` One case per line. Name the section when the file is long. No bare topic label ("Architecture: `path`"), no "See `path`", no "If you ..." opening, never a bare `@path`.
- **Rule**: one line, verb first, the wanted behaviour, exact command where one exists. A prohibition only for a guardrail. No capitals for emphasis. Nothing a tool can check (principle 7). A rule about one folder goes in that folder's README behind a pointer.

### The managed "Agent skills" text

Rendered in this repo it is 946 characters: heading 17, Issue tracker 121, Triage labels 156, Domain docs 201, Steering files 451.

| Sentence                                                              | Verdict                                                                                                               |
| --------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| "Local markdown under `.tracker/` (committed), never `.scratch/`."    | Earns its place: it overrides the skills' `.scratch/` default. "See ..." names no case                                |
| The five label strings                                                | Shorter: they are the canonical names the skills already hold. mattpocock/skills writes "Canonical names, unchanged." |
| "which bake manages; add new terms to this repo's own glossary"       | Move behind the pointer: `docs/agents/domain.md` says it and `bake mc sync` reverts a wrong edit                      |
| "Read `CODING_STANDARDS.md` before writing code or reviewing a diff." | Earns its place, and is hidden under a heading about Steering files. Move to part 3                                   |
| "For a retro ... instead of a skill's default ..."                    | Earns its place: it overrides a skill. Can be shorter                                                                 |
| "After an Implement, Automated review or review-fix run ..."          | Earns its place: nothing else in a run triggers it. Give it its own line                                              |
| "Read that file too before editing a Steering file."                  | Earns its place. Spell the path out and move to part 3                                                                |

Rewritten section, 695 characters:

```markdown
## Agent skills

- **Issue tracker**: markdown files in `.tracker/` (committed), not `.scratch/`. Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.
- **Triage labels**: canonical names, unchanged. Details: `docs/agents/triage-labels.md`.
- **Domain docs**: multi-context. Read `docs/agents/domain.md` before exploring code or naming a thing; `GLOSSARY-MAP.md` lists the glossaries.
- **Retro notes**: write them at the end of every Implement, Automated review and review-fix run, before opening a PR or resolving a ticket. Format: `docs/agents/steering.md`.
- **Retro**: follow "Running a retro" in `docs/agents/steering.md`; it replaces a skill's own retro steps.
```

Two lines moved to part 3, 135 characters:

```markdown
- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.
- Read `docs/agents/steering.md` before editing a Steering file.
```

Total 830 against 946. The gain is form more than size: every pointer names its case and the standards pointer sits where pointers are read.

### This repo's editable part (2,098 of 3,187 characters)

| Part                                                                     | Chars       | Verdict                                                                                                                                   |
| ------------------------------------------------------------------------ | ----------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Title and identity                                                       | 258         | Fits. The two CLIs are the fact a newcomer gets wrong                                                                                     |
| "Vocabulary: ... `GLOSSARY-MAP.md` ... `docs/adr/`"                      | part of 787 | Remove: the managed Domain docs line already says it (principle 2)                                                                        |
| "Architecture ...:", "Bakebook class ...:", "GitHub Actions caching:"    | part of 787 | Keep the targets, change the form: each names a topic, not a case                                                                         |
| The three "Before ..." lines                                             | part of 787 | Fit. Lead with "Read"                                                                                                                     |
| "Commands: `bake --help` (...)"                                          | part of 787 | Replace with the managed command line                                                                                                     |
| "Run targeted tests ..." and the 80 seconds                              | part of 393 | Fits. Belongs in Commands once that part exists                                                                                           |
| "Write no docstrings", "Do not commit automatically", the task list rule | part of 393 | Fit. The commit rule is a guardrail a Factory runner must follow too, so it stays in the shared file                                      |
| "Trying a Space for real" with its code block                            | 660         | Move: a procedure for one case, 21% of the file. No other doc holds it. Home: a section of `tests/README.md`, reached by one pointer line |

After these moves the editable part is about 1,300 characters.

### What the Factory should not put in AGENTS.md

- A layout, an architecture summary, a stack or dependency list.
- A copy of `CONTRIBUTING.md` or `CODING_STANDARDS.md` text beyond the generated command lines.
- A rule a lint step enforces.
- A procedure of more than one step. The file names the duty and points to the steps.
- The full command list, or `bake --help` as the way to find the daily commands.
- Emphasis words, and "See `<file>`" lines with no case.
- A bare `@path`: Claude Code and Gemini CLI inline it at launch.
- Harness-specific text. The file is shared, so every harness reads every line.
- One maintainer's preferences that a Factory runner need not follow (`CLAUDE.local.md` or user rules hold those).
- An append-only "Learnings" section. The Retro notes route replaces it.

### Findings that question the current design

1. **The `.claude/CLAUDE.md` link is no longer needed by current Claude Code and has a cost.** Claude Code 2.1.277 and later reads `AGENTS.md` when no `CLAUDE.md` exists. With the link present it reads `CLAUDE.md` files only, so a nested `AGENTS.md` never loads unless it gets its own link. On Windows without `core.symlinks` the link becomes a one-line text file. This is vendor documentation, strong on behaviour. It is a reason to reopen the decision only if the Factory wants nested files or Windows users; the link is still right for older versions.
2. **`bake --help` is the costly form.** Its output (8,181 characters, measured here) exceeds the whole file budget. The planned command line should carry the single-test invocation and what not to run, not only command names.
3. **The managed pointers are in the weakest place and form.** They sit under "Agent skills" at the end, three of five say "See" with no case, and the standards pointer is inside a paragraph about retros.

Smaller: the 80 line and 6,000 character budgets disagree for long bullet lines. A `.gitignore` entry for `CLAUDE.local.md` and `AGENTS.override.md` stops a committed override replacing the managed file in Codex.

### Open questions the sources do not settle

- Does an agent read a pointed file as reliably as it follows a pushed rule? No study tests pointers. The planned `Read` line in Retro notes would measure it.
- Case first or verb first in a pointer? The wording study tested "If ..." on an always-on rule, not a pointer.
- Does a reason clause help with cases the rule does not name? Does a one-sentence identity help at all? How many commands is too many? Not measured.
- Would nested files serve module READMEs better than pointers?
- Not checked: whether Cursor, Codex, Copilot and opencode strip HTML comments; the often-repeated Copilot code review limit of 4,000 characters (not found on the GitHub Docs pages read); Cursor skill locations; `@path` handling in Codex, Copilot and opencode.
- The Claude Code `/init` and `/doctor` texts were read from one binary (2.1.337). They are not published and may change.

## Evidence

Sources used often: Claude Code [memory](https://code.claude.com/docs/en/memory) and [best practices](https://code.claude.com/docs/en/best-practices), Anthropic [prompting](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices), [Codex guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [Codex init prompt](https://github.com/openai/codex/blob/main/codex-rs/tui/assets/prompt_for_init_command.md), [Cursor rules](https://docs.grok.com/build/agents-window/rules) (provenance caveat as in `best-practice.md`), [Copilot instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions). "CC binary" means prompt text read locally from the Claude Code 2.1.337 binary; it is shipped but not published.

### 1. Anatomy of real agent files

Bytes now, and bytes at the first commit (GitHub commits API).

- Routers and gate files: [ty](https://github.com/astral-sh/ty/blob/main/AGENTS.md) 323; [kubernetes](https://github.com/kubernetes/kubernetes/blob/master/AGENTS.md) 1,885 (was 3,615); [claude-code](https://github.com/anthropics/claude-code/blob/main/CLAUDE.md) 2,218; [uv](https://github.com/astral-sh/uv/blob/main/AGENTS.md) 3,746 (was 1,334); [mattpocock/skills](https://github.com/mattpocock/skills/blob/main/CLAUDE.md) 4,206 (was 488); [claude-code-action](https://github.com/anthropics/claude-code-action/blob/main/CLAUDE.md) 5,817.
- Self-contained files: [home-assistant](https://github.com/home-assistant/core/blob/dev/AGENTS.md) 10,338 (was 40,991); [zed](https://github.com/zed-industries/zed/blob/main/AGENTS.md) 12,272; [rust](https://github.com/rust-lang/rust/blob/HEAD/AGENTS.md) 14,532; [vscode](https://github.com/microsoft/vscode/blob/main/.github/copilot-instructions.md) 15,715; [openai-agents-python](https://github.com/openai/openai-agents-python/blob/main/AGENTS.md) 16,627; [opencode](https://github.com/sst/opencode/blob/dev/AGENTS.md) 19,591 (was 428); [pydantic-ai](https://github.com/pydantic/pydantic-ai/blob/main/AGENTS.md) 20,213; [ruff](https://github.com/astral-sh/ruff/blob/main/AGENTS.md) 21,221 (was 4,351); [airflow](https://github.com/apache/airflow/blob/main/AGENTS.md) 25,499 (was 3,153); [next.js](https://github.com/vercel/next.js/blob/canary/AGENTS.md) 30,556 (was 6,771).
- [convention] Files grow. Three were cut hard: Home Assistant moved content to a skill and has grown in every recent commit since; Kubernetes halved; openai/codex deleted its root file on 2026-09-30 and keeps five nested files of 156 to 2,719 bytes. [HA commits](https://github.com/home-assistant/core/commits/dev/AGENTS.md), [codex commits](https://github.com/openai/codex/commits/main/AGENTS.md)
- [convention] Files open with an identity sentence (ruff, Home Assistant), commands (claude-code-action), a gate (Rust) or rules (uv, zed). Only Next.js and VS Code open with a layout. Rule forms: uv has 30 flat bullets, no headings, each opening with a capital verb (ALWAYS, NEVER, PREFER). Kubernetes writes a bold fact, then the action ("**Generated files are read-only.** Never hand-edit ... Run `make update`."). ruff and pydantic-ai write paragraphs with reasons. Rust writes ordered gates.
- [convention] Pointer forms that name the case: ruff ("When the task matches a more specific ty workflow, also read and follow that skill", then `<case>: <path>` lines), Home Assistant ("When reviewing changes under `homeassistant/components/` ... use the `ha-integration-knowledge` skill"), Next.js ("Before editing or creating files in any subdirectory ... read all `README.md` files in the directory path"), openai-agents-python (a table with columns "When" and "Required action"). Bare link lists: Airflow's References, Rust's topic list.
- [convention] The "Agent skills" block comes from `setup-matt-pocock-skills`; `to-tickets`, `to-spec` and `triage` assume its facts are in context. [SKILL.md](https://github.com/mattpocock/skills/blob/main/skills/engineering/setup-matt-pocock-skills/SKILL.md)

### 2. Ordering, structure and phrasing

- [guidance] Anthropic and OpenAI both report that emphasis words now cause over-application; Anthropic says to state the wanted behaviour and that a reason helps the model generalize. The wording study below found no adherence gain from a reason. [prompting](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices), [GPT-5 guide](https://github.com/openai/openai-cookbook/blob/main/examples/gpt-5/gpt-5_prompting_guide.ipynb)
- [empirical] Position and file architecture had no detectable effect (`best-practice.md` section 4).
- [empirical] One mechanical rule in four wordings, 86 tasks, appended as the last line. Claude Code with Opus 5: direct 78.0%, with a reason 77.2%, conditional ("If you ...") 64.2%, prohibition 70.7%. With Sonnet 5: 71.6, 49.4, 35.6, 17.3. [arXiv 2611.04367](https://arxiv.org/abs/2611.04367)
- [guidance] Position matters mechanically. Codex: later files "override earlier guidance because they appear later in the combined prompt", and it truncates at the byte cap. Claude Code resolves a conflict "arbitrarily" and gives only the start of an on-demand file over 40,000 characters. [Codex guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [memory](https://code.claude.com/docs/en/memory)

### 3. Pointers

- No study measures whether an agent reads a file because the agent file said to.
- [guidance] Anthropic, on a file that tells Claude in words to read another: "Claude sees `AGENTS.md` only if it decides to open the file." [memory](https://code.claude.com/docs/en/memory)
- [empirical] Agents follow a stale instruction "when it is relevant to their tasks", and none repaired the file. [arXiv 2611.09802](https://arxiv.org/abs/2611.09802)
- [guidance] Claude Code reads `AGENTS.md` itself from v2.1.277, only when no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` is at or above the working directory. On Windows "use the `@AGENTS.md` import instead" of a symlink. It strips block-level HTML comments. [memory](https://code.claude.com/docs/en/memory)
- [guidance] Cross-harness: a prose pointer works everywhere and never loads for certain. `@path` is inlined by Claude Code and Gemini CLI only. Path-scoped rule files are one vendor each. Skills are the shared on-demand form: `.agents/skills` is read by Codex, Gemini CLI, opencode and Copilot, `.claude/skills` by Claude Code, opencode and Copilot. [Codex skills](https://learn.chatgpt.com/docs/build-skills), [Gemini skills](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md), [opencode skills](https://opencode.ai/docs/skills), [Copilot skills](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills)

### 4. Commands

- [guidance] Claude Code: "the exact test, typecheck, and lint commands, and how to run a single test file". Its newer `/init` includes "commands Claude can't guess" and excludes "Commands obvious from manifest files". [best practices](https://code.claude.com/docs/en/best-practices), CC binary
- [guidance] Cursor: avoid "Documenting every possible command". Codex `/init`: "List key commands". Copilot wants every scripted step. [Cursor rules](https://docs.grok.com/build/agents-window/rules), [Codex init prompt](https://github.com/openai/codex/blob/main/codex-rs/tui/assets/prompt_for_init_command.md), [Copilot instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)
- [convention] Small files list three or four commands (Kubernetes, claude-code-action, Home Assistant); Airflow lists 25. Airflow generates its block from its contributing docs with a pre-commit hook: the one precedent for the planned command line. [generator](https://github.com/apache/airflow/blob/main/scripts/ci/prek/generate_agent_skills.py)

### 5. What to leave out

- [guidance] Claude Code `/init` (new flow): "Would removing this cause Claude to make mistakes?" If no, cut it. `/doctor` cuts "directory and file layouts", "tech-stack and dependency lists", "architecture overviews and repo tours", and "rules a pre-commit hook, lint config, or CI check already enforces mechanically". It keeps gotchas, rationale, "repo etiquette", "domain glossaries" and "pointers to context that lives elsewhere". CC binary
- [guidance] Disagreement: Codex `/init` asks first for "Project Structure & Module Organization", and Copilot and Gemini CLI ask for an overview. Those prompts serve a cold start with no other docs. [Codex init prompt](https://github.com/openai/codex/blob/main/codex-rs/tui/assets/prompt_for_init_command.md), [Copilot instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions), [Gemini init](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/commands/init.ts)
- [convention] Zed's admission test: a new rule must be non-obvious, met more than once, and "Specific enough to act on". "Rules should be **traps to avoid**, not **maps to follow**." [zed](https://github.com/zed-industries/zed/blob/main/AGENTS.md)

### 6. Nested files

- [convention] Real nested files hold one invariant of one folder (codex `code-mode-host`, 156 bytes). They have no size pressure: pydantic-ai, bun and vscode each have one over 85 KB.
- [guidance] Codex reads files from the root to the working directory at start. Claude Code, Gemini CLI and opencode load a nested file when the agent first touches the folder. Claude Code reads a nested `AGENTS.md` only when no `CLAUDE.md` counts for the session. [Codex guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [memory](https://code.claude.com/docs/en/memory), [opencode](https://opencode.ai/docs/instructions/)
- [convention] pydantic-ai puts a `CLAUDE.md` symlink beside 15 of its 22 nested files. [tree](https://github.com/pydantic/pydantic-ai)

### 7. Per-user and local files

- [guidance] `CLAUDE.local.md` (Claude Code): gitignored, loaded after `CLAUDE.md`, and it counts as a `CLAUDE.md`. [memory](https://code.claude.com/docs/en/memory)
- [guidance] `AGENTS.override.md` (Codex): tried first in each directory, and Codex "includes at most one file per directory", so it replaces the shared file. [Codex guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
