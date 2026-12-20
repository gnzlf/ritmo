"""Time warps (Maya: Scene Time Warp and animCurveTT nodes feeding animation curves).

A warp is a curve "scene frame -> frame the animation is read at". It acts on the whole scene, on whole characters
or only on some channels (the controls the animator selected). The curves themselves are not touched, so a warp can be
edited, switched off or deleted at any time; `bake` writes it into the keys.

scene.timewarps: [{"name", "scene": bool, "targets": [{"ns": namespace, "cids": None (the whole rig) | [channel]}]}]
The curves live on a helper rig (one node per warp, channels `timewarp` and `enable`), so the Graph Editor, the
Channel Box, undo and the key tools work on them like on any other curve.

Curve time of a channel = channel warps(character warps(scene warp(frame))), the order of Maya's connections.
"""
import bisect

import numpy as np

from .animation import AnimCurve, Key

NS = "timewarps"


def make_rig(warps):
    from .deformers import _xform_values
    from .graph import Rig

    class WarpRig(Rig):
        is_warp_rig = True
    nodes = [{"name": "toolanim_timewarps", "type": "transform", "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]),
              "attrs": {}, "shapes": []}]
    for w in warps:
        vals = _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1])
        vals.update(timewarp=0.0, enable=1.0)
        nodes.append({"name": w["name"], "type": "transform", "parent": "toolanim_timewarps", "values": vals,
                      "isControl": True, "shapes": [],
                      "attrs": {"timewarp": {"plug": "timewarp", "comp": -1, "nice": "Time Warp", "type": "double"},
                                "enable": {"plug": "enable", "comp": -1, "nice": "Enable", "type": "bool",
                                           "min": 0.0, "max": 1.0}}})
    rig = WarpRig()
    rig.build({"format": "ritmo-rig", "version": 1, "name": NS, "nodes": nodes, "connections": []})
    rig.path = None
    return rig


# ----------------------------------------------------------------------------- evaluation
def _curve(winst, name):
    """The warp's curve, None when it is off or has no keys (time runs as it is)."""
    if winst.static.get(name + ".enable", 1.0) < 0.5:
        return None
    c = winst.layer_curves[0].get(name + ".timewarp")
    return c if c is not None and c.keys else None


def curve_at(c, f):
    """Warped time at scene time f. Past its ends a warp goes on at normal speed (pre / post "linear")."""
    a, b = c.keys[0], c.keys[-1]
    if f < a.t and c.pre == "linear":
        return a.v + (f - a.t) * (a.islope if a.itype == "fixed" else 1.0)
    if f > b.t and c.post == "linear":
        return b.v + (f - b.t) * (b.oslope if b.otype == "fixed" else 1.0)
    return c.evaluate(f)


def to_curve_time(bound, frame, cid=None):
    winst, whole, cids = bound
    names = whole + cids.get(cid, []) if cid is not None and cids else whole
    for nm in names:
        c = _curve(winst, nm)
        if c is not None:
            frame = curve_at(c, float(frame))
    if abs(frame - round(frame)) < 1e-7:
        return int(round(frame))
    return frame


def to_scene_time(bound, t, cid=None):
    """Scene frame at which a channel reads its curve at time t (where its key shows on the time slider)."""
    key = (sig(bound), float(t), cid if cid in bound[2] else None)
    memo = bound[0].__dict__.setdefault("_inv", {})
    hit = memo.get(key)
    if hit is not None:
        return hit
    if len(memo) > 20000:
        memo.clear()
    lo, hi = float(t) - 64.0, float(t) + 64.0
    for _ in range(16):
        if to_curve_time(bound, lo, cid) <= t:
            break
        lo -= 2 * (hi - lo)
    for _ in range(16):
        if to_curve_time(bound, hi, cid) >= t:
            break
        hi += 2 * (hi - lo)
    for _ in range(50):
        m = 0.5 * (lo + hi)
        if to_curve_time(bound, m, cid) < t:
            lo = m
        else:
            hi = m
    f = 0.5 * (lo + hi)
    if abs(f - round(f)) < 1e-4:
        f = float(round(f))
    memo[key] = f
    return f


def sig(bound):
    if bound is None:
        return 0
    winst, whole, cids = bound
    r = 0
    for nm in set(whole).union(*cids.values()) if cids else whole:
        c = winst.layer_curves[0].get(nm + ".timewarp")
        r = hash((r, nm, id(c), c.rev if c is not None else 0, winst.static.get(nm + ".enable", 1.0)))
    return hash((r, tuple(whole), len(cids)))


# ----------------------------------------------------------------------------- scene
def warp_rig(scene):
    for r in scene.rigs:
        if getattr(r.rig, "is_warp_rig", False):
            return r
    return None


