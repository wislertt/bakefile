# CI passes when arbitre skips GitHub lookups

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

The `arbitre-online` lint step (`src/bakelib/spaces/github_actions/space.py`) runs `arbitre --online`, which warns about a skipped GitHub lookup and exits 0. CI is then green with those checks not run. The lint job now passes its `GITHUB_TOKEN`, which raises the rate limit, but a lookup skipped for another reason, such as a network error, still passes.

## Evidence

- Two CI lint jobs with no token hit the rate limit and passed: [zerv, 2026-12-20](https://github.com/wislertt/zerv/actions/runs/50690189367/job/156415425604) and [leetcode-py, 2026-12-22](https://github.com/wislertt/leetcode-py/actions/runs/51063824390/job/157666703825).
- With arbitre 3.1.0 and an unreachable API URL, `--online` exits 0. `--online=strict` exits 3 with "52 GitHub lookups were skipped, so the online checks are incomplete".

## Proposal

Run `arbitre --online=strict` in CI and keep `--online` locally, where a developer may be offline or have no token. The cost is that a GitHub API outage then fails lint in every repo that lists `GitHubActionsSpace`, so decide whether a Space can turn it off.
