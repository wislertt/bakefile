def without_git_options(cmd: list[str]) -> list[str]:
    rest = cmd[1:]
    while rest and rest[0] in ("-c", "--no-optional-locks"):
        rest = rest[2:] if rest[0] == "-c" else rest[1:]
    return [cmd[0], *rest]
