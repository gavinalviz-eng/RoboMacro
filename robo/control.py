"""Runs the challenge on a thread of its own: start, pause, stop, settings, log. The engine (hivemind/) only ever talks
to the game through this."""
import json
import threading
import time
import traceback

from hivemind import HOME

SETTINGS = HOME / "settings"
FILE = SETTINGS / "robo.json"

DEFAULTS = {
    "settings": {"hiveSlot": 3, "moveSpeed": 28, "beeCount": 35, "keyDelay": 20, "glider": "Glider", "hiveType": "Blue",
                 "moveMethod": "Cannon", "glideStraights": True, "sprinkler": "Supreme", "sprinklerKey": 1,
                 "amuletKeepOld": True, "privateServer": "", "autoReconnect": True, "publicFallback": True,
                 "joinMethod": "Deeplink", "readSpeed": True},
    "rbc": {"passes": 1, "allPasses": False, "freePass": False, "buyPasses": False, "buyPassesMost": 10, "resetIfFaster": False, "endAtRound": True, "stopRound": 9, "gooQuests": True, "gumdropSlot": 0, "hiveCombos": True, "dodge": True, "beeOrder": {},  # {hive colour: your order}, else robo/bees.py
            "upgradeMode": "pick", "upgrades": ["Multithread", "Credit", "Botnet", "Stack Overflow", "Optimize"],
            "cogsForUpgrades": 15,
            "buyDrives": True, "drives": {"White": {"on": True, "max": 0}, "Red": {"on": True, "max": 0},
                                          "Blue": {"on": False, "max": 0}, "Glitched": {"on": False, "max": 0}},
            "drivesOnlyDigital": True, "materials": []},
    "paths": {"gliderAt": 0.66, "noReset": True, "check": True},
    "hotkeys": {"start": "F3", "pause": "F4", "stop": "F5"},
}


def _fill(new, old):
    return {**old, **{k: _fill(v, old[k]) if isinstance(v, dict) and isinstance(old.get(k), dict) else v
                      for k, v in new.items()}}


def load():
    try:
        return _fill(json.loads(FILE.read_text("utf-8")), json.loads(json.dumps(DEFAULTS)))
    except FileNotFoundError:
        pass
    except ValueError:
        FILE.replace(FILE.with_suffix(".bad"))  # damaged: kept beside it, start with the defaults
    return json.loads(json.dumps(DEFAULTS))


def save(cfg):
    SETTINGS.mkdir(parents=True, exist_ok=True)
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    new.replace(FILE)


