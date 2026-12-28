# started by its path: leads a terminal's session and outlives the program it starts, as a shell
import fcntl
import os
import signal
import subprocess
import sys
import termios


def _as_the_foreground_job() -> None:
    os.setpgid(0, 0)
    os.tcsetpgrp(0, os.getpid())
    for number in (signal.SIGINT, signal.SIGTTOU, signal.SIGTERM):
        signal.signal(number, signal.SIG_DFL)


fcntl.ioctl(0, termios.TIOCSCTTY, 0)
signal.signal(signal.SIGINT, signal.SIG_IGN)
signal.signal(signal.SIGTTOU, signal.SIG_IGN)
tell = int(sys.argv[1])
program = subprocess.Popen(sys.argv[2:], preexec_fn=_as_the_foreground_job)
os.write(tell, f"{program.pid}\n".encode())
os.write(tell, f"{program.wait()}\n".encode())
signal.pause()
