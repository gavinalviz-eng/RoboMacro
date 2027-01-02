"""Robo Macro's window."""
import os
import queue
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from . import bees, control, plan, ways

FIELDS = ("Pine Tree", "Rose", "Cactus", "Pumpkin", "Strawberry", "Spider", "Bamboo", "Pineapple", "Stump", "Mountain Top",
          "Mushroom", "Sunflower", "Dandelion", "Blue Flower", "Clover", "Pepper")

BG, CARD, FG, DIM, ACC, FIELD = "#15181d", "#1e2229", "#e8eaed", "#9aa3ad", "#4dd650", "#2a2f38"
KIND = {"ok": "#6fe073", "warn": "#ffc65c", "err": "#ff7b72", "info": "#c5cbd3"}
NO_SLOT = "Pick a slot"


class App:
    def __init__(self, root):
        self.root, self.q = root, queue.Queue()
        self.cfg = control.load()
        self.ctl = control.Control(self.cfg, lambda t, k="info": self.q.put(("log", t, k)),
                                   lambda t: self.q.put(("status", t, "")), lambda t: self.q.put(("where", t, "")))
        self.ctl.big = lambda t: self.q.put(("big", t, ""))
        self.strip = None
        root.title("Robo Macro")
        root.configure(bg=BG)
        root.geometry("860x680")
        root.minsize(860, 640)
        self._style()
        self.status = tk.StringVar(value="Ready")
        self._loading = False
        self._bound = {}

        bar = ttk.Frame(root, padding=(14, 12))
        bar.pack(fill="x")
        self.keys = self.cfg["hotkeys"]
        ttk.Button(bar, text=f"Start ({self.keys['start']})", style="Go.TButton", command=self.start).pack(side="left")
        ttk.Button(bar, text=f"Pause ({self.keys['pause']})", command=self.ctl.pause).pack(side="left", padx=8)
        ttk.Button(bar, text=f"Stop ({self.keys['stop']})", command=self.ctl.stop).pack(side="left")
        ttk.Label(bar, textvariable=self.status, style="Status.TLabel", wraplength=360).pack(side="left", padx=16)

        self.where = tk.StringVar(value="Position check: waiting for the macro to start")
        ttk.Label(root, textvariable=self.where, style="Status.TLabel").pack(anchor="w", padx=16, pady=(0, 8))

        tabs = self.tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        for name, build in (("Challenge", self.t_run), ("Bee priority", self.t_bees), ("Upgrades", self.t_upgrades), ("Materials", self.t_materials),
                            ("Buy drives", self.t_drives), ("Robo Passes", self.t_passes), ("Setup and path test", self.t_setup),
                            ("Travel", self.t_travel)):
            f = ttk.Frame(tabs, padding=16, style="Card.TFrame")
            tabs.add(f, text=name)
            build(f)
        self.hotkeys()
        root.after(100, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.close)

    # ---------------------------------------------------------------- looks and helpers
    def _style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        font = ("Segoe UI", 10)
        s.configure(".", background=BG, foreground=FG, font=font, fieldbackground=FIELD, bordercolor="#343a45",
                    lightcolor=CARD, darkcolor=CARD, troughcolor=CARD, arrowcolor=FG, insertcolor=FG)
        s.configure("Card.TFrame", background=CARD)
        for w in ("TLabel", "TCheckbutton", "TRadiobutton"):
            s.configure(f"Card.{w}", background=CARD)
            s.map(f"Card.{w}", background=[("active", CARD)], foreground=[("disabled", DIM)])
        for w in ("TCheckbutton", "TRadiobutton"):
            s.configure(f"Card.{w}", indicatorbackground=FIELD, indicatorforeground=ACC, indicatorsize=13)
            s.map(f"Card.{w}", indicatorbackground=[("selected", FIELD)], indicatorforeground=[("selected", ACC)])
        s.configure("Dim.TLabel", background=CARD, foreground=DIM)
        s.configure("Head.TLabel", background=CARD, font=("Segoe UI Semibold", 12))
        s.configure("Status.TLabel", foreground=DIM)
        s.configure("TButton", background=FIELD, padding=(12, 6), borderwidth=0)
        s.map("TButton", background=[("active", "#363d49")])
        s.configure("Go.TButton", background=ACC, foreground="#0c150c", font=("Segoe UI Semibold", 10))
        s.map("Go.TButton", background=[("active", "#6fe073")])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=BG, foreground=DIM, padding=(12, 7), borderwidth=0)
        s.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", FG)])
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
        s.configure("Vertical.TScrollbar", background=FIELD, bordercolor=CARD, relief="flat")
        s.map("Vertical.TScrollbar", background=[("disabled", CARD), ("active", "#363d49")])
        s.map("TNotebook.Tab", bordercolor=[("selected", "#343a45")], lightcolor=[("selected", CARD)])
        s.configure("Treeview", background=FIELD, fieldbackground=FIELD, rowheight=26, borderwidth=0)
        s.configure("Treeview.Heading", background=CARD, foreground=DIM, borderwidth=0)
        s.map("Treeview", background=[("selected", "#3b5a3d")])
        for opt, v in (("background", FIELD), ("foreground", FG), ("selectBackground", "#3b5a3d"), ("font", font)):
            self.root.option_add(f"*TCombobox*Listbox.{opt}", v)

    def head(self, f, text, note=None):
        ttk.Label(f, text=text, style="Head.TLabel").pack(anchor="w")
        if note:
            ttk.Label(f, text=note, style="Dim.TLabel", wraplength=780, justify="left").pack(anchor="w", pady=(2, 10))

    def bind(self, var, path, cast=lambda v: v):
        """Keep a widget's variable and a setting the same; saved on every valid change."""
        if path in self._bound:  # the same setting on a second tab: one variable for both, so they always show the same
            return self._bound[path]
        d = self.cfg
        *way, last = path.split(".")
        for p in way:
            d = d[p]
        var.set(d[last])

        def changed(*_):
            try:
                d[last] = cast(var.get())
            except (ValueError, tk.TclError):
                return  # half typed
            control.save(self.cfg)
        var.trace_add("write", changed)
        self._bound[path] = var
        return var

    def number(self, f, label, path, lo, hi, step=1, cast=int, note=""):
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=label, style="Card.TLabel", width=34).pack(side="left")
        v = self.bind(tk.StringVar(), path, lambda t: min(hi, max(lo, cast(t))))
        ttk.Spinbox(row, from_=lo, to=hi, increment=step, textvariable=v, width=8).pack(side="left")
        if note:
            ttk.Label(row, text=note, style="Dim.TLabel", wraplength=310, justify="left").pack(side="left", padx=10)

    def check(self, f, label, path):
        ttk.Checkbutton(f, text=label, style="Card.TCheckbutton", variable=self.bind(tk.BooleanVar(), path)
                        ).pack(anchor="w", pady=3)

    def choice(self, f, label, path, values):
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=label, style="Card.TLabel", width=34).pack(side="left")
        ttk.Combobox(row, values=values, state="readonly", width=16, textvariable=self.bind(tk.StringVar(), path)
                     ).pack(side="left")

    # ---------------------------------------------------------------- tabs
    def t_run(self, f):
        self.head(f, "Robo Bear Challenge")
        self.number(f, "Robo Passes it may use", "rbc.passes", 0, 50, note="0 = only finish a challenge that is already open")
        self.check(f, "Use every Robo Pass I have, one challenge after the other", "rbc.allPasses")
        self.check(f, "End the challenge at a certain round (off = keep going until a round is lost)", "rbc.endAtRound")
        self.number(f, "End after finishing round", "rbc.stopRound", 1, 99, note="Then it quits and claims the rewards")
        self.check(f, "Also reset between rounds when that is quicker than walking", "rbc.resetIfFaster")
        self.check(f, "Take goo quests (uses Gumdrops on them)", "rbc.gooQuests")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="Hotbar slot of your Gumdrops", style="Card.TLabel", width=34).pack(side="left")
        v = self.bind(tk.StringVar(), "rbc.gumdropSlot", lambda t: int(t) if t.isdigit() else 0)
        if v.get() == "0":
            v.set(NO_SLOT)
        ttk.Combobox(row, values=(NO_SLOT, *"1234567"), state="readonly", width=10, textvariable=v).pack(side="left")
        ttk.Label(row, text="Needed for goo quests. It presses that key, so no opening the inventory", style="Dim.TLabel", wraplength=310,
                  justify="left").pack(side="left", padx=10)
        self.check(f, "Prioritize bees that are in hive combos", "rbc.hiveCombos")
        self.check(f, "Dodge Mechsquito shots and Cogmowers", "rbc.dodge")
        ttk.Label(f, text="Log", style="Head.TLabel").pack(anchor="w", pady=(12, 4))
        self.logbox = tk.Text(f, bg=FIELD, fg=FG, relief="flat", height=10, wrap="word", state="disabled", highlightthickness=0,
                              font=("Segoe UI", 9), padx=10, pady=8)
        self.logbox.pack(fill="both", expand=True)
        for k, c in KIND.items():
            self.logbox.tag_configure(k, foreground=c)

    def t_bees(self, f):
        self.head(f, "Which bee it takes first", "Each time Robo Bear offers bees, it takes the one that is highest in this list. "
                  "With hive combos on (Challenge tab), a bee that belongs to a combo can go before a higher one.")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="Order for a", style="Card.TLabel").pack(side="left")
        hive = self.bee_hive = tk.StringVar(value=self.cfg["settings"].get("hiveType", "Blue"))
        pick = ttk.Combobox(row, values=("Blue", "Red", "White"), state="readonly", width=8, textvariable=hive)
        pick.pack(side="left", padx=8)
        ttk.Label(row, text="hive", style="Card.TLabel").pack(side="left")
        note = tk.StringVar()
        ttk.Label(row, textvariable=note, style="Dim.TLabel").pack(side="left", padx=14)
        box = ttk.Frame(f, style="Card.TFrame")
        box.pack(fill="both", expand=True, pady=4)
        t = self.bee_list = ttk.Treeview(box, show="tree", selectmode="extended", height=14)
        sb = ttk.Scrollbar(box, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        side = ttk.Frame(box, style="Card.TFrame")
        side.pack(side="left", padx=12, anchor="n")

        def show(select=()):
            y, now = t.yview()[0], bees.order(self.cfg["rbc"]["beeOrder"], hive.get())
            t.delete(*t.get_children())
            for i, b in enumerate(now, 1):
                t.insert("", "end", iid=b, text=f"{i}.  {b} Bee")
            t.selection_set(select)
            t.yview_moveto(y)
            if select:
                t.see(select[0])
            used = self.cfg["settings"].get("hiveType", "Blue")
            note.set(("Your own order" if self.cfg["rbc"]["beeOrder"].get(hive.get()) else "Recommended order")
                     + (", in use now" if used == hive.get() else f" (your hive is set to {used} in Setup)"))

        def move(to):
            """to(place, how many are selected, how long the list is) -> where the first of them goes."""
            now, sel = bees.order(self.cfg["rbc"]["beeOrder"], hive.get()), t.selection()
            if not sel:
                return
            sel = [b for b in now if b in sel]
            rest = [b for b in now if b not in sel]
            at = max(0, min(len(rest), to(now.index(sel[0]), len(rest))))
            self.cfg["rbc"]["beeOrder"][hive.get()] = rest[:at] + sel + rest[at:]
            control.save(self.cfg)
            show(sel)

        def recommended():
            self.cfg["rbc"]["beeOrder"].pop(hive.get(), None)
            control.save(self.cfg)
            show()
        for text, c in (("To the top", lambda: move(lambda i, n: 0)), ("Move up", lambda: move(lambda i, n: i - 1)),
                        ("Move down", lambda: move(lambda i, n: i + 1)), ("To the bottom", lambda: move(lambda i, n: n)),
                        ("Recommended order", recommended)):
            ttk.Button(side, text=text, command=c).pack(fill="x", pady=4)
        pick.bind("<<ComboboxSelected>>", lambda _: show())
        f.bind("<Map>", lambda _: show(t.selection()))  # (the hive colour can be changed in Setup)
        show()

    def t_upgrades(self, f):
        self.head(f, "Which upgrades it buys")
        mode = self.bind(tk.StringVar(), "rbc.upgradeMode")
        for v, t in (("none", "Don't buy upgrades"), ("pick", "Only the ones in my list, top one first"),
                     ("auto", "Let the macro decide")):
            ttk.Radiobutton(f, text=t, value=v, variable=mode, style="Card.TRadiobutton").pack(anchor="w")
        box = ttk.Frame(f, style="Card.TFrame")
        box.pack(fill="both", expand=True, pady=10)
        left, mid, right = (ttk.Frame(box, style="Card.TFrame") for _ in range(3))
        left.pack(side="left", fill="both", expand=True)
        mid.pack(side="left", padx=12)
        right.pack(side="left", fill="both", expand=True)

        def tree(parent, title):
            ttk.Label(parent, text=title, style="Dim.TLabel").pack(anchor="w", pady=(0, 4))
            t = ttk.Treeview(parent, show="tree", selectmode="extended", height=9)
            sb = ttk.Scrollbar(parent, command=t.yview)
            t.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            t.pack(side="left", fill="both", expand=True)
            return t
        have, mine = tree(left, "All upgrades"), tree(right, "My list")
        self.mine = mine

        def show(select=()):
            chosen = self.cfg["rbc"]["upgrades"]
            y = have.yview()[0]
            have.delete(*have.get_children())
            mine.delete(*mine.get_children())
            for group, names in plan.UPGRADES.items():
                have.insert("", "end", iid="#" + group, text=group, open=True)
                for n in names:
                    if n not in chosen:
                        have.insert("#" + group, "end", iid=n, text=n)
            for n in chosen:
                mine.insert("", "end", iid=n, text=n)
            mine.selection_set([s for s in select if s in chosen])
            have.yview_moveto(y)
            control.save(self.cfg)

        def add(*_):
            new = [n for n in have.selection() if not n.startswith("#")]
            self.cfg["rbc"]["upgrades"] += new
            show(new)

        def remove(*_):
            gone = set(mine.selection())
            self.cfg["rbc"]["upgrades"] = [n for n in self.cfg["rbc"]["upgrades"] if n not in gone]
            show()

        def move(by):
            sel, lst = mine.selection(), self.cfg["rbc"]["upgrades"]
            idx = sorted((lst.index(n) for n in sel), reverse=by > 0)
            if idx and all(0 <= i + by < len(lst) for i in idx):
                for i in idx:
                    lst[i], lst[i + by] = lst[i + by], lst[i]
            show(sel)
        for t, c in (("Add", add), ("Remove", remove), ("Move up", lambda: move(-1)), ("Move down", lambda: move(1))):
            ttk.Button(mid, text=t, command=c).pack(fill="x", pady=4)
        have.bind("<Double-1>", add)
        mine.bind("<Double-1>", remove)
        show()
        self.number(f, "Cogs to keep for upgrades", "rbc.cogsForUpgrades", 0, 500,
                    note="Held back when it buys drives, until the last round")

    def t_materials(self, f):
        self.head(f, "Materials to use each round",
                  "Pick an item or type any item's name as the Inventory shows it. Rounds: all, 5, 1-4, 7, 9+. "
                  "Again after 0 seconds means once per round.")
        self.check(f, "Only use drives if I have Digital Bee in the challenge", "rbc.drivesOnlyDigital")
        cols = (("item", "Item", 230), ("rounds", "Rounds", 110), ("amount", "Amount", 80), ("every", "Again after (s)", 110))
        t = ttk.Treeview(f, columns=[c[0] for c in cols], show="headings", height=8)
        for c, title, w in cols:
            t.heading(c, text=title, anchor="w")
            t.column(c, width=w, anchor="w")
        t.pack(fill="both", expand=True, pady=8)
        self.mats = t
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=4)
        v = {"item": tk.StringVar(), "rounds": tk.StringVar(value="all"), "amount": tk.StringVar(value="1"),
             "every": tk.StringVar(value="0")}
        self.mat_vars = v
        for key, label, w in (("item", "Item", 22), ("rounds", "Rounds", 9), ("amount", "Amount", 6), ("every", "Again after", 6)):
            cell = ttk.Frame(row, style="Card.TFrame")
            cell.pack(side="left", padx=(0, 10))
            ttk.Label(cell, text=label, style="Dim.TLabel").pack(anchor="w")
            if key == "item":
                ttk.Combobox(cell, values=plan.MATERIALS, textvariable=v[key], width=w).pack()
            else:
                ttk.Entry(cell, textvariable=v[key], width=w).pack(ipady=2)

        def show():
            t.delete(*t.get_children())
            for i, m in enumerate(self.cfg["rbc"]["materials"]):
                t.insert("", "end", iid=str(i), values=[m[c[0]] for c in cols])
            control.save(self.cfg)

        def add():
            m = {k: x.get().strip() for k, x in v.items()}
            m = {"item": m["item"], "rounds": m["rounds"] or "all", "amount": m["amount"] or "1", "every": m["every"] or "0"}
            wrong = plan.check_material(m)
            if wrong:
                return messagebox.showwarning("Robo Macro", wrong, parent=self.root)
            self.cfg["rbc"]["materials"].append({**m, "amount": int(m["amount"]), "every": int(m["every"])})
            show()

        def remove():
            gone = {int(i) for i in t.selection()}
            self.cfg["rbc"]["materials"] = [m for i, m in enumerate(self.cfg["rbc"]["materials"]) if i not in gone]
            show()
        self.add_material = add
        ttk.Button(row, text="Add", command=add).pack(side="left", anchor="s")
        ttk.Button(row, text="Remove", command=remove).pack(side="left", anchor="s", padx=8)
        show()

    def t_drives(self, f):
        self.head(f, "Drives to buy with your cogs",
                  "Bought at the drive shop above Robo Bear between rounds. It takes turns between the ones you tick.")
        self.check(f, "Go to the drive shop and buy drives", "rbc.buyDrives")
        for c in plan.COLOURS:
            row = ttk.Frame(f, style="Card.TFrame")
            row.pack(fill="x", pady=4)
            ttk.Checkbutton(row, text=f"{c} Drive", width=16, style="Card.TCheckbutton",
                            variable=self.bind(tk.BooleanVar(), f"rbc.drives.{c}.on")).pack(side="left")
            ttk.Label(row, text="Most per challenge", style="Dim.TLabel").pack(side="left", padx=(10, 6))
            ttk.Spinbox(row, from_=0, to=99, width=5, textvariable=self.bind(
                tk.StringVar(), f"rbc.drives.{c}.max", lambda t: max(0, int(t)))).pack(side="left")
            ttk.Label(row, text=f"{plan.DRIVE_COST[c]} cogs" + (" + 5 of each other drive" if c == "Glitched" else ""),
                      style="Dim.TLabel").pack(side="left", padx=12)
        ttk.Label(f, text="0 = no limit. Every drive also costs honey, and that price goes up with each one you buy.",
                  style="Dim.TLabel").pack(anchor="w", pady=8)

    def t_passes(self, f):
        self.head(f, "Get more Robo Passes", "When you run out, it goes to the dispensers behind the 30 Bee Gate, gets new ones and goes on.")
        self.check(f, "Buy Robo Passes with tickets (50 tickets each)", "rbc.buyPasses")
        self.number(f, "Most to buy each time you press Start", "rbc.buyPassesMost", 0, 200, note="0 = no limit. You can hold 10 at a time")
        self.check(f, "Also take the free Robo Pass every 22 hours", "rbc.freePass")
        ttk.Frame(f, style="Card.TFrame", height=10).pack()
        self.head(f, "How many to use")
        self.number(f, "Robo Passes it may use", "rbc.passes", 0, 50, note="The same number as on the Challenge tab")
        self.check(f, "Use every Robo Pass I have, one challenge after the other", "rbc.allPasses")
        ttk.Frame(f, style="Card.TFrame", height=10).pack()
        self.head(f, "Path test", "Goes to both dispensers until it worked 10 times in a row. It never presses E there, so it costs "
                  "no tickets. You need 30 bees to get through the gate.")
        ttk.Button(f, text="Test the Robo Pass path", command=self.test_passes).pack(anchor="w")

    def t_setup(self, f):
        self.head(f, "Setup")
        self.number(f, "Hive slot", "settings.hiveSlot", 1, 6, note="1 is next to the red cannon")
        self.number(f, "Movespeed without buffs", "settings.moveSpeed", 16, 60, 0.1, float,
                    note="In the game: Settings menu, Movespeed. Wrong = missed paths")
        self.check(f, "Read my movespeed from the game before each round", "settings.readSpeed")
        self.number(f, "How many bees you have", "settings.beeCount", 1, 50)
        self.choice(f, "Hive colour", "settings.hiveType", ("Blue", "Red", "White"))
        self.choice(f, "Glider", "settings.glider", ("Glider", "Parachute"))
        self.choice(f, "Sprinkler", "settings.sprinkler", ("Supreme", "Diamond", "Golden", "Silver", "Basic", "None"))
        self.number(f, "Hotbar slot of your sprinkler", "settings.sprinklerKey", 1, 7, note="The number key you press for it")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=3)
        ttk.Label(row, text="Private server link (for rejoining)", style="Card.TLabel", width=34).pack(side="left")
        ttk.Entry(row, textvariable=self.bind(tk.StringVar(), "settings.privateServer"), width=44).pack(side="left", ipady=2)
        self.check(f, "Rejoin when Roblox disconnects", "settings.autoReconnect")
        ttk.Frame(f, style="Card.TFrame", height=10).pack()
        self.head(f, "Path test", "Walks to Robo Bear, then to the drive shop, until each one worked 10 times in a row. It "
                  "tunes the glider timing for your PC and uses no Robo Pass or cogs. Run this before your first challenge.")
        ttk.Button(f, text="Run path test", command=self.test).pack(anchor="w")

    def t_travel(self, f):
        self.head(f, "Getting around")
        self.check(f, "Go straight from place to place instead of resetting", "paths.noReset")
        self.check(f, "Check the position all the time (sprinkler, quest progress, and a look from above)", "paths.check")
        ttk.Label(f, text="It then resets only when it has to: there is no known way on foot (like from Robo Bear until it learned one), it "
                  "isn't sure where it is, a second drive of the same colour is due, or the round is running out of time.", style="Dim.TLabel", wraplength=780,
                  justify="left").pack(anchor="w", pady=(2, 14))
        self.head(f, "Test going from field to field", "Goes to every field once without gathering, straight from one to the next, "
                  "and writes in the log which ways work on your PC. Takes about 10 minutes and uses no Robo Pass.")
        ttk.Button(f, text="Test field to field", command=self.test_fields).pack(anchor="w", pady=(0, 14))
        self.head(f, "Let it find the quickest ways by itself", "From Robo Bear it tries flying and walking to each field, checks from "
                  "above that it got there, times it, and keeps the quickest way that works twice. This can take a "
                  "few hours, and uses no Robo Pass. You can stop it: next time it goes on where it was.")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(0, 14))
        ttk.Button(row, text="Find ways to all fields", command=lambda: self.learn(FIELDS)).pack(side="left")
        ttk.Button(row, text="Only to the field below", command=lambda: self.learn((self.teach_field.get(),))).pack(side="left", padx=8)
        self.head(f, "Or show it a way yourself", "Pick a field and click Teach it. The macro goes to Robo Bear, then a green note at the top of the screen says it's your turn: go to the field with W A S D and Space, "
                  "turn the camera only with the , and . keys, and stand still in the middle. It checks the field, then "
                  "walks it once by itself. Run the path test first. Teach it without speed buffs.")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.teach_field = tk.StringVar(value="Pine Tree")
        ttk.Combobox(row, values=FIELDS, state="readonly", width=16, textvariable=self.teach_field).pack(side="left")
        ttk.Button(row, text="Teach it", command=self.teach).pack(side="left", padx=8)
        ttk.Button(row, text="Forget it", command=self.forget).pack(side="left")
        self.taught = tk.StringVar()
        ttk.Label(f, textvariable=self.taught, style="Dim.TLabel", wraplength=780).pack(anchor="w", pady=8)
        ttk.Label(f, textvariable=self.status, style="Dim.TLabel", wraplength=780, justify="left").pack(anchor="w", pady=(4, 0))
        self.show_taught()

    def note(self, text):
        """A strip at the top of the screen, over the game. It never takes the keyboard away from Roblox."""
        if not text:
            if self.strip:
                self.strip.withdraw()
            return
        if not self.strip:
            self.strip = t = tk.Toplevel(self.root, bg="#111417")
            t.withdraw()
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            t.attributes("-alpha", 0.92)  # (also makes Windows show it at all once clicks go through it)
            self.strip_big = tk.Label(t, bg="#111417", fg="#4ade5b", font=("Segoe UI", 20, "bold"), padx=24)
            self.strip_big.pack(pady=(10, 0))
            self.strip_small = tk.Label(t, bg="#111417", fg="#ffffff", font=("Segoe UI", 12), padx=24)
            self.strip_small.pack(pady=(2, 10))
            t.update_idletasks()
            try:  # WS_EX_NOACTIVATE and WS_EX_TRANSPARENT: clicks and keys go through it to the game
                import ctypes
                u = ctypes.windll.user32
                h = u.GetParent(t.winfo_id()) or t.winfo_id()
                u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x08000000 | 0x20)
            except (AttributeError, OSError):
                pass
        big, _, small = text.partition("\n")
        self.strip_big.config(text=big)
        self.strip_small.config(text=small)
        self.strip.update_idletasks()
        self.strip.geometry(f"+{(self.strip.winfo_screenwidth() - self.strip.winfo_reqwidth()) // 2}+40")
        if self.strip.state() == "withdrawn":
            self.strip.deiconify()

    # ---------------------------------------------------------------- doing things
    def show_taught(self):
        self.taught.set("Known from Robo Bear: " + (", ".join(f"{k} ({w['secs']:.0f} s)" for k, w in sorted(ways.known().items())) or "none yet"))

    def test_fields(self):
        from robo import ways
        if not self.ctl.go(ways.test_fields, "Testing field to field"):
            self.status.set("Already running")

    def learn(self, fields):
        if not self.ctl.go(control.learn(fields), "Finding the quickest ways"):
            self.status.set("Already running")

    def teach(self):
        if not self.ctl.go(control.teach(self.teach_field.get()), "Teaching a way"):
            self.status.set("Already running")

    def forget(self):
        w = ways.known()
        if w.pop(self.teach_field.get(), None):
            ways.forget(self.teach_field.get())
        self.show_taught()

    def start(self):
        wrong = plan.slot_wrong(self.cfg)
        if wrong:
            self.tabs.select(0)
            self.status.set(wrong)
            return messagebox.showwarning("Robo Macro", wrong, parent=self.root)
        if not self.ctl.go(control.challenge, "The Robo Bear Challenge"):
            self.status.set("Already running")

    def test(self):
        if not self.ctl.go(control.test_ways, "The path test"):
            self.status.set("Already running")

    def test_passes(self):
        if not self.ctl.go(control.test_passes, "The Robo Pass path test"):
            self.status.set("Already running")

    def hotkeys(self):
        if os.name != "nt":
            return
        from hivemind import win
        self.hk = win.Hotkeys(lambda t, k="warn": self.q.put(("log", t, k)))
        self.hk.start()
        self.hk.set({self.keys["start"]: lambda: self.q.put(("start", "", "")), self.keys["pause"]: self.ctl.pause, self.keys["stop"]: self.ctl.stop})

    def pump(self):
        """Log lines and status from the macro's thread: Tk may only be touched from its own."""
        try:
            while True:
                what, text, kind = self.q.get_nowait()
                if what == "status":
                    self.status.set(text)
                    self.show_taught()
                    continue
                if what == "big":
                    self.note(text)
                    continue
                if what == "where":
                    self.where.set("Position check: " + text)
                    continue
                if what == "start":
                    self.start()
                    continue
                self.logbox.configure(state="normal")
                self.logbox.insert("end", text + "\n", kind if kind in KIND else "info")
                if int(self.logbox.index("end-1c").split(".")[0]) > 600:
                    self.logbox.delete("1.0", "100.0")
                self.logbox.configure(state="disabled")
                self.logbox.see("end")
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def close(self):
        self.ctl.stop()
        if self.ctl.thread:
            self.ctl.thread.join(3)
        self.root.destroy()


def main():
    if os.name == "nt":
        from hivemind import ocr  # noqa: F401  sets the DPI mode through win before the window opens
        from hivemind import paddle, win  # noqa: F401
        ocr.MODE = lambda: "Optimized"
        if not paddle.load():
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Robo Macro", "The screen reader didn't start. Extract RoboMacro.zip again into a new folder "
                                 "(or, if you installed Python yourself, delete the .venv folder), then start RoboMacro.bat."
                                 + f"\n\n{paddle._s.get('why')}")
            return
    root = tk.Tk()
    App(root)
    root.mainloop()
