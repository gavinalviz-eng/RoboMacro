"""Going for the bees' tokens while gathering, with a trained YOLO model.

Which tokens count for which hive colour, the reading of the model's boxes and the choice between tokens come from Diamond Bee
Macro 1.1 (diamondbee/tokens.py, detect/detectors.py, engine.py; GPL-3.0). It needs a model that knows Bee Swarm's tokens: any
.onnx file in settings/models, with its kinds' names in it or in a .txt beside it. Without one nothing is chased."""
import ast
import functools
import math
import re
import time

import numpy as np
from PIL import Image

from hivemind import HOME

FOLDER = HOME / "settings" / "models"
DUPED = "Duped token"
MAIN = {
    "Blue": [DUPED, "Smile", "Token Link", "Glitch", "Inflate Balloons", "Inspire", "Baby Love", "Blue Boost", "Focus",
             "Melody", "Haste", "Blue Pulse", "Blue Bomb Sync", "Summon Frog", "Blue Bomb+"],
    "Red": [DUPED, "Last precision target", "Smile", "Precision target", "Token Link", "Target Practice", "Inferno",
            "Flame Fuel", "Inspire", "Baby Love", "Red Boost", "Focus", "Melody", "Haste", "Rage"],
    "White": [DUPED, "Smile", "Token Link", "Glitch", "Precision target", "Inspire", "Baby Love", "Focus", "Melody", "Haste",
              "Rage", "Blue Boost", "Red Boost", "White Boost", "Tabby Love"]}
STAND = {DUPED: 1.5, "Last precision target": 0.6, "Precision target": 0.6}  # seconds to stay on it
ALIAS = {"smiley": "smile", "inflateballoon": "inflateballoons", "dupe": "duped", "duplicate": "duped", "duplicated": "duped"}
CONF, OVERLAP = 0.5, 0.45
CONFIRM = 0.2  # seconds a token has to be in view first
REACH = 1.0    # tiles: that near is on it
LONGEST = 4.0  # seconds for one token


@functools.lru_cache(maxsize=2000)
def key(name):
    """One spelling for "Token Link", "token_link" and "TokenLink"; a duped one is "duped"."""
    plain = re.sub(r"[^a-z0-9+]", "", re.sub(r"[ _]plus\b", "+", name.lower()))
    plain = re.sub(r"(?<=.)tokens?$", "", plain)
    plain = ALIAS.get(plain, plain)
    return "duped" if re.match(r"duplicated|duped|dupe", plain) or re.search(r"(duplicated|duped|dupe)$", plain) else plain


def ranks(hive):
    """{key: (points, seconds to stand on it)}, the most important first."""
    names = MAIN.get(hive, MAIN["White"])
    return {key(n): (len(names) - i, STAND.get(n, 0.0)) for i, n in enumerate(names)}


def decode(out, classes, confidence=CONF, overlap=OVERLAP):
    """Raw YOLO output (v5, v8, v10, v11) -> [(x, y, w, h, score, kind)] in the model's pixels, the surest first."""
    a = np.asarray(out, np.float32)
    a = a[0] if a.ndim == 3 else a
    if a.ndim != 2 or max(a.shape) < 5 and a.size:
        raise ValueError("this model's output isn't a YOLO layout")
    if not a.size:
        return []
    if a.shape[1] == 6 and (a.shape[0] <= 1000 and classes != 1 or a.shape[0] <= 300):  # finished boxes: corners, score, kind
        return [((r[0] + r[2]) / 2, (r[1] + r[3]) / 2, r[2] - r[0], r[3] - r[1], r[4], int(r[5]))
                for r in a[a[:, 4] >= confidence].tolist()]
    if a.shape[0] < a.shape[1]:
        a = a.T
        scores = a[:, 4:]
    else:
        scores = a[:, 4:] if classes and a.shape[1] == 4 + classes else a[:, 4:5] * a[:, 5:]
    kind = scores.argmax(1)
    best = scores[np.arange(len(a)), kind]
    keep = best >= confidence
    a, kind, best = a[keep, :4], kind[keep], best[keep]
    order = np.argsort(-best)[:300]
    a, kind, best = a[order], kind[order], best[order]
    lo, hi, area = a[:, :2] - a[:, 2:] / 2, a[:, :2] + a[:, 2:] / 2, a[:, 2] * a[:, 3]
    found, left = [], np.arange(len(a))
    while len(left):
        i, left = left[0], left[1:]
        found.append((*a[i].tolist(), float(best[i]), int(kind[i])))
        side = np.clip(np.minimum(hi[i], hi[left]) - np.maximum(lo[i], lo[left]), 0, None)
        both = side[:, 0] * side[:, 1]
        left = left[~((both / (area[i] + area[left] - both + 1e-9) > overlap) & (kind[left] == kind[i]))]
    return found


