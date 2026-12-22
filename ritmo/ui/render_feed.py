"""What the Cycles window sends: the shot as the viewport shows it (rigs, environments, models, camera, materials),
only what changed since the last time."""
import numpy as np

from ..core import materials as mt
from ..cycles.client import pack
from .scenecam import res_aspect
from .. import crashlog


def _key_light():
    """Side light fixed to the camera, from its upper left: shapes read better than with a light on the lens."""
    z = np.array([-0.62, 0.62, 0.48])                    # towards the light, in camera space
    z /= np.linalg.norm(z)
    x = np.cross([0.0, 1.0, 0.0], z)
    x /= np.linalg.norm(x)
    L = np.identity(4)
    L[0, :3], L[1, :3], L[2, :3] = x, np.cross(z, x), z
    return L


KEY = _key_light()


def camera(vp, width, height, dof=False):
    """The panel's camera with the framing of a playblast (its render region), as Cycles needs it. Read back from
    the projection matrix, so film offsets, fits, squeeze and roll are all in it."""
    cam = vp.cam
    old = cam.playblast
    cam.playblast = True
    try:
        P, W, par = cam.proj(width / float(height)), np.linalg.inv(cam.view()), cam.params()
    finally:
        cam.playblast = old
    A = P[:2, :2]
    a, b = np.linalg.norm(A, axis=0)                     # scale of the picture in X and Y; what is left is the film roll
    R = np.identity(4)
    R[:2, :2] = A / [a, b]
    W = R.T @ W
    ortho = abs(P[3, 3] - 1.0) < 1e-9
    c = {"world": W.tolist(), "ortho": bool(ortho), "size": (int(width), int(height)),
         "pixel": float(a / b * width / height), "key": (KEY @ W).tolist(),
         "near": float(max(par["nearClipPlane"], 1e-3)), "far": float(max(par["farClipPlane"], 10.0))}
    if ortho:
        c["width"] = float(2.0 / a)
        c["shift"] = (float(-P[3, 0] / 2.0), float(-P[3, 1] / b * a / 2.0))
        c["far"] = max(c["far"], 1e5)
        return c
    c["lens"] = float(a * 18.0)                          # on a 36 mm wide sensor
    c["shift"] = (float(P[2, 0] / 2.0), float(P[2, 1] / b * a / 2.0))
    if dof and par.get("depthOfField"):
        # same opening as Maya's lens (focal / f-stop in mm, the scene in cm); Blender takes a unit for a metre
        f = par["focalLength"] / max(par["cameraScale"], 1e-6)
        n = max(par["fStop"] * max(par.get("focusRegionScale", 1.0), 1e-6), 0.01)
        c["dof"] = (float(par["focusDistance"]), float(max(n * c["lens"] / (100.0 * f), 1e-4)))
    return c


def _corner_topo(counts, verts, n, sh, tris, tri_face):
    """Polygons with their UVs and materials from the triangles the rig was exported with."""
    out = {"counts": pack(counts, np.int32), "verts": pack(verts, np.int32), "soft": True}
    if sh is None or tri_face is None or len(sh["triUV"]) != len(tris):
        return out
    face = np.repeat(np.arange(len(counts)), counts)
    key = face * n + verts
    tk = (np.repeat(tri_face, 3) * n + tris.reshape(-1))
    order = np.argsort(tk, kind="stable")
    at = np.clip(np.searchsorted(tk[order], key), 0, len(tk) - 1)
    uv = np.asarray(sh["uv"], float).reshape(-1, 2)
    if len(uv):
        out["uv"] = pack(uv[sh["triUV"].reshape(-1)[order][at]], np.float32)
    first = np.clip(np.searchsorted(tri_face, np.arange(len(counts))), 0, len(tri_face) - 1)
    out["mat"] = pack(np.asarray(sh["triMat"])[first], np.int32)
    return out


def rig_topo(rig, mi):
    m = rig.meshes[mi]
    hit = m.get("_cycles")
    if hit is not None:
        return hit
    tris = np.asarray(m["tris"], np.int64).reshape(-1, 3)
    n = int(m.get("n") or tris.max() + 1)
    counts = verts = None
    prog = getattr(rig, "prog", None)
    try:
        g = prog.data["display"][mi]["geo"]
        counts, verts = (np.asarray(prog.compiler.blob[g[k]], np.int64).reshape(-1) for k in ("polyCounts", "polyVerts"))
        if counts.sum() != len(verts) or len(m["tri_face"]) != len(tris):
            counts = None
    except (AttributeError, KeyError, IndexError, TypeError):
        counts = None
    if counts is None:                                   # older export: triangles
        counts, verts, tf = np.full(len(tris), 3), tris.reshape(-1), np.arange(len(tris))
    else:
        tf = np.asarray(m["tri_face"], np.int64)
    hit = m["_cycles"] = _corner_topo(counts, verts, n, m.get("shading"), tris, tf)
    return hit


