"""USD reader (pxr / usd-core): meshes with materials + textures, and cameras, in Maya units (cm, Y-up)."""
import os

import numpy as np


def _pxr():
    from pxr import Usd, UsdGeom, UsdShade, Gf, Sdf   # noqa
    return Usd, UsdGeom, UsdShade


def _conv(stage):
    Usd, UsdGeom, _ = _pxr()
    mpu = UsdGeom.GetStageMetersPerUnit(stage) or 0.01
    s = mpu * 100.0
    C = np.identity(4) * s; C[3, 3] = 1.0
    if UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z:
        C = C @ np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.0]])
    return C


def _material(prim, base_dir):
    Usd, UsdGeom, UsdShade = _pxr()
    color = [0.7, 0.7, 0.7]; tex = None; name = "default"
    mat, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
    if mat:
        name = mat.GetPrim().GetName()
        out = mat.GetSurfaceOutput()
        src = out.GetConnectedSource() if out else None
        shader = UsdShade.Shader(src[0].GetPrim()) if src and src[0] else None
        if shader:
            for nm in ("diffuseColor", "baseColor", "base_color", "color"):
                inp = shader.GetInput(nm)
                if not inp:
                    continue
                cs = inp.GetConnectedSource()
                if cs and cs[0]:
                    tsh = UsdShade.Shader(cs[0].GetPrim())
                    f = tsh.GetInput("file")
                    if f and f.Get() is not None:
                        ap = f.Get()
                        p = ap.resolvedPath or ap.path
                        tex = p if os.path.isabs(p) else os.path.join(base_dir, p)
                v = inp.Get()
                if v is not None:
                    color = [float(v[0]), float(v[1]), float(v[2])]
                break
    else:
        dc = UsdGeom.Gprim(prim).GetDisplayColorAttr().Get() if UsdGeom.Gprim(prim) else None
        if dc:
            color = [float(dc[0][0]), float(dc[0][1]), float(dc[0][2])]
    return {"name": name, "color": color, "texture": tex}


def _facevarying(pv_or_attr, interp, counts, fi, nv, time):
    if pv_or_attr is None:
        return None
    vals = np.asarray(pv_or_attr, float)
    if vals.size == 0:
        return None
    nfv = len(fi)
    if interp in ("faceVarying",) and len(vals) == nfv:
        return vals
    if interp in ("vertex", "varying") and len(vals) == nv:
        return vals[fi]
    if interp == "uniform" and len(vals) == len(counts):
        return np.repeat(vals, counts, axis=0)
    if interp == "constant":
        return np.repeat(vals[:1], nfv, axis=0)
    return None


def _bake_skel(stage):
    """Skinned characters (UsdSkel): their joints' animation is baked into the meshes' points, in the session layer
    (the file is not touched), so they play like any other animated mesh."""
    from pxr import UsdSkel
    if not any(p.IsA(UsdSkel.Root) for p in stage.Traverse()):
        return False
    try:
        stage.SetEditTarget(stage.GetSessionLayer())
        UsdSkel.BakeSkinning(stage.Traverse())
        return True
    except Exception:
        import traceback
        traceback.print_exc()
        return False


def _flat(pv, tc):
    """A primvar's values per element; an indexed primvar without its indices (Blender writes some) as it is."""
    try:
        return pv.ComputeFlattened(tc)
    except Exception:
        return pv.Get(tc)


