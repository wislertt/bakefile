# the command under test, started by its path: DIR NAME KIND SECONDS
import contextlib
import os
import signal
import sys
import time

folder, name, kind, seconds = sys.argv[1:5]


def touch(what: str, text: str) -> None:
    with open(f"{folder}/{name}.{what}.new", "w") as file:
        file.write(text)
    os.rename(f"{folder}/{name}.{what}.new", f"{folder}/{name}.{what}")


def put(data: bytes, to: int = 1) -> None:
    while data:
        data = data[os.write(to, data) :]


def turn_echo_off() -> None:
    import termios

    with contextlib.suppress(termios.error):
        settings = termios.tcgetattr(0)
        settings[3] &= ~(termios.ECHO | termios.ICANON)
        termios.tcsetattr(0, termios.TCSANOW, settings)


ignores = {"no-sigint": [signal.SIGINT], "no-signal": [signal.SIGINT, signal.SIGTERM]}
signal.signal(signal.SIGINT, signal.SIG_DFL)
for number in ignores.get(kind, []):
    signal.signal(number, signal.SIG_IGN)
touch("started", str(os.getpid()))
if kind == "raw":
    turn_echo_off()
lines = {"flood": 5000, "endless": sys.maxsize}.get(kind, 0)
for _ in range(lines):
    put(b"a" * 70 + b"\n")
if lines:
    time.sleep(float(seconds))
    os._exit(0)
with open(f"{folder}/payload", "rb") as file:
    payload = file.read()
# in the middle of a character
half = payload.index("€".encode()) + 1
put(payload[:half])
time.sleep(0.002)
put(payload[half:])
put(f"E:{name}\n".encode(), to=2)
touch("wrote", str(time.monotonic()))
if kind == "helper" and os.fork() == 0:
    time.sleep(40)
    os._exit(0)
time.sleep(float(seconds))
touch("over", "")
os._exit(0)
