"""Animation curves (Hermite, Maya-compatible tangents; weighted curves are cubic Beziers with tangent lengths)."""
import bisect
import math
import numpy as np

TANGENTS = ("auto", "spline", "clamped", "linear", "flat", "step", "fixed")


CYCLES = ("cycle", "cycleRelative", "oscillate")    # Maya infinity types that repeat the curve


class Key:
    __slots__ = ("t", "v", "itype", "otype", "islope", "oslope", "broken", "iw", "ow", "tick")

    def __init__(self, t, v, itype="auto", otype="auto", islope=0.0, oslope=0.0, broken=False, iw=None, ow=None,
                 tick=None):
        self.t = float(t); self.v = float(v)
        self.itype = itype; self.otype = otype
        self.islope = float(islope); self.oslope = float(oslope)
        self.broken = bool(broken)       # Maya "break tangents": in / out move independently
        self.iw = iw; self.ow = ow       # weighted curves: tangent length in frames (None: a third of the gap)
        self.tick = tick                 # colour on the time slider: None (red), "green" (Maya breakdown), "yellow" (special)

    def to_list(self):
        r = [self.t, self.v, self.itype, self.otype, self.islope, self.oslope]
        if self.broken or self.iw is not None or self.ow is not None:
            r.append(self.broken)
        if self.iw is not None or self.ow is not None:
            r += [self.iw, self.ow]
        if self.tick:
            r += [self.broken, None, None][len(r) - 6:]
            r.append(self.tick)
        return r

    @classmethod
    def from_list(cls, d):
        return cls(*d)


