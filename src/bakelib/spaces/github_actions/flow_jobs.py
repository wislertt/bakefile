from dataclasses import dataclass, field

ZERV_PEP440 = "${{ fromJson(needs.zerv-versioning.outputs.versions).pep440 }}"


@dataclass(frozen=True)
class FlowJob:
    ci: str
    cd: str
    workflows: dict[str, str] = field(default_factory=dict)


PYTHON_TEST_JOB = """\
# (editable) python-test flow job
{% editable job_python_test %}
test:
    uses: $/.github/workflows/test.yml
    # repository secrets; to use an environment, edit this job and drop the ignore
    # jactionlint ignore=secrets-outside-env
    secrets:
        SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
        CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}
{% endeditable %}

"""

PYTHON_PRE_COMMIT_JOB = """\
# (editable) python-pre-commit flow job
{% editable job_python_pre_commit %}
pre-commit:
    uses: $/.github/workflows/pre-commit.yml
{% endeditable %}

"""

PYPI_PUBLISH_CI_JOB = f"""\
# (editable) pypi-publish flow job
{{% editable job_pypi_publish %}}
publish-test-pypi:
    if: ${{{{ needs.check-pre-release.outputs.has_label == 'true' }}}}
    needs: [zerv-versioning, check-pre-release]
    uses: $/.github/workflows/publish.yml
    with:
        version: {ZERV_PEP440}
        python_version: "3.15"
        registry: test-pypi
        allow_fail: true # test-pypi is unreliable
    # repository secrets; to use an environment, edit this job and drop the ignore
    # jactionlint ignore=secrets-outside-env
    secrets:
        PYPI_API_TOKEN: ${{{{ secrets.TEST_PYPI_API_TOKEN }}}}
{{% endeditable %}}

"""

PYPI_PUBLISH_CD_JOB = f"""\
# (editable) pypi-publish flow job
{{% editable job_pypi_publish %}}
publish-pypi:
    needs: zerv-versioning
    uses: $/.github/workflows/publish.yml
    with:
        version: {ZERV_PEP440}
        python_version: "3.15"
        registry: pypi
    # repository secrets; to use an environment, edit this job and drop the ignore
    # jactionlint ignore=secrets-outside-env
    secrets:
        PYPI_API_TOKEN: ${{{{ secrets.PYPI_API_TOKEN }}}}
{{% endeditable %}}

"""

# the flow inserts jobs in this order, whatever the order of a Bakebook's bases
FLOW_JOBS: dict[str, FlowJob] = {
    "python-test": FlowJob(
        ci=PYTHON_TEST_JOB,
        cd=PYTHON_TEST_JOB,
        workflows={".github/workflows/test.yml": "test.yml"},
    ),
    "python-pre-commit": FlowJob(
        ci=PYTHON_PRE_COMMIT_JOB,
        cd=PYTHON_PRE_COMMIT_JOB,
        workflows={".github/workflows/pre-commit.yml": "pre-commit.yml"},
    ),
    "pypi-publish": FlowJob(
        ci=PYPI_PUBLISH_CI_JOB,
        cd=PYPI_PUBLISH_CD_JOB,
        workflows={".github/workflows/publish.yml": "publish.yml"},
    ),
}
