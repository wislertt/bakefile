import pytest

from bakelib import Step, Steps
from bakelib.spaces.base.steps import StepsError

CHECKPOINTS = ("pre", "main", "post")


def _noop() -> None: ...


def _step(at: str | None = None, **kwargs: object) -> Step:
    return Step(_noop, at=at, **kwargs)  # ty: ignore[invalid-argument-type]


def _parallel(at: str | None = None, **kwargs: object) -> Step:
    return _step(at, parallel=True, **kwargs)


def _steps(steps: dict[str, Step] | None = None) -> Steps[Step]:
    return Steps(steps, checkpoints=CHECKPOINTS)


class TestWithoutCheckpoints:
    def test_steps_run_in_declared_order(self) -> None:
        steps = Steps({"b": _step(), "a": _step(), "c": _step()})

        assert steps.run_order() == [("b",), ("a",), ("c",)]

    def test_at_is_an_error(self) -> None:
        with pytest.raises(StepsError, match="no checkpoints, so 'a' cannot use at="):
            Steps({"a": _step("main")})

    def test_after_still_orders_steps(self) -> None:
        steps = Steps({"b": _step(after="a"), "a": _step()})

        assert steps.run_order() == [("a",), ("b",)]

    def test_an_empty_collection_plans_nothing(self) -> None:
        assert Steps().run_order() == []


class TestCheckpoints:
    def test_checkpoints_run_in_series_whatever_the_declared_order(self) -> None:
        steps = _steps({"late": _step("post"), "mid": _step("main"), "early": _step("pre")})

        assert steps.run_order() == [("early",), ("mid",), ("late",)]

    def test_one_checkpoint_keeps_declared_order(self) -> None:
        steps = Steps({"b": _step("only"), "a": _step("only")}, checkpoints=["only"])

        assert steps.run_order() == [("b",), ("a",)]

    def test_an_empty_checkpoint_is_passed_over(self) -> None:
        steps = _steps({"a": _step("pre"), "b": _step("post")})

        assert steps.run_order() == [("a",), ("b",)]

    def test_duplicate_checkpoint_names_are_an_error(self) -> None:
        with pytest.raises(StepsError, match="Checkpoints repeat a name: 'main'"):
            Steps(checkpoints=["pre", "main", "main"])

    def test_a_step_without_at_is_an_error_listing_the_checkpoints(self) -> None:
        with pytest.raises(
            StepsError, match=r"'a' has no checkpoint: give it at=\. Checkpoints: pre, main, post\."
        ):
            _steps({"a": _step()})

    def test_an_unknown_checkpoint_suggests_the_closest_and_lists_them(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"'a' is at 'mian', which is no checkpoint\. Did you mean 'main'\? "
            r"Checkpoints: pre, main, post\.",
        ):
            _steps({"a": _step("mian")})


