"""Deformers made in toolanim, with Maya's math (checked against Maya in tests/test_deformers.py):
nonLinear bend / twist / flare / sine / squash / wave (in the handle's space, along its Y axis), cluster and
delta mush. They run on the deformed meshes of the rigs, after the rig, and export back to Maya."""
import math

import numpy as np

NONLINEAR = ["bend", "twist", "flare", "sine", "squash", "wave"]
TYPES = NONLINEAR + ["cluster", "deltaMush"]

# animatable parameters (Maya attribute names and defaults); angles in degrees like Maya's channel box
PARAMS = {
    "bend": {"curvature": 0.0, "lowBound": -1.0, "highBound": 1.0},
    "twist": {"startAngle": 0.0, "endAngle": 0.0, "lowBound": -1.0, "highBound": 1.0},
    "flare": {"startFlareX": 1.0, "startFlareZ": 1.0, "endFlareX": 1.0, "endFlareZ": 1.0, "curve": 0.0,
              "lowBound": -1.0, "highBound": 1.0},
    "sine": {"amplitude": 0.0, "wavelength": 2.0, "offset": 0.0, "dropoff": 0.0, "lowBound": -1.0, "highBound": 1.0},
    "squash": {"factor": 0.0, "expand": 1.0, "maxExpandPos": 0.5, "startSmoothness": 0.0, "endSmoothness": 0.0,
               "lowBound": -1.0, "highBound": 1.0},
    "wave": {"amplitude": 0.0, "wavelength": 1.0, "offset": 0.0, "dropoff": 0.0, "minRadius": 0.0, "maxRadius": 1.0},
    "cluster": {},
    "deltaMush": {"smoothingIterations": 10.0, "smoothingStep": 0.5, "displacement": 1.0},
}
for _p in PARAMS.values():
    _p["envelope"] = 1.0


def _get(p, k, typ):
    return float(p.get(k, PARAMS[typ][k]))


# ----------------------------------------------------------------------------- nonLinear (handle space)
def bend(P, p):
    c = math.radians(_get(p, "curvature", "bend"))      # Maya: an angle (degrees in the channel box)
    lo, hi = _get(p, "lowBound", "bend"), _get(p, "highBound", "bend")
    out = P.copy()
    if abs(c) < 1e-9:
        return out
    x, y = P[:, 0], P[:, 1]
    yc = np.clip(y, lo, hi)
    th = c * yc
    r = 1.0 / c
    ct, st = np.cos(th), np.sin(th)
    ex = y - yc
    out[:, 0] = r - (r - x) * ct + ex * st
    out[:, 1] = (r - x) * st + ex * ct
    return out


def twist(P, p):
    lo, hi = _get(p, "lowBound", "twist"), _get(p, "highBound", "twist")
    a0, a1 = math.radians(_get(p, "startAngle", "twist")), math.radians(_get(p, "endAngle", "twist"))
    yc = np.clip(P[:, 1], lo, hi)
    t = (yc - lo) / max(hi - lo, 1e-9)
    a = -(a0 + (a1 - a0) * t)                           # Maya twists clockwise seen from +Y
    ca, sa = np.cos(a), np.sin(a)
    out = P.copy()
    out[:, 0] = P[:, 0] * ca + P[:, 2] * sa
    out[:, 2] = -P[:, 0] * sa + P[:, 2] * ca
    return out


def flare(P, p):
    g = lambda k: _get(p, k, "flare")
    lo, hi = g("lowBound"), g("highBound")
    yc = np.clip(P[:, 1], lo, hi)
    t = (yc - lo) / max(hi - lo, 1e-9)
    bulge = g("curve") * np.sin(math.pi * t)
    sx = g("startFlareX") + (g("endFlareX") - g("startFlareX")) * t + bulge
    sz = g("startFlareZ") + (g("endFlareZ") - g("startFlareZ")) * t + bulge
    out = P.copy()
    out[:, 0] *= sx
    out[:, 2] *= sz
    return out


def sine(P, p):
    g = lambda k: _get(p, k, "sine")
    lo, hi = g("lowBound"), g("highBound")
    y = P[:, 1]
    yc = np.clip(y, lo, hi)
    lam = max(g("wavelength"), 1e-9)
    d = g("dropoff")
    span = max(abs(lo), abs(hi), 1e-9)
    drop = 1.0 - d * np.abs(yc) / span if d >= 0 else 1.0 + d * (1.0 - np.abs(yc) / span)
    out = P.copy()
    out[:, 0] = P[:, 0] + g("amplitude") * np.sin(2 * math.pi * (yc + g("offset")) / lam) * drop
    return out


