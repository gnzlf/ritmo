"""Pure-Python Alembic (Ogawa) writer: animated polygon meshes under transforms, the layout Maya's AbcExport writes.

No Maya and no Alembic library: the file is built block by block as AbcCoreOgawa lays it out (checked against files
written by Maya 2024's AbcExport, Alembic 1.8.3):

* Ogawa: "Ogawa", frozen byte, version 1, the root group offset; groups (child offset tables) and data blocks
  (size + bytes, high bit set in the offset). Groups are written after their children.
* Archive: [file version, library version, top object, archive metadata, time samplings, indexed metadata].
* Object group: [properties compound, child objects..., child headers + 32-byte hash].
* Compound property group: [property groups..., property headers]; scalar property: one data block per stored
  sample; array property: (data, dimensions) per stored sample. Samples start with a 16-byte key. A property
  whose samples never change stores one sample (Alembic's "constant" flag).
* PolyMesh (AbcGeom_PolyMesh_v1): .selfBnds, P, .faceIndices, .faceCounts, uv (.vals / .indices, face varying),
  N (face varying). Faces are written in Alembic's winding, reversed from Maya's, as AbcExport does.
* Xform (AbcGeom_Xform_v3): one matrix op (.ops, .vals, .inherits, isNotConstantIdentity, .animChans).
"""
import hashlib
import struct
import time

import numpy as np

from ..native import mod as _native

DATA_BIT = 0x8000000000000000
LIBRARY_VERSION = 10803                 # Alembic 1.8.3, as Maya 2024 writes
POD = {"bool": 0, "uint8": 1, "int8": 2, "uint16": 3, "int16": 4, "uint32": 5, "int32": 6, "uint64": 7,
       "int64": 8, "float16": 9, "float32": 10, "float64": 11, "string": 12}
NP = {0: np.bool_, 1: np.uint8, 2: np.int8, 3: np.uint16, 4: np.int16, 5: np.uint32, 6: np.int32, 7: np.uint64,
      8: np.int64, 10: np.float32, 11: np.float64}
POD_BYTES = {0: 1, 1: 1, 2: 1, 3: 2, 4: 2, 5: 4, 6: 4, 7: 8, 8: 8, 9: 2, 10: 4, 11: 8}

META_XFORM_OBJ = "schema=AbcGeom_Xform_v3;schemaObjTitle=AbcGeom_Xform_v3:.xform"
META_XFORM = "schema=AbcGeom_Xform_v3"
META_MESH_OBJ = "schema=AbcGeom_PolyMesh_v1;schemaBaseType=AbcGeom_GeomBase_v1;schemaObjTitle=AbcGeom_PolyMesh_v1:.geom"
META_MESH = "schema=AbcGeom_PolyMesh_v1;schemaBaseType=AbcGeom_GeomBase_v1"
META_BOX = "interpretation=box"
META_POINT = "geoScope=vtx;interpretation=point"
META_UV = "arrayExtent=1;geoScope=fvr;interpretation=vector;isGeomParam=true;podExtent=2;podName=float32_t"
META_N = "arrayExtent=1;geoScope=fvr;interpretation=normal;isGeomParam=true;podExtent=3;podName=float32_t"
IDENTITY = tuple(float(x) for x in np.identity(4).reshape(-1))


# ----------------------------------------------------------------------------- Ogawa blocks
class Ogawa:
    def __init__(self, path):
        self.f = open(path, "wb")
        self.f.write(b"Ogawa\x00\x00\x01" + struct.pack("<Q", 0))     # frozen = 0 while writing
        self.pos = 16

    def data(self, b):
        if not b:
            return DATA_BIT
        off = self.pos
        self.f.write(struct.pack("<Q", len(b))); self.f.write(b)
        self.pos += 8 + len(b)
        return off | DATA_BIT

    def group(self, kids):
        if not kids:
            return 0
        off = self.pos
        self.f.write(struct.pack("<Q%dQ" % len(kids), len(kids), *kids))
        self.pos += 8 + 8 * len(kids)
        return off

    def close(self, root):
        self.f.seek(5); self.f.write(b"\xff")                         # frozen: the file is complete
        self.f.seek(8); self.f.write(struct.pack("<Q", root))
        self.f.close()


def _key(raw, pod):
    """The 16-byte sample key (readers only use it to share identical samples)."""
    return hashlib.md5(bytes([pod]) + raw).digest()


