"""Alembic scene extraction on top of the Ogawa reader: world transforms (animated), meshes, cameras."""
import math

import numpy as np

from .alembic import Archive


def _rot_col(axis, deg):
    a = np.asarray(axis, float); n = np.linalg.norm(a)
    if n < 1e-12:
        return np.identity(3)
    x, y, z = a / n; t = math.radians(deg); c, s = math.cos(t), math.sin(t); C = 1 - c
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


def _op_matrix(kind, v):
    """Row-vector 4x4 of one Alembic xform op (0 scale, 1 translate, 2 rotate axis/angle, 3 matrix, 4-6 rotate X/Y/Z)."""
    m = np.identity(4)
    if kind == 0:
        m[0, 0], m[1, 1], m[2, 2] = v[0], v[1], v[2]
    elif kind == 1:
        m[3, :3] = v[:3]
    elif kind == 2:
        m[:3, :3] = _rot_col(v[:3], v[3]).T
    elif kind == 3:
        m = np.asarray(v[:16], float).reshape(4, 4)
    elif kind in (4, 5, 6):
        ax = [0.0, 0.0, 0.0]; ax[kind - 4] = 1.0
        m[:3, :3] = _rot_col(ax, v[0]).T
    return m


_NVALS = {0: 3, 1: 3, 2: 4, 3: 16, 4: 1, 5: 1, 6: 1}