class TestAfter:
    def test_after_inside_a_checkpoint_orders_steps(self) -> None:
        steps = _steps({"b": _step("main", after="a"), "a": _step("main")})

        assert steps.run_order() == [("a",), ("b",)]

    def test_a_step_with_after_keeps_its_declared_place(self) -> None:
        steps = _steps(
            {
                "a": _step("main"),
                "b": _step("main"),
                "c": _parallel("main"),
                "d": _parallel("main", after="a"),
            }
        )

        assert steps.run_order() == [("a",), ("b",), ("c", "d")]

    def test_a_waited_for_step_declared_later_moves_up_to_run_just_before(self) -> None:
        steps = _steps({"b": _step("main", after="a"), "c": _step("main"), "a": _step("main")})

        assert steps.run_order() == [("a",), ("b",), ("c",)]

    def test_after_naming_an_earlier_checkpoint_has_no_effect(self) -> None:
        steps = _steps({"a": _step("pre"), "b": _step("main"), "c": _step("main", after="a")})

        assert steps.run_order() == [("a",), ("b",), ("c",)]

    def test_after_naming_a_later_checkpoint_is_an_error(self) -> None:
        steps = _steps({"late": _step("post"), "a": _step("main", after="late")})

        with pytest.raises(
            StepsError,
            match="'a' is at 'main' but waits for 'late', which is at the later checkpoint 'post'",
        ):
            steps.run_order()

    def test_after_naming_a_missing_step_suggests_the_closest_name(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"'b' waits for 'aa', which does not exist\. Did you mean 'a'\? "
            r"Existing steps: a\.$",
        ):
            _steps({"a": _step("main"), "b": _step("main", after="aa")})

    def test_a_missing_wait_lists_the_other_steps_of_the_same_add_call(self) -> None:
        with pytest.raises(StepsError, match=r"Existing steps: x, a, c\.$"):
            _steps({"x": _step("main")}).add(
                {"a": _step("main"), "b": _step("main", after="zz"), "c": _step("main")}
            )

    def test_a_step_waiting_for_itself_fails_where_it_is_added(self) -> None:
        with pytest.raises(StepsError, match=r"^Step 'a' waits for itself\. "):
            _steps({"a": _step("main", after="a")})

    def test_a_step_waiting_for_itself_fails_where_it_is_replaced(self) -> None:
        steps = _steps({"a": _step("main")})

        with pytest.raises(StepsError, match=r"^Step 'a' waits for itself\. "):
            steps.replace("a", after="a")

    def test_after_may_name_a_step_of_the_same_add_call(self) -> None:
        steps = _steps({"x": _step("main")}).add(
            {"b": _step("main", after="a"), "a": _step("main")}
        )

        assert steps.run_order() == [("x",), ("a",), ("b",)]

    def test_after_takes_several_names(self) -> None:
        steps = _steps(
            {"c": _step("main", after=("a", "b")), "a": _step("main"), "b": _step("main")}
        )

        assert steps.run_order() == [("a",), ("b",), ("c",)]