class _Meta:
    """Indexed metadata (archive level): small strings get an index byte, the others are written inline."""

    def __init__(self):
        self.items = [""]
        self.index = {"": 0}

    def get(self, s):
        if s in self.index:
            return self.index[s]
        if len(s) < 256 and len(self.items) < 255:
            self.index[s] = len(self.items)
            self.items.append(s)
            return self.index[s]
        return 0xff

    def block(self):
        out = bytearray()
        for s in self.items[1:]:
            b = s.encode("utf-8")
            out += bytes([len(b)]) + b
        return bytes(out)


# ----------------------------------------------------------------------------- properties
class Property:
    """A scalar or array property whose samples are written as they come (dedupe of unchanged samples)."""

    def __init__(self, og, name, pod, extent=1, array=False, meta="", tsi=0, scalar_like=False):
        self.og, self.name, self.pod, self.extent = og, name, POD[pod], extent
        self.array, self.meta, self.tsi, self.scalar_like = array, meta, tsi, scalar_like
        self.kids = []                 # stored sample blocks
        self.n = 0                     # samples given
        self.first = self.last = 0     # Alembic's first / last changed index
        self.prev = None
        self.homog = True
        self.size0 = None

    def _raw(self, value):
        if self.pod == 12:
            vals = value if isinstance(value, (list, tuple)) else [value]
            return b"".join(str(v).encode("utf-8") + b"\0" for v in vals)
        return np.ascontiguousarray(value, NP[self.pod]).tobytes()

    def add(self, value):
        """One more sample. Stored as Alembic does: sample 0, then every sample from the first change to the last
        one (unchanged samples after the last change read the last stored sample)."""
        raw = self._raw(value)
        n = len(raw) // max(1, POD_BYTES.get(self.pod, 1) * self.extent) if self.pod != 12 else 1
        if self.size0 is None:
            self.size0 = n
        elif n != self.size0:
            self.homog = False
        i = self.n
        self.n += 1
        if i == 0:
            self._store(raw)
            self.prev, self.pending = raw, 0
            return
        if raw == self.prev:
            if self.first:
                self.pending += 1          # stored only if something changes later
            return
        if not self.first:
            self.first = i
        else:
            for _k in range(self.pending):
                self._store(self.prev)
        self.pending = 0
        self._store(raw)
        self.last = i
        self.prev = raw

    def _store(self, raw):
        if self.array:
            self.kids += [self.og.data(_key(raw, self.pod) + raw), DATA_BIT]    # rank-1: empty dimensions
        else:
            self.kids.append(self.og.data(_key(raw, self.pod) + raw))

    def finish(self):
        return self.og.group(self.kids)

    def header(self, meta):
        ptype = (3 if self.scalar_like else 2) if self.array else 1
        first, last = self.first, self.last
        constant = first == 0 and last == 0
        needs_first_last = not constant and not (first == 1 and last == self.n - 1)
        mi = meta.get(self.meta)
        name = self.name.encode("utf-8")
        mb = self.meta.encode("utf-8")
        vals = [self.n, len(name)] + ([first, last] if needs_first_last else []) + ([self.tsi] if self.tsi else []) \
            + ([len(mb)] if mi == 0xff else [])
        hint = 0 if max(vals) < 256 else 1 if max(vals) < 65536 else 2
        info = ptype | (hint << 2) | (self.pod << 4) | (self.extent << 12) | (mi << 20)
        if self.tsi:
            info |= 0x100
        if needs_first_last:
            info |= 0x200
        if self.homog:
            info |= 0x400
        if constant:
            info |= 0x800
        fmt = {0: "B", 1: "H", 2: "I"}[hint]
        out = struct.pack("<I", info) + struct.pack("<" + fmt, self.n)
        if needs_first_last:
            out += struct.pack("<" + fmt + fmt, first, last)
        if self.tsi:
            out += struct.pack("<" + fmt, self.tsi)
        out += struct.pack("<" + fmt, len(name)) + name
        if mi == 0xff:
            out += struct.pack("<" + fmt, len(mb)) + mb
        return out


