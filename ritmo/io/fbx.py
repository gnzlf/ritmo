"""Minimal FBX reader (binary 7.x and ASCII) for set / prop references.

Reads meshes (positions, polygons, normals, UVs, per-polygon materials), the model hierarchy with the full
FBX transform stack (pre/post rotation, pivots, offsets, geometric transform, rotation order), materials
(diffuse colour) and file textures. Units are converted to centimetres and Z-up files to Y-up.
Result: list of dicts {name, points (n,3) world, tris (m,3), normals (n,3), uv (n,2), tri_mat, materials}.
"""
import math
import os
import re
import struct
import zlib

import numpy as np


# ----------------------------------------------------------------------------- binary parser
class Node:
    __slots__ = ("name", "props", "children")

    def __init__(self, name, props, children):
        self.name = name; self.props = props; self.children = children

    def find(self, name):
        for c in self.children:
            if c.name == name:
                return c
        return None

    def find_all(self, name):
        return [c for c in self.children if c.name == name]

    def __repr__(self):
        return "Node(%s, %d props, %d children)" % (self.name, len(self.props), len(self.children))


_ARRAY = {b"f": ("f", 4), b"d": ("d", 8), b"l": ("q", 8), b"i": ("i", 4), b"b": ("b", 1)}


def _read_prop(data, o):
    t = data[o:o + 1]; o += 1
    if t == b"Y":
        return struct.unpack_from("<h", data, o)[0], o + 2
    if t == b"C":
        return bool(data[o]), o + 1
    if t == b"I":
        return struct.unpack_from("<i", data, o)[0], o + 4
    if t == b"F":
        return struct.unpack_from("<f", data, o)[0], o + 4
    if t == b"D":
        return struct.unpack_from("<d", data, o)[0], o + 8
    if t == b"L":
        return struct.unpack_from("<q", data, o)[0], o + 8
    if t in (b"S", b"R"):
        n = struct.unpack_from("<I", data, o)[0]; o += 4
        raw = data[o:o + n]
        return (raw.decode("utf-8", "replace") if t == b"S" else raw), o + n
    if t in _ARRAY:
        fmt, size = _ARRAY[t]
        count, enc, clen = struct.unpack_from("<III", data, o); o += 12
        raw = data[o:o + clen]; o += clen
        if enc == 1:
            raw = zlib.decompress(raw)
        dt = {"f": np.float32, "d": np.float64, "q": np.int64, "i": np.int32, "b": np.int8}[fmt]
        return np.frombuffer(raw, dt, count), o
    raise ValueError("unknown FBX property type %r at %d" % (t, o - 1))


def _read_node(data, o, wide):
    if wide:
        end, nprops, plen = struct.unpack_from("<QQQ", data, o); o += 24
    else:
        end, nprops, plen = struct.unpack_from("<III", data, o); o += 12
    nlen = data[o]; o += 1
    if end == 0:
        return None, o
    name = data[o:o + nlen].decode("ascii", "replace"); o += nlen
    props = []
    for _ in range(nprops):
        v, o = _read_prop(data, o)
        props.append(v)
    children = []
    sentinel = 25 if wide else 13
    while o < end:
        if end - o == sentinel:
            o = end
            break
        c, o = _read_node(data, o, wide)
        if c is None:
            break
        children.append(c)
    return Node(name, props, children), end


def parse_binary(data):
    version = struct.unpack_from("<I", data, 23)[0]
    wide = version >= 7500
    o = 27
    root = []
    while o < len(data):
        n, o2 = _read_node(data, o, wide)
        if n is None:
            break
        root.append(n)
        o = o2
    return Node("root", [], root), version


# ----------------------------------------------------------------------------- ASCII parser
_tok = re.compile(r'"[^"]*"|[A-Za-z_][\w|]*:|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|\{|\}|\*\d+|,|[A-Za-z_]\w*')


