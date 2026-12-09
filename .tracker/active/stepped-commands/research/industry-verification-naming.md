# Industry words for proving a build or a deploy works

Surveyed on 2026-12-09 for the [assert commands ticket](../issues/13-name-of-the-assert-commands.md). Every claim cites its official doc page; quotes are from those pages as fetched that day. Nothing here is from blog posts.

Three levels of gate run through the survey:

- **Checkout-only**: needs the repo and local tooling (types, lint, unit tests, metadata, syntax).
- **Built artifact**: needs something a build produced (a package, a wheel, a chart, built data in a warehouse).
- **Live environment**: needs a deployed or running environment (a cluster, a server, a disposable instance).

## Build tools

**Maven: verify**

- `verify` is a phase of the default lifecycle, after `package`. The phase table glosses it: "run any checks to verify the package is valid and meets quality criteria", and the short lifecycle list glosses it "run any checks on results of integration tests to ensure quality criteria are met".
- `mvn verify` "executes each default lifecycle phase in order (validate, compile, package, etc.), before executing verify".
- The integration-test story sits in the same phase band: "Failsafe and code coverage plugins bind goals to integration-test and verify phases. The net result is test and coverage reports are available after the verify phase."
- Gates a built artifact (plus whatever an integration-test plugin spins up), not a production environment. https://maven.apache.org/guides/introduction/introduction-to-the-lifecycle.html

**Gradle: check**

- Base plugin: "check — lifecycle task. Plugins and build authors should attach their verification tasks, such as ones that run tests, to this lifecycle task using check.dependsOn(task)." The counterpart `assemble` takes "tasks that produce distributions and other consumable artifacts".
- Java plugin: "Aggregate task that performs verification tasks, such as running the tests. Some plugins add their own verification tasks to check." It depends on `test`.
- Checkout-only. https://docs.gradle.org/current/userguide/base_plugin.html and https://docs.gradle.org/current/userguide/java_plugin.html

**Pants: check**

- The check goal: "Run type checking or the lightest variant of compilation available for a language."
- Checkout-only. https://www.pantsbuild.org/2.32/reference/goals/check

**cargo: check and verify-project**

- `cargo check`: "Check a local package and all of its dependencies for errors. This will essentially compile the packages without performing the final step of code generation, which is faster than running cargo build." The docs warn some diagnostics "are only emitted during code generation, so they inherently won't be reported with cargo check". Typecheck, no binaries. Checkout-only. https://doc.rust-lang.org/cargo/commands/cargo-check.html
- `cargo verify-project` checked the manifest: "This command will parse the local manifest and check its validity. It emits a JSON object with the result." The current book moves it to deprecated-and-removed: "verify-project — deprecated since Rust 1.84". Checkout-only. https://doc.rust-lang.org/1.83.0/cargo/commands/cargo-verify-project.html and https://doc.rust-lang.org/cargo/commands/deprecated-and-removed.html

## Python packaging

**twine: check**

- "Checks whether your distribution's long description will render correctly on PyPI." Runs on built dist files. Built artifact (metadata), not code. https://twine.readthedocs.io/en/latest/

**uv: publish**

- "uv publish: Upload distributions to an index." It performs no artifact validation. Its only "check" is `--check-url` ("Check an index URL for existing files to skip duplicate uploads", per `uv publish --help`), a duplicate-upload skip, and `--dry-run` ("Perform a dry run without uploading files"). The publish step has no proof step of its own. https://docs.astral.sh/uv/reference/cli/#uv-publish

## Config management and infrastructure

**Ansible: assert and --check**

- `ansible.builtin.assert` is a task module (version_added 1.5), not a CLI command: "Asserts given expressions are true with an optional custom message." It lives at the leaf of a play, evaluating expressions against the state of the target host. https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/assert_module.html
- `--check` is a dry run. The docs page is titled "Validating tasks: check mode and diff mode": "Ansible provides two modes of execution that validate tasks... In check mode, [no changes are made]" and "Check mode is just a simulation." Checkout/plan only. https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html

**Terraform and OpenTofu: validate, plan, test**

