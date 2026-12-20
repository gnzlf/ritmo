"""The shading nodes the viewport preview computes (shadeeval.Eval), by Maya / Arnold type.
Each function: fn(E, node, uv, output plug, type) -> (n, 3), (n,) or a constant."""
import numpy as np

from . import shadenet as sn
from .shadeeval import EMIT, SURF, file_path, flt, lum, node, rgb, to_hsv, to_rgb

_rng = np.random.RandomState(7)
_PERM = np.concatenate([_rng.permutation(256)] * 2)
_GRAD = _rng.normal(size=(256, 3))
_GRAD /= np.linalg.norm(_GRAD, axis=1)[:, None]
_RAND = _rng.rand(256, 3)


def _hash(i, dx, dy, dz):
    return _PERM[_PERM[_PERM[(i[:, 0] + dx) & 255] + ((i[:, 1] + dy) & 255)] + ((i[:, 2] + dz) & 255)]


def perlin(p):
    """Gradient noise -1..1 of (n, 3) points."""
    i = np.floor(p).astype(np.int64)
    f = p - i
    u = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) * (u[:, 2] if dz else 1 - u[:, 2])
                out = out + w * ((f - (dx, dy, dz)) * _GRAD[_hash(i, dx, dy, dz)]).sum(1)
    return out * 1.5


def fbm(p, octaves=4, ratio=0.5, fr=2.0):
    out, a = 0.0, 1.0
    for _ in range(int(max(1, min(8, octaves)))):
        out = out + a * perlin(p)
        p = p * fr + 17.3
        a *= ratio
    return out


