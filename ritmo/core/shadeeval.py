"""What the viewport shows for a shading network: the surface colour evaluated over the UV tile with numpy.

A material whose colour is one plain texture file gives that file; a constant network gives a colour; anything else
is baked to an image once per edit (Maya's viewport bakes procedural textures the same way). Nodes that need a
renderer (ambient occlusion, curvature, AOVs, OSL...) give their own colour, and solid (3D) textures are sampled on
the UV plane: good enough to work, the final look is the renderer's. The node functions are in shadenodes.py."""
import hashlib
import json
import os

import numpy as np

from . import shadenet as sn

LUM = np.array([0.2126, 0.7152, 0.0722])
NODES = {}
VERSION = 1


def node(*types):
    def deco(fn):
        for t in types:
            NODES[t] = fn
        return fn
    return deco


def rgb(x, n):
    x = np.asarray(x, float)
    if x.ndim == 0:
        return np.broadcast_to(x, (n, 3))
    if x.ndim == 1:
        if len(x) == n and n not in (2, 3, 4):
            return np.repeat(x[:, None], 3, 1)
        x = np.r_[x, 0.0, 0.0][:3]
        return np.broadcast_to(x[None], (n, 3))
    return x if x.shape[1] == 3 else np.c_[x, np.zeros((len(x), 1))] if x.shape[1] == 2 else x[:, :3]


def flt(x, n):
    x = np.asarray(x, float)
    if x.ndim == 0:
        return np.broadcast_to(x, (n,))
    if x.ndim == 2:
        return x.mean(1)
    return x if len(x) == n else np.broadcast_to(x.mean(), (n,))


def lum(c):
    return c @ LUM


def to_hsv(c):
    c = np.asarray(c, float)
    mx, mn = c.max(1), c.min(1)
    d = mx - mn
    dd = np.where(d > 1e-12, d, 1.0)
    h = np.where(mx == c[:, 0], (c[:, 1] - c[:, 2]) / dd % 6,
                 np.where(mx == c[:, 1], (c[:, 2] - c[:, 0]) / dd + 2, (c[:, 0] - c[:, 1]) / dd + 4)) / 6.0
    return np.c_[np.where(d > 1e-12, h, 0.0), np.where(mx > 1e-12, d / np.where(mx > 1e-12, mx, 1), 0.0), mx]


def to_rgb(h):
    i = (h[:, 0] % 1.0) * 6.0
    k = np.stack([(5 + i) % 6, (3 + i) % 6, (1 + i) % 6], 1)
    return h[:, 2:3] - h[:, 2:3] * h[:, 1:2] * np.clip(np.minimum(k, 4 - k), 0, 1)