- `terraform validate`: "validates the syntax of Terraform configuration files in a directory. It does not validate remote services, such as remote state or provider APIs." Checkout-only. https://developer.hashicorp.com/terraform/cli/commands/validate
- `terraform plan`: "creates an execution plan with a preview of the changes"; it reads remote state but "The plan command alone does not actually carry out the proposed changes." A preview against real backend state. https://developer.hashicorp.com/terraform/cli/commands/plan
- `terraform test`: "loads and executes Terraform testing files", whose checks are called assertions (the docs walk through "The assertion that local.true == \"true\" ... will pass"). https://developer.hashicorp.com/terraform/cli/commands/test
- OpenTofu repeats the wording: "The tofu validate command validates the configuration files in a directory, referring only to the configuration and not accessing any remote services such as remote state, provider APIs, etc." https://opentofu.org/docs/cli/commands/validate/ and https://opentofu.org/docs/cli/commands/plan/
- Neither tool has a `check` or a `verify` command; `validate` is their no-side-effects word.

**Packer: validate**

- "The packer validate command validates the syntax and configuration of a template." A `-syntax-only` flag stops at syntax: "Only the syntax of the template is checked. The configuration is not validated." Checkout-only. https://developer.hashicorp.com/packer/docs/commands/validate

## Deployment and live environments

**Test Kitchen: verify**

- The instance lifecycle is "destroy → create → converge → setup → verify → destroy". create: "The driver builds the compute instance." converge: "The provisioner configures the instance." setup: "The verifier installs whatever it needs to run tests." verify: "The verifier runs the tests."
- "Because the actions are cumulative, kitchen verify on a fresh checkout will create the instance, converge it, and set it up before running a single test." And "kitchen test runs the whole cycle from a clean slate and is the command you want in CI."
- Verifiers "test the configuration applied by the provisioner"; the gem ships the shell verifier and the legacy busser, and InSpec, Cinc Auditor, ServerSpec and Pester are documented verifier plugins.
- Live environment (a disposable instance). https://kitchen.ci/docs/commands/ and https://kitchen.ci/docs/verifiers/

**Helm: test, lint, verify**

