"""File > Import (Maya's Import, not Reference) of Alembic / FBX / USD.

Meshes that do not move become polygon models of the scene: editable like any toolanim model, with translate /
rotate / scale / visibility in the Channel Box and saved inside the .toolanim file. Meshes that deform or move
(simulations, caches) keep reading their animation from the file, as Maya's AlembicNode does, but stay in the
scene as an imported group that moves freely (no Set Dressing, not listed as a reference)."""
import os

import numpy as np


def model_mesh(md):
    """A loaded mesh (one point per face corner, fan triangles, triangle -> polygon) -> a model mesh dict
    {"points", "faces", "uvs", "fuv"} with shared vertices and Maya's polygons back."""
    P = np.asarray(md["points"], float).reshape(-1, 3)
    T = np.asarray(md["tris"], np.int64).reshape(-1, 3)
    cv = md.get("corner_vert")
    if cv is None or len(cv) != len(P):
        _u, first, cv = np.unique(np.round(P, 6), axis=0, return_index=True, return_inverse=True)
        cv = cv.reshape(-1)
    cv = np.asarray(cv, np.int64)
    nv = int(cv.max()) + 1 if len(cv) else 0
    V = np.zeros((nv, 3))
    V[cv] = P                                          # every corner of a vertex has its position
    tf = md.get("tri_face")
    faces_c = []                                       # corners of each polygon
    if tf is not None and len(tf) == len(T):
        tf = np.asarray(tf, np.int64)
        order = np.argsort(tf, kind="stable")
        bounds = np.flatnonzero(np.diff(tf[order])) + 1
        for grp in np.split(order, bounds):
            t0 = T[grp[0]]
            poly = [int(t0[0]), int(t0[1]), int(t0[2])]
            fan = True
            for ti in grp[1:]:
                t = T[ti]
                if t[0] != poly[0] or t[1] != poly[-1]:
                    fan = False
                    break
                poly.append(int(t[2]))
            if fan:
                faces_c.append(poly)
            else:                                      # not a fan: its triangles as they are
                faces_c += [[int(a) for a in T[ti]] for ti in grp]
    else:
        faces_c = [[int(a) for a in t] for t in T]
    out = {"points": np.round(V, 6).tolist(), "faces": [[int(cv[c]) for c in f] for f in faces_c]}
    uv = md.get("uv")
    if uv is not None and len(uv) == len(P):
        uv = np.asarray(uv, float).reshape(-1, 2)
        # corners of the same vertex with the same UV share a UV point (shells stay connected)
        key = np.c_[cv, np.round(uv, 6)]
        _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        out["uvs"] = np.round(uv[first], 6).tolist()
        out["fuv"] = [[int(inv[c]) for c in f] for f in faces_c]
    return out


def split(meshes):
    """(static meshes, animated meshes) of a loaded file."""
    from . import animcache
    static, anim = [], []
    for m in meshes:
        (anim if animcache.is_animated(m) or m.get("anim") is not None or m.get("vis") is not None else static).append(m)
    return static, anim


def base_name(m):
    n = (m.get("path") or m.get("name") or "mesh").rstrip("/").rsplit("/", 1)[-1].rsplit("|", 1)[-1]
    return "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in n) or "mesh"