def cells(p, jitter=1.0):
    """(distance to the nearest point, second nearest, random colour of the cell)."""
    i = np.floor(p).astype(np.int64)
    f = p - i
    d1 = np.full(len(p), 9.0)
    d2 = d1.copy()
    cid = np.zeros(len(p), np.int64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                h = _hash(i, dx, dy, dz)
                d = np.linalg.norm(np.array([dx, dy, dz]) + 0.5 + (_RAND[h] - 0.5) * jitter - f, axis=1)
                near = d < d1
                d2 = np.where(near, d1, np.minimum(d2, d))
                cid = np.where(near, h, cid)
                d1 = np.where(near, d, d1)
    return d1, d2, _RAND[cid]


def result(col, alpha, plug):
    return alpha if plug == "outAlpha" else 1 - alpha if plug == "outTransparency" else col


def _div(a, b):
    ok = np.abs(b) > 1e-9
    return np.where(ok, a / np.where(ok, b, 1.0), 0.0)


# ------------------------------------------------------------------------------------------ placement, files
def _rot(p, deg):
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    q = p - 0.5
    return np.c_[q[:, 0] * c + q[:, 1] * s, -q[:, 0] * s + q[:, 1] * c] + 0.5


@node("place2dTexture")
def _p2d(E, n, uv, plug, typ):
    g = lambda a: np.asarray(E.raw(n, a), float)
    cov, tr, p = g("coverage"), g("translateFrame"), uv
    if E.raw(n, "rotateFrame"):
        p = _rot(p, float(g("rotateFrame")))
    f = (p - tr) / np.where(np.abs(cov) > 1e-9, cov, 1)
    for k, w in ((0, "wrapU"), (1, "wrapV")):
        if cov[k] != 1.0 or tr[k] != 0.0:
            q = f[:, k] % (1 / cov[k] if cov[k] else 1) if E.raw(n, w) else f[:, k]
            f[:, k] = np.where((q >= 0) & (q <= 1), q, np.nan)          # outside the frame: the default colour
    q = f * g("repeatUV") + g("offset")
    if E.raw(n, "stagger"):
        q[:, 0] += 0.5 * (np.floor(q[:, 1]) % 2)
    for k, m in ((0, "mirrorU"), (1, "mirrorV")):
        if E.raw(n, m):
            i = np.floor(q[:, k])
            fr = q[:, k] - i
            q[:, k] = i + np.where(i % 2 == 1, 1 - fr, fr)
    if E.raw(n, "rotateUV"):
        q = _rot(q, float(g("rotateUV")))
    nz = g("noiseUV")
    if nz.any():
        s = np.nan_to_num(q) * 8
        q = q + np.c_[perlin(np.c_[s, np.zeros(E.n)]), perlin(np.c_[s, np.full(E.n, 5.5)])] * nz
    return q


@node("uvChooser")
def _uvc(E, n, uv, plug, typ):
    return uv


@node("aiUvTransform")
def _uvt(E, n, uv, plug, typ):
    g = lambda a: np.asarray(E.raw(n, a), float)
    u = {0: 180 / np.pi, 1: 1.0, 2: 360.0}.get(int(E.raw(n, "unit")), 1.0)
    q = _div(uv - g("pivotFrame"), g("scaleFrame")) + g("pivotFrame") - g("translateFrame")
    q = _div(_rot(q, float(g("rotateFrame")) * u), g("coverage")) * g("repeat") + g("offset")
    q = _rot(q, float(g("rotate")) * u)
    if E.raw(n, "flipU"):
        q[:, 0] = 1 - q[:, 0]
    if E.raw(n, "flipV"):
        q[:, 1] = 1 - q[:, 1]
    if E.raw(n, "swapUv"):
        q = np.array(q[:, ::-1])
    return E.c(n, "passthrough", q)


def sample(im, uv):
    w, h, data = im
    a = data.reshape(h, w, 4)
    u = (uv[:, 0] % 1.0) * w - 0.5
    v = (uv[:, 1] % 1.0) * h - 0.5
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    fu, fv = (u - i)[:, None], (v - j)[:, None]
    g = lambda x, y: a[y % h, x % w].astype(np.float32)
    c = (g(i, j) * (1 - fu) + g(i + 1, j) * fu) * (1 - fv) + (g(i, j + 1) * (1 - fu) + g(i + 1, j + 1) * fu) * fv
    return c[:, :3] / 255.0, c[:, 3] / 255.0


@node("file", "aiImage", "psdFileTex", "movie")
def _file(E, n, uv, plug, typ):
    q = E.coord(n, uv, "uvcoords" if typ == "aiImage" else "uvCoord")
    ok = np.isfinite(q).all(1)
    q = np.where(ok[:, None], q, 0.0)
    im = E.image(file_path(E.s, n).replace("<UDIM>", str(E.tile)))
    if typ == "aiImage":
        g = lambda a: float(E.raw(n, a) or 0)
        if im is None:
            col, al = np.broadcast_to(np.asarray(E.raw(n, "missingTextureColor"), float), (E.n, 3)), np.ones(E.n)
        else:
            q = np.array(q[:, ::-1]) if g("swapSt") else q
            if g("sflip"):
                q[:, 0] = 1 - q[:, 0]
            if g("tflip"):
                q[:, 1] = 1 - q[:, 1]
            col, al = sample(im, q * (g("sscale"), g("tscale")) + (g("soffset"), g("toffset")))
        return result(col * E.c(n, "multiply") + E.c(n, "offset"), al, plug)
    if im is None:
        return E.balance(n, uv, E.c(n, "defaultColor"), np.ones(E.n), plug)
    col, al = sample(im, q)
    return E.balance(n, uv, col * 2.0 ** float(E.raw(n, "exposure") or 0), al, plug, ok)


# ------------------------------------------------------------------------------------------ Maya 2D textures
def _interp(t, pos, val, mode):
    """Ramp lookup; mode per key: 0 none, 1 linear, 2 smooth, 3 spline. val: (k,), (k, 3) or a list of textures."""
    o = np.argsort(pos, kind="stable")
    pos = np.asarray(pos, float)[o]
    mode = np.broadcast_to(np.asarray(mode), (len(pos),))[o]
    val = np.stack([val[i] for i in o])                            # (k, n) or (k, n, 3)
    if len(pos) == 1:
        return val[0]
    t = np.nan_to_num(t)
    k = np.clip(np.searchsorted(pos, t, "right") - 1, 0, len(pos) - 2)
    x = np.clip((t - pos[k]) / np.maximum(pos[k + 1] - pos[k], 1e-9), 0, 1)
    m = mode[k]
    x = np.where(m == 0, (x >= 1).astype(float), np.where(m == 1, x, x * x * (3 - 2 * x)))
    x = x if val.ndim == 2 else x[:, None]
    r = np.arange(len(t))
    return val[k, r] * (1 - x) + val[k + 1, r] * x


def _ramp(E, n, t, arr, pos, val, interp, vec, mode=1):
    ids = sn.elements(E.s, n, arr)
    if not ids:
        return rgb(t, E.n) if vec else t
    e = ["%s[%d]." % (arr, i) for i in ids]
    P = [E.num(n, x + pos) for x in e]
    V = [np.array(E.c(n, x + val) if vec else E.f(n, x + val)) for x in e]
    M = [int(E.raw(n, x + interp) or 0) for x in e] if interp else [mode] * len(e)
    return _interp(t, P, V, M)


@node("ramp")
def _ramp2d(E, n, uv, plug, typ):
    q = E.coord(n, uv)
    ok = np.isfinite(q).all(1)
    u, v = np.nan_to_num(q[:, 0]), np.nan_to_num(q[:, 1])
    uw, vw = E.num(n, "uWave"), E.num(n, "vWave")
    u, v = (u + uw * 0.5 * np.sin(v * 2 * np.pi)) % 1.0, (v + vw * 0.5 * np.sin(u * 2 * np.pi)) % 1.0
    nz = E.num(n, "noise")
    if nz:
        v = v + nz * 0.5 * perlin(np.c_[np.c_[u, v] * E.num(n, "noiseFreq") * 10, np.zeros(E.n)])
    a, b = u - .5, v - .5
    kind = int(E.raw(n, "type"))
    if kind == 8:                                                 # tartan
        t = (u + v) / 2
    else:
        t = {0: v, 1: u, 2: (u + v) / 2, 3: np.arctan2(b, a) / (2 * np.pi) % 1, 4: np.hypot(a, b) * 2 ** .5,
             5: np.maximum(abs(a), abs(b)) * 2, 6: np.minimum(abs(a), abs(b)) * 2}.get(kind, v)
    ip = int(E.raw(n, "interpolation"))
    col = _ramp(E, n, t, "colorEntryList", "position", "color", None, True, 0 if ip == 0 else 1 if ip in (1, 2, 3) else 2)
    return E.balance(n, uv, col, lum(col), plug, ok)


@node("checker", "grid", "bulge")
def _checker(E, n, uv, plug, typ):
    q = E.coord(n, uv)
    ok = np.isfinite(q).all(1)
    f = np.nan_to_num(q) % 1.0
    if typ == "checker":
        m, a, b = ((f[:, 0] < .5) != (f[:, 1] < .5)).astype(float), E.c(n, "color2"), E.c(n, "color1")
    elif typ == "grid":
        m = ((f[:, 0] < E.num(n, "uWidth")) | (f[:, 1] < E.num(n, "vWidth"))).astype(float)
        a, b = E.c(n, "fillerColor"), E.c(n, "lineColor")
    else:
        w = [np.clip(np.sin(f[:, k] * np.pi) / max(1e-3, E.num(n, x) * 5), 0, 1) for k, x in ((0, "uWidth"), (1, "vWidth"))]
        m, a, b = w[0] * w[1], np.zeros((E.n, 3)), np.ones((E.n, 3))
    if typ != "bulge":
        m = 0.5 + (m - 0.5) * E.f(n, "contrast")
    return E.balance(n, uv, a + (b - a) * m[:, None], m, plug, ok)


@node("noise", "fractal", "simplexNoise", "mountain", "ocean", "water", "fluidTexture2D", "mandelbrot")
def _noise(E, n, uv, plug, typ):
    has = sn.ntype(typ).attrs
    q = np.nan_to_num(E.coord(n, uv))
    g = lambda a, d: E.num(n, a) if a in has else d
    fr = g("frequency", 8.0) / 2 if typ == "noise" else g("scale", 4.0) if typ == "simplexNoise" else 4.0
    p = np.c_[q * fr, np.full(E.n, g("time", 0.0))]
    if typ == "mandelbrot":
        z = np.zeros(E.n, complex)
        c = (q[:, 0] * 3 - 2.2) + 1j * (q[:, 1] * 3 - 1.5)
        m = np.zeros(E.n)
        for _ in range(40):
            z = np.where(np.abs(z) < 4, z * z + c, z)
            m += np.abs(z) < 4
        m = m / 40
    else:
        kind = int(E.raw(n, "noiseType") or 0) if typ == "noise" else 0
        if kind == 1:
            m = np.clip(1 - cells(p)[0], 0, 1)
        elif kind == 2:
            m = 0.5 + 0.5 * np.sin(p[:, 0] * 3 + 2 * perlin(p))
        else:
            x = fbm(p, g("depthMax", 4) + 1 if typ == "noise" else g("octaves", 5), g("ratio", .707), max(1.2, g("frequencyRatio", 2.0)))
            m = np.abs(x) if g("inflection", 0) else 0.5 + 0.5 * x
        m = np.clip(m * g("amplitude", 1.0) + g("threshold", 0.0), 0, 1)
    col = rgb(m, E.n)
    if typ == "mountain":
        col = np.where((m > g("snowAltitude", .5))[:, None], E.c(n, "snowColor"), E.c(n, "rockColor") * (0.6 + m[:, None] * .6))
    return E.balance(n, uv, col, m, plug) if "colorGain" in has else result(col, m, plug)


@node("cloth")
def _cloth(E, n, uv, plug, typ):
    i = (np.nan_to_num(E.coord(n, uv)) % 1.0) * 2
    j = np.floor(i).astype(int)
    f = i - j
    over = (j[:, 0] + j[:, 1]) % 2 == 0
    inu, inv = abs(f[:, 1] - .5) < E.num(n, "uWidth") / 2, abs(f[:, 0] - .5) < E.num(n, "vWidth") / 2
    c = np.where((inu & (over | ~inv))[:, None], E.c(n, "uColor"), np.where(inv[:, None], E.c(n, "vColor"), E.c(n, "gapColor")))
    return E.balance(n, uv, c, lum(c), plug)


# ------------------------------------------------------------------------------------------ solid textures
@node("solidFractal", "brownian", "cloud", "volumeNoise", "marble", "granite", "leather", "rock", "snow", "stucco", "wood",
      "crater", "mandelbrot3D", "fluidTexture3D")
def _solid(E, n, uv, plug, typ):
    has = sn.ntype(typ).attrs
    p = E.p3(n, uv) * 2
    x = fbm(p * 1.5, 5, E.num(n, "ratio") if "ratio" in has else 0.6)
    cols = [a for a, v in has.items() if v.kind == "color" and "i" in v.io and a not in ("colorGain", "colorOffset", "defaultColor")]
    if typ == "marble":
        m = np.clip(1 - abs(np.sin((p[:, 0] + x) * 4)) / max(.02, E.num(n, "veinWidth") * 6), 0, 1)
    elif typ == "wood":
        m = ((np.hypot(p[:, 0], p[:, 1]) * 8 + x) % 1.0) ** 2
    elif typ in ("leather", "rock", "granite", "stucco", "crater", "snow"):
        d1, d2, _r = cells(p * (4 if typ != "crater" else 1.5))
        m = np.clip((d2 - d1) * 2 if typ == "leather" else 1 - d1, 0, 1)
    else:
        m = np.clip(.5 + .5 * x, 0, 1)
    if len(cols) >= 2:
        a, b = E.c(n, cols[0]), E.c(n, cols[1])
        col = a + (b - a) * m[:, None]
    else:
        col = rgb(m, E.n)
    return E.balance(n, uv, col, m, plug)


@node("projection", "stencil")
def _proj(E, n, uv, plug, typ):
    col = E.c(n, "image", E.coord(n, uv) if typ == "stencil" else uv)
    if typ == "stencil" and E.linked(n, "mask"):
        m = E.f(n, "mask")[:, None]
        col = col * (1 - m) + E.c(n, "defaultColor") * m
    return E.balance(n, uv, col, np.ones(E.n), plug)


@node("layeredTexture")
def _layered(E, n, uv, plug, typ):
    out, oa = np.zeros((E.n, 3)), np.zeros(E.n)
    for i in reversed(sn.elements(E.s, n, "inputs")):                 # the last entry is the bottom layer
        e = "inputs[%d]." % i
        if not E.raw(n, e + "isVisible"):
            continue
        fs, al, bs = E.c(n, e + "color", uv), E.f(n, e + "alpha", uv), out
        fa = al[:, None]
        m = int(E.raw(n, e + "blendMode"))
        out = {0: lambda: fs, 1: lambda: fs * fa + bs * (1 - fa), 2: lambda: bs * fa, 3: lambda: bs * (1 - fa), 4: lambda: bs + fs * fa,
               5: lambda: bs - fs * fa, 6: lambda: bs * (fs * fa + 1 - fa), 7: lambda: abs(fs - bs) * fa + bs * (1 - fa),
               8: lambda: np.maximum(fs, bs) * fa + bs * (1 - fa), 9: lambda: np.minimum(fs, bs) * fa + bs * (1 - fa),
               10: lambda: bs * (1 + fs * fa), 11: lambda: bs * (1 - fs * fa), 12: lambda: bs * (2 * fs * fa + 1 - fa),
               13: lambda: bs * (fs * fa + 1 - fa)}.get(m, lambda: fs)()
        oa = al if m == 0 else np.clip(oa + al * (1 - oa), 0, 1)
    return result(out, oa, plug)


# ------------------------------------------------------------------------------------------ Maya utilities
@node("blendColors")
def _blend(E, n, uv, plug, typ):
    b = E.f(n, "blender", uv)[:, None]
    return E.c(n, "color1", uv) * b + E.c(n, "color2", uv) * (1 - b)


@node("reverse", "aiComplement")
def _rev(E, n, uv, plug, typ):
    return 1 - E.c(n, "input", uv)


@node("clamp")
def _clamp(E, n, uv, plug, typ):
    lo = E.c(n, "min", uv)
    return np.clip(E.c(n, "input", uv), lo, np.maximum(lo, E.c(n, "max", uv)))


@node("contrast")
def _contrast(E, n, uv, plug, typ):
    v, c, b = np.clip(E.c(n, "value", uv), 0, 1), E.c(n, "contrast", uv), np.clip(E.c(n, "bias", uv), 1e-3, .999)
    v = v ** (np.log(.5) / np.log(b))
    return np.where(v < .5, .5 * (2 * v) ** c, 1 - .5 * (2 * (1 - v)) ** c)


@node("gammaCorrect")
def _gamma(E, n, uv, plug, typ):
    return np.maximum(E.c(n, "value", uv), 0) ** (1 / np.maximum(E.c(n, "gamma", uv), 1e-4))


@node("hsvToRgb")
def _h2r(E, n, uv, plug, typ):
    h = np.array(E.c(n, "inHsv", uv))
    h[:, 0] /= 360.0
    return to_rgb(h)


@node("rgbToHsv")
def _r2h(E, n, uv, plug, typ):
    h = to_hsv(E.c(n, "inRgb", uv))
    h[:, 0] *= 360.0
    return h


@node("luminance")
def _lum(E, n, uv, plug, typ):
    return lum(E.c(n, "value", uv))


@node("remapValue", "remapColor", "remapHsv")
def _remap(E, n, uv, plug, typ):
    i0, i1, o0, o1 = [E.f(n, a, uv) for a in ("inputMin", "inputMax", "outputMin", "outputMax")]
    nrm = lambda x: np.clip(_div(x - i0, i1 - i0), 0, 1)
    if typ == "remapValue":
        t = nrm(E.f(n, "inputValue", uv))
        if plug == "outColor":
            return _ramp(E, n, t, "color", "color_Position", "color_Color", "color_Interp", True) * (o1 - o0)[:, None] + o0[:, None]
        return _ramp(E, n, t, "value", "value_Position", "value_FloatValue", "value_Interp", False) * (o1 - o0) + o0
    c = E.c(n, "color", uv)
    c = to_hsv(c) if typ == "remapHsv" else c
    names = ("red", "green", "blue") if typ == "remapColor" else ("hue", "saturation", "value")
    c = np.stack([_ramp(E, n, nrm(c[:, i]), a, a + "_Position", a + "_FloatValue", a + "_Interp", False) * (o1 - o0) + o0
                  for i, a in enumerate(names)], 1)
    return to_rgb(c) if typ == "remapHsv" else c


@node("condition")
def _cond(E, n, uv, plug, typ):
    a, b = E.f(n, "firstTerm", uv), E.f(n, "secondTerm", uv)
    ok = [abs(a - b) < 1e-9, abs(a - b) >= 1e-9, a > b, a >= b, a < b, a <= b][int(E.raw(n, "operation"))]
    return np.where(ok[:, None], E.c(n, "colorIfTrue", uv), E.c(n, "colorIfFalse", uv))


@node("setRange")
def _setrange(E, n, uv, plug, typ):
    v, a, b, c, d = [E.c(n, x, uv) for x in ("value", "min", "max", "oldMin", "oldMax")]
    return a + np.clip(_div(v - c, d - c), 0, 1) * (b - a)


@node("multiplyDivide")
def _md(E, n, uv, plug, typ):
    a, b, op = E.c(n, "input1", uv), E.c(n, "input2", uv), int(E.raw(n, "operation"))
    return a if op == 0 else a * b if op == 1 else _div(a, b) if op == 2 else np.maximum(a, 0) ** b


@node("plusMinusAverage")
def _pma(E, n, uv, plug, typ):
    d = {"output1D": "input1D", "output2D": "input2D"}.get(plug, "input3D")
    xs = [E.get(n, "%s[%d]" % (d, i), uv) for i in sn.elements(E.s, n, d)]
    if not xs:
        return np.asarray(0.0)
    xs = [flt(x, E.n) if d == "input1D" else rgb(x, E.n) for x in xs]
    op = int(E.raw(n, "operation"))
    return xs[0] if op == 0 else xs[0] - sum(xs[1:]) if op == 2 else sum(xs) / (len(xs) if op == 3 else 1)


@node("multDoubleLinear", "addDoubleLinear")
def _dl(E, n, uv, plug, typ):
    a, b = E.f(n, "input1", uv), E.f(n, "input2", uv)
    return a * b if typ[0] == "m" else a + b


@node("colorConstant", "floatConstant", "premultiply", "unpremultiply")
def _const(E, n, uv, plug, typ):
    if typ == "floatConstant":
        return E.f(n, "inFloat", uv)
    c, a = E.c(n, "inColor", uv), E.f(n, "inAlpha", uv)
    return result(c * a[:, None] if typ[0] == "p" else _div(c, a[:, None]) if typ[0] == "u" else c, a, plug)


def _math(op, a, b):
    return (lambda: a + b, lambda: a - b, lambda: a * b, lambda: _div(a, b), lambda: np.minimum(a, b),
            lambda: np.maximum(a, b), lambda: np.maximum(a, 0) ** b)[min(6, op)]()


@node("floatMath", "colorMath")
def _fm(E, n, uv, plug, typ):
    op = int(E.raw(n, "operation") or 0)
    if typ == "floatMath":
        return _math(op, E.f(n, "floatA", uv), E.f(n, "floatB", uv))
    if plug == "outAlpha":
        return _math(op, E.f(n, "alphaA", uv), E.f(n, "alphaB", uv))
    return _math(op, E.c(n, "colorA", uv), E.c(n, "colorB", uv))


def _comp(op, a, b, f):
    return (lambda: a + b * f, lambda: a - b * f, lambda: a * (1 - f) + b * f, lambda: a * (b * f + 1 - f),
            lambda: 1 - (1 - a) * (1 - b * f), lambda: np.where(a < .5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b)) * f + a * (1 - f),
            lambda: abs(a - b) * f + a * (1 - f), lambda: a / np.maximum(1 - b * f, 1e-4),
            lambda: 1 - (1 - a) / np.maximum(b * f, 1e-4))[min(8, op)]()


