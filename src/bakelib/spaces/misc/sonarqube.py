from typing import ClassVar

from bakelib.spaces.base import BaseSpace, CiStep, TokenPermission
from bakelib.spaces.base.steps import ON_TARGET_LEG

from ._ci_tests import check_ci_tests_are_written

SONARQUBE_SCAN = f"""\
- name: sonarqube-auth
  id: sonarqube-auth
  if: ${{{{ {ON_TARGET_LEG} }}}}
  uses: SonarSource/sonarqube-auth-action@b372e2c2930aadfcc4f4399446da1e12772709ad # v1.2.0

- name: sonarqube-scan
  if: ${{{{ {ON_TARGET_LEG} }}}}
  uses: SonarSource/sonarqube-scan-action@df8fcbf68e4d0aa897a60b23717c13dec6bfe079 # v9.0.0
  with:
      # Clippy would compile the project, so its build.rs would run beside the id-token
      args: >-
          -Dsonar.organization=${{{{ steps.sonarqube-auth.outputs.organization }}}}
          -Dsonar.projectKey=${{{{ steps.sonarqube-auth.outputs.project-key }}}}
          -Dsonar.rust.clippy.enabled=false
"""


class SonarQubeSpace(BaseSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _check_bakebook(self) -> None:
        super()._check_bakebook()
        check_ci_tests_are_written(self, SonarQubeSpace)

    def _get_ci_steps(self) -> dict[str, CiStep]:
        id_token = TokenPermission("write", "SonarQube Cloud secretless analysis")
        return {
            **super()._get_ci_steps(),
            "sonarqube-scan": CiStep(
                "after_test",
                SONARQUBE_SCAN,
                frozenset({"report"}),
                permissions={"id-token": id_token},
            ),
        }
