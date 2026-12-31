"""Where the time goes. Each second counts once, for the innermost thing going on."""
import time
from contextlib import contextmanager


class Ledger:
    def __init__(self):
        self.secs, self.stack, self.t, self.began = {}, [], time.time(), time.time()

    def _tick(self):
        now = time.time()
        what = self.stack[-1] if self.stack else "other"
        self.secs[what] = self.secs.get(what, 0.0) + now - self.t
        self.t = now

    @contextmanager
    def __call__(self, what):
        self._tick()
        self.stack.append(what)
        try:
            yield
        finally:
            self._tick()
            self.stack.pop()

    def text(self):
        self._tick()
        clock = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
        parts = sorted(((s, w) for w, s in self.secs.items() if s >= 1), reverse=True)
        return clock(self.t - self.began) + " = " + ", ".join(f"{w} {clock(s)}" for s, w in parts)


@contextmanager
def spent(g, what):
    """Count this on the game's ledger, when it has one."""
    book = g.__dict__.get("ledger")
    if book is None:
        yield
    else:
        with book(what):
            yield