@node("colorComposite", "floatComposite")
def _cc(E, n, uv, plug, typ):
    op, f = int(E.raw(n, "operation") or 0), E.f(n, "factor", uv)
    if typ[0] == "f":
        return _comp(op, E.f(n, "floatA", uv), E.f(n, "floatB", uv), f)
    return E.f(n, "alphaA", uv) if plug == "outAlpha" else _comp(op, E.c(n, "colorA", uv), E.c(n, "colorB", uv), f[:, None])


@node("colorCondition", "floatCondition")
def _ccond(E, n, uv, plug, typ):
    t = E.f(n, "condition", uv) > .5
    if typ[0] == "f":
        return np.where(t, E.f(n, "floatA", uv), E.f(n, "floatB", uv))
    if plug == "outAlpha":
        return np.where(t, E.f(n, "alphaA", uv), E.f(n, "alphaB", uv))
    return np.where(t[:, None], E.c(n, "colorA", uv), E.c(n, "colorB", uv))


@node("floatCorrect")
def _fcor(E, n, uv, plug, typ):
    v = np.maximum(E.f(n, "inFloat", uv) * E.f(n, "gain", uv) + E.f(n, "offset", uv), 0) ** (1 / np.maximum(E.f(n, "gammaScale", uv), 1e-4))
    return np.clip(v, E.f(n, "clampMin", uv), E.f(n, "clampMax", uv)) if E.raw(n, "clampOutput") else v


