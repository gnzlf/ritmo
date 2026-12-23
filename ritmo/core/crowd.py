"""Crowds: many characters from a few variants and animation clips, placed by scatter, swappable.

* source  = a character variant (a rig file: its .rrig.json, plus the Maya file it came from for the way back).
* clip    = an animation taken from a character of the scene over a frame range (every channel's value per frame),
            so it can be played by any variant of the same rig family (AdvancedSkeleton / same control names).
* agent   = one crowd member: source, clip, placement (world matrix), time offset, speed.

A (source, clip) pair is baked once into per-frame deformed meshes (the variant rig evaluated with the clip,
incremental evaluation makes it fast) and drawn by the viewport with GPU instancing: hundreds of agents cost a
few draw calls. Clips are made relative to the character's root at their first frame, so an agent's placement
puts the character there.

scene.crowd = {"sources": [...], "clips": [...], "agents": [...], "seed": int}
"""
import fnmatch
import math
import os
import time

import numpy as np

from . import mathutil as mu

ROOT_NAMES = ("Main", "RootX_M", "Root_M", "root", "Root", "master", "Master", "Global")


def data(scene):
    c = getattr(scene, "crowd", None)
    if not c:
        c = scene.crowd = {"sources": [], "clips": [], "agents": [], "seed": 1}
    return c


def root_control(rig):
    names = [n.name for n in rig.controls]
    for r in ROOT_NAMES:
        if r in names:
            return r
    top = [n for n in rig.controls if not any(p.is_control for p in _ancestors(n))]
    return top[0].name if top else (names[0] if names else None)


def _ancestors(n):
    p = getattr(n, "parent", None)
    while p is not None:
        yield p
        p = getattr(p, "parent", None)


# ----------------------------------------------------------------------------- sources / clips
def add_source(scene, rig_path, name=None, maya=None):
    c = data(scene)
    for i, s in enumerate(c["sources"]):
        if os.path.normcase(s["rig"]) == os.path.normcase(rig_path):
            return i
    c["sources"].append({"name": name or os.path.basename(rig_path).split("_Rigging")[0].split(".")[0],
                         "rig": rig_path, "maya": maya})
    return len(c["sources"]) - 1


def add_clip(scene, ri, start, end, name=None):
    """Animation of scene character ri over [start, end]: every channel that is animated or not at rest."""
    inst = scene.rigs[ri]
    frames = list(range(int(start), int(end) + 1))
    rest = getattr(inst.rig, "rest_values", {}) or {}
    cols = {}
    for f in frames:
        for cid, v in inst.all_values(f).items():
            cols.setdefault(cid, []).append(float(v))
    vals = {}
    for cid, vs in cols.items():
        a = np.asarray(vs, float)
        if len(a) != len(frames):
            continue
        if np.ptp(a) > 1e-7 or abs(a[0] - rest.get(cid, a[0])) > 1e-7:
            vals[cid] = np.round(a, 6).tolist()
    c = data(scene)
    c["clips"].append({"name": name or "%s_%d_%d" % (inst.namespace.split(":")[-1], start, end),
                       "start": int(start), "end": int(end), "values": vals,
                       "from": inst.namespace, "root": root_control(inst.rig)})
    return len(c["clips"]) - 1


# ----------------------------------------------------------------------------- baking (variant x clip)
_RIGS = {}
_BAKES = {}


def _rig(path):
    r = _RIGS.get(path)
    if r is None:
        from ..engine.adapter import EngineRig
        r = _RIGS[path] = EngineRig(path)
    return r


def bake_key(src, clip):
    return (os.path.normcase(src["rig"]), clip["name"], clip["start"], clip["end"], len(clip["values"]))