def bind(scene):
    """Tell every rig which warps act on it."""
    winst = warp_rig(scene) if scene.timewarps else None
    for r in scene.rigs:
        if winst is None or r is winst:
            r.warp = None
            continue
        whole = [w["name"] for w in scene.timewarps if w.get("scene")]
        cids = {}
        for w in scene.timewarps:
            if w.get("scene"):
                continue
            for t in w.get("targets") or ():
                if t["ns"] != r.namespace:
                    continue
                if t.get("cids") is None:
                    whole.append(w["name"])
                else:
                    for cid in t["cids"]:
                        cids.setdefault(cid, []).append(w["name"])
        r.warp = (winst, whole, cids) if whole or cids else None


def scene_time(scene, frame):
    """Frame after the scene warp only (props, caches: what has no toolanim curves)."""
    winst = warp_rig(scene) if scene.timewarps else None
    whole = [w["name"] for w in scene.timewarps if w.get("scene")] if winst is not None else []
    return to_curve_time((winst, whole, {}), frame) if whole else frame


def rebuild(scene, curves=None):
    from .scene import RigInstance
    old = warp_rig(scene)
    if not scene.timewarps:
        if old is not None:
            scene.rigs.remove(old)
        bind(scene)
        scene.invalidate()
        return None
    inst = RigInstance(make_rig(scene.timewarps), NS)
    inst.path = None
    inst.layers_meta = scene.layers
    inst.layer_curves = [{} for _ in range(len(scene.layers) + 1)]
    if old is not None:
        inst.layer_curves[0] = {k: c for k, c in old.layer_curves[0].items() if k in inst.rig.channels}
        inst.static.update({k: v for k, v in old.static.items() if k in inst.rig.channels})
        scene.rigs[scene.rigs.index(old)] = inst
    else:
        scene.rigs.append(inst)
    inst.layer_curves[0].update(curves or {})
    inst.active = scene.active_layer
    bind(scene)
    scene.invalidate()
    return inst


def add(scene, targets=None, name=None, curve=None):
    """New warp on the whole scene (targets None) or on targets [{"ns", "cids"}]. It starts as "no change": a key at
    each end of the playback range."""
    used = {w["name"] for w in scene.timewarps}
    base = name or ("sceneTimeWarp" if targets is None else "timeWarp")
    nm, k = base, 1
    while nm in used:
        nm = "%s%d" % (base, k); k += 1
    scene.checkpoint()
    if curve is None:
        curve = AnimCurve([Key(scene.start, scene.start, "linear", "linear"), Key(scene.end, scene.end, "linear", "linear")],
                          "linear", "linear")
    scene.timewarps.append({"name": nm, "scene": targets is None, "targets": targets or []})
    rebuild(scene, {nm + ".timewarp": curve})
    return nm


def delete(scene, name):
    scene.checkpoint()
    scene.timewarps = [w for w in scene.timewarps if w["name"] != name]
    rebuild(scene)


def set_enabled(scene, name, on):
    scene.checkpoint()
    warp_rig(scene).static[name + ".enable"] = 1.0 if on else 0.0
    scene.invalidate()


def enabled(scene, name):
    r = warp_rig(scene)
    return r is not None and r.static.get(name + ".enable", 1.0) >= 0.5


def bake(scene, name, every_frame=False):
    """Write the warp into the keys and remove it. Keys move to the frame where they play now and their tangents
    follow the speed there; the warp's own keys become keys too. every_frame: one key per frame (exact)."""
    w = next(x for x in scene.timewarps if x["name"] == name)
    if not enabled(scene, name):
        return delete(scene, name)
    winst = warp_rig(scene)
    wc = _curve(winst, name)
    scene.checkpoint()
    if wc is not None:
        one = (winst, [name], {})
        fwd = lambda f: to_curve_time(one, f)
        inv = lambda t: to_scene_time(one, t)
        for r in scene.rigs:
            if r is winst:
                continue
            ts = [t for t in w.get("targets") or () if t["ns"] == r.namespace]
            whole = w.get("scene") or any(t.get("cids") is None for t in ts)
            only = None if whole else {c for t in ts for c in t["cids"]}
            if not whole and not only:
                continue
            for lc in r.layer_curves:
                for cid, c in list(lc.items()):
                    if c.keys and (only is None or cid in only):
                        lc[cid] = _baked(c, wc, fwd, inv, (scene.start, scene.end) if every_frame else None)
            if whole:
                _bake_tracks(r, fwd, inv)
    scene.timewarps = [x for x in scene.timewarps if x["name"] != name]
    rebuild(scene)


