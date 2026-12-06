# 03: `bake bench-startup`, baseline report, target-Python cache PoC

Status: ready-for-agent
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 2, "Benchmark task and baseline".

## What to build

A dev task in this repo's `bakefile.py` (not shipped), `bake bench-startup`, grown from the PoC benchmark in [../poc/](../poc/). It runs a scenario N times, interleaving two builds (an installed release against the checkout, or two git refs), and reports median, p10 and p90 overall and per phase from the trace timestamps. An option runs one round under `-X importtime` for viewing in tuna. Not hyperfine (it cannot interleave).

With it, write the baseline report in this folder: where startup time goes today per scenario (inline, project-level, global, `bake --help`, a bakelib `bakefile.py`, and each `bakefile` command), so tickets 10 to 12 pick their cuts from data.

Also the target-Python cache PoC: a variant that skips `uv python find` using a cached path, measured on top of the PoC launcher, with the saving recorded in the report. Building the cache is out of scope.

## Acceptance criteria

- [ ] `bake bench-startup --help` documents scenario, rounds, the two builds and the importtime option.
- [ ] Rounds interleave the two builds; output shows median, p10, p90 per phase.
- [ ] The baseline report exists, covers every scenario above, and names the top costs per scenario.
- [ ] The report states what the target-Python cache would save and a recommendation.
- [ ] No test asserts on its output.
