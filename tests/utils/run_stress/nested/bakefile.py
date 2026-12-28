# a program between run() and the command under test
import json
import sys
import threading

from bake import Bakebook, command


class Book(Bakebook):
    @command()
    def job(self, how: str, cmd: str) -> None:
        argv = json.loads(cmd)
        if how == "captured":
            sys.stdout.buffer.write(self.ctx.run(argv, capture_output=True).stdout_bytes)
            sys.stdout.flush()
        elif how == "thread":
            thread = threading.Thread(target=self.ctx.run, args=(argv,))
            thread.start()
            thread.join()
        else:
            self.ctx.run(argv)


bakebook = Book()
