# No warning for a step gated on `ubuntu-latest`

Status: needs-triage

Raised on 2026-12-20 in the end-to-end test of the `dora` spec; filed by the 2026-12-22 retro.

The default test matrix moved from `ubuntu-latest` to fixed runner labels with no warning. A repo's own step gated on `matrix.os == 'ubuntu-latest'` then stops running and nothing fails: example-zerv-flow lost its Codecov and Sonar steps this way.

Proposal: a lint finding for a condition that compares `matrix.os` with a label the matrix does not hold, or a warning when the refresh changes the labels.