class Compound:
    def __init__(self, og, name="", meta=""):
        self.og, self.name, self.meta = og, name, meta
        self.props = []

    def add(self, p):
        self.props.append(p)
        return p

    def finish(self, meta):
        kids = [p.finish(meta) if isinstance(p, Compound) else p.finish() for p in self.props]
        hdr = b"".join(p.header(meta) for p in self.props)
        return self.og.group(kids + [self.og.data(hdr)])

    def header(self, meta):
        mi = meta.get(self.meta)
        name = self.name.encode("utf-8"); mb = self.meta.encode("utf-8")
        vals = [len(name)] + ([len(mb)] if mi == 0xff else [])
        hint = 0 if max(vals) < 256 else 1 if max(vals) < 65536 else 2
        fmt = {0: "B", 1: "H", 2: "I"}[hint]
        out = struct.pack("<I", (hint << 2) | (mi << 20)) + struct.pack("<" + fmt, len(name)) + name
        if mi == 0xff:
            out += struct.pack("<" + fmt, len(mb)) + mb
        return out



# ----------------------------------------------------------------------------- objects
class Obj:
    def __init__(self, og, name, meta):
        self.og, self.name, self.meta = og, name, meta
        self.props = Compound(og)
        self.children = []

    def child(self, o):
        self.children.append(o)
        return o

    def finish(self, meta):
        props = self.props.finish(meta)
        kids = [c.finish(meta) for c in self.children]
        hb = bytearray()
        for c in self.children:
            name = c.name.encode("utf-8")
            hb += struct.pack("<I", len(name)) + name
            mi = meta.get(c.meta)
            hb += bytes([mi])
            if mi == 0xff:
                mb = c.meta.encode("utf-8")
                hb += struct.pack("<I", len(mb)) + mb
        hb += hashlib.md5(b"props" + bytes(hb)).digest() + hashlib.md5(b"kids" + bytes(hb)).digest()
        return self.og.group([props] + kids + [self.og.data(bytes(hb))])


class Xform(Obj):
    """AbcGeom_Xform_v3 with one matrix op (row vectors, like Maya's matrices)."""

    def __init__(self, og, name, tsi=0):
        super().__init__(og, name, META_XFORM_OBJ)
        x = self.props.add(Compound(og, ".xform", META_XFORM))
        self.inherits = x.add(Property(og, ".inherits", "bool", 1, tsi=tsi))
        self.ops = x.add(Property(og, ".ops", "uint8", 1, tsi=tsi))
        self.vals = x.add(Property(og, ".vals", "float64", 16, tsi=tsi))
        self.identity = x.add(Property(og, "isNotConstantIdentity", "bool", 1))
        self.chans = x.add(Property(og, ".animChans", "uint32", 1, array=True, tsi=tsi, scalar_like=True))
        self._mats = []
        self._not_identity = False

    def sample(self, matrix=None):
        m = IDENTITY if matrix is None else tuple(float(v) for v in np.asarray(matrix, float).reshape(-1))
        self.inherits.add(np.array([1], np.bool_))
        self.ops.add(np.array([0x30], np.uint8))            # kMatrixOperation, kMatrixHint
        self.vals.add(np.array(m))
        self._not_identity |= any(abs(a - b) > 1e-12 for a, b in zip(m, IDENTITY))
        self._mats.append(m)

    def finish(self, meta):
        self.identity.add(np.array([self._not_identity], np.bool_))
        anim = [i for i in range(16) if len({mm[i] for mm in self._mats}) > 1]
        self.chans.add(np.array(anim, np.uint32))
        return super().finish(meta)