def _baked(c, wc, fwd, inv, span):
    if span:
        return AnimCurve([Key(f, c.evaluate(fwd(f)), "linear", "linear", tick=None) for f in range(span[0], span[1] + 1)],
                         c.pre, c.post)
    src = c.copy()
    for k in wc.keys:                                  # the speed changes there: a key keeps the shape
        if src.keys[0].t < k.v < src.keys[-1].t and src.key_at(k.v) is None:
            i = bisect.bisect_right(src._times, k.v) - 1
            if src.keys[i].otype == "step":
                continue
            h = 1e-3
            sl = (src.evaluate(k.v + h) - src.evaluate(k.v - h)) / (2 * h)
            src.keys.insert(i + 1, Key(k.v, src.evaluate(k.v), "fixed", "fixed", sl, sl))
            src._times.insert(i + 1, k.v)
    out = {}
    for k in src.keys:
        f = inv(k.t)
        h = 1e-3
        vi, vo = (fwd(f) - fwd(f - h)) / h, (fwd(f + h) - fwd(f)) / h          # speed before / after the key
        n = Key(f, k.v, k.itype if k.itype == "step" else "fixed", k.otype if k.otype == "step" else "fixed",
                k.islope * vi, k.oslope * vo, k.broken, tick=k.tick)
        n.iw = k.iw / vi if k.iw is not None and vi > 1e-6 else None
        n.ow = k.ow / vo if k.ow is not None and vo > 1e-6 else None
        out[round(f, 5)] = n
    b = AnimCurve(list(out.values()), c.pre, c.post)
    b.weighted = c.weighted
    # where the speed changes inside a segment the moved keys are not enough: keys are added until it fits
    lo, hi = int(np.ceil(b.keys[0].t)), int(np.floor(b.keys[-1].t))
    want = {f: c.evaluate(fwd(f)) for f in range(lo, hi + 1)}
    tol = 2e-3 * max(max((k.v for k in c.keys)) - min((k.v for k in c.keys)), 1e-9)
    for _ in range(len(want)):
        e, f = max(((abs(b.evaluate(f) - v), f) for f, v in want.items()), default=(0.0, 0))
        if e <= tol or b.key_at(f) is not None:
            break
        h = 1e-3
        sl = (c.evaluate(fwd(f + h)) - c.evaluate(fwd(f - h))) / (2 * h)
        b.keys.append(Key(f, want[f], "fixed", "fixed", sl, sl))
        b._sync()
    return b


def _bake_tracks(r, fwd, inv):
    """Motion baked per frame with the shot (constrained nodes, the rig's placement) and sculpt keys."""
    def track(a, start):
        n = len(a)
        xs = [min(max(fwd(start + i) - start, 0.0), n - 1.0) for i in range(n)]
        A = np.asarray(a, float)
        i0 = np.floor(xs).astype(int); i1 = np.minimum(i0 + 1, n - 1)
        u = (np.asarray(xs) - i0).reshape((-1,) + (1,) * (A.ndim - 1))
        return (A[i0] * (1 - u) + A[i1] * u).tolist()
    if r.driven:
        new = {}
        for nm, d in r.driven.items():
            e = dict(d)
            for k in ("t", "r", "s", "w"):
                if d.get(k):
                    e[k] = track(d[k], d["start"])
            if d.get("pb"):
                e["pb"] = {p: dict(x, w=track(x["w"], d["start"]), v2=track(x["v2"], d["start"])) for p, x in d["pb"].items()}
            new[nm] = e
        r.driven = new
    if r.root_parent and r.root_parent.get("tops"):
        r.root_parent = dict(r.root_parent, tops={k: dict(d, m=track(d["m"], d.get("start", 0)))
                                                  for k, d in r.root_parent["tops"].items()})
    if r.sculpt:
        r.sculpt = {mi: {int(round(inv(f))): P for f, P in keys.items()} for mi, keys in r.sculpt.items()}


# ----------------------------------------------------------------------------- files
def save(scene):
    r = warp_rig(scene)
    return [dict(w, enable=enabled(scene, w["name"]),
                 curve=(r.layer_curves[0].get(w["name"] + ".timewarp") or AnimCurve()).to_dict()) for w in scene.timewarps]


def load(scene, data):
    scene.timewarps = [{"name": w["name"], "scene": bool(w.get("scene")), "targets": w.get("targets") or []} for w in data or ()]
    inst = rebuild(scene, {w["name"] + ".timewarp": AnimCurve.from_dict(w["curve"]) for w in data or ()})
    if inst is not None:
        for w in data:
            inst.static[w["name"] + ".enable"] = 1.0 if w.get("enable", True) else 0.0
        bind(scene)
        scene.invalidate()


def export(scene):
    """For Maya (ritmo_maya.import_timewarps). Channels of toolanim's own objects are listed one by one."""
    out = save(scene)
    for w in out:
        ts = []
        for t in w["targets"]:
            r = next((x for x in scene.rigs if x.namespace == t["ns"]), None)
            if r is not None and t.get("cids") is None and getattr(r.rig, "is_model_rig", False):
                t = dict(t, cids=sorted(r.rig.channels))
            ts.append(t)
        w["targets"] = ts
    return out
