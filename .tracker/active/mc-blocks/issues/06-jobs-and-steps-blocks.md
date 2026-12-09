# 06: Jobs and steps blocks without comments

Status: resolved

**What to build:** A repo's own jobs go in a block at the top: directly under `jobs:` in each workflow, and directly under each section banner in ci and cd. A job's block for extra steps has fixed text on both sides. None of these blocks has an `(editable)` comment, and the generated zerv section text carries none. Block names stay as they are. Use the layouts recorded in ticket 01.

**Blocked by:** 01, 05 (05 only because both rewrite the same expected files)

**Status:** resolved

- [x] Every jobs block sits at the top of `jobs:` or of its section, with no comment
- [x] A shown zerv section with no declared jobs still renders and reads back
- [x] A section whose last declared job ends on a pinned `uses:` renders and reads back
- [x] Every steps block renders with no comment and no layout that oxfmt rewrites
- [x] Edits in a jobs or steps block survive a sync
- [x] The `jobs` Template hook of the security workflow still inserts a company Space's jobs
- [x] Every workflow case passes the template suite, oxfmt and jactionlint, with its `.expected` file regenerated
- [x] The managed-content page shows the new section layout and drops the "more jobs below" and "more steps below" lines

## Comments

- **Open: "Every steps block renders with no comment".** Done for `lint_steps`, `test_steps`, `publish_steps` and `semantic_pull_request_steps`. `trivy_scan_steps` and `gitleaks_steps` in `security.yml` keep `# (editable) more steps below`: the only text between each and the block before it (`trivy_scan_with`, `gitleaks_env`) is blank, so the comment can go only with the trivy and gitleaks layouts of ticket 07.
- **New suite cases.** `ZervFlowPinLastJobSpace` (a section whose last job ends on its pin, before a shown empty section in ci and as the last line of cd) and `CompanySecuritySpace` (a job with its own blocks inserted at the `jobs` hook of security). Ticket 07 regenerates `security.yml@CompanySecuritySpace.expected` with the rest.
- **The `after_test` limit of ticket 01 is now tested and documented:** a CI step at `after_test` whose text ends on its pinned `uses:` is refused when the template loads. The page says to put a key after it.
- **The repo's own workflows.** After the sync, the jobs this repo keeps in `checks`, `deploy_without_env` and `jobs` of test moved above the declared jobs with no blank line after them, as ticket 01 saw. A blank line was added by hand inside each block and stored with a second sync.
- The page still says, under "Comment markers", that a block empty by default needs an `(editable)` comment. That paragraph and ADR 0011 are left to tickets 07 and 09.
- **Closed by ticket 07.** With the trivy and gitleaks layouts of ticket 07, `trivy_scan_steps` follows the fixed `name: run-trivy-scan` line and `gitleaks_steps` follows the fixed `GITHUB_TOKEN` line, both with no comment, so the open checkbox above is ticked.
- **Developer decision of 2026-12-09, after the spec was implemented: jobs blocks go back to the end, under one fixed comment line.** This overrides spec story 23, the "Jobs blocks" decision of the spec and the jobs part of this ticket (commit `735c469d`). The block for a repo's own jobs sits after the last fixed job of `jobs:` in each of the seven workflows, and after the last declared job of each zerv section in ci and cd. Directly above every such block is the line `# additional jobs`, at job indentation, with one blank line before it; a shown section with no declared jobs is its banner, that line and the block. The line is fixed text, so a section or file whose last job ends on a pinned `uses:` renders and reads back (`ZervFlowPinLastJobSpace`). Block names are unchanged, nothing says `(editable)`, and the `jobs` Template hook of security sits above the line, where it sat before this ticket (`CompanySecuritySpace`). Steps blocks and `workflow_keys` are as this ticket left them. In this repo's own workflows the blank line added by hand inside `checks`, `deploy_without_env` and `jobs` of test was taken out again. The upgrade note no longer says these blocks move: a release before the cut-off had them at the end under `# (editable) more jobs below`, and a real upgrade from 0.0.99 kept a job in `checks` of ci and in `jobs` of lint in place, with only the line above it changed.
