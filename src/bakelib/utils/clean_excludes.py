# a base of CleanUtils and MetaBakebook, so both sets of excludes hold in any base order
class CleanExcludesHook:
    def _get_default_exclude_patterns(self) -> set[str]:
        return set()

    # those of the default excludes that name one folder, compared as a path, never as a pattern
    def _get_excluded_folders(self) -> set[str]:
        return set()