def load(path, time=None):
    """Returns (meshes, cameras) like the FBX / Alembic readers."""
    Usd, UsdGeom, UsdShade = _pxr()
    stage = Usd.Stage.Open(path)
    if stage is None:
        raise ValueError("cannot open USD file %s" % path)
    _bake_skel(stage)
    C = _conv(stage)
    tc = Usd.TimeCode.Default() if time is None else Usd.TimeCode(time)
    cache = UsdGeom.XformCache(tc)
    base_dir = os.path.dirname(os.path.abspath(path))
    meshes = []
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Mesh) or not UsdGeom.Imageable(prim).ComputeVisibility(tc) != UsdGeom.Tokens.invisible:
            continue
        m = UsdGeom.Mesh(prim)
        P = m.GetPointsAttr().Get(tc); fc = m.GetFaceVertexCountsAttr().Get(tc); fi = m.GetFaceVertexIndicesAttr().Get(tc)
        if P is None or fc is None or fi is None or len(fc) == 0:
            continue
        P = np.asarray(P, float); fc = np.asarray(fc, np.int64); fi = np.asarray(fi, np.int64)
        left = m.GetOrientationAttr().Get() == UsdGeom.Tokens.leftHanded
        W = np.asarray(cache.GetLocalToWorldTransform(prim), float) @ C
        starts = np.r_[0, np.cumsum(fc)[:-1]]
        if left:
            corner = np.arange(len(fi)); face_of = np.repeat(np.arange(len(fc)), fc)
            order = starts[face_of] + (fc[face_of] - 1 - (corner - starts[face_of]))
        else:
            order = np.arange(len(fi))
        verts = fi[order]
        pv = UsdGeom.PrimvarsAPI(prim)
        uv = None
        for nm in ("st", "map1", "uv", "st0"):
            p = pv.GetPrimvar(nm)
            if p and p.HasValue():
                uv = _facevarying(_flat(p, tc), p.GetInterpolation(), fc, fi, len(P), tc)
                break
        N = None
        npv = pv.GetPrimvar("normals")
        if npv and npv.HasValue():
            N = _facevarying(_flat(npv, tc), npv.GetInterpolation(), fc, fi, len(P), tc)
        elif m.GetNormalsAttr().HasValue():
            N = _facevarying(m.GetNormalsAttr().Get(tc), m.GetNormalsInterpolation(), fc, fi, len(P), tc)
        if uv is not None:
            uv = uv[order]
        if N is not None:
            N = N[order] @ np.linalg.inv(W[:3, :3]).T
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        pts = (np.c_[P[verts], np.ones(len(verts))] @ W)[:, :3]
        nt_per = np.maximum(fc - 2, 0)
        poly_rep = np.repeat(np.arange(len(fc)), nt_per)
        first = np.repeat(np.cumsum(np.r_[0, nt_per[:-1]]), nt_per)
        k = np.arange(len(poly_rep)) - first + 1
        s0 = starts[poly_rep]
        tri = np.stack([s0, s0 + k, s0 + k + 1], 1).astype(np.int64)
        mats = [_material(prim, base_dir)]
        face_mat = np.zeros(len(fc), np.int64)
        for sub in UsdGeom.Subset.GetAllGeomSubsets(m):
            if sub.GetFamilyNameAttr().Get() not in ("materialBind", None):
                continue
            idx = sub.GetIndicesAttr().Get(tc)
            if idx is None:
                continue
            mats.append(_material(sub.GetPrim(), base_dir))
            face_mat[np.clip(np.asarray(idx, np.int64), 0, len(fc) - 1)] = len(mats) - 1
        if np.linalg.det(W[:3, :3]) < 0:
            tri = tri[:, ::-1]
        xf = prim.GetParent() if prim.GetName().endswith("Shape") else prim
        md = {"name": xf.GetName(), "path": str(xf.GetPath()), "points": pts.astype(np.float32), "tris": tri,
              "normals": None if N is None else N.astype(np.float32),
              "uv": None if uv is None else np.asarray(uv, np.float32).reshape(-1, 2),
              "tri_mat": face_mat[poly_rep], "tri_face": poly_rep, "materials": mats}
        if time is None and _is_animated(prim, m):
            # its points or a transform above it change over time: read again at every frame
            md["deform"] = {"fmt": "usd", "file": os.path.abspath(path), "prim": str(prim.GetPath())}
            md["corner_vert"] = verts.astype(np.int64)
        meshes.append(md)
    return meshes, cameras(stage, C)


