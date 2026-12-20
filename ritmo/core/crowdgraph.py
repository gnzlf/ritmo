"""Node-based crowds: a graph of small nodes describes how a crowd is made, and cooking it (re)creates the agents.

    Variant ─┐
    Clip ────┼─> Populate ─> Crowd Output
    Scatter ─> Orient ─> Jitter ─┘

* Variant      a character (a rig of the scene, or a .rrig.json file) with a weight in the mix
* Clip         an animation of a scene character over a frame range
* Scatter Area / Points on Objects   where agents go (a rectangle of ground, or set-object pivots: seats...)
* Orient       which way they look (face a point, random, the object's own direction, a fixed angle)
* Jitter       position / height / turn variation
* Merge Points several point sources into one
* Populate     agents on the points: variants and clips picked at random (weighted), scale, time offset, speed
* Crowd Output the agents that go into the scene (several Populate nodes can feed it)

Inputs take several links (a Populate with three Variants mixes them). Cooking is deterministic (every node has a
seed): the same graph always gives the same crowd. Agents made by hand (Agents tab) are kept; agents made by the
graph are replaced on every cook.

scene.crowd["graph"] = {"nodes": [{"id", "type", "name", "pos": [x, y], "params": {...}}],
                        "links": [[src id, src port, dst id, dst port]], "next": int}
"""
import math

import numpy as np

from . import crowd as cr

NODE_TYPES = {
    "variant": {"label": "Variant", "inputs": [], "outputs": ["variant"], "color": (70, 120, 170),
                "params": [("character", "character", ""), ("rig", "file", ""), ("weight", "float", 1.0)]},
    "clip": {"label": "Clip", "inputs": [], "outputs": ["clip"], "color": (150, 110, 60),
             "params": [("character", "character", ""), ("start", "int", 1), ("end", "int", 24)]},
    "scatter": {"label": "Scatter Area", "inputs": [], "outputs": ["points"], "color": (70, 140, 90),
                "params": [("center_x", "float", 0.0), ("center_z", "float", 0.0), ("height", "float", 0.0),
                           ("width", "float", 2000.0), ("depth", "float", 1000.0), ("count", "int", 50),
                           ("min_distance", "float", 60.0), ("seed", "int", 1)]},
    "objects": {"label": "Points on Objects", "inputs": [], "outputs": ["points"], "color": (70, 140, 90),
                "params": [("pattern", "str", "*seat*, *chair*"), ("place", "choice:pivot,bottom,top", "pivot"),
                           ("height", "float", 0.0)]},
    "merge": {"label": "Merge Points", "inputs": ["points"], "outputs": ["points"], "color": (90, 120, 100),
              "params": []},
    "orient": {"label": "Orient", "inputs": ["points"], "outputs": ["points"], "color": (110, 100, 150),
               "params": [("mode", "choice:face point,random,object direction,fixed", "face point"),
                          ("target_x", "float", 0.0), ("target_z", "float", 0.0), ("angle", "float", 0.0),
                          ("seed", "int", 1)]},
    "jitter": {"label": "Jitter", "inputs": ["points"], "outputs": ["points"], "color": (110, 100, 150),
               "params": [("position", "float", 0.0), ("height", "float", 0.0), ("turn", "float", 15.0),
                          ("seed", "int", 1)]},
    "populate": {"label": "Populate", "inputs": ["points", "variants", "clips"], "outputs": ["agents"],
                 "color": (160, 80, 80),
                 "params": [("scale_min", "float", 0.95), ("scale_max", "float", 1.05), ("offset_max", "int", 40),
                            ("speed_min", "float", 1.0), ("speed_max", "float", 1.0), ("seed", "int", 1)]},
    "output": {"label": "Crowd Output", "inputs": ["agents"], "outputs": [], "color": (90, 90, 90),
               "params": [("enabled", "bool", True)]},
}