class TestExtend:
    def test_extend_keeps_the_declared_place_and_pulls_the_waited_for_step_forward(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main"), "c": _step("main")})

        steps.extend("a", after="c")

        assert steps.run_order() == [("c",), ("a",), ("b",)]

    def test_extend_twice_on_one_step_keeps_both_waits(self) -> None:
        steps = _steps(
            {"a": _step("main"), "b": _step("main"), "c": _step("main"), "d": _step("main")}
        )

        steps.extend("a", after="c").extend("a", after="d")

        assert steps.run_order() == [("c",), ("d",), ("a",), ("b",)]

    def test_extend_with_a_misspelt_wait_fails_when_called(self) -> None:
        steps = _steps({"alpha": _step("main"), "beta": _step("main")})

        with pytest.raises(StepsError, match=r"waits for 'betta'.*Did you mean 'beta'\?"):
            steps.extend("alpha", after="betta")

    def test_extend_making_a_step_wait_for_itself_fails_when_called(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main")})

        with pytest.raises(StepsError, match=r"^Step 'a' waits for itself\. "):
            steps.extend("a", after=("b", "a"))

    def test_extend_of_a_misspelt_step_fails_when_called(self) -> None:
        steps = _steps({"alpha": _step("main")})

        with pytest.raises(StepsError, match=r"No step named 'alpa'\. Did you mean 'alpha'\?"):
            steps.extend("alpa", after="alpha")

    def test_extend_adds_to_the_step_own_after(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main"), "c": _step("main", after="a")})

        steps.extend("c", after="b")

        assert steps["c"].after == ("a", "b")

    def test_replace_after_sets_every_wait_including_one_extend_added(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main"), "c": _step("main")})

        steps.extend("c", after="b").replace("c", after="a")

        assert steps["c"].after == "a"


class TestParallel:
    def test_neighbouring_parallel_steps_run_together(self) -> None:
        steps = _steps({"a": _parallel("main"), "b": _parallel("main"), "c": _step("main")})

        assert steps.run_order() == [("a", "b"), ("c",)]

    def test_an_alone_step_breaks_a_group(self) -> None:
        steps = _steps({"a": _parallel("main"), "b": _step("main"), "c": _parallel("main")})

        assert steps.run_order() == [("a",), ("b",), ("c",)]

    def test_the_step_after_a_group_waits_for_all_of_it(self) -> None:
        steps = _steps(
            {
                "a": _parallel("main"),
                "b": _parallel("main"),
                "c": _step("main"),
                "d": _parallel("main"),
            }
        )

        assert steps.run_order() == [("a", "b"), ("c",), ("d",)]

    def test_a_step_waiting_inside_a_group_runs_beside_the_next_step(self) -> None:
        steps = _steps(
            {
                "a": _parallel("main"),
                "b": _parallel("main"),
                "c": _parallel("main"),
                "late": _parallel("main", after="a"),
            }
        )

        assert steps.run_order() == [("a", "b", "c"), ("late",)]

    def test_parallel_groups_do_not_cross_checkpoints(self) -> None:
        steps = _steps({"a": _parallel("pre"), "b": _parallel("main")})

        assert steps.run_order() == [("a",), ("b",)]


class TestLoops:
    def test_a_loop_of_two_is_spelled_out_without_the_step_list(self) -> None:
        steps = _steps({"a": _step("main", after="b"), "b": _step("main", after="a")})

        with pytest.raises(StepsError, match=r"in a loop: (a -> b -> a|b -> a -> b)\.$"):
            steps.run_order()

    def test_a_loop_of_three_made_by_extend_is_an_error(self) -> None:
        steps = _steps(
            {"a": _step("main"), "b": _step("main", after="a"), "c": _step("main", after="b")}
        )
        steps.extend("a", after="c")

        with pytest.raises(StepsError, match=r"in a loop: \w -> \w -> \w -> \w\.$"):
            steps.run_order()


class TestChangingSteps:
    def test_removing_a_step_another_waits_for_names_both(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main", after="a")}).remove("a")

        with pytest.raises(StepsError, match="'b' waits for 'a', which was removed"):
            steps.run_order()

    def test_removing_a_step_extend_made_another_wait_for_names_both(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main")})
        steps.extend("b", after="a").remove("a")

        with pytest.raises(StepsError, match="'b' waits for 'a', which was removed"):
            steps.run_order()

    def test_replace_with_after_naming_a_missing_step_fails_where_it_is_written(self) -> None:
        steps = _steps({"fetch": _step("main"), "build": _step("main")})

        with pytest.raises(
            StepsError,
            match=r"'build' waits for 'fecth', which does not exist\. Did you mean 'fetch'\? "
            r"Existing steps: fetch, build\.$",
        ):
            steps.replace("build", after="fecth")

        assert steps.waits_for("build") == ()

    def test_replace_keeps_a_wait_for_a_removed_step_until_planning(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main", after="a")}).remove("a")
        steps.replace("b", parallel=True)

        with pytest.raises(StepsError, match="'b' waits for 'a', which was removed"):
            steps.run_order()

    def test_replace_moving_a_step_to_another_checkpoint_moves_it(self) -> None:
        steps = _steps({"a": _step("main"), "b": _step("main")}).replace("b", at="pre")

        assert steps.run_order() == [("b",), ("a",)]

    def test_replace_with_an_unknown_checkpoint_is_an_error(self) -> None:
        steps = _steps({"a": _step("main")})

        with pytest.raises(StepsError, match="'a' is at 'pots', which is no checkpoint"):
            steps.replace("a", at="pots")

    def test_replace_of_a_misspelt_step_suggests_the_closest(self) -> None:
        steps = _steps({"alpha": _step("main"), "beta": _step("main")})

        with pytest.raises(
            StepsError,
            match=r"No step named 'alpa'\. Did you mean 'alpha'\? Existing steps: alpha, beta\.",
        ):
            steps.replace("alpa", at="pre")

    def test_remove_of_a_misspelt_step_suggests_the_closest(self) -> None:
        steps = _steps({"alpha": _step("main"), "beta": _step("main")})

        with pytest.raises(StepsError, match=r"No step named 'bta'\. Did you mean 'beta'\?"):
            steps.remove("bta")


class TestAddCheckpoint:
    @pytest.mark.parametrize(
        ("after", "expected"),
        [
            ("pre", ["pre", "mine", "main", "post"]),
            ("main", ["pre", "main", "mine", "post"]),
            ("post", ["pre", "main", "post", "mine"]),
        ],
    )
    def test_a_child_checkpoint_goes_after_the_one_named(
        self, after: str, expected: list[str]
    ) -> None:
        steps = _steps().add_checkpoint("mine", after=after)

        assert list(steps.checkpoints) == expected

    def test_steps_at_a_child_checkpoint_run_in_its_place(self) -> None:
        steps = _steps({"a": _step("pre"), "b": _step("main")})
        steps.add_checkpoint("mine", after="pre").add({"c": _step("mine")})

        assert steps.run_order() == [("a",), ("c",), ("b",)]

    def test_an_unknown_anchor_suggests_the_closest_checkpoint(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"No checkpoint named 'mian'\. Did you mean 'main'\? "
            r"Checkpoints: pre, main, post",
        ):
            _steps().add_checkpoint("mine", after="mian")

    def test_a_repeated_checkpoint_name_is_an_error(self) -> None:
        with pytest.raises(StepsError, match="Checkpoint 'main' already exists"):
            _steps().add_checkpoint("main", after="pre")

    @pytest.mark.parametrize(
        ("before", "expected"),
        [
            ("pre", ["mine", "pre", "main", "post"]),
            ("main", ["pre", "mine", "main", "post"]),
            ("post", ["pre", "main", "mine", "post"]),
        ],
    )
    def test_a_child_checkpoint_goes_before_the_one_named(
        self, before: str, expected: list[str]
    ) -> None:
        steps = _steps().add_checkpoint("mine", before=before)

        assert list(steps.checkpoints) == expected

    def test_steps_at_a_checkpoint_before_the_first_run_first(self) -> None:
        steps = _steps({"a": _step("pre"), "b": _step("main")})
        steps.add_checkpoint("mine", before="pre").add({"c": _step("mine")})

        assert steps.run_order() == [("c",), ("a",), ("b",)]

    def test_an_unknown_before_suggests_the_closest_checkpoint(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"No checkpoint named 'psot'\. Did you mean 'post'\? "
            r"Checkpoints: pre, main, post\.",
        ):
            _steps().add_checkpoint("mine", before="psot")

    def test_both_before_and_after_is_an_error(self) -> None:
        with pytest.raises(
            StepsError, match=r"Place checkpoint 'mine' with before= or after=, not both\."
        ):
            _steps().add_checkpoint("mine", before="main", after="pre")

    def test_neither_before_nor_after_is_an_error(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"Place checkpoint 'mine' with before= or after=\. "
            r"Checkpoints: pre, main, post\.",
        ):
            _steps().add_checkpoint("mine")

    def test_a_repeated_name_placed_before_lists_the_checkpoints(self) -> None:
        with pytest.raises(
            StepsError, match=r"^Checkpoint 'main' already exists\. Checkpoints: pre, main, post\.$"
        ):
            _steps().add_checkpoint("main", before="pre")


class TestRebuild:
    def test_a_rebuild_dropping_a_checkpoint_a_parent_step_uses_names_the_step(self) -> None:
        parent = _steps({"a": _step("pre"), "b": _step("main")})

        with pytest.raises(StepsError, match=r"Step 'b' is at 'main', which is no checkpoint\."):
            Steps(parent, checkpoints=("pre", "post"))

    def test_a_rebuild_dropping_a_tier_a_parent_step_uses_names_the_step(self) -> None:
        parent = _tiered({"a": _step(tier="fast"), "b": _step(tier="medium")})

        with pytest.raises(StepsError, match=r"Step 'b' has tier 'medium', which is no tier\."):
            Steps(parent, tiers=("fast", "slow"), default_tier="fast")

    def test_a_rebuild_reorders_checkpoints_and_tiers(self) -> None:
        parent = Steps(
            {"a": _step("pre", tier="slow"), "b": _step("main", tier="fast")},
            checkpoints=CHECKPOINTS,
            tiers=TIERS,
            default_tier="medium",
        )

        steps = Steps(
            parent, checkpoints=("main", "pre"), tiers=("slow", "fast"), default_tier="slow"
        )

        assert steps.run_order() == [("b",), ("a",)]
        assert steps.tiers == ("slow", "fast")


TIERS = ("fast", "medium", "slow")


def _tiered(steps: dict[str, Step] | None = None) -> Steps[Step]:
    return Steps(steps, tiers=TIERS, default_tier="medium")


class TestTiers:
    def test_a_command_keeps_its_tiers_in_declared_order_and_its_default(self) -> None:
        steps = _tiered()

        assert steps.tiers == TIERS
        assert steps.default_tier == "medium"

    def test_a_command_without_tiers_has_none(self) -> None:
        steps = Steps()

        assert steps.tiers == ()
        assert steps.default_tier is None

    def test_duplicate_tier_names_are_an_error(self) -> None:
        with pytest.raises(StepsError, match="Tiers repeat a name: 'fast'"):
            Steps(tiers=["fast", "slow", "fast"], default_tier="fast")

    def test_tiers_without_a_default_tier_are_an_error(self) -> None:
        with pytest.raises(StepsError, match=r"give it default_tier=\. Tiers: fast, medium, slow"):
            Steps(tiers=TIERS)

    def test_an_unknown_default_tier_suggests_the_closest(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"Default tier 'meduim' is no tier\. Did you mean 'medium'\? "
            r"Tiers: fast, medium, slow",
        ):
            Steps(tiers=TIERS, default_tier="meduim")

    def test_a_default_tier_without_tiers_is_an_error(self) -> None:
        with pytest.raises(StepsError, match="no tiers, so its default tier cannot be 'fast'"):
            Steps(default_tier="fast")

    def test_set_default_tier_changes_the_default_and_keeps_the_steps(self) -> None:
        steps = _tiered({"a": _step(tier="fast"), "b": _step(tier="fast")}).extend("a", after="b")

        steps.set_default_tier("slow")

        assert steps.default_tier == "slow"
        assert steps.waits_for("a") == ("b",)

    def test_set_default_tier_to_an_unknown_tier_suggests_the_closest(self) -> None:
        with pytest.raises(StepsError, match=r"No tier named 'slwo'\. Did you mean 'slow'\?"):
            _tiered().set_default_tier("slwo")

    def test_a_step_takes_one_of_the_command_tiers(self) -> None:
        steps = _tiered({"a": _step(tier="slow"), "b": _step(tier="fast")})

        assert steps.run_order() == [("a",), ("b",)]

    def test_an_unknown_step_tier_suggests_the_closest_and_lists_them(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"Step 'a' has tier 'slwo', which is no tier\. Did you mean 'slow'\? "
            r"Tiers: fast, medium, slow",
        ):
            _tiered({"a": _step(tier="slwo")})

    def test_a_step_without_a_tier_is_an_error_listing_the_tiers(self) -> None:
        with pytest.raises(
            StepsError, match=r"Step 'a' has no tier: give it tier=\. Tiers: fast, medium, slow"
        ):
            _tiered({"a": _step()})

    def test_a_step_tier_on_a_command_without_tiers_fails_when_added(self) -> None:
        with pytest.raises(StepsError, match="no tiers, so 'a' cannot use tier="):
            Steps({"a": _step(tier="fast")})

    def test_replace_giving_a_tier_on_a_command_without_tiers_fails_when_called(self) -> None:
        steps = Steps({"a": _step()})

        with pytest.raises(StepsError, match="no tiers, so 'a' cannot use tier="):
            steps.replace("a", tier="fast")

    def test_replace_with_an_unknown_tier_is_an_error(self) -> None:
        steps = _tiered({"a": _step(tier="fast")})

        with pytest.raises(StepsError, match="'a' has tier 'quick', which is no tier"):
            steps.replace("a", tier="quick")

    def test_replace_changing_the_tier_keeps_the_place(self) -> None:
        steps = _tiered({"a": _step(tier="fast"), "b": _step(tier="fast")})
        steps.replace("a", tier="slow")

        assert steps.run_order() == [("a",), ("b",)]
        assert steps["a"].tier == "slow"

    def test_tiers_and_checkpoints_combine(self) -> None:
        steps = Steps(
            {"late": _step("post", tier="fast"), "early": _step("pre", tier="slow")},
            checkpoints=CHECKPOINTS,
            tiers=TIERS,
            default_tier="fast",
        )

        assert steps.run_order() == [("early",), ("late",)]


class TestAddTier:
    @pytest.mark.parametrize(
        ("place", "expected"),
        [
            ({"before": "fast"}, ("mine", "fast", "medium", "slow")),
            ({"after": "fast"}, ("fast", "mine", "medium", "slow")),
            ({"before": "slow"}, ("fast", "medium", "mine", "slow")),
            ({"after": "slow"}, ("fast", "medium", "slow", "mine")),
        ],
    )
    def test_a_tier_goes_next_to_the_one_named(
        self, place: dict[str, str], expected: tuple[str, ...]
    ) -> None:
        steps = _tiered().add_tier("mine", **place)

        assert steps.tiers == expected

    def test_add_tier_keeps_the_default(self) -> None:
        assert _tiered().add_tier("mine", before="fast").default_tier == "medium"

    def test_a_step_takes_an_added_tier(self) -> None:
        steps = _tiered({"a": _step(tier="fast")}).add_tier("mine", after="fast")
        steps.add({"b": _step(tier="mine")})

        assert steps["b"].tier == "mine"

    def test_set_default_tier_accepts_an_added_tier(self) -> None:
        steps = _tiered().add_tier("mine", after="slow").set_default_tier("mine")

        assert steps.default_tier == "mine"

    def test_both_before_and_after_is_an_error(self) -> None:
        with pytest.raises(
            StepsError, match=r"Place tier 'mine' with before= or after=, not both\."
        ):
            _tiered().add_tier("mine", before="slow", after="fast")

    def test_neither_before_nor_after_is_an_error(self) -> None:
        with pytest.raises(
            StepsError,
            match=r"Place tier 'mine' with before= or after=\. Tiers: fast, medium, slow\.",
        ):
            _tiered().add_tier("mine")

    @pytest.mark.parametrize("place", [{"before": "meduim"}, {"after": "meduim"}])
    def test_an_unknown_neighbour_suggests_the_closest_and_lists_them(
        self, place: dict[str, str]
    ) -> None:
        with pytest.raises(
            StepsError,
            match=r"No tier named 'meduim'\. Did you mean 'medium'\? Tiers: fast, medium, slow\.",
        ):
            _tiered().add_tier("mine", **place)

    def test_a_repeated_name_suggests_nothing_and_lists_the_tiers(self) -> None:
        with pytest.raises(
            StepsError, match=r"^Tier 'medium' already exists\. Tiers: fast, medium, slow\.$"
        ):
            _tiered().add_tier("medium", after="slow")

    def test_a_command_without_tiers_cannot_add_one(self) -> None:
        with pytest.raises(StepsError, match=r"No tier named 'fast'\. Tiers: \(none\)\."):
            Steps().add_tier("mine", after="fast")