@node("colorCorrect")
def _ccor(E, n, uv, plug, typ):
    if plug == "outAlpha":
        return E.f(n, "inAlpha", uv)
    h = to_hsv(E.c(n, "inColor", uv))
    h[:, 0] += E.f(n, "hueShift", uv) / 360.0
    h[:, 1] = np.clip(h[:, 1] * E.f(n, "satGain", uv), 0, 1)
    h[:, 2] *= E.f(n, "valGain", uv)
    c = np.maximum(to_rgb(h) * E.c(n, "colGain", uv) + E.c(n, "colOffset", uv), 0) ** (1 / np.maximum(E.c(n, "colGamma", uv), 1e-4))
    return np.clip(c, E.c(n, "colClampMin", uv), E.c(n, "colClampMax", uv)) if E.raw(n, "colClamp") else c


@node("colorMask")
def _cmask(E, n, uv, plug, typ):
    m = E.f(n, "maskAlpha", uv) if E.linked(n, "maskAlpha") else lum(E.c(n, "mask", uv))
    return result(E.c(n, "inColor", uv) * (1 if E.raw(n, "preserveColor") else m[:, None]), E.f(n, "inAlpha", uv) * m, plug)


@node("choice", "blendTwoAttr")
def _choice(E, n, uv, plug, typ):
    ids = sn.elements(E.s, n, "input")
    if not ids:
        return np.asarray(0.0)
    if typ == "choice":
        k = int(E.num(n, "selector"))
        return E.get(n, "input[%d]" % (k if k in ids else ids[0]), uv)
    b, x = E.f(n, "attributesBlender", uv), [E.f(n, "input[%d]" % i, uv) for i in ids]
    return x[0] if len(x) == 1 else x[0] * (1 - b) + x[1] * b


