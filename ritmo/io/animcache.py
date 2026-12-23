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
    flat per face when the loader did not give the vertices. A compiled kernel does the sums (np.add.at took most
    of the time of a deforming cache: ~80 ms a frame for a 20 MB cloth Alembic, ~2 ms now)."""
    tris = md.get("_tris64")
    if tris is None:
        tris = md["_tris64"] = np.ascontiguousarray(np.asarray(md["tris"], np.int64).reshape(-1, 3))
    P = np.ascontiguousarray(P, np.float64)
    cv = md.get("corner_vert")
    if cv is not None and len(cv) == len(P):
        cvi = md.get("_cv64")
        if cvi is None:
            cvi = md["_cv64"] = np.ascontiguousarray(np.asarray(cv, np.int64))
        nv = int(cvi.max()) + 1 if len(cvi) else 0
    else:
        cvi = np.arange(len(P), dtype=np.int64)
        nv = len(P)
    return _normals_kernel(P, tris, cvi, nv)


def _normals_kernel(P, tris, cv, nv):
    global _normals_kernel
    try:
        from numba import njit

        @njit(cache=True, error_model="numpy")
        def k(P, tris, cv, nv):
            acc = np.zeros((nv, 3))
            for t in range(tris.shape[0]):
                a, b, c = tris[t, 0], tris[t, 1], tris[t, 2]
                ux = P[b, 0] - P[a, 0]; uy = P[b, 1] - P[a, 1]; uz = P[b, 2] - P[a, 2]
                vx = P[c, 0] - P[a, 0]; vy = P[c, 1] - P[a, 1]; vz = P[c, 2] - P[a, 2]
                nx = uy * vz - uz * vy; ny = uz * vx - ux * vz; nz = ux * vy - uy * vx
                for q in (a, b, c):
                    i = cv[q]
                    acc[i, 0] += nx; acc[i, 1] += ny; acc[i, 2] += nz
            out = np.empty((P.shape[0], 3), np.float32)
            for q in range(P.shape[0]):
                i = cv[q]
                x, y, z = acc[i, 0], acc[i, 1], acc[i, 2]
                ln = (x * x + y * y + z * z) ** 0.5
                if ln < 1e-20:
                    ln = 1.0
                out[q, 0] = x / ln; out[q, 1] = y / ln; out[q, 2] = z / ln
            return out
        _normals_kernel = k
    except Exception:                       # no numba: the same with numpy
        def k(P, tris, cv, nv):
            fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
            idx = cv[tris].reshape(-1)
            w = np.repeat(fn, 3, axis=0)
            acc = np.stack([np.bincount(idx, w[:, j], minlength=nv) for j in range(3)], 1)
            N = acc[cv]
            ln = np.linalg.norm(N, axis=1, keepdims=True)
            return (N / np.where(ln < 1e-20, 1.0, ln)).astype(np.float32)
        _normals_kernel = k
    return _normals_kernel(P, tris, cv, nv)
