# Languages, tools and flows are separate classes that meet in `BaseSpace` hooks

A language Space, a Space for a tool or service, and a flow Space each know only their own subject. A tool or service that a repo can want apart from its host is a Space the repo lists. Every switch is written in the bakebook: as a class, as a class attribute, or as a Mixin when several bakebooks share the choice. The classes exchange data through `BaseSpace` hooks. The rules, with a test and an example for each, are in `src/bakelib/spaces/README.md`.

The class line is what a repo's reader sees first and what bakelib keeps stable, so it should say what the repo uses. When `PythonSpace` carried the Codecov and SonarQube steps, a Python repo without those projects had to remove the steps by name, and a Rust repo that wanted them had to copy them. As `CodecovSpace` and `SonarQubeSpace`, the same steps serve every language, and a repo that lists neither has neither.

A language or tool Space may write a GitHub Actions step, as a `CiStep` it returns from `_get_ci_steps()`. GitHub Actions is the only CI host bakelib writes for, so the step needs no neutral form. The flow still decides which jobs exist and where a step runs.

## Considered Options

- **Detect what a repo uses**, from a file, a secret or the text of a step. Rejected: the bakebook no longer shows what runs, a change in one file silently changes another, and the list of detected things sits inside bakelib, where a company's own Space cannot join it.
- **Every switch is a class.** Rejected: a switch such as `bake_manage_content` changes how many listed classes behave and brings nothing of its own, so a class for it would name no thing the repo uses (ADR 0006 rejects `ManagedContentSpace`).
- **Steps of a service inside each language Space.** Rejected: every language repeats the step, and a repo without an account has to remove it.