@node("singleShadingSwitch", "doubleShadingSwitch", "tripleShadingSwitch", "quadShadingSwitch")
def _sw(E, n, uv, plug, typ):
    return E.get(n, "default", uv)


@node("samplerInfo", "aiFacingRatio")
def _sampler(E, n, uv, plug, typ):
    return uv if plug == "uvCoord" else np.full(E.n, 0.85)          # seen from the front: the preview has no camera


@node("bump2d", "bump3d", "aiBump2d", "aiBump3d", "aiNormalMap", "aiRoundCorners")
def _bump(E, n, uv, plug, typ):
    return np.broadcast_to(np.asarray([0.5, 0.5, 1.0]), (E.n, 3))


# ------------------------------------------------------------------------------------------ Arnold
_AIM = {"aiAdd": 0, "aiSubtract": 1, "aiMultiply": 2, "aiDivide": 3, "aiMin": 4, "aiMax": 5}


@node(*_AIM)
def _aim(E, n, uv, plug, typ):
    return _math(_AIM[typ], E.c(n, "input1", uv), E.c(n, "input2", uv))


@node("aiPow", "aiModulo", "aiAbs", "aiSqrt", "aiNegate", "aiExp", "aiLog", "aiFraction", "aiReciprocal", "aiSign", "aiCache")
def _aiu(E, n, uv, plug, typ):
    if typ == "aiPow":
        return np.maximum(E.c(n, "base", uv), 0) ** E.c(n, "exponent", uv)
    x = E.c(n, "input", uv)
    if typ == "aiModulo":
        d = E.c(n, "divisor", uv)
        return np.where(abs(d) > 1e-9, x % np.where(abs(d) > 1e-9, d, 1), 0)
    return {"aiAbs": lambda: abs(x), "aiSqrt": lambda: np.sqrt(np.maximum(x, 0)), "aiNegate": lambda: -x,
            "aiExp": lambda: np.exp(np.clip(x, -50, 50)), "aiLog": lambda: np.log(np.maximum(x, 1e-9)),
            "aiFraction": lambda: x - np.floor(x), "aiCache": lambda: x, "aiReciprocal": lambda: _div(np.ones_like(x), x),
            "aiSign": lambda: np.sign(x)}[typ]()