def parse_ascii(text):
    text = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(";"))
    toks = _tok.findall(text)
    pos = 0

    def val(t):
        if t.startswith('"'):
            return t[1:-1]
        try:
            return int(t)
        except ValueError:
            try:
                return float(t)
            except ValueError:
                return t

    def node_list(stop_brace):
        nonlocal pos
        out = []
        while pos < len(toks):
            t = toks[pos]
            if t == "}":
                pos += 1
                return out
            if t.endswith(":"):
                name = t[:-1]; pos += 1
                props = []
                children = []
                while pos < len(toks):
                    t2 = toks[pos]
                    if t2 == "{":
                        pos += 1
                        # array form  { a: 1,2,3 }
                        if pos < len(toks) and toks[pos] == "a:":
                            pos += 1
                            arr = []
                            while toks[pos] != "}":
                                if toks[pos] != ",":
                                    arr.append(val(toks[pos]))
                                pos += 1
                            pos += 1
                            props.append(np.array(arr, float))
                        else:
                            children = node_list(True)
                        break
                    if t2.endswith(":") or t2 == "}":
                        break
                    if t2 != "," and not t2.startswith("*"):
                        props.append(val(t2))
                    pos += 1
                out.append(Node(name, props, children))
            else:
                pos += 1
        return out
    return Node("root", [], node_list(False)), 7400


def parse(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:18] == b"Kaydara FBX Binary":
        return parse_binary(data)
    return parse_ascii(data.decode("utf-8", "replace"))


# ----------------------------------------------------------------------------- scene
def _props70(node):
    res = {}
    p70 = node.find("Properties70") if node is not None else None
    if p70 is None:
        return res
    for p in p70.find_all("P"):
        if not p.props:
            continue
        vals = p.props[4:]
        res[p.props[0]] = vals[0] if len(vals) == 1 else (list(vals) if vals else None)
    return res


def _rot(r, order=0):
    """FBX euler (degrees) -> column-vector rotation matrix. order: 0 XYZ ... 5 ZYX (applied first to last)."""
    rx, ry, rz = [math.radians(a) for a in r]
    X = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
    Y = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Z = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
    seq = {0: "XYZ", 1: "XZY", 2: "YZX", 3: "YXZ", 4: "ZXY", 5: "ZYX"}.get(int(order), "XYZ")
    M = np.identity(3)
    for a in seq:                       # first letter applied first: M = ... * B * A
        M = {"X": X, "Y": Y, "Z": Z}[a] @ M
    R = np.identity(4); R[:3, :3] = M
    return R


def _T(v):
    m = np.identity(4); m[:3, 3] = v; return m


def _S(v):
    m = np.identity(4); m[0, 0], m[1, 1], m[2, 2] = v; return m


def _local_matrix(p):
    g = lambda k, d: np.asarray(p.get(k, d), float)
    T = g("Lcl Translation", [0, 0, 0]); R = g("Lcl Rotation", [0, 0, 0]); S = g("Lcl Scaling", [1, 1, 1])
    ro = int(p.get("RotationOrder", 0) or 0)
    Roff = g("RotationOffset", [0, 0, 0]); Rp = g("RotationPivot", [0, 0, 0])
    Soff = g("ScalingOffset", [0, 0, 0]); Sp = g("ScalingPivot", [0, 0, 0])
    pre = _rot(g("PreRotation", [0, 0, 0]), 0); post = _rot(g("PostRotation", [0, 0, 0]), 0)
    return (_T(T) @ _T(Roff) @ _T(Rp) @ pre @ _rot(R, ro) @ np.linalg.inv(post) @ _T(-Rp)
            @ _T(Soff) @ _T(Sp) @ _S(S) @ _T(-Sp))


def _geometric(p):
    g = lambda k, d: np.asarray(p.get(k, d), float)
    return _T(g("GeometricTranslation", [0, 0, 0])) @ _rot(g("GeometricRotation", [0, 0, 0])) @ _S(g("GeometricScaling", [1, 1, 1]))