def squash(P, p):
    g = lambda k: _get(p, k, "squash")
    lo, hi = g("lowBound"), g("highBound")
    f = g("factor")
    y = P[:, 1]
    yc = np.clip(y, lo, hi)
    sy = 1.0 + f if f >= 0 else 1.0 / (1.0 - f)          # Maya: stretch by 1 + f, squash by 1 / (1 - f)
    t = (yc - lo) / max(hi - lo, 1e-9)
    m = g("maxExpandPos")
    prof = np.where(t <= m, t / max(m, 1e-9), (1.0 - t) / max(1.0 - m, 1e-9))
    prof = np.clip(prof, 0.0, 1.0)
    e = 1.0 + (g("expand") * (1.0 / max(sy, 1e-6) ** 0.5 - 1.0)) * prof if f != 0 else np.ones_like(y)
    out = P.copy()
    out[:, 1] = yc * sy + (y - yc)
    out[:, 0] *= e
    out[:, 2] *= e
    return out


def wave(P, p):
    g = lambda k: _get(p, k, "wave")
    x, z = P[:, 0], P[:, 2]
    r = np.sqrt(x * x + z * z)
    r0, r1 = g("minRadius"), g("maxRadius")
    rc = np.clip(r, r0, r1)
    lam = max(g("wavelength"), 1e-9)
    d = g("dropoff")
    drop = 1.0 - d * (rc - r0) / max(r1 - r0, 1e-9)
    out = P.copy()
    out[:, 1] = P[:, 1] + g("amplitude") * np.cos(2 * math.pi * (rc - r0 + g("offset")) / lam) * drop
    return out


FUNCS = {"bend": bend, "twist": twist, "flare": flare, "sine": sine, "squash": squash, "wave": wave}


def nonlinear(typ, P_world, handle_world, params):
    """Deform world points with a nonLinear deformer whose handle has world matrix handle_world (row vectors)."""
    W = np.asarray(handle_world, float)
    Wi = np.linalg.inv(W)
    P = np.asarray(P_world, float)
    L = P @ Wi[:3, :3] + Wi[3, :3]
    D = FUNCS[typ](L, params)
    out = D @ W[:3, :3] + W[3, :3]
    env = float(params.get("envelope", 1.0))
    return P + (out - P) * env if env != 1.0 else out


def cluster(P_world, handle_world, rest_world, params, weights=None):
    """Points follow the handle's motion since the cluster was made (Maya cluster, relative off)."""
    M = np.linalg.inv(np.asarray(rest_world, float)) @ np.asarray(handle_world, float)
    P = np.asarray(P_world, float)
    out = P @ M[:3, :3] + M[3, :3]
    w = float(params.get("envelope", 1.0)) * (1.0 if weights is None else np.asarray(weights, float)[:, None])
    return P + (out - P) * w


# ----------------------------------------------------------------------------- delta mush (toolanim side)
def mesh_neighbours(tris, n):
    """CSR one-ring (unique edges) of a triangle mesh: (rowptr, cols)."""
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = np.concatenate([e, e[:, ::-1]])
    key = np.unique(e[:, 0] * n + e[:, 1])
    r, c = key // n, key % n
    rowptr = np.zeros(n + 1, np.int64)
    np.add.at(rowptr, r + 1, 1)
    return np.cumsum(rowptr), c


def _smooth(P, rowptr, cols, iters, step):
    n = len(P)
    rows = np.repeat(np.arange(n), np.diff(rowptr))
    deg = np.maximum(np.diff(rowptr), 1)[:, None]
    S = P.copy()
    for _ in range(int(iters)):
        M = np.zeros_like(S)
        for k in range(3):
            M[:, k] = np.bincount(rows, S[cols, k], n)
        S = S + step * (M / deg - S)
    return S


def _frames(S, tris, rowptr, cols):
    t = np.asarray(tris, np.int64).reshape(-1, 3)
    fn = np.cross(S[t[:, 1]] - S[t[:, 0]], S[t[:, 2]] - S[t[:, 0]])
    N = np.zeros_like(S)
    for k in range(3):
        np.add.at(N, t[:, k], fn)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    first = cols[np.minimum(rowptr[:-1], len(cols) - 1)]
    T = S[first] - S
    T -= (T * N).sum(1, keepdims=True) * N
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    B = np.cross(N, T)
    return np.stack([T, B, N], 1)