def set_topo(m):
    hit = m.get("_cycles")
    if hit is None:
        T = np.asarray(m["tris"], np.int64).reshape(-1, 3)
        used, inv = np.unique(T.reshape(-1), return_inverse=True)
        hit = {"counts": pack(np.full(len(T), 3), np.int32), "verts": pack(inv.reshape(-1), np.int32),
               "mat": pack(m["tri_mat"], np.int32), "soft": m.get("normals") is not None}
        if m.get("uv") is not None:
            hit["uv"] = pack(np.asarray(m["uv"])[T.reshape(-1)], np.float32)
        if m.get("normals") is not None:
            hit["normals"] = pack(np.asarray(m["normals"])[T.reshape(-1)], np.float32)
        m["_cycles_P"] = np.asarray(m["points"], np.float32)[used]
        m["_cycles_used"] = used
        m["_cycles"] = hit
    return hit


class Feed:
    def __init__(self, app):
        self.app = app
        self.reset()

    def reset(self):
        self.sent = {}

    # ---------------------------------------------------------------- materials
    def _material(self, md, dirs, raw=None):
        from ..core import shadenodes as sn
        from .textures import resolve_path, udim_pattern
        s = self.app.scene
        d = {"name": str(md.get("name") or "material"), "color": [round(float(c), 5) for c in (md.get("color") or (.7, .7, .7))[:3]],
             "weight": round(float(md.get("weight", 1.0) or 1.0), 4), "alpha": round(float(md.get("alpha", 1.0)), 4)}
        p = resolve_path(md.get("texture"), dirs) if md.get("texture") else None
        if p:
            d["texture"] = udim_pattern(p)
        if md.get("pbr"):
            d["rough"], d["spec"] = .4, .5
            try:                                          # the values of the shader itself when its network is known
                g = lambda a, v: float(sn.value(s, md["name"], a) if sn.value(s, md["name"], a) is not None else v)
                d["rough"] = round(g("specularRoughness", .4), 4)
                d["metal"] = round(g("metalness", 0.0), 4)
                d["spec"] = round(min(1.0, .5 * g("specular", 1.0)), 4)
            except Exception:
                crashlog.warn("render material values not read")
        return d

    def _gpu_materials(self, g):
        s, vp = self.app.scene, self.app.viewport
        dirs = [x for x in (g.get("base_dirs") or ()) if x]
        mats = g.get("materials") or [{"color": g.get("color")}]
        over = vp._assigned_view(g)
        if over is not None:
            return [self._material(over, dirs)] * len(mats)
        tgt = vp.mat_target(g)
        return [self._material(mt.resolve(s, m, tgt[1] if tgt else None, dirs), dirs) for m in mats]

    # ---------------------------------------------------------------- objects
    def _objects(self, vp, snaps):
        """(id, topology, points, matrix, smooth this?, materials()) of everything that is shown."""
        s = self.app.scene
        vis = vp._mesh_visibility()
        for k, g in enumerate(vp.mesh_gpu):
            if not vis[k] or (not g.get("static") and not vp.show_mesh):
                continue
            mats = lambda g=g: self._gpu_materials(g)
            if g.get("static"):
                m = vp._load_set(s.sets[g["set"]]["path"])[g["mi"]]
                if not len(m["tris"]):
                    continue
                topo = set_topo(m)
                P = m["_cycles_P"]
                if m.get("deform"):                   # an animated cache: its points at this frame
                    from ..io import animcache
                    from ..core.timewarp import scene_time
                    Pt = animcache.points(m, float(scene_time(s, s.frame)) / float(s.fps or 24.0))
                    if Pt is not None:
                        P = Pt[m["_cycles_used"]]
                yield ("set", g["set"], g["mi"]), topo, P, vp.set_matrix(g), False, mats
                continue
            ri, mi = g["ri"], g["mi"]
            if ri >= len(snaps) or snaps[ri] is None:
                continue
            rig = s.rigs[ri].rig
            P = snaps[ri]["mesh"][mi]
            m = rig.meshes[mi]
            if not g.get("dynamic"):                      # older rigs: the skinning happens on the graphics card
                P = self._skinned(m, np.asarray(P, float).reshape(-1, 4, 4))
            if len(P) and len(m["tris"]):
                yield ("rig", id(rig), mi), rig_topo(rig, mi), P, None, True, mats
        yield from self._models(vp, snaps)

    @staticmethod
    def _skinned(m, pal):
        P = np.c_[np.asarray(m["points"], float), np.ones(len(m["points"]))]
        if "wIdx" not in m:
            return (P @ pal[0])[:, :3]
        out = np.zeros((len(P), 3))
        for k in range(4):
            out += np.einsum("ij,ijk->ik", P, pal[np.asarray(m["wIdx"])[:, k].astype(int)])[:, :3] * np.asarray(m["wVal"])[:, k:k + 1]
        return out

    def _models(self, vp, snaps):
        s, tools = self.app.scene, vp.model_tools
        mr = s.model_rig()
        if mr is None or not mr.visible:
            return
        for m in s.models:
            if m["name"] in (getattr(mr, "hidden_nodes", None) or ()):
                continue
            key = (m.get("rev", 0), m.get("smooth", 0), len(m["mesh"]["points"]), len(m["mesh"]["faces"]),
                   getattr(s, "mat_rev", 0))
            hit = m.get("_cycles")
            if hit is None or hit[0] != key:
                whole, faces = mt.assigned(s, ["model", m["name"]])
                names = [whole] + sorted(set(faces.values()) - {whole}, key=str)
                if m.get("nurbs"):
                    g = tools.nurbs_geo(m)
                    if "curve" in g:
                        continue
                    T = np.asarray(g["T"], np.int64).reshape(-1, 3)
                    P = np.asarray(g["P"], np.float32)
                    topo = {"counts": pack(np.full(len(T), 3), np.int32), "verts": pack(T.reshape(-1), np.int32), "soft": True}
                else:
                    F = [list(f) for f in m["mesh"]["faces"]]
                    if not F:
                        continue
                    P = np.asarray(m["mesh"]["points"], np.float32).reshape(-1, 3)
                    topo = {"counts": pack([len(f) for f in F], np.int32), "verts": pack([v for f in F for v in f], np.int32),
                            "mat": pack([names.index(faces.get(i, whole)) for i in range(len(F))], np.int32),
                            "soft": bool(m.get("soft") or m.get("smooth"))}
                    uv, fuv = m["mesh"].get("uvs"), m["mesh"].get("fuv")
                    if uv and fuv and [len(f) for f in fuv] == [len(f) for f in F]:
                        topo["uv"] = pack(np.asarray(uv, float).reshape(-1, 2)[[i for f in fuv for i in f]], np.float32)
                hit = m["_cycles"] = (key, topo, P, names)
            _k, topo, P, names = hit
            def mats(m=m, names=names):
                return [self._material(mt.look(s, mt.get(s, n) or n) if n else {"name": "model", "color": m.get("color", [.62] * 3)}, [])
                        for n in names]
            yield ("model", m["name"]), topo, P, tools.world(m["name"], snaps), int(m.get("smooth", 0)), mats

    # ---------------------------------------------------------------- message
    def message(self, vp, snaps, opts):
        """opts: width, height, smooth (0-3), mode (clay / objects / textured), flipped, dof, key, sky."""
        out, seen = [], set()
        textured, mrev = opts["mode"] == "textured", getattr(self.app.scene, "mat_rev", 0)
        for oid, topo, P, M, smooth, mats in self._objects(vp, snaps):
            seen.add(oid)
            old = self.sent.get(oid)
            level = opts["smooth"] if smooth is True else int(smooth)
            new = {"topo": topo, "P": P, "M": None if M is None else np.asarray(M, float).tobytes(), "smooth": level,
                   "mats": mrev if textured else (old or {}).get("mats"), "hide": False}
            d = {"id": oid}
            if old is None or old["topo"] is not topo:
                d["topo"] = topo
                old = None
            if old is None or old["P"] is not P:          # the engine makes a new array when something moved
                d["P"] = pack(np.nan_to_num(np.asarray(P, np.float32)), np.float32)
            if M is not None and (old is None or old["M"] != new["M"]):
                d["M"] = np.asarray(M, float).tolist()
            if old is None or old["smooth"] != level:
                d["smooth"] = level
            if old is None or old["hide"]:
                d["hide"] = False
            if textured and (old is None or old["mats"] != mrev):
                d["mats"] = mats()
            self.sent[oid] = new
            if len(d) > 1:
                out.append(d)
        gone = []
        ids = {id(r.rig) for r in self.app.scene.rigs}
        for oid, st in list(self.sent.items()):
            if oid in seen:
                continue
            if oid[0] == "rig" and oid[1] in ids:         # hidden on this frame: kept on the other side
                if not st["hide"]:
                    st["hide"] = True
                    out.append({"id": oid, "hide": True})
            else:
                gone.append(oid)
                del self.sent[oid]
        return {"op": "update", "meshes": out, "remove": gone,
                "camera": camera(vp, opts["width"], opts["height"], opts["dof"]),
                "look": {k: opts[k] for k in ("mode", "flipped", "key", "sky")}}


def resolution(scene, percent):
    """The shot's render size (Maya's Render Settings) at a percentage, even numbers."""
    r = getattr(scene, "render_resolution", None) or [1920, 1080]
    w = max(64, int(round(float(r[0]) * percent / 200.0)) * 2)
    return w, max(64, int(round(w / res_aspect(scene) / 2.0)) * 2)
