"""Set / prop / camera references: one entry point for FBX, Alembic and USD, plus per-object overrides."""
import math
import os
import re

import numpy as np

SET_FILTER = "Sets and props (*.fbx *.abc *.usd *.usda *.usdc *.usdz)"


def _apply_materials(meshes, side):
    """Alembic exported from a Maya shot: colours / textures from the sidecar written next to it."""
    if not os.path.exists(side):
        return
    import json
    with open(side) as f:
        mm = json.load(f)
    excl = set(mm.get("exclude") or ())
    if excl:
        # meshes of other references (a rig parented under the set's group) are not part of this set
        meshes[:] = [m for m in meshes if m.get("path") not in excl]
    hidden = mm.get("hiddenFaces") or {}
    for m in meshes:
        hf = hidden.get(m["name"].split(":")[-1])
        if hf and m.get("tri_face") is not None:
            # faces hidden in Maya (Hide > Faces) are not drawn there: drop their triangles
            keep = ~np.isin(m["tri_face"], np.asarray(hf, np.int64))
            m["tris"] = m["tris"][keep]; m["tri_mat"] = m["tri_mat"][keep]; m["tri_face"] = m["tri_face"][keep]
        mats = []
        for mat in m["materials"]:
            info = mm["sets"].get(mat["name"].split(":")[-1])
            if info is None and mat["name"] == "default":
                info = mm["meshes"].get(m["name"].split(":")[-1])
            mats.append(dict(mat, color=info["color"], texture=info["texture"]) if info else mat)
        m["materials"] = mats


SET_CACHE_VERSION = 2      # bump when the meshes read from an Alembic change shape (2: deforming caches)


def _cache_file(path):
    import hashlib
    from ..app_paths import data_dir
    parts = []
    for f in (path, path + ".materials.json"):
        try:
            st = os.stat(f)
            parts.append("%d|%d" % (st.st_size, st.st_mtime_ns))
        except OSError:
            parts.append("-")
    h = hashlib.sha1(("%s|%s|v%d" % (os.path.normcase(os.path.abspath(path)), "|".join(parts),
                                     SET_CACHE_VERSION)).encode()).hexdigest()[:16]
    d = os.path.join(data_dir(), "maya_cache", "sets")
    return os.path.join(d, "%s_%s.pkl" % (os.path.splitext(os.path.basename(path))[0][:40], h))


def _disk_cache(path, value=None):
    """The meshes of an Alembic already read, kept next to the Maya cache: a set opens at once the next time.
    Keyed by the file's size and date, so a new export is read again."""
    import pickle
    if os.environ.get("TOOLANIM_NO_SET_CACHE"):
        return None
    try:
        f = _cache_file(path)
        if value is None:
            if not os.path.exists(f):
                return None
            with open(f, "rb") as fh:
                return pickle.load(fh)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + ".tmp"
        with open(tmp, "wb") as fh:
            pickle.dump(value, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, f)
    except Exception:          # a cache never stops a set from loading
        return None
    return None


def load(path):
    """(meshes, cameras) in Maya units. Meshes carry a stable 'path' used to key overrides."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        from . import fbx
        return fbx.load(path)[0], []
    if ext == ".abc":
        cached = _disk_cache(path)
        if cached is not None:
            return cached
        from .abc_scene import Scene
        sc = Scene(path)
        meshes = sc.meshes(None)
        _apply_materials(meshes, path + ".materials.json")
        res = (meshes, sc.cameras())
        _disk_cache(path, res)
        return res
    if ext in (".usd", ".usda", ".usdc", ".usdz"):
        from . import usd
        return usd.load(path)
    raise ValueError("unsupported reference format: %s" % ext)


def load_cameras(path, fps=24.0):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".abc":
        from .abc_scene import Scene
        return Scene(path).cameras(fps)
    if ext in (".usd", ".usda", ".usdc", ".usdz"):
        from . import usd
        return usd.load(path)[1]
    if ext == ".rcam" or path.endswith(".rcam.json"):
        import json
        d = json.load(open(path, encoding="utf-8"))
        res = []
        skip = {"m", "fl", "hfa", "vfa", "near", "far"}
        for c in d.get("cameras", []):
            # 7th element: the rest of Maya's camera attributes (film fit, offsets, overscan, pan/zoom, DoF...)
            res.append({"name": c["name"], "path": c["name"], "resolution": d.get("resolution"),
                        "samples": {float(f): (np.asarray(s["m"], float).reshape(4, 4), s["fl"], s["hfa"], s["vfa"],
                                               s.get("near", 0.1), s.get("far", 100000.0),
                                               {**(c.get("static") or {}), **{k: v for k, v in s.items() if k not in skip}})
                                    for f, s in c["samples"].items()}})
        return res
    raise ValueError("cameras are read from Alembic, USD or .rcam.json files")


# ----------------------------------------------------------------------------- overrides
def euler_xyz(r):
    rx, ry, rz = [math.radians(a) for a in r]
    X = np.array([[1, 0, 0], [0, math.cos(rx), math.sin(rx)], [0, -math.sin(rx), math.cos(rx)]])
    Y = np.array([[math.cos(ry), 0, -math.sin(ry)], [0, 1, 0], [math.sin(ry), 0, math.cos(ry)]])
    Z = np.array([[math.cos(rz), math.sin(rz), 0], [-math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    return X @ Y @ Z      # row-vector, x applied first (Maya xyz)


def override_matrix(ov, pivot):
    """Row-vector world delta for an override {t, r (deg), s} applied about the object's pivot."""
    t = np.asarray(ov.get("t", [0, 0, 0]), float)
    r = ov.get("r", [0, 0, 0])
    s = np.asarray(ov.get("s", [1, 1, 1]), float)
    M = np.identity(4)
    M[:3, :3] = np.diag(s) @ euler_xyz(r)
    A = np.identity(4); A[3, :3] = -np.asarray(pivot, float)
    B = np.identity(4); B[3, :3] = np.asarray(pivot, float) + t
    return A @ M @ B


def mesh_pivot(points):
    p = np.asarray(points, float)
    if len(p) == 0:
        return np.zeros(3)
    lo, hi = p.min(0), p.max(0)
    return np.array([(lo[0] + hi[0]) * 0.5, lo[1], (lo[2] + hi[2]) * 0.5])    # bottom centre (like a prop's pivot)


# ----------------------------------------------------------------------------- versions
_VER = re.compile(r"^(.*?)([._-]v)(\d+)(.*)$", re.IGNORECASE)


def latest_version(path):
    """Newest sibling file that only differs in its version number (name_v003.abc -> name_v007.abc)."""
    d, base = os.path.split(path)
    m = _VER.match(base)
    if not m or not os.path.isdir(d):
        return None
    pre, sep, num, post = m.groups()
    best, bestn = None, int(num)
    for f in os.listdir(d):
        mm = _VER.match(f)
        if mm and mm.group(1) == pre and mm.group(4) == post and int(mm.group(3)) > bestn:
            best, bestn = os.path.join(d, f), int(mm.group(3))
    return best