class AnimCurve:
    weighted = False             # Maya Curves > Weighted Tangents: handle length shapes the curve

    def __init__(self, keys=None, pre="constant", post="constant"):
        self.keys = sorted(keys or [], key=lambda k: k.t)
        self.pre = pre; self.post = post
        self._times = [k.t for k in self.keys]
        self.recompute()

    # ---------------------------------------------------------------- editing
    rev = 0                    # bumped on every edit: tells the scene cache which rigs changed

    def _sync(self):
        self.rev += 1
        self.keys.sort(key=lambda k: k.t)
        self._times = [k.t for k in self.keys]

    def set_key(self, t, v, tangent=None):
        t = float(t)
        i = bisect.bisect_left(self._times, t - 1e-6)
        if i < len(self.keys) and abs(self.keys[i].t - t) < 1e-6:
            self.keys[i].v = float(v)
            if tangent:
                self.keys[i].itype = self.keys[i].otype = tangent
        else:
            tg = tangent or "auto"
            self.keys.insert(i, Key(t, v, tg, tg))
            self._times.insert(i, t)
        self.recompute()

    def remove_key(self, t):
        for i, k in enumerate(self.keys):
            if abs(k.t - t) < 1e-6:
                del self.keys[i]
                break
        self._sync(); self.recompute()

    def key_at(self, t):
        for k in self.keys:
            if abs(k.t - t) < 1e-6:
                return k
        return None

    def recompute(self):
        """Compute slopes for keys whose tangents are not fixed (Maya-like)."""
        self.rev += 1
        ks = self.keys
        n = len(ks)
        for i, k in enumerate(ks):
            for side in ("i", "o"):
                typ = k.itype if side == "i" else k.otype
                if typ in ("fixed",):
                    continue
                s = 0.0
                if typ == "linear":
                    if side == "i" and i > 0:
                        s = (k.v - ks[i - 1].v) / max(k.t - ks[i - 1].t, 1e-9)
                    elif side == "o" and i < n - 1:
                        s = (ks[i + 1].v - k.v) / max(ks[i + 1].t - k.t, 1e-9)
                elif typ in ("flat", "step"):
                    s = 0.0
                else:  # auto / spline / clamped
                    if 0 < i < n - 1:
                        p, nx = ks[i - 1], ks[i + 1]
                        s = (nx.v - p.v) / max(nx.t - p.t, 1e-9)
                        if typ in ("auto", "clamped"):
                            # no overshoot: flat on extrema, clamp near neighbours
                            if (k.v - p.v) * (nx.v - k.v) <= 0:
                                s = 0.0
                            else:
                                s1 = 3 * (k.v - p.v) / max(k.t - p.t, 1e-9)
                                s2 = 3 * (nx.v - k.v) / max(nx.t - k.t, 1e-9)
                                s = np.sign(s) * min(abs(s), abs(s1), abs(s2))
                    elif typ == "spline" and n > 1:
                        if i == 0:
                            s = (ks[1].v - k.v) / max(ks[1].t - k.t, 1e-9)
                        else:
                            s = (k.v - ks[i - 1].v) / max(k.t - ks[i - 1].t, 1e-9)
                if side == "i":
                    k.islope = s
                else:
                    k.oslope = s

    # ---------------------------------------------------------------- eval
    def evaluate(self, t):
        ks = self.keys
        if not ks:
            return 0.0
        if len(ks) > 1 and ((t < ks[0].t and self.pre in CYCLES) or (t > ks[-1].t and self.post in CYCLES)):
            # Maya's Pre / Post Infinity: Cycle, Cycle with Offset, Oscillate
            mode = self.pre if t < ks[0].t else self.post
            t0, t1 = ks[0].t, ks[-1].t
            span = t1 - t0
            if span <= 1e-9:
                return ks[0].v
            n = math.floor((t - t0) / span)
            u = t - n * span
            if mode == "oscillate" and n % 2:
                u = t1 - (u - t0)
            v = self._eval_in(u)
            if mode == "cycleRelative":
                v += n * (ks[-1].v - ks[0].v)
            return v
        return self._eval_in(t)

    def _eval_in(self, t):
        ks = self.keys
        if t <= ks[0].t:
            if self.pre == "linear" and len(ks) > 1:
                return ks[0].v + (t - ks[0].t) * ks[0].islope
            return ks[0].v
        if t >= ks[-1].t:
            if self.post == "linear" and len(ks) > 1:
                return ks[-1].v + (t - ks[-1].t) * ks[-1].oslope
            return ks[-1].v
        i = bisect.bisect_right(self._times, t) - 1
        a, b = ks[i], ks[i + 1]
        if a.otype == "step":
            return a.v
        if self.weighted and (getattr(a, "ow", None) is not None or getattr(b, "iw", None) is not None):
            return self._bezier(a, b, t)
        h = b.t - a.t
        s = (t - a.t) / h
        s2 = s * s; s3 = s2 * s
        return ((2 * s3 - 3 * s2 + 1) * a.v + (s3 - 2 * s2 + s) * h * a.oslope
                + (-2 * s3 + 3 * s2) * b.v + (s3 - s2) * h * b.islope)

    def weight(self, i, side):
        """Tangent length in frames of key i (side "i" / "o"): its weight, or a third of the gap (Hermite)."""
        k = self.keys[i]
        w = getattr(k, "iw" if side == "i" else "ow", None)
        if w is not None:
            return float(w)
        j = i - 1 if side == "i" else i + 1
        if 0 <= j < len(self.keys):
            return abs(self.keys[j].t - k.t) / 3.0
        return 1.0

    def _bezier(self, a, b, t):
        """Weighted segment: Bezier through (a.t, a.v), the two tangent ends and (b.t, b.v); x(u) = t is solved
        by bisection (lengths are clamped to the gap, so x is monotonic)."""
        h = b.t - a.t
        wo = min(max(a.ow if a.ow is not None else h / 3.0, 1e-6), h)
        wi = min(max(b.iw if b.iw is not None else h / 3.0, 1e-6), h)
        x0, x1, x2, x3 = a.t, a.t + wo, b.t - wi, b.t
        y0, y1, y2, y3 = a.v, a.v + a.oslope * wo, b.v - b.islope * wi, b.v
        lo, hi = 0.0, 1.0
        for _ in range(40):
            u = 0.5 * (lo + hi)
            m = 1 - u
            x = m * m * m * x0 + 3 * m * m * u * x1 + 3 * m * u * u * x2 + u * u * u * x3
            if x < t:
                lo = u
            else:
                hi = u
        u = 0.5 * (lo + hi); m = 1 - u
        return m * m * m * y0 + 3 * m * m * u * y1 + 3 * m * u * u * y2 + u * u * u * y3

    def set_weighted(self, on):
        """Maya Weighted / Non-Weighted Tangents. Going back to non-weighted drops the lengths (Maya does too)."""
        self.weighted = bool(on)
        if not on:
            for k in self.keys:
                k.iw = k.ow = None
        self.rev += 1

    def copy(self):
        """Independent copy (undo, layers). Keys are cloned slot by slot and the slopes are kept, so nothing is
        recomputed (an undo checkpoint copies thousands of curves)."""
        new = Key.__new__
        ks = []
        for k in self.keys:
            n = new(Key)
            n.t = k.t; n.v = k.v; n.itype = k.itype; n.otype = k.otype
            n.islope = k.islope; n.oslope = k.oslope; n.broken = k.broken
            n.iw = getattr(k, "iw", None); n.ow = getattr(k, "ow", None)
            n.tick = k.tick
            ks.append(n)
        c = AnimCurve.__new__(AnimCurve)
        c.keys = ks
        c.pre = self.pre; c.post = self.post
        if self.weighted:
            c.weighted = True
        c._times = list(self._times)
        return c

    def to_dict(self):
        d = {"keys": [k.to_list() for k in self.keys], "pre": self.pre, "post": self.post}
        if self.weighted:
            d["weighted"] = True
        return d

    @classmethod
    def from_dict(cls, d):
        c = cls([Key.from_list(k) for k in d.get("keys", [])], d.get("pre", "constant"), d.get("post", "constant"))
        if d.get("weighted"):
            c.weighted = True
        return c
