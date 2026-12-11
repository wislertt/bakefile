from collections.abc import Callable

import pytest
from pydantic import PrivateAttr

from bake import Bakebook, InitStep, Skip, Step, Steps, StepsError, Warn, unwrap
from bakelib.bakebooks.environ import BaseEnv, EnvBakebook, EnvBakebooks


class Recording(Bakebook):
    _ran: list[str] = PrivateAttr(default_factory=list)

    def _record(self, name: str) -> Callable[[], None]:
        return lambda: self._ran.append(name)


class Parent(Recording):
    def _get_init_steps(self) -> Steps[InitStep]:
        return (
            super()
            ._get_init_steps()
            .add(
                {
                    "parent_set": InitStep(self._record("parent_set"), at="set"),
                    "parent_resolve": InitStep(self._record("parent_resolve"), at="resolve"),
                    "parent_validate": InitStep(self._record("parent_validate"), at="validate"),
                }
            )
        )


class Child(Parent):
    def _get_init_steps(self) -> Steps[InitStep]:
        return (
            super()
            ._get_init_steps()
            .add(
                {
                    "child_validate": InitStep(self._record("child_validate"), at="validate"),
                    "child_resolve": InitStep(self._record("child_resolve"), at="resolve"),
                    "child_set": InitStep(self._record("child_set"), at="set"),
                }
            )
        )


class TestPhaseOrder:
    def test_every_layer_finishes_a_phase_before_the_next_phase_starts(self) -> None:
        assert Child()._ran == [
            "parent_set",
            "child_set",
            "parent_resolve",
            "child_resolve",
            "parent_validate",
            "child_validate",
        ]


class TestChildEdits:
    def test_a_child_step_placed_after_runs_where_the_parent_step_waits_for_it(self) -> None:
        class Early(Parent):
            def _get_init_steps(self) -> Steps[InitStep]:
                steps = super()._get_init_steps()
                steps.add({"child_defaults": InitStep(self._record("child_defaults"), at="set")})
                return steps.extend("parent_set", after="child_defaults")

        assert Early()._ran[:2] == ["child_defaults", "parent_set"]

    def test_a_replaced_parent_step_runs_the_child_function_in_its_place(self) -> None:
        class Replacing(Parent):
            def _get_init_steps(self) -> Steps[InitStep]:
                steps = super()._get_init_steps()
                return steps.replace("parent_resolve", run=self._record("child_resolve"))

        assert Replacing()._ran == ["parent_set", "child_resolve", "parent_validate"]

    def test_a_removed_parent_step_does_not_run(self) -> None:
        class Removing(Parent):
            def _get_init_steps(self) -> Steps[InitStep]:
                return super()._get_init_steps().remove("parent_validate")

        assert Removing()._ran == ["parent_set", "parent_resolve"]

    @pytest.mark.parametrize(
        "edit",
        [
            lambda steps: steps.remove("parent_sett"),
            lambda steps: steps.replace("parent_sett", run=lambda: None),
            lambda steps: steps.extend("parent_sett", after="parent_resolve"),
        ],
        ids=["remove", "replace", "extend"],
    )
    def test_a_wrong_step_name_raises(self, edit: Callable[[Steps[InitStep]], object]) -> None:
        class Wrong(Parent):
            def _get_init_steps(self) -> Steps[InitStep]:
                steps = super()._get_init_steps()
                edit(steps)
                return steps

        with pytest.raises(StepsError, match=r"No step named 'parent_sett'\. Did you mean"):
            Wrong()


RUN_ONLY_FIELDS = {
    "tier": "fast",
    "parallel": True,
    "machine_lock": "uv",
    "interactive": True,
    "nested_rows": ("row",),
}


class TestRunOnlyFields:
    @pytest.mark.parametrize(("field", "value"), RUN_ONLY_FIELDS.items())
    def test_an_init_step_that_sets_one_raises_when_declared(
        self, field: str, value: object
    ) -> None:
        with pytest.raises(StepsError, match=rf"An init step cannot set {field}="):
            InitStep(lambda: None, at="set", **{field: value})  # ty: ignore[invalid-argument-type]

    # a tier is refused by the collection itself: init steps have no tiers
    @pytest.mark.parametrize(
        ("field", "value"),
        [(key, value) for key, value in RUN_ONLY_FIELDS.items() if key != "tier"],
    )
    def test_a_plain_step_that_sets_one_raises_naming_it(self, field: str, value: object) -> None:
        step = Step(lambda: None, at="set", **{field: value})  # ty: ignore[invalid-argument-type]

        class Plain(Bakebook):
            def _get_init_steps(self) -> Steps[InitStep]:
                return super()._get_init_steps().add({"plain": step})  # ty: ignore[invalid-argument-type]

        with pytest.raises(StepsError, match=rf"Init step 'plain' cannot set {field}="):
            Plain()


