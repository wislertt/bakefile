# a str, so an override can still take it out of the default excludes by its text
class ExcludedFolder(str):
    __slots__ = ()


# a base of CleanUtils and MetaBakebook, so both sets of excludes hold in any base order
class CleanExcludesHook:
    def _get_default_exclude_patterns(self) -> set[str]:
        return set()
