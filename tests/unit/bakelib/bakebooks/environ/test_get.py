from pathlib import Path

import pytest

from bakelib.bakebooks.environ import EnvBakebook
from bakelib.bakebooks.environ.base import BaseEnv
from bakelib.bakebooks.environ.get import get_bakebook
from tests.utils.bakebook import DevEnvBB, ProdEnvBB, StagingEnvBB
from tests.utils.cli import CMD_BAKE, RunCli

ENV_BAKEFILE = """\
from bake import InitStep, Steps, command
from bakelib.bakebooks.environ import BaseEnv, EnvBakebook, get_bakebook


class Book(EnvBakebook[BaseEnv]):
    def get_init_steps(self) -> Steps[InitStep]:
        step = InitStep(lambda: print(f"init steps ran for {self.env}"), at="set")
        return super().get_init_steps().add({"record": step})

    def lazy_init(self) -> None:
        print(f"lazy_init ran for {self.env}")

    @command()
    def hello(self) -> None:
        print(f"hello ran for {self.env}")


bakebook = get_bakebook([Book(env=BaseEnv("dev")), Book(env=BaseEnv("prod"))])
"""


class TestGetBakebook:
    def test_raises_error_on_empty_list(self):
        with pytest.raises(ValueError, match="bakebooks list cannot be empty"):
            get_bakebook([])

    @pytest.mark.parametrize("env_value", ["dev", "prod"])
    def test_matches_exact_env_value(self, monkeypatch: pytest.MonkeyPatch, env_value: str):
        monkeypatch.setenv("ENV", env_value)
        bb_dev = DevEnvBB()
        bb_prod = ProdEnvBB()
        assert str(bb_dev.env) == "dev"
        assert str(bb_prod.env) == "prod"
        bakebook_map = {"dev": bb_dev, "prod": bb_prod}

        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_prod]
        result = get_bakebook(bbs)
        assert result is bakebook_map[env_value]
        assert str(result.env) == env_value

    def test_falls_to_lowest_priority_when_env_unset(self):
        bb_dev = DevEnvBB()
        bb_prod = ProdEnvBB()

        assert bb_dev.env < bb_prod.env
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_prod]
        result = get_bakebook(bbs)
        assert result is bb_dev

    def test_raises_error_on_no_match(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("ENV", "staging")
        bb_dev = DevEnvBB()
        bb_prod = ProdEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_prod]

        with pytest.raises(
            ValueError,
            match="No bakebook found with env='staging'",
        ):
            get_bakebook(bbs)

    def test_uses_custom_env_var_name(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setenv("MY_ENV", "prod")
        bb_dev = DevEnvBB()
        bb_prod = ProdEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_prod]

        result = get_bakebook(bbs, env_var_name="MY_ENV")
        assert result is bb_prod

    def test_handles_all_env_aware_bakebooks(self, monkeypatch: pytest.MonkeyPatch):
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bb_prod = ProdEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging, bb_prod]

        # staging has higher priority (index 1) than prod (index 2)
        monkeypatch.setenv("ENV", "prod")
        result = get_bakebook(bbs)
        assert result is bb_prod
        assert str(result.env) == "prod"

        monkeypatch.setenv("ENV", "staging")
        result = get_bakebook(bbs)
        assert result is bb_staging
        assert str(result.env) == "staging"

    def test_raises_error_on_duplicate_env(self):
        bb_dev1 = DevEnvBB()
        bb_dev2 = DevEnvBB()

        with pytest.raises(ValueError, match="Duplicate env 'dev' found"):
            get_bakebook([bb_dev1, bb_dev2])

    def test_raises_error_on_missing_env_attribute(self):
        class FakeBakebook:
            pass

        fake_bb = FakeBakebook()
        bb_dev = DevEnvBB()

        with pytest.raises(ValueError, match="All bakebooks must have an 'env' attribute"):
            get_bakebook([fake_bb, bb_dev])  # ty: ignore[invalid-argument-type]


class TestGetBakebookLazyInit:
    def test_selecting_does_not_run_lazy_init(self, monkeypatch: pytest.MonkeyPatch):
        calls: list[str] = []

        class CustomDev(DevEnvBB):
            def lazy_init(self) -> None:
                calls.append("dev")

        class CustomProd(ProdEnvBB):
            def lazy_init(self) -> None:
                calls.append("prod")

        monkeypatch.setenv("ENV", "prod")
        bb_prod = CustomProd()

        result = get_bakebook([CustomDev(), bb_prod])

        assert result is bb_prod
        assert calls == []

    def test_init_steps_run_for_every_env_and_lazy_init_for_the_selected_one(
        self, tmp_path: Path, run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
    ):
        (tmp_path / "bakefile.py").write_text(ENV_BAKEFILE)
        monkeypatch.setenv("ENV", "prod")

        captured = run_cli(command=CMD_BAKE, dir_path=tmp_path, args=["hello"])

        assert captured.exit_code == 0
        assert captured.out.splitlines() == [
            "init steps ran for dev",
            "init steps ran for prod",
            "lazy_init ran for prod",
            "hello ran for prod",
        ]


class TestGetBakebookFallbackEnv:
    def test_fallback_env_value_used_when_env_unset(self):
        """fallback_env_value is used when ENV is not set."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs, fallback_env_value="staging")
        assert result is bb_staging
        assert str(result.env) == "staging"

    def test_fallback_env_value_used_when_env_empty(self):
        """fallback_env_value is used when ENV is empty string."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs, env_value="", fallback_env_value="staging")
        assert result is bb_staging
        assert str(result.env) == "staging"

    def test_env_value_takes_precedence_over_fallback(self):
        """env_value takes precedence over fallback_env_value."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs, env_value="dev", fallback_env_value="staging")
        assert result is bb_dev
        assert str(result.env) == "dev"

    def test_env_var_takes_precedence_over_fallback(self, monkeypatch: pytest.MonkeyPatch):
        """ENV var takes precedence over fallback_env_value."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]
        monkeypatch.setenv("ENV", "dev")

        result = get_bakebook(bbs, fallback_env_value="staging")
        assert result is bb_dev
        assert str(result.env) == "dev"

    def test_both_fallback_and_env_none_uses_min(self):
        """When both env_value and fallback_env_value are None, uses min."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs)
        assert result is bb_dev
        assert str(result.env) == "dev"

    def test_invalid_fallback_env_value_raises_error(self):
        """Invalid fallback_env_value raises ValueError."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        with pytest.raises(ValueError, match="No bakebook found with env='prod'"):
            get_bakebook(bbs, fallback_env_value="prod")

    def test_fallback_chain_env_none_fallback_valid_uses_fallback(self):
        """env_value=None, valid fallback_env_value → uses fallback."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs, env_value=None, fallback_env_value="staging")
        assert result is bb_staging

    def test_fallback_chain_env_empty_fallback_valid_uses_fallback(self):
        """env_value='', valid fallback_env_value → uses fallback."""
        bb_dev = DevEnvBB()
        bb_staging = StagingEnvBB()
        bbs: list[EnvBakebook[BaseEnv]] = [bb_dev, bb_staging]

        result = get_bakebook(bbs, env_value="", fallback_env_value="staging")
        assert result is bb_staging
