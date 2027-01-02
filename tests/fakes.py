"""Lets the Windows-only engine load anywhere, for the tests."""
import sys
import threading
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def install():
    import sys
    if isinstance(getattr(sys.modules.get("hivemind.win"), "events", None), list):
        return sys.modules["hivemind.win"]  # (a second fake Windows would leave the game with the first)
    events = []
    win = types.ModuleType("hivemind.win")
    win.held, win.events = set(), events
    win.SC = {}

    win.moving = None  # (as the real one: the map is told before a walking key changes)

    def down(k):
        if win.moving and k in "wasd" and k not in win.held:
            win.moving()
        win.held.add(k)
        events.append(("down", k))

    def up(k):
        if win.moving and k in "wasd" and k in win.held:
            win.moving()
        win.held.discard(k)
        events.append(("up", k))
    win.key_down, win.key_up = down, up
    win.tap = lambda k, hold=0.05: (down(k), up(k))
    win.release_all = lambda: set()
    win.mouse_button = lambda on: None
    win.keep_awake = win.press_again = lambda *a: None
    win.__getattr__ = lambda name: (lambda *a, **k: None)
    ocr = types.ModuleType("hivemind.ocr")
    ocr.read = lambda *a, **k: []
    from difflib import SequenceMatcher
    ocr.similar = lambda a, b, t=0.8: SequenceMatcher(None, a.lower(), b.lower()).ratio() >= t
    import hivemind
    mss = types.ModuleType("mss")
    sys.modules.setdefault("mss", mss)
    sys.modules["hivemind.win"], sys.modules["hivemind.ocr"] = win, ocr
    hivemind.win, hivemind.ocr = win, ocr
    return win


class Clock:
    """A clock the tests drive: sleeping takes no time, so a five minute round is over in a second."""

    def __init__(self):
        self.t, self.lock = 1_700_000_000.0, threading.Lock()

    def time(self):
        return self.t

    def sleep(self, s):
        import time
        with self.lock:
            if threading.current_thread() is threading.main_thread():
                self.t += max(0.0, s)
        time.sleep(0.0002)

    def strftime(self, *a):
        import time
        return time.strftime(*a)