class PolyMesh(Obj):
    def __init__(self, og, name, tsi, counts, faces, uv=None, normals=True):
        """counts / faces: Maya polygons (face vertex counts, face vertex indices); uv: per face vertex (n, 2)."""
        super().__init__(og, name, META_MESH_OBJ)
        counts = np.asarray(counts, np.int32)
        faces = np.asarray(faces, np.int64)
        # Alembic winding: each face's vertices reversed, as AbcExport writes
        starts = np.r_[0, np.cumsum(counts)[:-1]]
        order = np.concatenate([np.arange(s + c - 1, s - 1, -1) for s, c in zip(starts, counts)]) if len(counts) else np.zeros(0, int)
        self.order = order
        g = self.props.add(Compound(og, ".geom", META_MESH))
        self.bnds = g.add(Property(og, ".selfBnds", "float64", 6, meta=META_BOX, tsi=tsi))
        self.P = g.add(Property(og, "P", "float32", 3, array=True, meta=META_POINT, tsi=tsi))
        self.fi = g.add(Property(og, ".faceIndices", "int32", 1, array=True, tsi=tsi))
        self.fc = g.add(Property(og, ".faceCounts", "int32", 1, array=True, tsi=tsi))
        self._fi = faces[order].astype(np.int32)
        self._fc = counts
        self.uvp = None
        if uv is not None and len(uv) == len(faces):
            uvc = g.add(Compound(og, "uv", META_UV))
            uvr = np.asarray(uv, np.float32).reshape(-1, 2)[order]
            vals, idx = np.unique(uvr, axis=0, return_inverse=True)
            self.uv_vals = uvc.add(Property(og, ".vals", "float32", 2, array=True, meta=META_UV, tsi=tsi))
            self.uv_idx = uvc.add(Property(og, ".indices", "uint32", 1, array=True, tsi=tsi))
            self._uv = (vals.astype(np.float32), idx.reshape(-1).astype(np.uint32))
            self.uvp = True
        self.N = g.add(Property(og, "N", "float32", 3, array=True, meta=META_N, tsi=tsi)) if normals else None
        self._faces = faces
        self._counts = counts

    def _normals(self, P):
        """Smooth vertex normals (area weighted), per face vertex in Alembic's order."""
        P = np.asarray(P, float)
        counts, faces = self._counts, self._faces
        if _native is not None:                    # Rust, same numbers (tests/test_native.py)
            return _native.smooth_normals(np.ascontiguousarray(P), np.ascontiguousarray(counts, np.int64),
                                          np.ascontiguousarray(faces), np.ascontiguousarray(self.order, np.int64))
        starts = np.r_[0, np.cumsum(counts)[:-1]]
        vn = np.zeros_like(P)
        for k in range(1, int(counts.max()) - 1 if len(counts) else 1):        # fan triangles of every face
            sel = counts > k + 1
            if not sel.any():
                break
            a = faces[starts[sel]]; b = faces[starts[sel] + k]; c = faces[starts[sel] + k + 1]
            fn = np.cross(P[b] - P[a], P[c] - P[a])
            for v in (a, b, c):
                np.add.at(vn, v, fn)
        ln = np.linalg.norm(vn, axis=1)
        vn = vn / np.where(ln < 1e-20, 1.0, ln)[:, None]
        return vn[faces[self.order]].astype(np.float32)

    def sample(self, P):
        P = np.asarray(P, np.float32).reshape(-1, 3)
        lo, hi = (P.min(0), P.max(0)) if len(P) else (np.zeros(3), np.zeros(3))
        self.bnds.add(np.r_[lo, hi].astype(np.float64))
        self.P.add(P)
        self.fi.add(self._fi)
        self.fc.add(self._fc)
        if self.uvp:
            self.uv_vals.add(self._uv[0]); self.uv_idx.add(self._uv[1])
        if self.N is not None:
            self.N.add(self._normals(P))
        return lo, hi


class Archive:
    """An Alembic file being written: objects under its top object, sampled at uniform times."""

    def __init__(self, path, fps=24.0, start=1.0, step=1.0, app="toolanim", description=""):
        self.og = Ogawa(path)
        self.path = path
        self.fps, self.start, self.step = float(fps), float(start), float(step)
        self.top = Obj(self.og, "", "")
        self.bnds = self.top.props.add(Property(self.og, ".childBnds", "float64", 6, meta=META_BOX, tsi=1))
        self.app, self.description = app, description
        self.nsamples = 0

    def xform(self, name, parent=None):
        return (parent or self.top).child(Xform(self.og, name, tsi=1))

    def mesh(self, name, parent, counts, faces, uv=None, normals=True):
        return parent.child(PolyMesh(self.og, name, 1, counts, faces, uv, normals))

    def end_sample(self, lo, hi):
        """After every object got its sample for this time: the archive's bounds."""
        self.bnds.add(np.r_[lo, hi].astype(np.float64))
        self.nsamples += 1

    def close(self):
        og = self.og
        meta = _Meta()
        samples = self.top.props.add(Property(og, "1.samples", "uint32", 1))
        samples.add(np.array([self.nsamples], np.uint32))
        top = self.top.finish(meta)
        am = ";".join([
            "_ai_AlembicVersion=Alembic 1.8.3 (toolanim writer)",
            "_ai_Application=%s" % self.app,
            "_ai_DateWritten=%s" % time.strftime("%a %b %d %H:%M:%S %Y"),
            "_ai_Description=%s" % (self.description or "Exported from toolanim"),
            "_ai_FPS=%g" % self.fps])
        ts = struct.pack("<IdI", 1, 1.0, 1) + struct.pack("<d", 0.0)
        ts += struct.pack("<IdI", max(1, self.nsamples), self.step / self.fps, 1) + struct.pack("<d", self.start / self.fps)
        root = og.group([og.data(struct.pack("<i", 0)), og.data(struct.pack("<i", LIBRARY_VERSION)), top,
                         og.data(am.encode("utf-8")), og.data(ts), og.data(meta.block())])
        og.close(root)
        return self.path