@node("aiTrigo")
def _trig(E, n, uv, plug, typ):
    x = E.c(n, "input", uv) * (np.pi / 180 if E.raw(n, "units") else 1) * E.c(n, "frequency", uv) + E.c(n, "phase", uv)
    f = int(E.raw(n, "function"))
    return (np.cos, np.sin, np.tan, np.arccos, np.arcsin, np.arctan, np.cosh, np.sinh, np.tanh)[f](np.clip(x, -1, 1) if f in (3, 4) else x)


@node("aiDot", "aiCross", "aiLength", "aiNormalize", "aiCompare")
def _aiv(E, n, uv, plug, typ):
    if typ == "aiCompare":
        a, b = E.f(n, "input1", uv), E.f(n, "input2", uv)
        return [a == b, a != b, a < b, a > b, a <= b, a >= b][int(E.raw(n, "test"))].astype(float)
    if typ in ("aiDot", "aiCross"):
        a, b = E.c(n, "input1", uv), E.c(n, "input2", uv)
        return (a * b).sum(1) if typ == "aiDot" else np.cross(a, b)
    x = E.c(n, "input", uv)
    l = np.linalg.norm(x, axis=1)
    return l if typ == "aiLength" else _div(x, l[:, None])


@node("aiClamp")
def _aic(E, n, uv, plug, typ):
    a, b = ("minColor", "maxColor") if E.raw(n, "mode") else ("min", "max")
    a, b = E.c(n, a, uv), E.c(n, b, uv)
    return np.clip(E.c(n, "input", uv), a, np.maximum(a, b))


def _biasgain(x, b, g):
    b, g = np.clip(b, 1e-3, .999), np.clip(g, 1e-3, .999)
    bias = lambda t, a: t / ((1 / a - 2) * (1 - t) + 1)
    x = bias(np.clip(x, 0, 1), b)
    return np.where(x < .5, bias(np.clip(2 * x, 0, 1), g) / 2, bias(np.clip(2 * x - 1, 0, 1), 1 - g) / 2 + .5)


@node("aiRange")
def _range(E, n, uv, plug, typ):
    g = lambda a: E.c(n, a, uv)
    x = _div(g("input") - g("inputMin"), g("inputMax") - g("inputMin"))
    c, b, k = g("contrast"), g("bias"), g("gain")
    if not np.allclose(c, 1):
        x = (x - g("contrastPivot")) * c + g("contrastPivot")
    if not (np.allclose(b, .5) and np.allclose(k, .5)):
        x = _biasgain(x, b, k)
    if E.raw(n, "smoothstep"):
        x = np.clip(x, 0, 1)
        x = x * x * (3 - 2 * x)
    return x * (g("outputMax") - g("outputMin")) + g("outputMin")