- `helm test`: "The test command runs the tests for a release. The tests to be run are defined in the chart that was installed." Its `--logs` flag "dump[s] the logs from test pods", so the tests run as pods in the cluster. Live environment. https://helm.sh/docs/helm/helm_test/
- `helm lint`: "takes a path to a chart and runs a series of tests to verify that the chart is well-formed." Chart source only. https://helm.sh/docs/helm/helm_lint/
- `helm verify`: "Verify that the given chart has a valid provenance file. Provenance files provide cryptographic verification that a chart has not been tampered with, and was packaged by a trusted provider." Built artifact (the packaged chart's signature), not the deployment. https://helm.sh/docs/helm/helm_verify/

**Kubernetes: probes and server dry-run**

- "A probe is a diagnostic performed periodically by the kubelet on a container... Based on the probe results, Kubernetes can restart unhealthy containers or stop sending traffic to containers that are not ready." Startup probes "verify whether the application within a container is started"; liveness probes "determine when to restart a container"; readiness probes "determine when a container is ready to accept traffic". Live runtime, continuous. https://kubernetes.io/docs/concepts/workloads/pods/probes/
- `kubectl apply --dry-run=server`: "If server strategy, submit server-side request without persisting the resource." Schema and admission validation against a live cluster, nothing persisted. https://kubernetes.io/docs/reference/kubectl/generated/kubectl_apply/ and the API concept: dry run "helps to evaluate a request through the typical request stages (admission chain, validation, merge conflicts) up until persisting objects to storage". https://kubernetes.io/docs/reference/using-api/api-concepts/

**AWS CodeDeploy: validation hooks**

- EC2 and on-prem deployments end in `ValidateService`: "This is the last deployment lifecycle event. It is used to verify the deployment was completed successfully."
- ECS deployments run Lambda "validation functions" as `AfterAllowTestTraffic` (after the test listener gets traffic), `BeforeAllowTraffic` and `AfterAllowTraffic`: "Following completion of the validation tests, the Lambda AfterAllowTraffic function calls back CodeDeploy" with success or failure.
- Live deployment, timed between traffic shifts. https://docs.aws.amazon.com/codedeploy/latest/userguide/reference-appspec-file-structure-hooks.html

**Argo CD: health checks**

- "Argo CD provides built-in health assessment for several standard Kubernetes types, which is then surfaced to the overall Application health status." The checks are conditions on live resources: observed generation equal to desired generation, updated replicas equal to desired replicas, non-empty load balancer ingress. Live environment. https://argo-cd.readthedocs.io/en/stable/operator-manual/health/

## CI, registries and platforms

**GitHub: checks**

- Status checks on pull requests "ensure commits meet repository conditions, assist pull request reviews, and manage validations like builds, tests, and deployments." https://docs.github.com/en/pull-requests/reference/status-checks
- The unit a CI system reports is a check run: "Use the REST API to manage check runs." https://docs.github.com/en/rest/checks/runs
- Branch rulesets: "Required status checks ensure that all required CI tests are passing before collaborators can make changes to a branch or tag targeted by your ruleset. Required status checks can be checks or statuses." So in GitHub's vocabulary "check" is the umbrella for everything CI reports on a commit, mostly pre-merge. https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets

**npm: test, doctor, audit, publish --dry-run**

- `npm test`: "This runs a predefined command specified in the \"test\" property of a package's \"scripts\" object." Checkout-only. https://docs.npmjs.com/cli/v11/commands/npm-test
- `npm doctor`: "runs a set of checks to ensure that your npm installation has what it needs to manage your JavaScript packages" (registry reachability, versions, permissions, cache). Diagnoses the tool's environment, not the project. https://docs.npmjs.com/cli/v11/commands/npm-doctor
- `npm audit`: "submits a description of the dependencies configured in your project to your default registry and asks for a report of known vulnerabilities"; it "will exit with a 0 exit code if no vulnerabilities were found". `npm audit signatures` "will also verify the provenance attestations of downloaded packages". Checkout-only, registry report. https://docs.npmjs.com/cli/v11/commands/npm-audit
- `npm publish --dry-run`: dry run "Indicates that you don't want npm to make any changes and that it should only report what it would have done... as well as pack and publish." A preview of the publish. https://docs.npmjs.com/cli/v11/commands/npm-publish

**dbt: test**

- "Data tests are assertions you make about your models and other resources in your dbt project... When you run dbt test, dbt will tell you if each test in your project passes or fails." And "data tests are SQL queries... select statements that seek to grab \"failing\" records, ones that disprove your assertion." Built artifact: the models built and loaded in the warehouse. https://docs.getdbt.com/docs/build/data-tests and https://docs.getdbt.com/reference/commands/test

**Chef InSpec: check and exec, no verify**

- The current CLI reference has no `verify` subcommand. `check`: "Verify the metadata in the inspec.yml file, verify that control blocks have the correct fields (title, description, impact), and define that all controls have visible tests and the controls aren't using deprecated InSpec DSL code." Profile structure, checkout-only.
- `exec`: "Run all test files at the specified locations... connects to the target and executes any controls in the profiles." Live target.
- The subcommand list backs this up in source: v1.51.0 says `check PATH, "verify all tests at the specified PATH"`, v3.9.3 and v4.56.20 repeat it, v5.22.97 and main carry the long metadata wording, and none define a `verify`. https://docs.chef.io/inspec/latest/reference/cli/ and https://github.com/inspec/inspec/blob/main/lib/inspec/cli.rb

## The word itself

**smoke**

- ISTQB, the testing-standards body: smoke testing is "a test type to gain sufficient confidence that a test object is ready for planned testing". https://glossary.istqb.org/en_US/term/smoke-testing
- Grafana k6: "Smoke tests have a minimal load. Run them to verify that the system works well under minimal load and to gather baseline performance values", and "The smoke test initially validates that your script runs without errors." https://grafana.com/docs/k6/latest/testing-guides/test-types/smoke-testing/
- None of the tools above reserve a `smoke` command. The term floats over the slot Test Kitchen's `verify` and CodeDeploy's `ValidateService` occupy: broad and shallow, right after a build or a deploy.

**serverspec and testinfra**

- "With Serverspec, you can write RSpec tests for checking your servers are configured correctly... Serverspec tests your servers' actual state by executing command locally, via SSH, via WinRM, via Docker API and so on." https://serverspec.org/
- "With Testinfra you can write unit tests in Python to test actual state of [servers]... Testinfra aims to be a Serverspec equivalent in python and is written as a plugin to the powerful Pytest test engine." https://testinfra.readthedocs.io/en/latest/
- Both keep `test` for the live proof of a server's actual state, and both are Test Kitchen verifier plugins.

## Synthesis: per word

**check** carries four senses. The aggregate gate everything attaches to (Gradle `check`, GitHub checks, which include "builds, tests, and deployments"). Static checking without artifacts (Pants `check`, cargo `check`). No-side-effects preview (Ansible `--check`, kubectl `--dry-run`). Diagnostics of a tool's own installation (npm doctor). No tool uses `check` for the proof of a deployed release; the CI umbrella sense is pre-merge.

**verify** carries three senses. The post-build proof of a packaged artifact after integration (Maven `verify`). The proof that a provisioned instance works (Test Kitchen `verify`). Integrity and provenance of a package (Helm `verify`, npm audit signatures, npm install-time integrity). Two counterexamples to the "live proof" reading: cargo verify-project (manifest parse, deprecated) and helm verify (signature, not the running system).

**validate** is the most consistent word in the survey: a no-side-effects structural check. Terraform/OpenTofu validate "does not validate remote services"; Packer validate checks syntax and configuration; kubectl server-side validation persists nothing; Ansible's check-mode page is titled "Validating tasks". No tool uses `validate` for a live-environment proof of a running application. CodeDeploy's `ValidateService` is the one exception, and even there it is the last lifecycle event, not a dry run.

**assert** is always the leaf statement inside a run, never a pipeline gate: the Ansible assert module, dbt "data tests are assertions", Terraform testing files' assertions. No surveyed tool names a command or lifecycle stage `assert`.

**test** is the generic runner and appears at every level: checkout-only (Gradle `test`, npm `test`), built artifact (dbt `test` on built models, terraform `test`), and live (kitchen `test`, helm `test`, serverspec/testinfra). It is the only word that spans all three levels as a command name.

**probe** is Kubernetes-only and always live-runtime: a diagnostic the kubelet performs "periodically" on running containers. It is the only word in the survey used exclusively for live-environment checks.

**smoke** is an industry name, not a reserved command, for the broad shallow proof after build or deploy.

No word is used only for repo-only gates: `check`, the most static word in build tools, is the umbrella CI gate in GitHub where checks cover builds and deployments; `verify`, the most artifact-ward word, also covers kitchen's live instances.

## Bearing on assert- vs check- vs verify- for a post-deploy CI command

- **check-deploy** collides twice: with the no-side-effects reading (Ansible `--check`, kubectl `--dry-run`: check means "nothing actually happens") and with the pre-merge CI gate reading (Gradle check, GitHub checks). The command's whole point is that the deploy did happen and this proves it.
- **verify-deploy** matches the closest precedents: kitchen `verify` proves a converged instance; Maven `verify` proves the package after integration; CodeDeploy's `ValidateService` is "the last deployment lifecycle event" that verifies "the deployment was completed successfully". The industry's live-proof slot is called verify (or validate, or test).
- **assert-deploy** has no industry precedent as a gate name: assert is reserved for leaf statements (Ansible module, dbt assertions, terraform assertions). It is unclaimed, so it cannot collide, and it conveys a binary pass/fail; but no surveyed doc reads "assert" as "prove a deployment", so the meaning rests entirely on this repo's convention.
- The surveyed tools place this proof after the deploy and name it verify (kitchen), test (helm), or ValidateService (CodeDeploy); the informal industry name for the same slot is the smoke test.