def _layer_values(layer, name, index_name, poly_vertex_count, poly_index_of_corner, vert_of_corner):
    """Per polygon-vertex values of a LayerElement (handles mapping/reference modes)."""
    if layer is None:
        return None
    d = layer.find(name)
    if d is None:
        return None
    vals = np.asarray(d.props[0], float)
    comp = 2 if name.startswith("UV") else 3
    vals = vals.reshape(-1, comp)
    mapping = (layer.find("MappingInformationType").props[0] if layer.find("MappingInformationType") else "ByPolygonVertex")
    ref = (layer.find("ReferenceInformationType").props[0] if layer.find("ReferenceInformationType") else "Direct")
    idx_node = layer.find(index_name)
    if ref in ("IndexToDirect", "Index") and idx_node is not None:
        idx = np.asarray(idx_node.props[0], np.int64)
    else:
        idx = None
    if mapping in ("ByPolygonVertex",):
        sel = idx if idx is not None else np.arange(poly_vertex_count)
    elif mapping in ("ByVertice", "ByVertex", "ByControlPoint"):
        sel = (idx[vert_of_corner] if idx is not None else vert_of_corner)
    elif mapping == "ByPolygon":
        sel = (idx[poly_index_of_corner] if idx is not None else poly_index_of_corner)
    elif mapping == "AllSame":
        sel = np.zeros(poly_vertex_count, np.int64)
    else:
        return None
    sel = np.clip(sel, 0, len(vals) - 1)
    return vals[sel]