class Eval:
    def __init__(self, scene, uv, tile=1001, image=None):
        self.s, self.uv, self.n, self.tile = scene, uv, len(uv), tile
        self.image = image or (lambda p: None)
        self.memo, self.busy = {}, set()
        self._in, self._val = {}, {}

    def src(self, n):
        d = self._in.get(n)
        if d is None:
            d = self._in[n] = sn.inputs(self.s, n)
            self._val[n] = sn.values(self.s, n)
        return d

    def linked(self, n, plug):
        return plug in self.src(n)

    def raw(self, n, plug):
        """The value typed on a node (no connections)."""
        self.src(n)
        v = self._val[n].get(plug)
        return sn.value(self.s, n, plug) if v is None else v

    def get(self, n, plug, uv=None):
        uv = self.uv if uv is None else uv
        ins = self.src(n)
        s = ins.get(plug)
        if s is not None:
            return self.out(*s.split(".", 1), uv)
        a, k = sn.attr(sn.node_type(self.s, n), plug)
        v = self.raw(n, plug)
        if a is not None and k is None and a.children:
            head = plug.rpartition(".")[0]
            kids = [(head + "." if head else "") + c for c in a.children]
            if any(c in ins for c in kids):
                base = list(v or [0.0] * len(kids))
                return np.stack([np.array(flt(self.out(*ins[c].split(".", 1), uv), self.n)) if c in ins
                                 else np.full(self.n, float(base[i])) for i, c in enumerate(kids)], 1)
        return np.asarray(0.0 if v is None or isinstance(v, str) else v, float)

    def c(self, n, plug, uv=None):
        return rgb(self.get(n, plug, uv), self.n)

    def f(self, n, plug, uv=None):
        return flt(self.get(n, plug, uv), self.n)

    def num(self, n, plug):
        """A number that does not change over the surface (the mean when it is driven)."""
        v = np.asarray(self.get(n, plug), float)
        return float(v.mean()) if v.size else 0.0

    def out(self, n, plug, uv):
        typ = sn.node_type(self.s, n)
        if typ is None:
            return np.asarray(0.5)
        _a, k = sn.attr(typ, plug)
        if k is not None:
            p, k = sn.parent_plug(typ, plug)
            v = np.asarray(self.out(n, p, uv), float)
            return v[:, k] if v.ndim == 2 and k < v.shape[1] else v[k] if v.ndim == 1 and v.shape[0] in (2, 3) else v
        key = (n, plug, id(uv))
        if key in self.memo:
            return self.memo[key][0]
        if key in self.busy:
            return np.asarray(0.5)
        self.busy.add(key)
        try:
            fn = NODES.get(typ)
            v = fn(self, n, uv, plug, typ) if fn is not None else self.fallback(n, uv, typ)
        except Exception as e:
            print("shading node %s (%s): %s" % (n, typ, e))
            v = np.asarray(0.5)
        self.busy.discard(key)
        self.memo[key] = (v, uv)                         # uv kept alive: its id is the key
        return v

    def fallback(self, n, uv, typ):
        """A node this preview does not know: its first connected (else first) colour input."""
        t = sn.ntype(typ)
        ins = self.src(n)
        if t is None:
            s = next(iter(ins.values()), None)
            return self.out(*s.split(".", 1), uv) if s else np.asarray([0.5] * 3)
        ks = [a.name for a in t.attrs.values() if "i" in a.io and not a.parent and not a.multi and a.kind == "color"]
        for a in [x for x in ks if x in ins] + ks[:1]:
            return self.c(n, a, uv)
        return np.asarray([0.5] * 3)

    def coord(self, n, uv, plug="uvCoord"):
        if plug in self.src(n):
            v = np.asarray(self.get(n, plug, uv), float)
            return v if v.ndim == 2 else uv
        return uv

    def p3(self, n, uv):
        """A point for a solid texture: the UV plane through its place3dTexture (Maya: -1..1 cube)."""
        p = np.c_[uv * 2 - 1, np.zeros(self.n)]
        s = self.src(n).get("placementMatrix")
        if s:
            pl = s.split(".")[0]
            sc = np.asarray(sn.value(self.s, pl, "scale") or [1, 1, 1], float)
            p = (p - np.asarray(sn.value(self.s, pl, "translate") or [0, 0, 0], float)) / np.where(np.abs(sc) > 1e-6, sc, 1)
        return p

    def balance(self, n, uv, col, alpha, plug, inside=None):
        """Maya's Color Balance / Effects of every texture."""
        if self.raw(n, "invert"):
            col, alpha = 1 - col, 1 - alpha
        if self.raw(n, "alphaIsLuminance"):
            alpha = lum(col)
        col = col * self.c(n, "colorGain") + self.c(n, "colorOffset")
        alpha = alpha * self.f(n, "alphaGain") + self.f(n, "alphaOffset")
        if inside is not None and not inside.all():
            col = np.where(inside[:, None], col, self.c(n, "defaultColor"))
        return alpha if plug == "outAlpha" else 1 - rgb(alpha, self.n) if plug == "outTransparency" else col


def file_path(scene, n):
    """The texture a file / aiImage node reads, as a <UDIM> pattern when it is tiled."""
    typ = sn.node_type(scene, n)
    p = sn.value(scene, n, "filename" if typ == "aiImage" else "fileTextureName") or ""
    p = p.replace("<udim>", "<UDIM>")
    if typ == "file" and sn.value(scene, n, "uvTilingMode") == 3 and "<UDIM>" not in p:
        pat = (sn.value(scene, n, "fileTextureNamePattern") or "").replace("<udim>", "<UDIM>")
        if "<UDIM>" in pat:
            return pat
        from ..ui.textures import udim_pattern
        p = udim_pattern(p)
    return p


# ------------------------------------------------------------------------------------------ the look of a material
# type -> (colour, weight); everything else goes through Eval.fallback
SURF = {"lambert": ("color", "diffuse"), "blinn": ("color", "diffuse"), "phong": ("color", "diffuse"),
        "phongE": ("color", "diffuse"), "anisotropic": ("color", "diffuse"), "standardSurface": ("baseColor", "base"),
        "aiStandardSurface": ("baseColor", "base"), "aiLambert": ("KdColor", "Kd"), "aiFlat": ("color", None),
        "surfaceShader": ("outColor", None), "aiToon": ("baseColor", "base"), "aiCarPaint": ("baseColor", "base"),
        "aiStandardHair": ("baseColor", "base"), "aiStandard": ("color", "Kd"), "aiSkin": ("shallowScatterColor", None),
        "aiMatte": ("color", None), "aiUtility": ("color", None), "aiWireframe": ("fillColor", None),
        "aiAmbientOcclusion": ("white", None), "aiStandardVolume": ("scatterColor", "scatter"),
        "useBackground": ("specularColor", None), "volumeFog": ("color", None), "envFog": ("color", None),
        "lightFog": ("color", None), "aiFog": ("color", None)}