# ----------------------------------------------------------------------------- toolanim scene -> Alembic
_HELPER_RIGS = ("is_model_rig", "is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig")


def _unpack(t):
    if t is None:
        return None
    dt, shape, raw = t
    return np.frombuffer(raw, np.dtype(dt)).reshape(shape)


def _rig_meshes(scene, roots, strip):
    """(key, transform name, shape name, counts, faces, uv, points(snapshot) function) of what is exported."""
    from ..ui.render_feed import rig_topo, Feed
    want_ns = {r[0] for r in roots or () if r[2] == "control"}
    want_mesh = {(r[0], r[1]) for r in roots or () if r[2] == "mesh"}
    out = []
    for ri, inst in enumerate(scene.rigs):
        rig = inst.rig
        if any(getattr(rig, k, False) for k in _HELPER_RIGS):
            continue
        disp = {}
        try:
            for d in rig.prog.compiler.data.get("display") or ():
                disp[d.get("name")] = d.get("transform")
        except AttributeError:
            pass
        for mi, m in enumerate(rig.meshes):
            name = m.get("name") or "mesh%d" % mi
            if roots and inst.namespace not in want_ns and (inst.namespace, name) not in want_mesh:
                continue
            if not len(m.get("tris", ())):
                continue
            topo = rig_topo(rig, mi)
            counts, faces = _unpack(topo["counts"]), _unpack(topo["verts"])
            uv = _unpack(topo.get("uv"))
            xf = disp.get(name) or m.get("transform") or (name[:-5] if name.endswith("Shape") else name + "_xform")
            pre = "" if strip else inst.namespace + ":"

            def points(snaps, ri=ri, mi=mi, m=m):
                P = np.asarray(snaps[ri]["mesh"][mi], float)
                if P.ndim == 2 and P.shape[1] == 3 and len(P) == int(m.get("n") or len(P)):
                    return P
                return Feed._skinned(m, P.reshape(-1, 4, 4))     # older rigs: skinned on the graphics card
            out.append((pre + xf, pre + name, counts, faces, uv, points))
    return out


def _model_meshes(scene, roots):
    from ..core import polymesh as pm
    mr = scene.model_rig() if getattr(scene, "models", None) else None
    if mr is None:
        return []
    mri = scene.rigs.index(mr)
    want = {r[1] for r in roots or ()}
    out = []
    for mdl in scene.models:
        if roots and mdl["name"] not in want:
            continue
        mesh = pm.PolyMesh.from_dict(mdl["mesh"])
        counts = np.array([len(f) for f in mesh.faces], np.int32)
        faces = np.array([v for f in mesh.faces for v in f], np.int64)
        uv = None
        uvs, fuv = mdl["mesh"].get("uvs"), mdl["mesh"].get("fuv")
        if uvs and fuv and [len(f) for f in fuv] == [len(f) for f in mesh.faces]:
            uv = np.asarray(uvs, float).reshape(-1, 2)[[i for f in fuv for i in f]]
        base = np.asarray(mesh.points, float)

        def points(snaps, name=mdl["name"], base=base):
            W = np.asarray(snaps[mri]["ctrl"].get(name, np.identity(4)), float)
            return (np.c_[base, np.ones(len(base))] @ W)[:, :3]
        out.append((mdl["name"], mdl["name"] + "Shape", counts, faces, uv, points))
    return out