def bake(src, clip, progress=None):
    """{"meshes": [{"name", "tris", "P": (nf, nv, 3) f32, "N": (nf, nv, 3) f32, "shading"...}], "nf", "radius"}:
    the variant evaluated with the clip, relative to its root at the first frame."""
    key = bake_key(src, clip)
    b = _BAKES.get(key)
    if b is not None:
        return b
    rig = _rig(src["rig"])
    rest = dict(rig.rest_values)
    rig.apply_values(rest)
    nf = clip["end"] - clip["start"] + 1
    vals = {cid: np.asarray(v, float) for cid, v in clip["values"].items() if cid in rig.channels}
    keep = [mi for mi, m in enumerate(rig.meshes) if m.get("visible", True) is not False]
    Ps = {mi: np.zeros((nf, rig.meshes[mi]["n"], 3), np.float32) for mi in keep}
    Ns = {mi: np.zeros((nf, rig.meshes[mi]["n"], 3), np.float32) for mi in keep}
    root = clip.get("root") or root_control(rig)
    origin = None
    t0 = time.time()
    for k in range(nf):
        rig.apply_values({cid: a[k] for cid, a in vals.items()})
        rig.evaluate(True)
        sn = rig.snapshot()
        if origin is None:
            W = sn["ctrl"].get(root)
            origin = np.asarray(W, float)[3, :3].copy() if W is not None else np.zeros(3)
            origin[1] = 0.0                                    # keep the height: agents stand on their placement
        for mi in keep:
            Ps[mi][k] = np.asarray(sn["mesh"][mi], np.float32) - origin.astype(np.float32)
            Ns[mi][k] = sn["nrm"][mi]
        if progress and (k % 5 == 0 or k == nf - 1):
            progress(k + 1, nf)
    rig.apply_values(rest)
    meshes = []
    rad = 0.0
    for mi in keep:
        m = rig.meshes[mi]
        rad = max(rad, float(np.linalg.norm(Ps[mi].reshape(-1, 3), axis=1).max()))
        meshes.append({"name": m["name"], "tris": np.asarray(m["tris"], np.uint32).reshape(-1), "n": m["n"],
                       "mi": mi, "P": Ps[mi], "N": Ns[mi], "shading": m.get("shading"), "color": m.get("color", [0.62, 0.64, 0.68]),
                       "base_dir": m.get("base_dir", "")})
    b = _BAKES[key] = {"meshes": meshes, "nf": nf, "radius": rad, "time": time.time() - t0,
                       "origin": (origin if origin is not None else np.zeros(3)).tolist()}
    return b


def clear_bakes():
    _BAKES.clear()


# ----------------------------------------------------------------------------- agents
def agent_matrix(pos, yaw, scale=1.0):
    return mu.compose(pos, (0.0, yaw, 0.0), (scale, scale, scale), 0)


def add_agents(scene, points, yaws=None, sources=None, clips=None, offset_range=(0, 0), scale_range=(1.0, 1.0),
               yaw_jitter=0.0, jitter=0.0, seed=None, source_weights=None):
    """New agents on `points` with random variants / clips / time offsets (seeded, reproducible)."""
    c = data(scene)
    if not c["sources"] or not c["clips"]:
        raise ValueError("add at least one variant (source) and one clip first")
    rng = np.random.RandomState(c.get("seed", 1) if seed is None else seed)
    srcs = list(range(len(c["sources"]))) if sources is None else list(sources)
    cls = list(range(len(c["clips"]))) if clips is None else list(clips)
    w = None
    if source_weights is not None:
        w = np.asarray(source_weights, float); w = w / w.sum()
    out = []
    nid = max([a["id"] for a in c["agents"]] + [0]) + 1
    for i, p in enumerate(points):
        p = np.asarray(p, float) + (rng.uniform(-jitter, jitter, 3) * [1, 0, 1] if jitter else 0.0)
        yaw = (yaws[i] if yaws is not None else rng.uniform(-math.pi, math.pi)) + rng.uniform(-yaw_jitter, yaw_jitter)
        sc = rng.uniform(*scale_range)
        a = {"id": nid, "source": int(srcs[rng.choice(len(srcs), p=w)] if w is not None else srcs[rng.randint(len(srcs))]),
             "clip": int(cls[rng.randint(len(cls))]), "M": agent_matrix(p, yaw, sc).reshape(-1).tolist(),
             "offset": int(rng.randint(offset_range[0], offset_range[1] + 1)) if offset_range[1] > offset_range[0] else int(offset_range[0]),
             "speed": 1.0}
        nid += 1
        c["agents"].append(a)
        out.append(a["id"])
    c["seed"] = int(rng.randint(1, 2 ** 31 - 1))
    return out