class Model:
    def __init__(self, session, path):
        self.s, inp = session, session.get_inputs()[0]
        if len(inp.shape) != 4:
            raise ValueError("it doesn't take pictures")
        self.input, self.half = inp.name, "float16" in inp.type
        self.ih, self.iw = (n if isinstance(n, int) and n > 0 else 640 for n in inp.shape[2:])
        try:
            names = ast.literal_eval(session.get_modelmeta().custom_metadata_map.get("names", ""))
            self.names = [str(names[k]) for k in sorted(names)] if isinstance(names, dict) else [str(n) for n in names]
        except (ValueError, SyntaxError, TypeError):
            try:
                self.names = [x.strip() for x in path.with_suffix(".txt").read_text(encoding="utf-8").splitlines() if x.strip()]
            except OSError:
                self.names = []
        if not self.names:
            raise ValueError("it doesn't say which kinds it knows (put their names in a .txt beside it)")

    def __call__(self, img):
        """[(name, x, y)]: the boxes' middles on the screen."""
        from .tokens import GPU
        h, w = img.shape[:2]
        k = min(self.iw / w, self.ih / h)
        fw, fh = max(1, int(w * k)), max(1, int(h * k))
        left, top = (self.iw - fw) // 2, (self.ih - fh) // 2
        page = np.full((self.ih, self.iw, 3), 114, np.uint8)
        page[top:top + fh, left:left + fw] = np.asarray(Image.fromarray(np.ascontiguousarray(img[..., :3]).astype("uint8")).resize((fw, fh), Image.BILINEAR))
        batch = (page.transpose(2, 0, 1)[None] / 255).astype(np.float16 if self.half else np.float32)
        with GPU:
            out = self.s.run(None, {self.input: batch})[0]
        return [(self.names[c], (x - left) / k, (y - top) / k) for x, y, _, _, _, c in decode(out, len(self.names)) if c < len(self.names)]


_model = []


def load(log):
    """The model in settings/models, or None. Looked for once."""
    if not _model:
        _model.append(None)
        try:
            files = sorted(FOLDER.glob("*.onnx"), key=lambda p: p.stat().st_mtime)
        except OSError:
            files = []
        if files:
            try:
                import onnxruntime as ort
                have = ort.get_available_providers()
                opts = ort.SessionOptions()
                opts.log_severity_level, opts.enable_mem_pattern = 3, False
                _model[0] = Model(ort.InferenceSession(str(files[-1]), opts, providers=[p for p in (
                    "DmlExecutionProvider", "CPUExecutionProvider") if p in have]), files[-1])
                log(f"Tokens: using {files[-1].name}", "ok")
            except Exception as e:
                log(f"Tokens: {files[-1].name} can't be used ({str(e)[:150]})", "warn")
    return _model[0]


class Seeker:
    """The tokens seen lately, on a grid of tiles, and the one to go for."""

    def __init__(self, hive, room=(6.0, 6.0)):
        self.ranks, self.room = ranks(hive), room
        self.known, self.skip, self.got = [], [], 0  # known: [kind, x, y, first seen, last seen]

    def look(self, found, me, w, h, now=None, down=None):
        """found = the model's [(name, x, y)] of a picture taken at `me`."""
        from .mechs import flat
        down, now = down or flat, now or time.time()
        for name, sx, sy in found:
            kind, p = key(name), down(sx, sy, w, h)
            if kind not in self.ranks or p is None:
                continue
            x, y = p[0] + me[0], p[1] + me[1]
            old = min((k for k in self.known if k[0] == kind), key=lambda k: math.dist(k[1:3], (x, y)), default=None)
            if old and math.dist(old[1:3], (x, y)) < 1.5:
                old[1], old[2], old[4] = x, y, now
            else:
                self.known.append([kind, x, y, now, now])
        self.known = [k for k in self.known if now - k[4] < 0.6]
        self.skip = [s for s in self.skip if s[2] > now]

    def best(self, me, pos, now=None):
        """(points, x, y, seconds to stand, kind) of the token to go for, or None. pos = your tiles from the field's middle."""
        now, out = now or time.time(), []
        for kind, x, y, first, last in self.known:
            at = (pos[0] + x - me[0], pos[1] + y - me[1])
            if last - first < CONFIRM or now - last > 0.6 or abs(at[0]) > self.room[0] or abs(at[1]) > self.room[1] \
                    or any(math.dist((x, y), s[:2]) < 1 for s in self.skip):
                continue
            points, stay = self.ranks[kind]
            out.append((points * 1000 - math.dist((x, y), me), x, y, stay, kind))  # the order decides, then the nearest
        return max(out, default=None)

    def taken(self, x, y, got, now=None):
        """Not back to the same spot for 5 s."""
        self.got += got
        self.skip.append((x, y, (now or time.time()) + 5))