class Scene:
    """Alembic archive with world-space evaluation at a time in seconds (None = first sample)."""

    def __init__(self, path):
        self.a = Archive(path)
        self.path = path

    def _sample(self, p, t, interp=False):
        if p is None:
            return None
        if p.nsamples <= 1 or t is None:
            return self.a.read(p, 0)
        i0, i1, f = self.a.sample_index(p, t)
        v0 = self.a.read(p, i0)
        if interp and i1 != i0 and f > 0 and p.pod in (10, 11):
            v1 = self.a.read(p, i1)
            if v1 is not None and np.shape(v0) == np.shape(v1):
                return v0 * (1 - f) + v1 * f
        return v0

    def _xform(self, obj, t):
        x = obj.props.get(".xform") if obj.props else None
        if x is None or not x.children:
            return np.identity(4), True
        ch = x.children
        ops = self._sample(ch.get(".ops"), t)
        vals = self._sample(ch.get(".vals"), t, interp=True)
        inherits = self._sample(ch.get(".inherits"), t)
        inh = True if inherits is None or len(np.atleast_1d(inherits)) == 0 else bool(np.atleast_1d(inherits)[0])
        if ops is None:
            return np.identity(4), inh
        ops = np.atleast_1d(ops).ravel()
        vals = np.atleast_1d(vals).ravel() if vals is not None else np.zeros(0)
        m = np.identity(4); k = 0
        for op in ops:
            kind = int(op) >> 4
            n = _NVALS.get(kind, 0)
            v = vals[k:k + n] if k + n <= len(vals) else np.zeros(n)
            k += n
            m = _op_matrix(kind, v) @ m
        return m, inh

    def world(self, obj, t):
        """World matrix of obj at time t. Parents are shared by many meshes: each (node, time) is computed once."""
        cache = self.__dict__.setdefault("_world_cache", {})
        key = (id(obj), t)
        m = cache.get(key)
        if m is not None:
            return m
        if obj is None or not obj.name:
            m = np.identity(4)
        else:
            m = self.world(obj.parent, t)
            if obj.schema.startswith("AbcGeom_Xform"):
                local, inh = self._xform(obj, t)
                m = local @ m if inh else local
        cache[key] = m
        return m

    def times(self):
        """Every time (seconds) where some property has a sample."""
        ts = set()

        def visit(props):
            for p in (props or {}).values():
                if p.children:
                    visit(p.children)
                elif p.nsamples > 1:
                    for i in range(p.nsamples):
                        ts.add(round(self.a.sample_time(p.tsi, i), 9))
        for o, _ in self.a.walk():
            visit(o.props)
        return sorted(ts)

    # ---------------------------------------------------------------- meshes
    def meshes(self, t=None):
        out = []
        for o, _ in self.a.walk():
            if not o.schema.startswith("AbcGeom_PolyMesh"):
                continue
            g = o.props.get(".geom")
            if g is None or not g.children:
                continue
            G = g.children
            P = self._sample(G.get("P"), t, interp=True)
            fi = self._sample(G.get(".faceIndices"), t)
            fc = self._sample(G.get(".faceCounts"), t)
            if P is None or fi is None or fc is None or len(fc) == 0:
                continue
            P = np.asarray(P, float).reshape(-1, 3)
            fi = np.asarray(fi, np.int64).ravel(); fc = np.asarray(fc, np.int64).ravel()
            # Alembic stores polygons clockwise: reverse each face to recover the Maya winding
            starts = np.r_[0, np.cumsum(fc)[:-1]]
            corner = np.arange(len(fi))
            face_of = np.repeat(np.arange(len(fc)), fc)
            rev = starts[face_of] + (fc[face_of] - 1 - (corner - starts[face_of]))
            verts = fi[rev]

            def facevarying(prop):
                if prop is None:
                    return None
                if prop.ptype == 0 and prop.children is not None:     # indexed (.vals, .indices)
                    vals = self._sample(prop.children.get(".vals"), t)
                    idx = self._sample(prop.children.get(".indices"), t)
                    if vals is None:
                        return None
                    vals = np.asarray(vals, float)
                    if idx is not None and len(idx) == len(fi):
                        data = vals[np.asarray(idx, np.int64)]
                    else:
                        data = vals
                else:
                    data = self._sample(prop, t)
                    data = np.asarray(data, float) if data is not None else None
                if data is None:
                    return None
                if len(data) == len(fi):
                    return data[rev]
                if len(data) == len(P):
                    return data[verts]
                return None
            uv = facevarying(G.get("uv"))
            N = facevarying(G.get("N"))
            W = self.world(o, t)
            pts = (np.c_[P[verts], np.ones(len(verts))] @ W)[:, :3]
            if N is not None:
                N = np.asarray(N, float).reshape(-1, 3) @ np.linalg.inv(W[:3, :3]).T
                N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
            nt_per = np.maximum(fc - 2, 0)
            poly_rep = np.repeat(np.arange(len(fc)), nt_per)
            first = np.repeat(np.cumsum(np.r_[0, nt_per[:-1]]), nt_per)
            k = np.arange(len(poly_rep)) - first + 1
            s0 = starts[poly_rep]
            tri = np.stack([s0, s0 + k, s0 + k + 1], 1).astype(np.int64)
            mats = []
            face_mat = np.zeros(len(fc), np.int64)
            for c in o.children:
                if c.schema.startswith("AbcGeom_FaceSet"):
                    fs = c.props.get(".faceset")
                    faces = self._sample(fs.children.get(".faces"), t) if fs is not None and fs.children else None
                    if faces is not None:
                        mats.append({"name": c.name, "color": [0.7, 0.7, 0.7], "texture": None})
                        face_mat[np.clip(np.asarray(faces, np.int64), 0, len(fc) - 1)] = len(mats) - 1
            if not mats:
                mats = [{"name": "default", "color": [0.7, 0.7, 0.7], "texture": None}]
            if np.linalg.det(W[:3, :3]) < 0:
                tri = tri[:, ::-1]
            xf = o.parent if o.parent is not None and o.parent.name else o
            md = {"name": xf.name, "path": xf.path, "points": pts.astype(np.float32), "tris": tri,
                  "normals": None if N is None else N.astype(np.float32),
                  "uv": None if uv is None else np.asarray(uv, np.float32).reshape(-1, 2),
                  "tri_mat": face_mat[poly_rep], "tri_face": poly_rep, "materials": mats}
            vis = self._visibility(o)
            if vis is not None:
                md["vis"] = vis
            if t is None:
                if G.get("P") is not None and G["P"].nsamples > 1:
                    # a deforming cache (character, cloth): its points are read again at every frame
                    md["deform"] = {"fmt": "abc", "file": self.path, "obj": o.path}
                    md["corner_vert"] = verts.astype(np.int64)
                else:          # rigid animation of the transforms: per-sample delta from the loaded pose
                    anim = self._rigid_anim(o, W)
                    if anim is not None:
                        md["anim"] = anim
            out.append(md)
        return out

    def _visibility(self, obj):
        """(times, 0/1 array) of the object's visibility combined with its parents', or None if always visible."""
        chain = []
        o = obj
        while o is not None and o.name:
            p = (o.props or {}).get("visible")
            if p is not None:
                chain.append(p)
            o = o.parent
        if not chain:
            return None
        ts = self.__dict__.get("_times_cache")
        if ts is None:
            ts = self._times_cache = self.times()
        ts = ts or [0.0]
        out = np.ones(len(ts), np.int8)
        for p in chain:
            for k, tt in enumerate(ts):
                v = self._sample(p, tt)
                v = int(np.atleast_1d(v)[0]) if v is not None and np.size(v) else -1
                if v == 0:
                    out[k] = 0
        if out.all():
            return None
        return np.asarray(ts, float), out

    def points_at(self, obj_path, t):
        """World points of a mesh at time t (seconds), one per face corner, in the order meshes() gives them."""
        objs = self.__dict__.get("_by_path")
        if objs is None:
            objs = self._by_path = {o.path: o for o, _ in self.a.walk()}
        o = objs.get(obj_path)
        if o is None:
            return None
        G = o.props[".geom"].children
        vc = self.__dict__.setdefault("_verts", {})
        verts = vc.get(obj_path)
        if verts is None:
            fi = np.asarray(self._sample(G.get(".faceIndices"), None), np.int64).ravel()
            fc = np.asarray(self._sample(G.get(".faceCounts"), None), np.int64).ravel()
            starts = np.r_[0, np.cumsum(fc)[:-1]]
            corner = np.arange(len(fi)); face_of = np.repeat(np.arange(len(fc)), fc)
            verts = vc[obj_path] = fi[starts[face_of] + (fc[face_of] - 1 - (corner - starts[face_of]))]
        P = np.asarray(self._sample(G.get("P"), t, interp=True), float).reshape(-1, 3)
        if len(P) <= int(verts.max(initial=-1)):
            return None                       # the topology changed (a fluid / particles): not played here
        wc = self.__dict__.get("_world_cache")
        if wc is not None and len(wc) > 20000:
            wc.clear()
        W = self.world(o, t)
        return (np.c_[P[verts], np.ones(len(verts))] @ W)[:, :3].astype(np.float32)

    def _rigid_anim(self, obj, W0):
        """(times in seconds, row-vector deltas D with pts_t = pts_loaded @ D) or None when it does not move."""
        ts = self.__dict__.get("_times_cache")
        if ts is None:
            ts = self._times_cache = self.times()
        if len(ts) < 2:
            return None
        inv0 = np.linalg.inv(W0)
        D = np.array([inv0 @ self.world(obj, tt) for tt in ts])
        if np.abs(D - np.identity(4)).max() < 1e-9:
            return None
        return np.asarray(ts, float), D

    # ---------------------------------------------------------------- cameras
    def cameras(self, fps=24.0):
        """[{name, path, samples: {frame: (world 4x4 row-vector, focal mm, h aperture in, v aperture in, near, far)}}]"""
        res = []
        times = self.times() or [0.0]
        for o, _ in self.a.walk():
            if not o.schema.startswith("AbcGeom_Camera"):
                continue
            g = o.props.get(".geom")
            core = g.children.get(".core") if g is not None and g.children else None
            samples = {}
            for t in times:
                c = self._sample(core, t, interp=True)
                c = np.asarray(c, float).ravel() if c is not None else \
                    np.array([35, 3.6, 0, 2.4, 0, 1, 0, 0, 0, 0, 5.6, 5, 0, 0, 0.1, 100000.0])
                W = self.world(o, t)
                samples[round(t * fps, 4)] = (W, float(c[0]), float(c[1]) / 2.54, float(c[3]) / 2.54,
                                              float(c[14]), float(c[15]))
            xf = o.parent if o.parent is not None and o.parent.name else o
            res.append({"name": xf.name, "path": o.path, "samples": samples})
        return res