@node("aiColorCorrect")
def _aicc(E, n, uv, plug, typ):
    f = lambda a: E.f(n, a, uv)[:, None]
    if plug == "outAlpha":
        a = E.f(n, "alphaMultiply", uv) + E.f(n, "alphaAdd", uv)
        return 1 - a if E.raw(n, "invertAlpha") else a
    x = E.c(n, "input", uv)
    c = np.maximum(x, 0) ** (1 / np.maximum(f("gamma"), 1e-4))
    h, s = E.f(n, "hueShift", uv), E.f(n, "saturation", uv)
    if h.any() or not np.allclose(s, 1):
        v = to_hsv(c)
        v[:, 0] += h
        v[:, 1] = np.clip(v[:, 1] * s, 0, 1)
        c = to_rgb(v)
    p = f("contrastPivot")
    c = ((c - p) * f("contrast") + p) * 2.0 ** f("exposure") * E.c(n, "multiply", uv) + E.c(n, "add", uv)
    return x * (1 - f("mask")) + c * f("mask")


@node("aiColorJitter", "aiTriplanar", "aiSpaceTransform", "aiCameraProjection", "aiUvProjection")
def _pass(E, n, uv, plug, typ):
    for a in ("input", "projectionColor"):
        if a in sn.ntype(typ).attrs:
            return E.c(n, a, uv)
    return E.fallback(n, uv, typ)


@node("aiRampRgb", "aiRampFloat")
def _air(E, n, uv, plug, typ):
    vec = typ == "aiRampRgb"
    u, v = uv[:, 0] % 1, uv[:, 1] % 1
    a, b = u - .5, v - .5
    k = int(E.raw(n, "type"))
    x = E.f(n, "input", uv) if k == 0 else {1: u, 2: v, 3: (u + v) / 2, 4: np.arctan2(b, a) / (2 * np.pi) % 1, 5: np.hypot(a, b) * 2 ** .5,
                                            6: np.maximum(abs(a), abs(b)) * 2}.get(k, np.zeros(E.n))
    return _ramp(E, n, x, "ramp", "ramp_Position", "ramp_Color" if vec else "ramp_FloatValue", "ramp_Interp", vec)


@node("aiCheckerboard")
def _aich(E, n, uv, plug, typ):
    g = lambda a: E.num(n, a)
    i = np.floor(uv[:, 0] * g("uFrequency") * 2 + g("uOffset")) + np.floor(uv[:, 1] * g("vFrequency") * 2 + g("vOffset"))
    m = (.5 + (i % 2 - .5) * E.f(n, "contrast", uv))[:, None]
    return E.c(n, "color1", uv) * (1 - m) + E.c(n, "color2", uv) * m


@node("aiNoise", "aiCellNoise", "aiFlakes")
def _ain(E, n, uv, plug, typ):
    s = np.asarray(E.raw(n, "scale"), float)
    if typ == "aiFlakes":
        return cells(np.c_[uv, np.zeros(E.n)] / max(1e-3, float(s)))[2] * .5 + .5
    p = np.c_[uv if int(E.raw(n, "coordSpace")) == 3 else uv * 2 - 1, np.zeros(E.n)]
    p = p * np.where(s == 0, 1, s) + np.asarray(E.raw(n, "offset"), float)
    p[:, 2] += E.num(n, "time")
    amp = E.f(n, "amplitude", uv)
    if typ == "aiCellNoise":
        d1, d2, c = cells(p * 2, E.num(n, "randomness"))
        k = int(E.raw(n, "pattern"))
        if k in (2, 3):
            return c * E.c(n, "palette", uv)
        return rgb(np.clip((d2 - d1 if k == 5 else d1) * amp, 0, 1), E.n) * E.c(n, "color", uv)
    m = np.clip(.5 + .5 * amp * fbm(p, E.num(n, "octaves"), .5, E.num(n, "lacunarity")), 0, 1)[:, None]
    return E.c(n, "color1", uv) * (1 - m) + E.c(n, "color2", uv) * m


def _arnold_blend(op, a, b):
    """a (the layer) on b, by Arnold's operation names; both opaque."""
    f = {"overwrite": lambda: a, "over": lambda: a, "atop": lambda: a, "A": lambda: a, "in": lambda: a, "under": lambda: b, "B": lambda: b,
         "mask": lambda: b, "out": lambda: a * 0, "stencil": lambda: a * 0, "average": lambda: (a + b) / 2,
         "color_burn": lambda: 1 - np.clip((1 - b) / np.maximum(a, 1e-4), 0, 1),
         "color_dodge": lambda: np.clip(b / np.maximum(1 - a, 1e-4), 0, 1), "difference": lambda: abs(a - b), "divide": lambda: _div(b, a),
         "exclusion": lambda: a + b - 2 * a * b, "geometric": lambda: _div(2 * a * b, a + b),
         "hard_light": lambda: np.where(a < .5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b)),
         "overlay": lambda: np.where(b < .5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b)), "max": lambda: np.maximum(a, b),
         "min": lambda: np.minimum(a, b), "minus": lambda: a - b, "subtract": lambda: b - a, "multiply": lambda: a * b,
         "plus": lambda: a + b, "screen": lambda: 1 - (1 - a) * (1 - b), "soft_light": lambda: (1 - 2 * a) * b * b + 2 * a * b,
         "hypot_diagonal": lambda: np.sqrt(a * a + b * b), "negation": lambda: 1 - abs(1 - a - b)}.get(op)
    return f() if f else a


def _opname(E, n, typ, plug):
    v = int(E.raw(n, plug))
    return next((x for x, k in sn.attr(typ, plug)[0].enum or () if k == v), "over")