class Control:
    def __init__(self, cfg, on_log=print, on_status=print, on_where=lambda t: None):
        self.data, self.on_log, self.on_status, self.where = cfg, on_log, on_status, on_where
        self.interrupt = None  # the round's referee: breaks off what is going on once the round is over
        self.big = lambda text: None  # the note on top of the game; "" takes it away
        self.stop_ev, self.run_ev = threading.Event(), threading.Event()
        self.run_ev.set()
        self.paused_total, self.thread = 0.0, None
        self._lock = threading.Lock()
        self.game = None

    # ---- what the engine uses
    def cfg(self, key, default=None):
        cur = self.data
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return default if cur is None else cur

    def set_setting(self, key, value):
        *path, last = key.split(".")
        cur = self.data
        for p in path:
            cur = cur.setdefault(p, {})
        cur[last] = value
        save(self.data)

    def sleep(self, secs):
        from hivemind import win
        from hivemind.game import Stop
        end = time.time() + float(secs)
        while True:
            if self.stop_ev.is_set():
                raise Stop()
            if self.interrupt:
                self.interrupt()
            if not self.run_ev.is_set():  # paused: let go of the keys, press them again afterwards
                was, t = win.release_all(), time.time()
                self.run_ev.wait()
                gone = time.time() - t
                end += gone
                self.paused_total += gone
                if self.stop_ev.is_set():
                    raise Stop()
                self.game.moved = True
                if was:
                    self.game.to_front()
                win.press_again(was)
            left = end - time.time()
            if left <= 0:
                return
            time.sleep(min(left, 0.02))

    def log(self, text, kind="info"):
        self.on_log(text, kind)
        SETTINGS.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS / "log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + f"[{kind}] {text}\n")

    def status(self, text, state=None):
        self.on_status(text)

    # ---- buttons
    @property
    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    def go(self, job, what):
        """Run job(game, self) in the background. False when something is running already."""
        with self._lock:
            if self.busy:
                return False
            self.stop_ev.clear()
            self.run_ev.set()
            self.thread = threading.Thread(target=self._run, args=(job, what), daemon=True)
            self.thread.start()
            return True

    def pause(self):
        if self.busy:
            (self.run_ev.clear if self.run_ev.is_set() else self.run_ev.set)()
            self.on_status("Running" if self.run_ev.is_set() else "Paused: press the key again to go on")

    def stop(self):
        self.stop_ev.set()
        self.run_ev.set()

    def _run(self, job, what):
        from hivemind import win
        from hivemind.game import Game, Stop
        end = "Done"
        try:
            win.keep_awake(True)
            self.game = g = Game(self)
            for n in (3, 2, 1):
                self.status(f"{what} starts in {n}... let go of the mouse")
                self.sleep(1)
            g.focus()
            g.check_layout()
            said = job(g, self)
            end = said if isinstance(said, str) else end
        except Stop:
            end = "Stopped"
        except Exception as e:
            end = f"Stopped: {e or type(e).__name__}"
            self.log(end, "err")
            with open(SETTINGS / "log.txt", "a", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        finally:
            self.big("")
            win.release_all()
            win.keep_awake(False)
            self.status(end)


# ------------------------------------------------------------------ the jobs
def _online(g, ctl, job, most=3):
    """job(), and when Roblox disconnects during it: rejoin, claim a hive and do it again, up to `most` times."""
    from hivemind import reconnect
    from hivemind.game import NoRoblox
    for n in range(most + 1):
        try:
            r = job()
        except NoRoblox:
            r = None
        if r is not None and not reconnect.disconnected(g):
            return r
        if not ctl.cfg("settings.autoReconnect", True) or n == most:
            raise RuntimeError("Roblox disconnected")
        if not reconnect.rejoin(g, ctl) or not reconnect.claim_hive(g, ctl):
            raise RuntimeError("couldn't rejoin and claim a hive")
        g.moved = True


def challenge(g, ctl):
    """Challenge after challenge until the Robo Passes you allowed are used. A lost connection is rejoined, and an
    unfinished challenge is carried on; the passes already used still count."""
    from hivemind import rbc
    from robo import passes, ways
    ways.install()
    stock = passes.Stock(ctl)
    allowed = 10 ** 6 if ctl.cfg("rbc.allPasses", False) else max(0, int(ctl.cfg("rbc.passes", 1) or 0))
    ctl.spent, bad, n = 0, 0, 0
    while True:
        if not stock.fill(g, ctl, allowed - ctl.spent) and n:  # (the first time a challenge from before can still be open)
            ctl.log("No Robo Passes left", "info")
            return r
        before, began, n = ctl.spent, time.time(), n + 1
        r = _online(g, ctl, lambda: rbc.run(g, ctl, min(1, max(0, allowed - ctl.spent))))
        stock.spent(ctl.spent - before)
        ctl.log(f"Challenge {n} took {(time.time() - began) / 60:.0f} minutes", "info")
        # One that went wrong without costing a pass gets another try: a single hiccup mustn't end the night
        bad = 0 if r["ok"] else bad + 1
        if ctl.spent >= allowed or not r["ok"] and (ctl.spent > before or bad >= 2):
            return r


def learn(fields):
    """The job behind "Find the quickest ways": try ways from Robo Bear to these fields and keep the quickest."""
    def job(g, ctl):
        from robo import ways
        ok = ways.learn(g, ctl, fields)
        return ("Stopped: I can't get to Robo Bear. Run the path test in the Setup tab first" if ok is None else
                "All of them have a way now" if ok else "Finished, but some fields still have no way: see the log")
    return job


def teach(field):
    """The job behind "Teach it": record your way from Robo Bear to this field."""
    def job(g, ctl):
        from robo import ways
        ways.install()
        return ways.teach(g, ctl, field)[1]
    return job


def test_passes(g, ctl):
    from robo import passes, ways
    ways.install()
    return passes.test(g, ctl)


def test_ways(g, ctl, goal=10, most=30):
    """Walk to Robo Bear and to the drive shop, over and over, until each got there `goal` times in a row at the first
    try, and report. No Robo Pass and no cogs are used: it never presses E there. When tries miss, the moment the
    glider opens is moved a little and the best one is kept, since it depends on this PC's lag and frame rate."""
    from hivemind import pace, rbc
    pace.check(g, ctl)
    steps, out = (0, 0.03, -0.02, 0.06, 0.09, -0.04), {}
    start = float(ctl.cfg("paths.gliderAt", rbc.GLIDER_AT))
    delays = list(dict.fromkeys(min(0.82, max(0.62, round(start + s, 3))) for s in steps))
    seen = {d: [0, 0] for d in delays}  # delay -> [arrived, tried]
    d = delays[0]
    for what, go in (("Robo Bear", rbc.go_robo), ("Drive Shop", rbc.go_shop)):
        row = best = total = 0
        while row < goal and total < most:
            ctl.data["paths"]["gliderAt"] = d
            ok = go(g, ctl, tries=1, fresh=True)
            total += 1
            seen[d][0] += ok
            seen[d][1] += 1
            row = row + 1 if ok else 0
            best = max(best, row)
            ctl.log(f"Path test \u00b7 {what}: {'arrived' if ok else 'MISSED'} \u00b7 {row} in a row "
                    f"(run {total}, glider at {d:.2f} s)", "ok" if ok else "warn")
            if not ok:  # the most promising timing next; one that wasn't tried yet counts as good
                d = max(delays, key=lambda x: ((seen[x][0] + 1) / (seen[x][1] + 1), -abs(x - start)))
        out[what] = row >= goal
        ctl.log(f"Path test \u00b7 {what}: " + (f"PASSED, {goal} out of {goal} in a row" if out[what] else
                f"FAILED, best was {best} in a row in {total} runs. Pictures of the misses: settings/captures"),
                "ok" if out[what] else "err")
    ctl.set_setting("paths.gliderAt", d)
    return out