def agent_frame(a, clip, frame):
    """Clip frame index the agent shows at a scene frame (clips loop)."""
    n = clip["end"] - clip["start"] + 1
    return int(math.floor((frame - 1) * a.get("speed", 1.0) + a.get("offset", 0))) % max(n, 1)


def swap(scene, ids, source=None, clip=None, randomize=False, seed=None):
    """Change the variant and / or clip of agents (randomize: a random one each)."""
    c = data(scene)
    rng = np.random.RandomState(seed if seed is not None else c.get("seed", 1))
    idset = set(ids)
    for a in c["agents"]:
        if a["id"] not in idset:
            continue
        if source is not None:
            a["source"] = int(source)
        elif randomize == "source":
            a["source"] = int(rng.randint(len(c["sources"])))
        if clip is not None:
            a["clip"] = int(clip)
        elif randomize == "clip":
            a["clip"] = int(rng.randint(len(c["clips"])))
        if randomize == "offset":
            n = c["clips"][a["clip"]]["end"] - c["clips"][a["clip"]]["start"] + 1
            a["offset"] = int(rng.randint(0, max(n, 1)))
    c["seed"] = int(rng.randint(1, 2 ** 31 - 1))


def delete_agents(scene, ids):
    c = data(scene)
    idset = set(ids)
    c["agents"] = [a for a in c["agents"] if a["id"] not in idset]


# ----------------------------------------------------------------------------- scatter
def scatter_area(center, size, count, min_dist=0.0, seed=1):
    """Random points on a rectangle of the ground (x, z), at least min_dist apart (dart throwing)."""
    rng = np.random.RandomState(seed)
    cx, cy, cz = center
    pts = []
    tries = 0
    while len(pts) < count and tries < count * 60:
        tries += 1
        p = np.array([cx + rng.uniform(-size[0] / 2, size[0] / 2), cy, cz + rng.uniform(-size[1] / 2, size[1] / 2)])
        if min_dist > 0 and pts and np.min(np.linalg.norm(np.asarray(pts) - p, axis=1)) < min_dist:
            continue
        pts.append(p)
    return np.asarray(pts)


def face_yaws(points, target):
    """Yaw for each point so the character (looking down +Z) faces the target point."""
    d = np.asarray(target, float)[None] - np.asarray(points, float)
    return np.arctan2(d[:, 0], d[:, 2])


def set_object_pivots(viewport, pattern="*", only_visible=True, place="pivot"):
    """World pivots of the set objects whose path matches `pattern` (e.g. "*seat*", "*chair*"), with the
    object's override / Alembic motion: [(path, pivot)]."""
    out = []
    vis = viewport._mesh_visibility() if only_visible else None
    pats = [p.strip() for p in pattern.split(",") if p.strip()] or ["*"]
    for k, g in enumerate(viewport.mesh_gpu):
        if not g.get("static"):
            continue
        path = g.get("path", "")
        leaf = path.split("/")[-1].split(":")[-1]
        if not any(fnmatch.fnmatch(path.lower(), p.lower()) or fnmatch.fnmatch(leaf.lower(), p.lower()) for p in pats):
            continue
        if vis is not None and not vis[k]:
            continue
        M = viewport.set_matrix(g)
        pv = (np.r_[np.asarray(g["pivot"], float)[:3], 1.0] @ M)[:3]
        bb = g.get("bbox")
        if place in ("bottom", "top") and bb is not None:
            ys = (np.asarray(bb, float) @ M)[:, 1]
            pv[1] = ys.min() if place == "bottom" else ys.max()
        out.append((path, pv))
    return out


# ----------------------------------------------------------------------------- save
def serialize(c):
    return c


def summary(c):
    by = {}
    for a in c["agents"]:
        by[(a["source"], a["clip"])] = by.get((a["source"], a["clip"]), 0) + 1
    return by