def graph(scene):
    c = cr.data(scene)
    g = c.get("graph")
    if not g:
        g = c["graph"] = {"nodes": [], "links": [], "next": 1}
    return g


def defaults(kind):
    return {k: v for k, _t, v in NODE_TYPES[kind]["params"]}


def add_node(g, kind, pos=(0.0, 0.0), name=None, **params):
    if kind not in NODE_TYPES:
        raise ValueError("crowd node types: %s" % ", ".join(NODE_TYPES))
    nid = int(g.get("next", 1))
    g["next"] = nid + 1
    p = defaults(kind)
    p.update(params)
    base = name or NODE_TYPES[kind]["label"].replace(" ", "")
    names = {n["name"] for n in g["nodes"]}
    nm, k = base, 1
    while nm in names:
        k += 1
        nm = "%s%d" % (base, k)
    g["nodes"].append({"id": nid, "type": kind, "name": nm, "pos": [float(pos[0]), float(pos[1])], "params": p})
    return nid


def node(g, nid):
    for n in g["nodes"]:
        if n["id"] == nid:
            return n
    return None


def connect(g, src, src_port, dst, dst_port):
    """Link an output to an input (ports by name). Refuses wrong port names, cycles and duplicates."""
    a, b = node(g, src), node(g, dst)
    if a is None or b is None or src == dst:
        raise ValueError("unknown node")
    if src_port not in NODE_TYPES[a["type"]]["outputs"] or dst_port not in NODE_TYPES[b["type"]]["inputs"]:
        raise ValueError("no such port")
    if not compatible(src_port, dst_port):
        raise ValueError("%s cannot go into %s" % (src_port, dst_port))
    if _reaches(g, dst, src):
        raise ValueError("that link would make a cycle")
    link = [src, src_port, dst, dst_port]
    if link not in g["links"]:
        g["links"].append(link)


def compatible(src_port, dst_port):
    return {"variant": "variants", "clip": "clips"}.get(src_port, src_port) == dst_port


def disconnect(g, link):
    g["links"] = [l for l in g["links"] if l != list(link)]


def delete_node(g, nid):
    g["nodes"] = [n for n in g["nodes"] if n["id"] != nid]
    g["links"] = [l for l in g["links"] if l[0] != nid and l[2] != nid]


def _reaches(g, a, b):
    """True when b is downstream of a."""
    todo, seen = [a], set()
    while todo:
        x = todo.pop()
        if x == b:
            return True
        if x in seen:
            continue
        seen.add(x)
        todo += [l[2] for l in g["links"] if l[0] == x]
    return False


def inputs(g, nid, port):
    return [(l[0], l[1]) for l in g["links"] if l[2] == nid and l[3] == port]


def default_graph(scene):
    """A starting graph: every character of the scene as a variant, a clip of the first one, a scatter."""
    g = graph(scene)
    g["nodes"], g["links"], g["next"] = [], [], 1
    chars = [inst for inst in scene.rigs if _is_character(inst)]
    pop = add_node(g, "populate", (520, 120))
    out = add_node(g, "output", (760, 120))
    connect(g, pop, "agents", out, "agents")
    for i, inst in enumerate(chars[:4] or [None]):
        v = add_node(g, "variant", (40, 20 + 90 * i), character=inst.namespace if inst else "")
        connect(g, v, "variant", pop, "variants")
    k = add_node(g, "clip", (40, 30 + 90 * max(len(chars[:4]), 1)), character=chars[0].namespace if chars else "",
                 start=int(scene.start), end=int(scene.end))
    connect(g, k, "clip", pop, "clips")
    sc = add_node(g, "scatter", (40, 300 + 90 * max(len(chars[:4]), 1)))
    orr = add_node(g, "orient", (280, 300 + 90 * max(len(chars[:4]), 1)))
    connect(g, sc, "points", orr, "points")
    connect(g, orr, "points", pop, "points")
    return g


