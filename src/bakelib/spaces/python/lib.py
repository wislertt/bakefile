from pathlib import Path

import typer

from bake import Step, Steps, console
from bakelib.spaces.base import DeployJob, RegistryJob, TokenPermission
from bakelib.spaces.base.deployable import DEPLOY_PHASE, POST_DEPLOY_PHASE, PRE_DEPLOY_PHASE
from bakelib.spaces.lib import BaseLibSpace, Publisher
from bakelib.spaces.lib.registry import (
    RETRY_LIMIT_SECONDS,
    RETRY_SECONDS,
    Retry,
    check_registry_has_version,
)
from bakelib.utils.dry_run import remove_tree

from .pypi import DIST, PyPIPublisher
from .space import PythonSpace

PUBLISH_STEP = "uv-publish"
# latest-known is the newest uv whose checksum this pinned action holds
SETUP_UV = """\
- name: setup-uv
  uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
  with:
      version: latest-known
      require-checksums: true
      enable-cache: false # a publishing job restores no cache

"""
TRUSTED_PUBLISHING = RegistryJob(
    {"id-token": TokenPermission("write", "upload by trusted publishing")},
    publisher=PyPIPublisher,
    publish_step=PUBLISH_STEP,
    upload_setup=SETUP_UV,
)
NO_WHEEL = f"{DIST}/ has no wheel. Run 'bake build' first."
DISTRIBUTIONS = (".whl", ".tar.gz")


def _distributions() -> list[Path]:
    return [path for path in Path(DIST).iterdir() if path.name.endswith(DISTRIBUTIONS)]


def _distribution_version(path: Path) -> str:
    # wheel and sdist names are {name}-{version}..., with '-' escaped in both parts
    return path.name.removesuffix(".tar.gz").split("-")[1]


class PythonLibSpace(PythonSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return super().get_publish_registries() | set(PyPIPublisher.valid_registries)

    def _get_production_envs(self) -> set[str]:
        return super()._get_production_envs() | {"pypi"}

    def get_publisher(self, registry: str) -> Publisher:
        if registry in PyPIPublisher.valid_registries:
            return PyPIPublisher(registry)
        return super().get_publisher(registry)

    def _default_registry(self) -> str:
        return "test-pypi"

    def _get_deploy_jobs(self) -> list[DeployJob]:
        return [*super()._get_deploy_jobs(), DeployJob("cd", "pypi")]

    def _get_registry_jobs(self) -> dict[str, RegistryJob]:
        registries = dict.fromkeys(PyPIPublisher.valid_registries, TRUSTED_PUBLISHING)
        return {**super()._get_registry_jobs(), **registries}

    def _get_check_deploy_steps(
        self, version: str, *, registry: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = super()._get_check_deploy_steps(version, registry=registry, **options)
        if registry not in PyPIPublisher.valid_registries:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: check_registry_has_version(
                        self.ctx,
                        registry,
                        self._get_package_name_from_pyproject_toml(),
                        version,
                        Path(DIST),
                        retry=Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS),
                    ),
                    help=f"Check that the Registry has the version and every file in {DIST}/",
                )
            }
        )

    def _get_build_steps(
        self, version: str, *, target: str | None = None, **options: object
    ) -> Steps[Step]:
        steps = (
            super()
            ._get_build_steps(version, target=target, **options)
            .add(
                {
                    "clean-dist": Step(
                        lambda: remove_tree(DIST, dry_run=self.ctx.dry_run),
                        help=f"Remove {DIST}/ from an earlier build",
                    ),
                    "uv-build": Step(lambda: self.ctx.run("uv build"), help=f"Build into {DIST}/"),
                }
            )
        )
        return steps.add_context(
            "build-version",
            lambda: self._version_bump_context(version),
            help="Sets the project's version for the build",
        )

    def _get_deploy_steps(
        self,
        *,
        version: str | None = None,
        registry: str | None = None,
        token: str | None = None,
        dry_run: bool = False,
        **options: object,
    ) -> Steps[Step]:
        steps = super()._get_deploy_steps(
            version=version, registry=registry, token=token, dry_run=dry_run, **options
        )
        if registry not in PyPIPublisher.valid_registries:
            return steps
        if dry_run:
            steps.add(
                {
                    "build-if-needed": Step(
                        lambda: self._build_if_no_wheel(version),
                        at=PRE_DEPLOY_PHASE,
                        help=f"Build when {DIST}/ has no wheel",
                    )
                }
            )
        if version is not None:
            steps.add(
                {
                    "dist-has-version": Step(
                        lambda: self._check_dist_version(version),
                        # deploy too: a job that only uploads may hold another dist/
                        tier=(PRE_DEPLOY_PHASE, DEPLOY_PHASE),
                        at=PRE_DEPLOY_PHASE,
                        help=f"Check that {DIST}/ has a wheel and every file has the version",
                    )
                }
            )
        steps.add(
            {
                PUBLISH_STEP: Step(
                    lambda: self._upload_dist(registry, token, check=dry_run),
                    help=f"Upload {DIST}/ to the Registry",
                )
            }
        )
        if dry_run:
            return steps
        return steps.add(
            {
                "registry-has-version": Step(
                    lambda: self._wait_for_registry(registry, version),
                    at=POST_DEPLOY_PHASE,
                    help=f"Wait until the Registry has the version and every file in {DIST}/",
                )
            }
        )

    def _wait_for_registry(self, registry: str, version: str | None) -> None:
        package = self._get_package_name_from_pyproject_toml()
        if version is None:
            if self.ctx.dry_run:
                console.info(
                    f"Would check {registry} for {package} at the version in {DIST}/",
                    markup=False,
                )
                return
            version = self._dist_version()
        retry = Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS)
        check_registry_has_version(self.ctx, registry, package, version, Path(DIST), retry=retry)

    def _dist_version(self) -> str:
        distributions = _distributions() if Path(DIST).is_dir() else []
        if not distributions:
            console.error(
                f"{DIST}/ holds no wheel or sdist to take the version from: "
                "run 'bake build' first, or pass --version.",
                markup=False,
            )
            raise typer.Exit(1)
        versions = sorted({_distribution_version(path) for path in distributions})
        if len(versions) != 1:
            console.error(
                f"{DIST}/ holds {', '.join(versions)}, not one version: pass --version.",
                markup=False,
            )
            raise typer.Exit(1)
        return versions[0]

    def _build_if_no_wheel(self, version: str | None) -> None:
        if any(Path(DIST).glob("*.whl")):
            console.skip(f"{DIST}/ has a wheel: no build needed")
            return
        self.build(version)

    def _check_dist_version(self, version: str) -> None:
        if self.ctx.dry_run:
            return
        self._check_wheel()
        others = sorted(
            path.name for path in _distributions() if _distribution_version(path) != version
        )
        if others:
            console.error(
                f"{DIST}/ has files at another version than {version}: {', '.join(others)}. "
                f"Run 'bake build --version {version}' first.",
                markup=False,
            )
            raise typer.Exit(1)

    def _check_wheel(self) -> None:
        # a dry run's build only printed, so dist/ may hold nothing yet
        if not self.ctx.dry_run and not any(Path(DIST).glob("*.whl")):
            console.error(NO_WHEEL, markup=False)
            raise typer.Exit(1)

    def _upload_dist(self, registry: str, token: str | None, *, check: bool) -> None:
        self._check_wheel()
        self._upload(registry, token, check=check)
