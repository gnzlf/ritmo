"""Animated geometry of referenced sets / props / caches (Alembic, USD, FBX), evaluated at any time.

A loader marks a mesh that moves or deforms with md["deform"] = {"fmt": "abc" | "usd" | "fbx", "file", ...} (plain
data: it survives the set disk cache). points(md, t) gives its world points at t seconds, one per face corner and in
the order of md["points"], so the viewport, Cycles and exports only swap the points. The files are opened once and
kept (a cache of the last ones used).
"""
import collections
import threading

import numpy as np

_OPEN = collections.OrderedDict()           # (fmt, file) -> reader
_LOCK = threading.Lock()
_MAX_OPEN = 8


def _reader(fmt, path):
    key = (fmt, path)
    with _LOCK:
        r = _OPEN.get(key)
        if r is not None:
            _OPEN.move_to_end(key)
            return r
    if fmt == "abc":
        from .abc_scene import Scene
        r = Scene(path)
    elif fmt == "usd":
        from . import usd
        r = usd.Animated(path)
    elif fmt == "fbx":
        from . import fbx
        r = fbx.Animated(path)
    else:
        return None
    with _LOCK:
        _OPEN[key] = r
        while len(_OPEN) > _MAX_OPEN:
            _OPEN.popitem(last=False)
    return r


def forget(path=None):
    """Drop the open readers (all, or the ones of one file): the file changed on disk."""
    with _LOCK:
        for k in [k for k in _OPEN if path is None or k[1] == path]:
            del _OPEN[k]


def is_animated(md):
    return bool(md.get("deform"))


def points(md, t):
    """World points of an animated mesh at t seconds (float32, one per face corner), or None."""
    d = md.get("deform")
    if not d:
        return None
    try:
        r = _reader(d["fmt"], d["file"])
        if r is None:
            return None
        if d["fmt"] == "abc":
            P = r.points_at(d["obj"], t)
        else:
            P = r.points_at(d, t)
    except Exception:
        import traceback
        traceback.print_exc()
        return None
    if P is None or len(P) != len(md["points"]):
        return None
    return np.asarray(P, np.float32)


def normals(md, P):
    """Smooth normals of the corners for points P: averaged over the corners of the same vertex (corner_vert),
    flat per face when the loader did not give the vertices."""
    tris = np.asarray(md["tris"], np.int64).reshape(-1, 3)
    fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    cv = md.get("corner_vert")
    if cv is not None and len(cv) == len(P):
        nv = int(cv.max()) + 1 if len(cv) else 0
        acc = np.zeros((nv, 3))
        for k in range(3):
            np.add.at(acc, cv[tris[:, k]], fn)
        N = acc[cv]
    else:
        N = np.zeros((len(P), 3))
        for k in range(3):
            np.add.at(N, tris[:, k], fn)
    ln = np.linalg.norm(N, axis=1, keepdims=True)
    return (N / np.where(ln < 1e-20, 1.0, ln)).astype(np.float32)
