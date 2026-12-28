from collections.abc import Generator


def chain(exc: BaseException | None) -> Generator[BaseException]:
    while exc is not None:
        yield exc
        exc = exc.__context__


def all_an_error_holds(error: BaseException) -> str:
    # `vars` leaves out what a built-in error keeps in C, such as its object and filename
    c_fields = ("object", "filename", "filename2")
    return "\n".join(
        str([str(exc), repr(exc), exc.args, vars(exc), *(getattr(exc, f, None) for f in c_fields)])
        for exc in chain(error)
    )