def _is_animated(prim, mesh):
    Usd, UsdGeom, _ = _pxr()
    if mesh.GetPointsAttr().GetNumTimeSamples() > 1:
        return True
    p = prim
    while p and p.IsValid() and not p.IsPseudoRoot():
        x = UsdGeom.Xformable(p)
        if x and x.TransformMightBeTimeVarying():
            return True
        p = p.GetParent()
    return False


class Animated:
    """A USD stage kept open: world points of animated meshes at any time (seconds)."""

    def __init__(self, path):
        Usd, UsdGeom, _ = _pxr()
        self.stage = Usd.Stage.Open(path)
        if self.stage is None:
            raise ValueError("cannot open USD file %s" % path)
        _bake_skel(self.stage)
        self.C = _conv(self.stage)
        self.tcps = self.stage.GetTimeCodesPerSecond() or 24.0
        self.topo = {}

    def points_at(self, d, t):
        Usd, UsdGeom, _ = _pxr()
        prim = self.stage.GetPrimAtPath(d["prim"])
        if not prim:
            return None
        m = UsdGeom.Mesh(prim)
        tc = Usd.TimeCode(float(t) * self.tcps)
        verts = self.topo.get(d["prim"])
        if verts is None:
            fc = np.asarray(m.GetFaceVertexCountsAttr().Get(Usd.TimeCode.Default()) or m.GetFaceVertexCountsAttr().Get(tc), np.int64)
            fi = np.asarray(m.GetFaceVertexIndicesAttr().Get(Usd.TimeCode.Default()) or m.GetFaceVertexIndicesAttr().Get(tc), np.int64)
            starts = np.r_[0, np.cumsum(fc)[:-1]]
            if m.GetOrientationAttr().Get() == UsdGeom.Tokens.leftHanded:
                corner = np.arange(len(fi)); face_of = np.repeat(np.arange(len(fc)), fc)
                order = starts[face_of] + (fc[face_of] - 1 - (corner - starts[face_of]))
            else:
                order = np.arange(len(fi))
            verts = self.topo[d["prim"]] = fi[order]
        P = m.GetPointsAttr().Get(tc)
        if P is None:
            return None
        P = np.asarray(P, float)
        if len(P) <= int(verts.max(initial=-1)):
            return None
        W = np.asarray(UsdGeom.XformCache(tc).GetLocalToWorldTransform(prim), float) @ self.C
        return (np.c_[P[verts], np.ones(len(verts))] @ W)[:, :3].astype(np.float32)


def cameras(stage, C=None):
    Usd, UsdGeom, _ = _pxr()
    C = _conv(stage) if C is None else C
    fps = stage.GetTimeCodesPerSecond() or 24.0
    t0, t1 = stage.GetStartTimeCode(), stage.GetEndTimeCode()
    frames = list(range(int(t0), int(t1) + 1)) if t1 > t0 else [None]
    res = []
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Camera):
            continue
        cam = UsdGeom.Camera(prim)
        samples = {}
        for f in frames:
            tc = Usd.TimeCode.Default() if f is None else Usd.TimeCode(f)
            W = np.asarray(UsdGeom.XformCache(tc).GetLocalToWorldTransform(prim), float) @ C
            g = cam.GetCamera(tc)
            # Gf.Camera apertures / focal length are in tenths of a scene unit (mm for cm scenes)
            samples[float(f if f is not None else 1)] = (W, g.focalLength, g.horizontalAperture / 25.4,
                                                          g.verticalAperture / 25.4, g.clippingRange.min, g.clippingRange.max)
        xf = prim.GetParent() if prim.GetName().endswith("Shape") else prim
        res.append({"name": xf.GetName(), "path": str(prim.GetPath()), "samples": samples, "fps": fps})
    return res