class TestOutcomes:
    def test_a_raising_step_error_comes_out_of_construction_unchanged(self) -> None:
        error = ValueError("glz_region_name is required")

        def fail() -> None:
            raise error

        class Raising(Bakebook):
            def _get_init_steps(self) -> Steps[InitStep]:
                return super()._get_init_steps().add({"check": InitStep(fail, at="validate")})

        with pytest.raises(ValueError) as caught:
            Raising()
        assert caught.value is error

    @pytest.mark.parametrize("outcome", [Skip("not here"), Warn("careful")], ids=["skip", "warn"])
    def test_skip_or_warn_raises_naming_the_step(self, outcome: Skip | Warn) -> None:
        class Outcome(Bakebook):
            def _get_init_steps(self) -> Steps[InitStep]:
                step = InitStep(lambda: outcome, at="set")
                return super()._get_init_steps().add({"region": step})

        with pytest.raises(
            StepsError,
            match=rf"Init step 'region' returned {type(outcome).__name__}.*only in lazy-init steps",
        ):
            Outcome()


class TestQuiet:
    def test_init_steps_print_nothing(self, capsys: pytest.CaptureFixture[str]) -> None:
        Child()

        assert capsys.readouterr() == ("", "")


class ArtifactRegistryUtils(Bakebook):
    glz_region_name: str = "asia-southeast1"
    service_name: str | None = None
    ar_docker_image_name: str | None = None
    ar_docker_artifact_name: str | None = None

    def _get_init_steps(self) -> Steps[InitStep]:
        return (
            super()
            ._get_init_steps()
            .add(
                {
                    "ar_docker_set": InitStep(self._set_ar_docker_vars, at="set"),
                    "ar_docker_artifact": InitStep(self._set_ar_docker_artifact, at="set"),
                    "ar_docker_validate": InitStep(self._validate_ar_docker_vars, at="validate"),
                }
            )
        )

    def _set_ar_docker_vars(self) -> None:
        if self.ar_docker_image_name is None:
            self.ar_docker_image_name = self.service_name

    def _set_ar_docker_artifact(self) -> None:
        self.ar_docker_artifact_name = f"repo/{unwrap(self.ar_docker_image_name)}"

    def _validate_ar_docker_vars(self) -> None:
        unwrap(self.ar_docker_artifact_name)


class CloudRunUtils(ArtifactRegistryUtils):
    run_name_description: str = "api"
    run_region_name: str | None = None

    def _get_init_steps(self) -> Steps[InitStep]:
        steps = super()._get_init_steps()
        steps.add({"cloud_run_defaults": InitStep(self._set_cloud_run_defaults, at="set")})
        steps.extend("ar_docker_set", after="cloud_run_defaults")
        return steps.replace("ar_docker_artifact", run=self._set_run_artifact)

    def _set_cloud_run_defaults(self) -> None:
        if self.run_region_name is None:
            self.run_region_name = self.glz_region_name
        if self.ar_docker_image_name is None:
            self.ar_docker_image_name = self.run_name_description

    def _set_run_artifact(self) -> None:
        self.ar_docker_artifact_name = (
            f"repo/{unwrap(self.run_region_name)}/{unwrap(self.ar_docker_image_name)}"
        )


class TestCloudRunChain:
    def test_the_parent_alone_names_the_artifact_after_the_service(self) -> None:
        assert ArtifactRegistryUtils(service_name="web").ar_docker_artifact_name == "repo/web"

    def test_the_child_sets_the_image_name_before_the_parent_reads_it(self) -> None:
        assert CloudRunUtils(service_name="web").ar_docker_image_name == "api"

    @pytest.mark.parametrize(
        ("region", "image", "artifact"),
        [
            (None, None, "repo/asia-southeast1/api"),
            ("europe-west1", None, "repo/europe-west1/api"),
            (None, "worker", "repo/asia-southeast1/worker"),
        ],
    )
    def test_the_child_replaces_the_artifact_name_instead_of_overwriting_it(
        self, region: str | None, image: str | None, artifact: str
    ) -> None:
        built = CloudRunUtils(run_region_name=region, ar_docker_image_name=image)

        assert built.ar_docker_artifact_name == artifact


ENVS_BUILT: list[str] = []


class RecordingEnvBakebook(EnvBakebook[BaseEnv]):
    region: str = "asia-southeast1"

    def _get_init_steps(self) -> Steps[InitStep]:
        return (
            super()
            ._get_init_steps()
            .add(
                {
                    "record": InitStep(lambda: ENVS_BUILT.append(str(self.env)), at="set"),
                    "region": InitStep(self._validate_region, at="validate"),
                }
            )
        )

    def _validate_region(self) -> None:
        if not self.region:
            raise ValueError(f"region is empty in env {self.env}")


class TestEnvBakebooks:
    def test_init_steps_run_once_for_every_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ENV", "prod")
        ENVS_BUILT.clear()

        class Group(EnvBakebooks[RecordingEnvBakebook]):
            dev = RecordingEnvBakebook(env=BaseEnv("dev"))
            prod = RecordingEnvBakebook(env=BaseEnv("prod"))

        selected = Group.get()

        assert str(selected.env) == "prod"
        assert ENVS_BUILT == ["dev", "prod"]

    def test_a_bad_config_in_an_env_that_is_not_selected_fails_at_load(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENV", "dev")
        with pytest.raises(ValueError, match="region is empty in env prod"):

            class Group(EnvBakebooks[RecordingEnvBakebook]):
                dev = RecordingEnvBakebook(env=BaseEnv("dev"))
                prod = RecordingEnvBakebook(env=BaseEnv("prod"), region="")