def load(path):
    """Returns (meshes, info) with meshes in Maya units (cm, Y-up)."""
    root, version = parse(path)
    objects = root.find("Objects")
    conns = root.find("Connections")
    gs = _props70(root.find("GlobalSettings"))
    unit = float(gs.get("UnitScaleFactor", 1.0) or 1.0)           # cm per file unit
    up = int(gs.get("UpAxis", 1) or 1)
    by_id = {}
    for n in (objects.children if objects else []):
        if n.props and isinstance(n.props[0], (int, np.integer)):
            by_id[int(n.props[0])] = n
    parent = {}; children = {}; op = {}
    for c in (conns.children if conns else []):
        if c.name not in ("C", "Connect") or len(c.props) < 3:
            continue
        kind, a, b = c.props[0], c.props[1], c.props[2]
        try:
            a = int(a); b = int(b)
        except (TypeError, ValueError):
            continue
        children.setdefault(b, []).append(a)
        if kind == "OO":
            parent.setdefault(a, b)
        elif kind == "OP":
            op.setdefault(b, []).append((a, c.props[3] if len(c.props) > 3 else ""))

    def clean(n):
        s = n.props[1] if len(n.props) > 1 else ""
        s = s.split("\x00\x01")[0] if isinstance(s, str) else str(s)
        return s.split("::")[-1]

    world_cache = {}

    def world(mid):
        if mid in world_cache:
            return world_cache[mid]
        n = by_id.get(mid)
        if n is None or n.name != "Model":
            return np.identity(4)
        M = _local_matrix(_props70(n))
        p = parent.get(mid)
        if p is not None and p in by_id and by_id[p].name == "Model":
            M = world(p) @ M
        world_cache[mid] = M
        return M

    conv = np.identity(4)
    conv[:3, :3] *= unit
    if up == 2:   # Z-up -> Y-up
        conv = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1.0]]) @ conv

    base_dir = os.path.dirname(os.path.abspath(path))

    def texture_of(mat_id):
        for a, prop in op.get(mat_id, []) + [(x, "") for x in children.get(mat_id, [])]:
            t = by_id.get(a)
            if t is None or t.name != "Texture":
                continue
            if prop and "diffuse" not in prop.lower() and "color" not in prop.lower() and "base" not in prop.lower():
                continue
            for key in ("RelativeFilename", "FileName"):
                fnode = t.find(key)
                if fnode is not None and fnode.props and fnode.props[0]:
                    fp = str(fnode.props[0]).replace("\\", "/")
                    cand = fp if os.path.isabs(fp) else os.path.join(base_dir, fp)
                    if os.path.exists(cand):
                        return cand
                    alt = os.path.join(base_dir, os.path.basename(fp))
                    if os.path.exists(alt):
                        return alt
                    return cand
        return None

    meshes = []
    for gid, g in by_id.items():
        if g.name != "Geometry" or (len(g.props) > 2 and g.props[2] not in ("Mesh", b"Mesh")):
            continue
        vnode = g.find("Vertices"); inode = g.find("PolygonVertexIndex")
        if vnode is None or inode is None:
            continue
        pts = np.asarray(vnode.props[0], float).reshape(-1, 3)
        pvi = np.asarray(inode.props[0], np.int64)
        ends = pvi < 0
        verts = np.where(ends, -pvi - 1, pvi)
        npv = len(verts)
        poly_of = np.cumsum(np.r_[0, ends[:-1]]).astype(np.int64)
        starts = np.r_[0, np.nonzero(ends)[0] + 1][:-1] if ends.any() else np.array([0])
        counts = np.diff(np.r_[starts, npv])
        nrm_c = _layer_values(g.find("LayerElementNormal"), "Normals", "NormalsIndex", npv, poly_of, verts)
        uv_c = _layer_values(g.find("LayerElementUV"), "UV", "UVIndex", npv, poly_of, verts)
        mat_layer = g.find("LayerElementMaterial")
        mat_poly = None
        if mat_layer is not None and mat_layer.find("Materials") is not None:
            mm = np.asarray(mat_layer.find("Materials").props[0], np.int64)
            mapping = mat_layer.find("MappingInformationType").props[0] if mat_layer.find("MappingInformationType") else "AllSame"
            mat_poly = np.full(len(counts), mm[0] if len(mm) else 0) if mapping == "AllSame" else mm
        # models using this geometry (instancing)
        models = [m for m in ([parent.get(gid)] + children.get(gid, [])) if m in by_id and by_id[m].name == "Model"]
        models = [parent[gid]] if gid in parent and parent[gid] in by_id else models
        for mid in models:
            model = by_id[mid]
            mp = _props70(model)
            W = conv @ world(mid) @ _geometric(mp)
            # corners (unwelded): exact normals / UVs, triangulated as fans
            P = (np.c_[pts[verts], np.ones(npv)] @ W.T)[:, :3]
            N = None
            if nrm_c is not None:
                N = nrm_c @ np.linalg.inv(W[:3, :3])
                N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
            # fan triangulation, vectorised: polygon with c corners -> c-2 triangles (s, s+k, s+k+1)
            nt_per = np.maximum(counts - 2, 0)
            poly_rep = np.repeat(np.arange(len(counts)), nt_per)
            first = np.repeat(np.cumsum(np.r_[0, nt_per[:-1]]), nt_per)
            k = np.arange(len(poly_rep)) - first + 1
            s0 = starts[poly_rep]
            tri = np.stack([s0, s0 + k, s0 + k + 1], 1).astype(np.int64)
            if mat_poly is not None and len(mat_poly) >= len(counts):
                tmat = np.asarray(mat_poly, np.int64)[poly_rep]
            else:
                tmat = np.zeros(len(tri), np.int64)
            mat_ids = [c for c in children.get(mid, []) if c in by_id and by_id[c].name == "Material"]
            mats = []
            for mtid in mat_ids:
                mprops = _props70(by_id[mtid])
                col = mprops.get("DiffuseColor") or mprops.get("Diffuse") or mprops.get("BaseColor") or [0.7, 0.7, 0.7]
                mats.append({"name": clean(by_id[mtid]), "color": [float(x) for x in list(col)[:3]],
                             "texture": texture_of(mtid)})
            if not mats:
                mats = [{"name": "default", "color": [0.7, 0.7, 0.7], "texture": None}]
            if np.linalg.det(W[:3, :3]) < 0:
                tri = tri[:, ::-1]
            chain = []
            pm = mid
            while pm in by_id and by_id[pm].name == "Model":
                chain.append(clean(by_id[pm])); pm = parent.get(pm)
            meshes.append({"name": clean(model), "path": "/" + "/".join(reversed(chain)),
                           "points": P.astype(np.float32), "tris": tri,
                           "normals": None if N is None else N.astype(np.float32),
                           "uv": None if uv_c is None else uv_c.astype(np.float32),
                           "tri_mat": tmat, "tri_face": poly_rep, "materials": mats})
    return meshes, {"version": version, "unit_cm": unit, "up": up}