def _is_character(inst):
    r = inst.rig
    return bool(getattr(r, "path", None)) and not any(getattr(r, k, False) for k in (
        "is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig", "is_model_rig"))


def _rig_of(scene, namespace):
    for ri, inst in enumerate(scene.rigs):
        if inst.namespace == namespace:
            return ri, inst
    return None, None


# ----------------------------------------------------------------------------- cooking
class CookError(Exception):
    pass


def cook(scene, viewport=None):
    """Evaluate the graph: replace the agents made by the graph. Returns (agent ids, report lines)."""
    g = graph(scene)
    c = cr.data(scene)
    report = []
    cache = {}

    def ev(nid, port):
        k = (nid, port)
        if k not in cache:
            cache[k] = _eval(scene, viewport, g, node(g, nid), port, ev, report)
        return cache[k]

    agents = []
    for n in g["nodes"]:
        if n["type"] == "output" and n["params"].get("enabled", True):
            for src, sp in inputs(g, n["id"], "agents"):
                agents += ev(src, sp)
    c["agents"] = [a for a in c["agents"] if not a.get("gen")]
    nid = max([a["id"] for a in c["agents"]] + [0]) + 1
    ids = []
    for a in agents:
        a["id"] = nid
        ids.append(nid)
        nid += 1
        c["agents"].append(a)
    report.append("%d agents" % len(ids))
    return ids, report


def _points(P, yaw=None, src=None):
    P = np.asarray(P, float).reshape(-1, 3)
    return {"P": P, "yaw": None if yaw is None else np.asarray(yaw, float).reshape(-1), "src": src}


def _merge(items):
    items = [x for x in items if x is not None and len(x["P"])]
    if not items:
        return _points(np.zeros((0, 3)))
    P = np.concatenate([x["P"] for x in items])
    if all(x["yaw"] is None for x in items):
        return _points(P)
    yaw = np.concatenate([x["yaw"] if x["yaw"] is not None else np.full(len(x["P"]), np.nan) for x in items])
    return _points(P, yaw)