class DeltaMush:
    """Smooth the deformed mesh and add back the detail it had at the rest pose (frame of creation)."""

    def __init__(self, rest_points, tris):
        self.rest = np.asarray(rest_points, float)
        self.tris = np.asarray(tris, np.int64).reshape(-1)
        self.rowptr, self.cols = mesh_neighbours(self.tris, len(self.rest))
        self._delta = {}

    def delta(self, iters, step):
        k = (int(iters), round(float(step), 5))
        if k not in self._delta:
            S0 = _smooth(self.rest, self.rowptr, self.cols, iters, step)
            F0 = _frames(S0, self.tris, self.rowptr, self.cols)
            self._delta[k] = np.einsum("nij,nj->ni", F0, self.rest - S0)
        return self._delta[k]

    def apply(self, P, params):
        iters = max(0, int(round(float(params.get("smoothingIterations", 10)))))
        step = float(params.get("smoothingStep", 0.5))
        disp = float(params.get("displacement", 1.0))
        P = np.asarray(P, float)
        if len(P) != len(self.rest):
            return P
        S = _smooth(P, self.rowptr, self.cols, iters, step)
        F = _frames(S, self.tris, self.rowptr, self.cols)
        out = S + disp * np.einsum("nij,ni->nj", F, self.delta(iters, step))
        env = float(params.get("envelope", 1.0))
        return P + (out - P) * env


# ----------------------------------------------------------------------------- the "deformers" rig
_TR = ["translate", "rotate", "scale"]


def handle_shape(typ):
    """Curve points (handle space) drawn for a deformer handle, like Maya's."""
    if typ in NONLINEAR:
        ts = np.linspace(0, 2 * math.pi, 17)
        ring = [[0.25 * math.cos(a), 0.0, 0.25 * math.sin(a)] for a in ts]
        line = [[0, -1, 0], [0, 1, 0]]
        top = [[p[0], 1.0, p[2]] for p in ring]
        bot = [[p[0], -1.0, p[2]] for p in ring]
        return [line, top, bot]
    if typ == "cluster":
        ts = np.linspace(0.6, 2 * math.pi - 0.6, 15)       # a "C"
        return [[[0.5 * math.cos(a), 0.5 * math.sin(a), 0.0] for a in ts]]
    d = 0.4                                                # delta mush: a small diamond
    return [[[d, 0, 0], [0, d, 0], [-d, 0, 0], [0, -d, 0], [d, 0, 0]], [[0, 0, d], [0, d, 0], [0, 0, -d], [0, -d, 0], [0, 0, d]]]


def build_rig_data(defs):
    """v1 rig description: a group with one control per deformer (handle transform + its parameters)."""
    nodes = [{"name": "toolanim_deformers", "type": "transform", "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]),
              "attrs": {}, "shapes": []}]
    for d in defs:
        h = d["handle"]
        vals = _xform_values(h["t"], h["r"], h["s"])
        attrs = {}
        for i, a in enumerate(_TR):
            for j, ax in enumerate("XYZ"):
                attrs[a + ax] = {"plug": a, "comp": j, "nice": "%s %s" % (a.capitalize(), ax),
                                 "type": "angle" if a == "rotate" else "double"}
        for k, v in PARAMS[d["type"]].items():
            vals[k] = float(d.get("params", {}).get(k, v))
            attrs[k] = {"plug": k, "comp": -1, "nice": k[0].upper() + k[1:], "type": "double"}
        shapes = [{"type": "curve", "points": pts, "color": [0.9, 0.9, 0.3] if d["type"] in NONLINEAR else [0.4, 0.9, 1.0]}
                  for pts in handle_shape(d["type"])]
        nodes.append({"name": d["name"], "type": "transform", "parent": "toolanim_deformers", "values": vals,
                      "attrs": attrs, "isControl": True, "shapes": shapes})
    return {"format": "ritmo-rig", "version": 1, "name": "deformers", "nodes": nodes, "connections": []}


def _xform_values(t, r, s):
    return {"translate": list(map(float, t)), "rotate": [math.radians(x) for x in r], "scale": list(map(float, s)),
            "rotateOrder": 0.0, "rotateAxis": [0.0, 0.0, 0.0], "shear": [0.0, 0.0, 0.0], "rotatePivot": [0.0, 0.0, 0.0],
            "rotatePivotTranslate": [0.0, 0.0, 0.0], "scalePivot": [0.0, 0.0, 0.0], "scalePivotTranslate": [0.0, 0.0, 0.0],
            "inheritsTransform": 1.0, "offsetParentMatrix": np.identity(4).reshape(-1).tolist(), "visibility": 1.0}


def make_rig(defs):
    from .graph import Rig

    class DeformerRig(Rig):
        is_deformer_rig = True

        def snapshot(self):
            snap = Rig.snapshot(self)
            snap["params"] = {d["name"]: {k: float(self.nodes[d["name"]].values.get(k, v))
                                          for k, v in PARAMS[d["type"]].items()} for d in defs if d["name"] in self.nodes}
            return snap
    rig = DeformerRig()
    rig.build(build_rig_data(defs))
    rig.path = None
    return rig
