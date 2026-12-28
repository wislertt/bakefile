import threading


# which of stdout (1) and stderr (2) a command may have left in the middle of a line
class OpenLines:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = 0
        self._open: set[int] = set()

    def command_began(self) -> None:
        with self._lock:
            self._running += 1

    def command_ended(self, *left_open: int) -> None:
        with self._lock:
            self._running -= 1
            self._open.update(left_open)

    def may_be_open(self, fd: int) -> bool:
        with self._lock:
            return self._running > 0 or fd in self._open

    def close(self, fd: int) -> None:
        with self._lock:
            self._open.discard(fd)


open_lines = OpenLines()
