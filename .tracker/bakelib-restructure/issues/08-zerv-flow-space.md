# 08: Zerv flow Space

Type: grilling

Status: open

Blocked by: 03

## Question

What does the zerv flow Space own, and what is it called?

The zerv flow: `ci.yml` versions PRs with zerv and runs the `space_jobs` block; `cd.yml` has semantic-release cut `vX.Y.Z` on main and zerv add the `vMAJOR` and `vMAJOR.MINOR` tags; `semantic-pull-request.yml` enforces conventional PR titles; `.releaserc.mjs` configures semantic-release. Today `ZervGitHubActionsTools` holds it. Only bakefile uses it; 7 repos write it by hand ([repo survey](../research/repo-survey.md)).

To grill:

- Name and glossary entry. [Split GitHubActionsTools](03-split-github-actions.md) set the rule (a Space managing GitHub Actions workflows ends in `GitHubActionsSpace`) and the parent (`GitHubActionsSpace` only; Renovate and security are separate Spaces a repo adds itself), so the working name is `ZervFlowGitHubActionsSpace`. `.releaserc.mjs` belongs to semantic-release, not zerv.
- How language and library Spaces plug their jobs (`test.yml`, `pre-commit.yml`, `publish.yml`, today wired by hand in bakefile's `bakefile.py`) into `ci.yml`.
- The same plug-in problem recurs in the factory: each factory task's workflow needs the language Space's setup steps ([Factory bakebook](06-factory.md)). One mechanism for both?
- What blocks the 7 hand-written repos from adopting it.