@node("aiLayerRgba", "aiLayerShader", "aiLayerFloat")
def _ail(E, n, uv, plug, typ):
    out = np.zeros((E.n, 3))
    for i in range(1, 9):
        if not E.raw(n, "enable%d" % i):
            continue
        c, m = E.c(n, "input%d" % i, uv), E.f(n, "mix%d" % i, uv)[:, None]
        if typ == "aiLayerRgba":
            c = _arnold_blend(_opname(E, n, typ, "operation%d" % i), c, out)
        out = out * (1 - m) + c * m
    return out[:, 0] if typ == "aiLayerFloat" else result(out, np.ones(E.n), plug)


@node("aiComposite")
def _aico(E, n, uv, plug, typ):
    return _arnold_blend(_opname(E, n, typ, "operation"), E.c(n, "A", uv), E.c(n, "B", uv))


@node("aiShuffle")
def _shuf(E, n, uv, plug, typ):
    c = np.c_[E.c(n, "color", uv), E.f(n, "alpha", uv)]
    o = [c[:, int(E.raw(n, "channel" + x))] for x in "RGBA"]
    o = np.stack([1 - v if E.raw(n, "negate" + x) else v for x, v in zip("RGBA", o)], 1)
    return o[:, 3] if plug == "outAlpha" else o[:, :3]


@node("aiColorConvert")
def _aicv(E, n, uv, plug, typ):
    c, a, b = E.c(n, "input", uv), int(E.raw(n, "from")), int(E.raw(n, "to"))
    return c if a == b else to_hsv(c) if a == 0 else to_rgb(c)


@node("aiFloatToRgba")
def _f2c(E, n, uv, plug, typ):
    return E.f(n, "a", uv) if plug == "outAlpha" else np.stack([E.f(n, x, uv) for x in "rgb"], 1)


@node("aiRgbaToFloat", "aiColorToFloat")
def _c2f(E, n, uv, plug, typ):
    c = E.c(n, "input", uv)
    return (lambda: c.min(1), lambda: c.max(1), lambda: c.mean(1), lambda: c.sum(1), lambda: lum(c), lambda: c[:, 0],
            lambda: c[:, 1], lambda: c[:, 2], lambda: np.ones(E.n))[int(E.raw(n, "mode"))]()


@node("aiRgbToVector", "aiVectorToRgb", "aiVectorMap")
def _same(E, n, uv, plug, typ):
    return E.c(n, "input", uv)


@node("aiUserDataColor", "aiUserDataFloat", "aiUserDataInt", "aiUserDataVector")
def _ud(E, n, uv, plug, typ):
    return E.get(n, "default", uv)


@node("aiStateFloat")
def _sf(E, n, uv, plug, typ):
    v = plug if plug in ("u", "v") else _opname(E, n, typ, "variable")
    return uv[:, 0] if v in ("u", "bu") else uv[:, 1] if v in ("v", "bv") else np.full(E.n, .5)


@node("aiBlackbody")
def _bb(E, n, uv, plug, typ):
    t = np.clip(E.f(n, "temperature", uv), 1000, 40000) / 100.0
    r = np.where(t <= 66, 255, 329.7 * np.maximum(t - 60, 1) ** -.1332)
    g = np.where(t <= 66, 99.47 * np.log(t) - 161.1, 288.1 * np.maximum(t - 60, 1) ** -.0755)
    b = np.where(t >= 66, 255, np.where(t <= 19, 0, 138.5 * np.log(np.maximum(t - 10, 1)) - 305.0))
    return np.clip(np.stack([r, g, b], 1) / 255.0, 0, 1) * E.f(n, "intensity", uv)[:, None]


# ------------------------------------------------------------------------------------------ materials
@node(*SURF)
def _surf(E, n, uv, plug, typ):
    col, w = SURF[typ]
    c = E.c(n, col, uv) * (E.f(n, w, uv)[:, None] if w else 1.0)
    em = EMIT.get(typ)
    if em and (em[1] is None or E.linked(n, em[1]) or E.raw(n, em[1])):
        c = c + E.c(n, em[0], uv) * (E.f(n, em[1], uv)[:, None] if em[1] else 1.0)
    return c


@node("aiMixShader", "aiTwoSided", "aiSwitch", "aiRaySwitch", "layeredShader", "rampShader")
def _mix(E, n, uv, plug, typ):
    if typ == "aiMixShader":
        a, b, m = E.c(n, "shader1", uv), E.c(n, "shader2", uv), E.f(n, "mix", uv)[:, None]
        return a + b if E.raw(n, "mode") else a * (1 - m) + b * m
    if typ == "aiTwoSided":
        return E.c(n, "front", uv)
    if typ == "aiRaySwitch":
        return E.c(n, "camera", uv)
    if typ == "aiSwitch":
        return E.c(n, "input%d" % max(0, min(19, int(E.num(n, "index")))), uv)
    if typ == "rampShader":
        return _ramp(E, n, np.full(E.n, .85), "color", "color_Position", "color_Color", "color_Interp", True) * E.f(n, "diffuse", uv)[:, None]
    out = None
    for i in reversed(sn.elements(E.s, n, "inputs")):
        c, t = E.c(n, "inputs[%d].color" % i, uv), E.c(n, "inputs[%d].transparency" % i, uv)
        out = c if out is None else c * (1 - t) + out * t
    return out if out is not None else np.asarray([0.5] * 3)