def _eval(scene, viewport, g, n, port, ev, report):
    t, p = n["type"], n["params"]
    ins = lambda prt: [ev(s, sp) for s, sp in inputs(g, n["id"], prt)]
    if t == "variant":
        path, ns = p.get("rig") or "", p.get("character") or ""
        maya = None
        if not path and ns:
            ri, inst = _rig_of(scene, ns)
            if inst is None:
                report.append("%s: no character %r in the scene" % (n["name"], ns))
                return None
            path, maya = getattr(inst.rig, "path", ""), getattr(inst, "source", None)
        if not path:
            report.append("%s: pick a character or a rig file" % n["name"])
            return None
        si = cr.add_source(scene, path, (ns.split(":")[-1] if ns else None), maya)
        return (si, float(p.get("weight", 1.0)))
    if t == "clip":
        ns = p.get("character") or ""
        ri, inst = _rig_of(scene, ns)
        if inst is None:
            report.append("%s: no character %r in the scene" % (n["name"], ns))
            return None
        s0, s1 = int(p.get("start", 1)), int(p.get("end", 24))
        if s1 < s0:
            s0, s1 = s1, s0
        c = cr.data(scene)
        for ci, k in enumerate(c["clips"]):
            if k.get("from") == inst.namespace and k["start"] == s0 and k["end"] == s1 and k.get("graph") == n["id"]:
                return ci
        ci = cr.add_clip(scene, ri, s0, s1, name="%s_%s" % (n["name"], inst.namespace.split(":")[-1]))
        c["clips"][ci]["graph"] = n["id"]
        return ci
    if t == "scatter":
        P = cr.scatter_area((float(p["center_x"]), float(p["height"]), float(p["center_z"])),
                            (float(p["width"]), float(p["depth"])), int(p["count"]), float(p["min_distance"]),
                            seed=int(p["seed"]))
        return _points(P)
    if t == "objects":
        if viewport is None:
            report.append("%s: needs the viewport (set objects)" % n["name"])
            return _points(np.zeros((0, 3)))
        found = cr.set_object_pivots(viewport, p.get("pattern", "*"), place=p.get("place", "pivot"))
        if not found:
            report.append("%s: no set object matches %r" % (n["name"], p.get("pattern")))
        P = np.asarray([q for _path, q in found], float).reshape(-1, 3) + [0.0, float(p.get("height", 0.0)), 0.0]
        return _points(P, np.zeros(len(P)))          # the object's own direction unless an Orient says otherwise
    if t == "merge":
        return _merge(ins("points"))
    if t == "orient":
        pts = _merge(ins("points"))
        n_ = len(pts["P"])
        mode = p.get("mode", "face point")
        rng = np.random.RandomState(int(p.get("seed", 1)))
        if mode == "face point":
            yaw = cr.face_yaws(pts["P"], (float(p["target_x"]), 0.0, float(p["target_z"]))) if n_ else np.zeros(0)
        elif mode == "random":
            yaw = rng.uniform(-math.pi, math.pi, n_)
        elif mode == "fixed":
            yaw = np.full(n_, math.radians(float(p.get("angle", 0.0))))
        else:
            yaw = pts["yaw"] if pts["yaw"] is not None else np.zeros(n_)
            yaw = np.where(np.isnan(yaw), 0.0, yaw) + math.radians(float(p.get("angle", 0.0)))
        return _points(pts["P"], yaw)
    if t == "jitter":
        pts = _merge(ins("points"))
        n_ = len(pts["P"])
        rng = np.random.RandomState(int(p.get("seed", 1)))
        P = pts["P"].copy()
        j = float(p.get("position", 0.0))
        if j:
            P[:, 0] += rng.uniform(-j, j, n_); P[:, 2] += rng.uniform(-j, j, n_)
        P[:, 1] += float(p.get("height", 0.0))
        yaw = pts["yaw"]
        tj = math.radians(float(p.get("turn", 0.0)))
        if tj:
            base = np.zeros(n_) if yaw is None else np.where(np.isnan(yaw), 0.0, yaw)
            yaw = base + rng.uniform(-tj, tj, n_)
        return _points(P, yaw)
    if t == "populate":
        pts = _merge(ins("points"))
        vs = [v for v in ins("variants") if v is not None]
        cs = [k for k in ins("clips") if k is not None]
        if not len(pts["P"]) or not vs or not cs:
            report.append("%s: needs points, at least one variant and one clip" % n["name"])
            return []
        rng = np.random.RandomState(int(p.get("seed", 1)))
        w = np.asarray([max(v[1], 0.0) for v in vs], float)
        w = w / w.sum() if w.sum() > 0 else np.full(len(vs), 1.0 / len(vs))
        c = cr.data(scene)
        out = []
        for i, P in enumerate(pts["P"]):
            yaw = pts["yaw"][i] if pts["yaw"] is not None and not np.isnan(pts["yaw"][i]) else rng.uniform(-math.pi, math.pi)
            sc = rng.uniform(float(p["scale_min"]), max(float(p["scale_max"]), float(p["scale_min"])))
            si = vs[rng.choice(len(vs), p=w)][0]
            ci = cs[rng.randint(len(cs))]
            clip = c["clips"][ci]
            nfr = clip["end"] - clip["start"] + 1
            om = min(int(p.get("offset_max", 0)), max(nfr - 1, 0))
            out.append({"id": 0, "source": int(si), "clip": int(ci),
                        "M": cr.agent_matrix(P, float(yaw), sc).reshape(-1).tolist(),
                        "offset": int(rng.randint(0, om + 1)) if om > 0 else 0,
                        "speed": float(rng.uniform(float(p["speed_min"]), max(float(p["speed_max"]), float(p["speed_min"])))),
                        "gen": n["id"]})
        return out
    return None