def _set_meshes(scene, roots):
    """Referenced / imported sets (Alembic, FBX, USD): their meshes as polygons, in world space at every frame
    (deforming caches, rigid motion, overrides and the set's keyable group), hidden ones left out."""
    if roots or not getattr(scene, "sets", None):
        return []
    from . import sets as setio, importgeo, setxform
    out = []
    for si, st in enumerate(scene.sets):
        if not st.get("visible", True):
            continue
        try:
            meshes = setio.load(st["path"])[0]
        except Exception as e:
            print("alembic export: set %s skipped (%s)" % (st.get("name"), e))
            continue
        skip = set(st.get("exclude") or ())
        grp = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in st.get("name", "set"))
        for md in meshes:
            if md.get("path", md.get("name")) in skip or not len(md.get("tris", ())):
                continue
            if not setxform.visible(scene, si, md, scene.frame):     # hidden in the outliner / Channel Box
                continue
            try:
                mm = importgeo.model_mesh(md)
            except Exception:
                continue
            counts = np.array([len(f) for f in mm["faces"]], np.int32)
            faces = np.array([v for f in mm["faces"] for v in f], np.int64)
            uv = None
            if mm.get("uvs") and mm.get("fuv"):
                uv = np.asarray(mm["uvs"], float).reshape(-1, 2)[[i for f in mm["fuv"] for i in f]]
            cv = md.get("corner_vert")
            if cv is None or len(cv) != len(md["points"]):
                _u, cv = np.unique(np.round(np.asarray(md["points"], float), 6), axis=0, return_inverse=True)
            cv = np.asarray(cv, np.int64).reshape(-1)
            nv = len(mm["points"])
            name = grp + "_" + importgeo.base_name(md)

            def points(snaps, si=si, md=md, cv=cv, nv=nv):
                P = setxform.corner_points(scene, md, scene.frame)
                V = np.zeros((nv, 3))
                V[cv] = P
                W = setxform.object_matrix(scene, si, md, scene.frame, snaps)
                return (np.c_[V, np.ones(nv)] @ W)[:, :3]
            out.append((name, name + "Shape", counts, faces, uv, points))
    return out


def frame_range(scene, options):
    r = int(options.get("range", 2))
    if r == 3:
        return float(options.get("start", scene.start)), float(options.get("end", scene.end))
    if r == 1:
        rr = getattr(scene, "render_range", None)
        if rr:
            return float(rr[0]), float(rr[1])
    return float(scene.start), float(scene.end)


def export_scene(scene, path, options=None, roots=None, progress=None):
    """Cache > Alembic Cache > Export All / Selection, written by toolanim itself (no Maya).

    options: Maya's Alembic Export Options (range / start / end / step, uvWrite, noNormals, stripNamespaces...);
    roots: [[namespace, name, "control" | "mesh"]] (Export Selection), None = everything. The characters' meshes
    are written deformed, in world space, each under its transform. progress(i, n) -> False cancels.
    Returns {"file", "frames", "meshes", "samples"}."""
    o = dict(options or {})
    start, end = frame_range(scene, o)
    step = max(1e-3, float(o.get("step", 1.0)))
    frames, f = [], start
    while f <= end + 1e-6:
        frames.append(round(f, 6)); f += step
    items = (_rig_meshes(scene, roots, bool(o.get("stripNamespaces"))) + _model_meshes(scene, roots)
             + _set_meshes(scene, roots))
    if not items:
        raise ValueError("nothing to export: no character or polygon meshes%s" % (" in the selection" if roots else ""))
    from .. import __version__
    ar = Archive(path, fps=scene.fps, start=frames[0], step=step, app="toolanim %s" % __version__,
                 description="Exported from: %s" % (scene.path or "toolanim scene"))
    objs = []
    used = set()
    for xf, shape, counts, faces, uv, points in items:
        nm = xf
        k = 1
        while nm in used:                       # names are unique among siblings
            k += 1; nm = "%s%d" % (xf, k)
        used.add(nm)
        x = ar.xform(nm)
        m = ar.mesh(shape, x, counts, faces, uv if o.get("uvWrite", True) else None, not o.get("noNormals"))
        objs.append((x, m, points))
    keep = scene.frame
    try:
        for i, fr in enumerate(frames):
            if progress is not None and progress(i, len(frames)) is False:
                raise RuntimeError("export cancelled")
            scene.frame = fr                     # set caches / groups read the frame from the scene
            snaps = scene.snapshot(fr)
            lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
            for x, m, points in objs:
                x.sample()
                a, b = m.sample(points(snaps))
                lo, hi = np.minimum(lo, a), np.maximum(hi, b)
            if not np.isfinite(lo).all():
                lo, hi = np.zeros(3), np.zeros(3)
            ar.end_sample(lo, hi)
    except Exception:
        ar.og.f.close()
        raise
    finally:
        scene.frame = keep
    ar.close()
    return {"file": path, "frames": (frames[0], frames[-1]), "meshes": len(objs), "samples": len(frames)}
