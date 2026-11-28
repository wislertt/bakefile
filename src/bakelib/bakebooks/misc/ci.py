from bake import Bakebook


class CiVars(Bakebook):
    ci: bool = False
    github_actions: bool = False
