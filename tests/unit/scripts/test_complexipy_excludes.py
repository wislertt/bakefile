from scripts.complexipy_excludes import exclude_args


def test_untracked_paths_under_src_become_globs_relative_to_the_project() -> None:
    untracked = ["src/new.py", "src/new dir/", "src/pkg/[new].py", "src/é.py"]

    assert exclude_args(untracked, "") == [
        "--exclude=src/new.py",
        "--exclude=src/new?dir/**",
        "--exclude=src/pkg/?new?.py",
        "--exclude=src/?.py",
    ]


def test_an_untracked_file_outside_src_hides_no_file_of_that_name_in_src() -> None:
    assert exclude_args(["new.py", "tests/new.py"], "") == []


def test_the_pyproject_excludes_are_passed_again() -> None:
    pyproject = '[tool.complexipy]\nexclude = ["src/generated/**"]\n'

    assert exclude_args(["src/new.py"], pyproject) == [
        "--exclude=src/generated/**",
        "--exclude=src/new.py",
    ]


def test_with_no_untracked_file_complexipy_reads_its_own_config() -> None:
    assert exclude_args([], '[tool.complexipy]\nexclude = ["src/generated/**"]\n') == []