PBR = {"standardSurface", "aiStandardSurface"}
EMIT = {"standardSurface": ("emissionColor", "emission"), "aiStandardSurface": ("emissionColor", "emission"),
        "lambert": ("incandescence", None), "blinn": ("incandescence", None), "phong": ("incandescence", None),
        "phongE": ("incandescence", None), "anisotropic": ("incandescence", None), "aiToon": ("emissionColor", "emission")}
BALANCE = ("colorGain", "colorOffset", "invert", "exposure", "multiply", "offset", "swapSt", "sflip", "tflip", "sscale",
           "tscale", "soffset", "toffset")


# What makes a material see-through in Maya's viewport: (opacity plug, transmission plug, opacity is a transparency)
ALPHA = {"standardSurface": ("opacity", "transmission", False), "aiStandardSurface": ("opacity", "transmission", False),
         "aiToon": ("opacity", "transmission", False), "aiStandard": ("opacity", "Kt", False),
         "aiLambert": ("opacity", None, False), "aiFlat": (None, None, False), "aiStandardHair": ("opacity", None, False),
         "lambert": ("transparency", None, True), "blinn": ("transparency", None, True),
         "phong": ("transparency", None, True), "phongE": ("transparency", None, True),
         "anisotropic": ("transparency", None, True), "layeredShader": ("inputs[0].transparency", None, True)}
TRANSMISSION_SEEN = 0.85       # full transmission keeps a trace of the surface (Maya's viewport shows its reflections)


def see_through(opacity, transmission):
    """Viewport alpha of a surface from its opacity (0..1) and transmission weight (0..1)."""
    return float(np.clip(opacity, 0.0, 1.0)) * (1.0 - TRANSMISSION_SEEN * float(np.clip(transmission, 0.0, 1.0)))


def alpha(scene, name, E=None):
    """The viewport alpha of a material: its opacity / transparency and its transmission (1 = opaque)."""
    typ = sn.node_type(scene, name)
    a = ALPHA.get(typ)
    if a is None:
        return 1.0
    op_plug, tr_plug, inverted = a
    try:
        E = E or Eval(scene, _grid(8), image=_images(()))
        op = float(np.nan_to_num(E.c(name, op_plug)).mean()) if op_plug else 1.0
        if op_plug and inverted:
            op = 1.0 - op
        tr = float(np.nan_to_num(E.f(name, tr_plug)).mean()) if tr_plug else 0.0
    except Exception:
        return 1.0
    return see_through(op, tr)


def _plain_file(scene, n, plug):
    """The texture of a colour input when it is one file as it is (no placement, balance or anything between)."""
    s = sn.inputs(scene, n).get(plug)
    if s is None or not s.endswith(".outColor"):
        return None
    f = s.split(".")[0]
    if sn.node_type(scene, f) not in ("file", "aiImage"):
        return None
    if any(k in BALANCE for k in sn.values(scene, f)):
        return None
    for k, src in sn.inputs(scene, f).items():
        p = src.split(".")[0]
        if sn.node_type(scene, p) != "place2dTexture":
            if k.startswith(BALANCE) or k in ("uvCoord", "uvcoords"):
                return None
        elif any(a not in ("uvFilterSize", "fast") for a in sn.values(scene, p)) or \
                any(a.startswith("uvCoord") for a in sn.inputs(scene, p)):
            return None
    return file_path(scene, f) or None


def files(scene, name):
    return [f for f in (file_path(scene, n) for n in sn.upstream(scene, name)
                        if sn.node_type(scene, n) in ("file", "aiImage", "psdFileTex", "movie")) if f]


def _images(dirs=()):
    from ..ui import textures
    cache = {}

    def get(p):
        if p not in cache:
            q = textures.resolve_path(p, dirs) if p else None
            try:
                cache[p] = textures._image(q) if q and os.path.exists(q) else None
            except Exception:
                cache[p] = None
        return cache[p]
    return get


def _grid(res):
    x = (np.arange(res) + .5) / res
    return np.stack(np.meshgrid(x, x), -1).reshape(-1, 2)


def thumb(scene, name, plug=None, res=40, dirs=()):
    """(res, res, 3) float image of a node's output, row 0 at the top: its swatch. None: nothing to show."""
    typ = sn.node_type(scene, name)
    if typ is None or typ in ("shadingEngine", "place3dTexture") or sn.ntype(typ) is None:
        return None
    plug = plug or sn.main_out(typ)
    if plug is None:
        return None
    E = Eval(scene, _grid(res), image=_images(dirs))
    return np.clip(np.nan_to_num(rgb(E.out(name, plug, E.uv), res * res)), 0, 1).reshape(res, res, 3)[::-1]


def _signature(scene, name):
    net = [(n, sn.node_type(scene, n), sn.values(scene, n), sn.inputs(scene, n)) for n in sn.upstream(scene, name)]
    return hashlib.sha1(json.dumps([VERSION, net], sort_keys=True, default=str).encode()).hexdigest()[:20]


def look(scene, name, dirs=()):
    """{"name", "color", "texture", "pbr", "weight", "alpha"} for the viewport, cached until the network changes."""
    cache = scene.__dict__.setdefault("_look_cache", {})
    rev = getattr(scene, "mat_rev", 0)
    hit = cache.get(name)
    if hit is not None and hit[0] == rev:
        return hit[1]
    sig = _signature(scene, name)
    out = hit[1] if hit is not None and hit[2] == sig else _look(scene, name, sig, dirs)
    cache[name] = (rev, out, sig)
    return out


def _look(scene, name, sig, dirs):
    typ = sn.node_type(scene, name)
    out = {"name": name, "color": [0.5, 0.5, 0.5], "texture": None, "pbr": typ in PBR, "weight": 1.0, "alpha": 1.0}
    ins, v = sn.inputs(scene, name), sn.values(scene, name)
    if typ in SURF:
        col, w = SURF[typ]
        path = _plain_file(scene, name, col)
        em = EMIT.get(typ)
        glow = em and (any(p.startswith(em[0]) for p in ins) and (em[1] is None or v.get(em[1]) or em[1] in ins)
                       or (any(v.get(em[0]) or ()) if em[1] is None else bool(v.get(em[1]))))
        if path and not glow and w not in ins:
            out["alpha"] = alpha(scene, name)
            out["texture"] = path
            out["weight"] = float(sn.value(scene, name, w)) if w else 1.0
            out["color"] = [out["weight"]] * 3
            return out
    fs = files(scene, name)
    E = Eval(scene, _grid(8), image=_images(dirs))
    plug = sn.main_out(typ) or "outColor"
    small = rgb(np.nan_to_num(E.out(name, plug, E.uv)), 64)
    out["color"] = [float(x) for x in np.clip(small.mean(0), 0, 1)]
    out["alpha"] = alpha(scene, name, E)
    if fs or _varies(scene, name):
        out["texture"] = bake(scene, name, plug, sig, fs, dirs)
    return out


def _varies(scene, name):
    """Is there a texture in the network? (a fine pattern can look flat on a coarse grid)"""
    for n in sn.upstream(scene, name):
        t = sn.ntype(sn.node_type(scene, n) or "")
        if t is not None and ("Texture" in t.group[1] or t.name in ("aiRampRgb", "aiRampFloat", "simplexNoise", "aiStateFloat")):
            return True
    return False


def _tiles(fs, dirs):
    from ..ui import textures
    for f in fs:
        if "<UDIM>" in f:
            q = textures.resolve_path(f, dirs) or f
            pre, post = os.path.basename(q).split("<UDIM>")
            try:
                ids = {x[len(pre):len(x) - len(post)] for x in os.listdir(os.path.dirname(q)) if x.startswith(pre) and x.endswith(post)}
            except OSError:
                continue
            ids = sorted(int(x) for x in ids if x.isdigit())[:24]
            if ids:
                return ids, True
    return [1001], False


def bake(scene, name, plug, sig, fs, dirs=()):
    """Image of the network over the UV tile (one per UDIM tile when its files are tiled)."""
    from PySide6 import QtGui

    from ..app_paths import data_dir
    d = os.path.join(data_dir(), "shade_bake")
    os.makedirs(d, exist_ok=True)
    tiles, udim = _tiles(fs, dirs)
    res = 1024 if fs and not udim else 512
    get = _images(dirs)
    for t in tiles:
        p = os.path.join(d, "%s%s.png" % (sig, ".%d" % t if udim else ""))
        if os.path.exists(p):
            continue
        E = Eval(scene, _grid(res), t, get)
        a = np.clip(np.nan_to_num(rgb(E.out(name, plug, E.uv), res * res)), 0, 1)
        a = (a * 255 + .5).astype(np.uint8).reshape(res, res, 3)[::-1]
        a = np.ascontiguousarray(np.dstack([a, np.full((res, res, 1), 255, np.uint8)]))
        QtGui.QImage(a.data, res, res, res * 4, QtGui.QImage.Format_RGBA8888).save(p)
    return os.path.join(d, sig + (".<UDIM>" if udim else "") + ".png").replace("\\", "/")


from . import shadenodes  # noqa: E402,F401  (fills NODES)
