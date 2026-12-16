"""Grease pencil, Blender style: 2D drawing over the shot, frame by frame, exported to Maya as strokes.

Like Blender's Grease Pencil:
* Modes (Tool Settings > Grease Pencil, or keys while the pencil tool is on): Draw, Erase, Fill, Edit.
  Tab switches Draw <-> Edit, E toggles Erase, [ and ] change the brush size.
* Draw: brushes (Pencil, Pencil Soft, Ink Pen, Ink Pen Rough, Marker), pen pressure (tablets; speed with a mouse),
  StreamLine stabiliser, taper. Shift + drag: straight line. Ctrl + drag or right drag: quick erase (whole strokes).
* Materials: stroke colour and fill colour, each one on / off (the active material is used by new strokes; changing
  a material changes the strokes that use it, as in Blender). "Layer Colour" draws with the layer's colour.
* Erase: Point (cuts strokes), Soft (thins them away) or Stroke (whole strokes).
* Fill: click inside a closed area of the drawing: a fill shape is made behind the lines (gaps up to "Gap closure"
  pixels are closed; an open area is refused, like Blender's leak check).
* Edit: click / Shift+click / box select strokes; drag a selected stroke to move it; G move, R rotate, S scale
  (left click or Enter confirms, right click or Esc cancels), X / Delete delete, Shift+D duplicate,
  A select all, Alt+A select none, Alt+C open / close the stroke.
* Layers: visibility, lock, onion skin, opacity, order. Keyframes: a drawing holds until the next drawn frame;
  Insert Blank Keyframe, Duplicate Active Keyframe, Delete Keyframe, Interpolate Sequence (in-betweens made from
  the previous and next drawings, stroke by stroke).
* Onion skin: Keyframes or Frames mode, colours before / after, fade.
* Strokes live on the camera's film plane (millimetres): they stay on the framing when the panel is resized or the
  gates / overscan / 2D pan-zoom change, and each camera keeps its own drawings.
* Export to Maya (File > Export Animation / Export to Maya scene): every stroke becomes a Paint Effects stroke on
  a curve that rides with its camera on the film plane, fills become polygons, each drawing is shown from its
  frame until the next one (ritmo_maya.import_grease).

Data: scene.grease = {"layers": [{"name", "color", "visible", "lock", "onion", "opacity", "frames": {frame: [stroke]}}],
"active", "materials": [{"name", "stroke": rgba | None, "fill": rgba, "show_stroke", "show_fill"}], "mat",
"onion": {"on", "mode", "before", "after", "opacity", "before_color", "after_color"}, "mode", "erase_mode",
"eraser", "additive", "width", "brush", "stabilizer", "taper", "pressure", "fill_gap", "playblast"};
stroke = {"cam", "pts": [[x, y] mm], "p": [pressure], "color", "width", "brush", "taper", "mat", "cyclic",
"fill": rgba (fill shapes), "show_stroke"}.
"""
import copy
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

MODES = ("draw", "erase", "fill", "edit")
ERASE_MODES = ("point", "soft", "stroke")

DEFAULT_MATERIALS = [
    {"name": "Layer Colour", "stroke": None, "fill": [0.5, 0.5, 0.5, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "Black", "stroke": [0.0, 0.0, 0.0, 1.0], "fill": [0.0, 0.0, 0.0, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "White", "stroke": [1.0, 1.0, 1.0, 1.0], "fill": [1.0, 1.0, 1.0, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "Red", "stroke": [0.9, 0.12, 0.1, 1.0], "fill": [0.9, 0.12, 0.1, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "Green", "stroke": [0.15, 0.8, 0.25, 1.0], "fill": [0.15, 0.8, 0.25, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "Blue", "stroke": [0.15, 0.4, 0.95, 1.0], "fill": [0.15, 0.4, 0.95, 1.0], "show_stroke": True, "show_fill": False},
    {"name": "Grey Fill", "stroke": [0.1, 0.1, 0.1, 1.0], "fill": [0.55, 0.55, 0.55, 1.0], "show_stroke": False, "show_fill": True},
    {"name": "Skin Fill", "stroke": [0.1, 0.1, 0.1, 1.0], "fill": [0.96, 0.78, 0.66, 1.0], "show_stroke": False, "show_fill": True},
]


def data(scene):
    g = getattr(scene, "grease", None)
    if not g:
        g = scene.grease = {"layers": [{"name": "Notes", "color": [1.0, 0.55, 0.1], "visible": True, "frames": {}}],
                            "active": 0, "onion": {"before": 1, "after": 1, "opacity": 0.35, "on": True},
                            "additive": False, "width": 3.0, "playblast": True}
    for k, v in (("brush", "pen"), ("stabilizer", 0.45), ("taper", 0.35), ("pressure", True), ("mode", "draw"),
                 ("erase_mode", "point"), ("eraser", 14.0), ("mat", 0), ("fill_gap", 3.0)):
        g.setdefault(k, v)
    if not g.get("materials"):
        g["materials"] = copy.deepcopy(DEFAULT_MATERIALS)
    on = g.setdefault("onion", {})
    for k, v in (("on", True), ("mode", "keyframes"), ("before", 1), ("after", 1), ("opacity", 0.35),
                 ("before_color", [0.95, 0.3, 0.3]), ("after_color", [0.3, 0.85, 0.4])):
        on.setdefault(k, v)
    for lay in g["layers"]:
        for k, v in (("visible", True), ("lock", False), ("onion", True), ("opacity", 1.0)):
            lay.setdefault(k, v)
    return g


BRUSHES = {                      # width from pressure, opacity from pressure, min width share
    "pen": (1.0, 0.0, 0.15),     # Ink Pen
    "ink": (1.0, 0.0, 0.45),
    "ink rough": (1.0, 0.0, 0.45),
    "pencil": (0.6, 0.7, 0.35),
    "pencil soft": (0.5, 0.9, 0.3),
    "marker": (0.0, 0.0, 1.0),
}
BRUSH_LABELS = [("pencil", "Pencil"), ("pencil soft", "Pencil Soft"), ("pen", "Ink Pen"), ("ink", "Ink Pen Bold"),
                ("ink rough", "Ink Pen Rough"), ("marker", "Marker")]


def layer(scene, i=None):
    g = data(scene)
    i = g["active"] if i is None else i
    return g["layers"][max(0, min(i, len(g["layers"]) - 1))]


def _frames(lay):
    """Drawn frames of a layer as ints (JSON keys come back as strings)."""
    fr = lay["frames"]
    for k in [k for k in fr if not isinstance(k, int)]:
        fr[int(float(k))] = fr.pop(k)
    return sorted(fr)


def held_key(lay, frame):
    """The drawn frame shown at `frame` (latest key at or before it), or None."""
    ks = [k for k in _frames(lay) if k <= frame]
    return ks[-1] if ks else None


def neighbour_keys(lay, frame, before, after, mode="keyframes"):
    """Drawings shown as onion skin: the keys before / after the held one (Keyframes mode), or the drawings held
    on the `before` frames before and `after` frames after the current one (Frames mode)."""
    ks = _frames(lay)
    cur = held_key(lay, frame)
    if mode == "frames":
        prev = []
        for f in range(frame - 1, frame - 1 - before, -1):
            k = held_key(lay, f)
            if k is not None and k != cur and k not in prev:
                prev.append(k)
        nxt = [k for k in ks if frame < k <= frame + after]
        return sorted(prev), nxt
    prev = [k for k in ks if cur is not None and k < cur][-before:] if before else []
    nxt = [k for k in ks if k > frame][:after] if after else []
    return prev, nxt


# ----------------------------------------------------------------------------- film plane <-> panel pixels
def to_film(vp, x, y):
    W, H = max(1, vp.width()), max(1, vp.height())
    cx, cy, w, h = vp.cam.region(W / H)
    return [cx + (x / W - 0.5) * w, cy - (y / H - 0.5) * h]


def to_film_arr(vp, pp):
    W, H = max(1, vp.width()), max(1, vp.height())
    cx, cy, w, h = vp.cam.region(W / H)
    p = np.asarray(pp, float).reshape(-1, 2)
    return np.stack([cx + (p[:, 0] / W - 0.5) * w, cy - (p[:, 1] / H - 0.5) * h], 1)


def to_panel(vp, pts):
    W, H = max(1, vp.width()), max(1, vp.height())
    cx, cy, w, h = vp.cam.region(W / H)
    p = np.asarray(pts, float).reshape(-1, 2)
    return np.stack([((p[:, 0] - cx) / w + 0.5) * W, (0.5 - (p[:, 1] - cy) / h) * H], 1)


def film_to_camera(pts, focal_mm, depth, camera_scale=1.0):
    """Film-plane millimetres -> camera space at `depth` in front of the lens (Maya camera: looks down -Z)."""
    f = focal_mm / max(camera_scale, 1e-9)
    p = np.asarray(pts, float).reshape(-1, 2)
    return np.c_[p[:, 0] / f * depth, p[:, 1] / f * depth, np.full(len(p), -float(depth))]


# ----------------------------------------------------------------------------- style
def _material(g, s):
    m, mats = s.get("mat"), g.get("materials") or []
    if isinstance(m, int) and 0 <= m < len(mats):
        return mats[m]
    return None


def stroke_style(g, s, lay=None):
    """(stroke rgba or None when hidden, fill rgba or None) of a stroke: its material, else its own colours."""
    m = _material(g, s) if g else None
    base = s.get("color") or (lay or {}).get("color") or [1, 0.55, 0.1]
    col = list(base[:3]) + [1.0]
    show = s.get("show_stroke", True)
    fill = s.get("fill")
    if m is not None:
        if m.get("stroke") is not None:
            col = list(m["stroke"][:3]) + [m["stroke"][3] if len(m["stroke"]) > 3 else 1.0]
        show = show and m.get("show_stroke", True)
        if m.get("show_fill"):
            fill = m.get("fill")
    if fill is not None:
        fill = list(fill[:3]) + [fill[3] if len(fill) > 3 else 1.0]
    return (col if show else None), fill


# ----------------------------------------------------------------------------- drawing
def draw(vp, painter):
    scene = vp.app.scene
    g = getattr(scene, "grease", None)
    if not g:
        return
    if getattr(vp, "hide_overlay", False) and not g.get("playblast", True):
        return
    cam = vp.cam.name
    f = int(round(scene.frame))
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    on = g.get("onion", {})
    sel = {id(s) for s in getattr(vp, "_gp_sel", [])}
    for lay in g["layers"]:
        if not lay.get("visible", True):
            continue
        lop = float(lay.get("opacity", 1.0))
        if on.get("on", True) and lay.get("onion", True) and not getattr(vp, "hide_overlay", False):
            prev, nxt = neighbour_keys(lay, f, int(on.get("before", 1)), int(on.get("after", 1)), on.get("mode", "keyframes"))
            op = float(on.get("opacity", 0.35)) * lop
            for keys, tint in ((prev, on.get("before_color", (0.95, 0.3, 0.3))), (nxt, on.get("after_color", (0.3, 0.85, 0.4)))):
                for n, k in enumerate(reversed(keys) if keys is prev else keys):
                    a = op * (1.0 - n / (len(keys) + 0.5))
                    _draw_strokes(vp, painter, lay["frames"].get(k, []), cam, tint, a, g, lay)
        k = held_key(lay, f)
        if k is not None:
            _draw_strokes(vp, painter, lay["frames"].get(k, []), cam, None, lop, g, lay, sel)
    st = getattr(vp, "_gp_stroke", None)
    if st is not None and st.get("pts"):
        _draw_strokes(vp, painter, [st], cam, None, 1.0, g, layer(scene))
    box = getattr(vp, "_gp_box", None)
    if box is not None:
        painter.setPen(QtGui.QPen(QtGui.QColor(240, 240, 240), 1, QtCore.Qt.DashLine)); painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRect(QtCore.QRectF(box[0], box[1]).normalized())
    cur = getattr(vp, "_gp_cursor", None)
    if vp.tool == "pencil" and cur is not None and getattr(vp, "_gp_xf", None) is None:
        mode = g.get("mode", "draw")
        painter.setBrush(QtCore.Qt.NoBrush)
        if getattr(vp, "_gp_erasing", False) or mode == "erase":
            r = float(g.get("eraser", 14.0))
            painter.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1, QtCore.Qt.DashLine))
            painter.drawEllipse(cur, r, r)
        elif mode == "draw":
            r = max(float(g.get("width", 3.0)) * 0.5, 1.5)
            painter.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230, 160), 1))
            painter.drawEllipse(cur, r, r)
        elif mode == "fill":
            painter.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1))
            painter.drawLine(cur + QtCore.QPointF(-7, 0), cur + QtCore.QPointF(7, 0))
            painter.drawLine(cur + QtCore.QPointF(0, -7), cur + QtCore.QPointF(0, 7))
    xf = getattr(vp, "_gp_xf", None)
    if xf is not None:
        painter.setPen(QtGui.QPen(QtGui.QColor(240, 200, 80), 1, QtCore.Qt.DashLine))
        painter.drawLine(QtCore.QPointF(*xf["pivot"]), cur or QtCore.QPointF(*xf["pivot"]))


def stroke_widths(st, n=None):
    """Per-point width in pixels: brush response to pressure and the taper at both ends."""
    pts = st["pts"]
    n = len(pts) if n is None else n
    w0 = float(st.get("width", 3.0))
    pr = np.asarray(st.get("p") or [1.0] * n, float)[:n]
    if len(pr) < n:
        pr = np.r_[pr, np.ones(n - len(pr))]
    kw, ko, wmin = BRUSHES.get(st.get("brush", "marker" if "p" not in st else "pen"), BRUSHES["pen"])
    w = w0 * (wmin + (1.0 - wmin) * (1.0 - kw + kw * pr)) / max(wmin + (1.0 - wmin), 1e-6)
    tp = float(st.get("taper", 0.0))
    if tp > 0 and n > 2 and not st.get("cyclic"):
        P = np.asarray(pts, float)
        seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        L = seg[-1]
        if L > 0:
            span = max(L * 0.25 * tp, 1e-9)
            a = np.clip(seg / span, 0, 1); b = np.clip((L - seg) / span, 0, 1)
            w = w * (0.15 + 0.85 * np.sqrt(np.minimum(a, b)))
    return w, pr, ko


_CIRC = {}


def _circle(k):
    if k not in _CIRC:
        t = np.linspace(0, 2 * np.pi, k, endpoint=False)
        _CIRC[k] = list(zip(np.cos(t), np.sin(t)))
    return _CIRC[k]


def _stroke_path(pp, r, cyclic=False):
    """One filled outline: the union of round dabs and segment quads, every piece wound the same way so the
    winding fill joins them (no holes, no darker overlaps with transparency)."""
    path = QtGui.QPainterPath()
    path.setFillRule(QtCore.Qt.WindingFill)
    for (x, y), rr in zip(pp, r):
        k = 10 if rr < 4 else 16
        path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(x + rr * c, y + rr * sn) for c, sn in _circle(k)]))
    if cyclic and len(pp) > 2:
        pp = np.vstack([pp, pp[:1]]); r = np.r_[r, r[:1]]
    if len(pp) > 1:
        d = np.diff(pp, axis=0)
        ln = np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
        nrm = np.c_[-d[:, 1], d[:, 0]] / ln
        for i in range(len(d)):
            n0 = nrm[i] * r[i]; n1 = nrm[i] * r[i + 1]
            a0, a1 = pp[i], pp[i + 1]
            q = [a0 - n0, a1 - n1, a1 + n1, a0 + n0]       # same turning direction as the circles
            path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(*v) for v in q]))
    return path


def _draw_strokes(vp, painter, strokes, cam, tint, alpha, g=None, lay=None, sel=()):
    painter.setPen(QtCore.Qt.NoPen)
    for s in strokes:
        if s.get("cam", cam) != cam or len(s["pts"]) < 1:
            continue
        col, fill = stroke_style(g, s, lay)
        if tint is not None:
            col = list(tint[:3]) + [1.0] if col is not None else None
            fill = list(tint[:3]) + [0.5] if fill is not None else None
        pp = to_panel(vp, s["pts"])
        if fill is not None and len(pp) > 2:
            painter.setBrush(QtGui.QColor.fromRgbF(fill[0], fill[1], fill[2], max(0.0, min(1.0, alpha * fill[3]))))
            painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(*v) for v in pp]))
        if col is not None:
            w, pr, ko = stroke_widths(s, len(pp))
            a = alpha * col[3] * (1.0 - ko + ko * float(np.clip(pr.mean(), 0.05, 1.0))) if len(pr) else alpha
            painter.setBrush(QtGui.QColor.fromRgbF(col[0], col[1], col[2], max(0.0, min(1.0, a))))
            painter.drawPath(_stroke_path(pp, np.maximum(w * 0.5, 0.35), s.get("cyclic", False)))
        if id(s) in sel:
            painter.setBrush(QtGui.QColor(255, 160, 40))
            for x, y in pp:
                painter.drawRect(QtCore.QRectF(x - 2, y - 2, 4, 4))
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 160, 40), 1))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(*v) for v in pp]))
            painter.setPen(QtCore.Qt.NoPen)


# ----------------------------------------------------------------------------- input helpers
def _pressure(vp, e, g):
    """Pen pressure from a tablet event; a mouse gets speed-based pressure (slow = heavier)."""
    if not g.get("pressure", True):
        return 1.0
    p = getattr(e, "pressure", None)
    if callable(p) and getattr(vp, "_gp_tablet", False):
        return float(max(0.02, min(1.0, p())))
    st = getattr(vp, "_gp_stroke", None)
    if st is None or not st.get("_raw"):
        return 0.6
    lx, ly = st["_raw"]
    q = e.position()
    v = math.hypot(q.x() - lx, q.y() - ly)
    target = 1.0 - min(v / 60.0, 0.65)
    prev = st["p"][-1] if st.get("p") else 0.6
    return prev + (target - prev) * 0.35


def _finish(st):
    """Final smoothing of a hand stroke (Chaikin, pressure carried along) and resampling."""
    P = np.asarray(st["pts"], float)
    pr = np.asarray(st.get("p") or [1.0] * len(P), float)
    if st.get("_stab", 0.0) > 0 and len(P) > 3:
        for _ in range(2):
            Q = np.empty((2 * (len(P) - 1), 2)); R = np.empty(2 * (len(P) - 1))
            Q[0::2] = 0.75 * P[:-1] + 0.25 * P[1:]; Q[1::2] = 0.25 * P[:-1] + 0.75 * P[1:]
            R[0::2] = 0.75 * pr[:-1] + 0.25 * pr[1:]; R[1::2] = 0.25 * pr[:-1] + 0.75 * pr[1:]
            P = np.vstack([P[:1], Q, P[-1:]]); pr = np.r_[pr[:1], R, pr[-1:]]
    if st.get("brush") == "ink rough" and len(P) > 2:        # a hand-inked edge: a little seeded wobble
        rng = np.random.RandomState(len(P))
        d = np.linalg.norm(np.diff(P, axis=0), axis=1).mean() if len(P) > 1 else 0.0
        P[1:-1] += rng.normal(0.0, d * 0.25, (len(P) - 2, 2))
    st["pts"] = np.round(P, 4).tolist()
    st["p"] = np.round(pr, 3).tolist()


def _msg(vp, text):
    st = getattr(vp.app, "status", None)
    if st is not None and hasattr(st, "showMessage"):
        st.showMessage(text, 5000)
    gp = getattr(vp.app, "grease_panel", None)
    if gp is not None:
        gp.hint.setText(text)


def _draw_frame(scene, lay, f):
    """The drawing on frame f of a layer, made (empty, or from the held one with Additive) when f has none."""
    g = data(scene)
    if f not in lay["frames"]:
        held = held_key(lay, f)
        lay["frames"][f] = copy.deepcopy(lay["frames"][held]) if (g.get("additive") and held is not None) else []
    return lay["frames"][f]


def _dist(pp, q):
    """Distance in pixels from q to a polyline."""
    if len(pp) == 1:
        return float(np.hypot(*(pp[0] - q)))
    a_, b_ = pp[:-1], pp[1:]
    ab = b_ - a_
    t = np.clip(((q - a_) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-9), 0, 1)
    return float(np.min(np.linalg.norm(a_ + ab * t[:, None] - q, axis=1)))


def _held_strokes(vp, lay):
    k = held_key(lay, int(round(vp.app.scene.frame)))
    return lay["frames"].get(k, []) if k is not None else []


# ----------------------------------------------------------------------------- events
def press(vp, e):
    """Returns True when the pencil took the click."""
    if vp.tool != "pencil" or e.modifiers() & QtCore.Qt.AltModifier:
        return False
    if e.button() not in (QtCore.Qt.LeftButton, QtCore.Qt.RightButton):
        return False
    scene = vp.app.scene
    g = data(scene)
    p = e.position()
    vp._gp_cursor = p
    if getattr(vp, "_gp_xf", None) is not None:                # G / R / S running: click confirms / cancels
        _xf_end(vp, e.button() == QtCore.Qt.LeftButton)
        return True
    lay = layer(scene)
    mode = g.get("mode", "draw")
    if mode == "edit":
        return _edit_press(vp, e)
    if lay.get("lock"):
        _msg(vp, "Layer %s is locked." % lay["name"])
        return True
    quick = e.button() == QtCore.Qt.RightButton or (e.button() == QtCore.Qt.LeftButton and e.modifiers() & QtCore.Qt.ControlModifier)
    f = int(round(scene.frame))
    if mode == "fill" and not quick:
        scene.checkpoint()
        fill_at(vp, p.x(), p.y())
        vp.update()
        return True
    scene.checkpoint()
    strokes = _draw_frame(scene, lay, f)
    vp._gp_stroke = None
    if quick or mode == "erase":
        vp._gp_erasing = "stroke" if (quick and mode != "erase") else g.get("erase_mode", "point")
        vp._gp_erase_at = QtCore.QPointF(p)
        erase(vp, strokes, p, float(g.get("eraser", 14.0)), vp._gp_erasing)
    else:
        vp._gp_erasing = False
        pr0 = _pressure(vp, e, g)
        mats = g.get("materials") or []
        mi = int(g.get("mat", 0)) if 0 <= int(g.get("mat", 0)) < len(mats) else None
        vp._gp_stroke = {"cam": vp.cam.name, "pts": [to_film(vp, p.x(), p.y())], "p": [pr0],
                         "color": list(lay.get("color", [1, 0.55, 0.1])), "width": float(g.get("width", 3.0)),
                         "brush": g.get("brush", "pen"), "taper": float(g.get("taper", 0.35)), "mat": mi,
                         "line": bool(e.modifiers() & QtCore.Qt.ShiftModifier), "_frame": f,
                         "_raw": (p.x(), p.y()), "_sm": (p.x(), p.y()), "_stab": float(g.get("stabilizer", 0.45))}
    vp.update()
    return True


def move(vp, e):
    if vp.tool != "pencil":
        return False
    p = e.position()
    vp._gp_cursor = p
    if getattr(vp, "_gp_xf", None) is not None:
        _xf_update(vp, p)
        vp.update()
        return True
    st = getattr(vp, "_gp_stroke", None)
    if getattr(vp, "_gp_box", None) is not None and e.buttons():
        vp._gp_box = (vp._gp_box[0], p)
    elif getattr(vp, "_gp_drag", None) is not None and e.buttons():
        _xf_update(vp, p)
    elif getattr(vp, "_gp_erasing", False) and e.buttons():
        g = data(vp.app.scene)
        lay = layer(vp.app.scene)
        f = int(round(vp.app.scene.frame))
        r = float(g.get("eraser", 14.0))
        last = getattr(vp, "_gp_erase_at", None) or p
        n = max(1, int(math.hypot(p.x() - last.x(), p.y() - last.y()) / max(r * 0.5, 1.0)))
        for i in range(1, n + 1):                   # along the whole drag: a fast hand does not skip strokes
            erase(vp, lay["frames"].setdefault(f, []), last + (p - last) * (i / n), r, vp._gp_erasing)
        vp._gp_erase_at = QtCore.QPointF(p)
    elif st is not None and e.buttons():
        g = data(vp.app.scene)
        pr = _pressure(vp, e, g)
        if st["line"]:
            st["pts"] = [st["pts"][0], to_film(vp, p.x(), p.y())]
            st["p"] = [st["p"][0], pr]
        else:
            # StreamLine: the pen point follows the hand with a lag, which takes out the jitter
            k = 1.0 - 0.85 * float(st.get("_stab", 0.0))
            sx, sy = st["_sm"]
            sx += (p.x() - sx) * k; sy += (p.y() - sy) * k
            st["_sm"] = (sx, sy)
            last = to_panel(vp, [st["pts"][-1]])[0]
            if math.hypot(last[0] - sx, last[1] - sy) >= 1.2:
                st["pts"].append(to_film(vp, sx, sy))
                st["p"].append(pr)
        st["_raw"] = (p.x(), p.y())
    vp.update()
    return True


def release(vp, e):
    if vp.tool != "pencil":
        return False
    if getattr(vp, "_gp_box", None) is not None:
        _box_select(vp, e.modifiers() & QtCore.Qt.ShiftModifier)
    if getattr(vp, "_gp_drag", None) is not None:
        vp._gp_drag = None
        vp._gp_xf = None
    st = getattr(vp, "_gp_stroke", None)
    if st is not None and st["pts"]:
        lay = layer(vp.app.scene)
        f = st.pop("_frame")
        if not st.pop("line", False):
            sx, sy = st["_sm"]                       # catch up with the hand at the end of the stroke
            last = to_panel(vp, [st["pts"][-1]])[0]
            raw = st["_raw"]
            if math.hypot(last[0] - raw[0], last[1] - raw[1]) >= 1.2:
                st["pts"].append(to_film(vp, *raw)); st["p"].append(st["p"][-1])
            _finish(st)
        for k in ("_raw", "_sm", "_stab"):
            st.pop(k, None)
        if st.get("mat") is None:
            st.pop("mat", None)
        lay["frames"].setdefault(f, []).append(st)
    vp._gp_stroke = None
    vp._gp_erasing = False
    vp.update()
    if hasattr(vp.app, "timeline"):
        vp.app.timeline.update()
    return True


# ----------------------------------------------------------------------------- erase
def _erase(vp, strokes, p, radius=14.0):
    """Remove the strokes that pass within `radius` pixels of the cursor (Blender stroke eraser)."""
    erase(vp, strokes, p, radius, "stroke")


def _resample_px(pp, step):
    """Insert points so no segment is longer than `step` pixels; returns (points, source param per point)."""
    out, par = [pp[0]], [0.0]
    for i in range(len(pp) - 1):
        a, b = pp[i], pp[i + 1]
        n = max(1, int(math.ceil(float(np.hypot(*(b - a))) / step)))
        for k in range(1, n + 1):
            out.append(a + (b - a) * (k / n)); par.append(i + k / n)
    return np.asarray(out), np.asarray(par)


def erase(vp, strokes, p, radius, mode="point"):
    """Blender eraser on a drawing: 'stroke' removes whole strokes, 'point' cuts the points under the cursor out
    (a stroke can split in two), 'soft' thins them away (pressure falls; points that reach nothing go)."""
    cam = vp.cam.name
    q = np.array([p.x(), p.y()])
    out = []
    for s in strokes:
        if s.get("cam", cam) != cam:
            out.append(s); continue
        pp = to_panel(vp, s["pts"])
        if _dist(pp, q) >= radius:
            out.append(s); continue
        if mode == "stroke" or len(pp) < 2 or (s.get("fill") is not None and not s.get("show_stroke", True)):
            continue
        cyc = bool(s.get("cyclic")) and len(pp) > 2
        src = np.vstack([pp, pp[:1]]) if cyc else pp
        pr0 = np.asarray(s.get("p") or [1.0] * len(pp), float)
        if cyc:
            pr0 = np.r_[pr0, pr0[:1]]
        rp, par = _resample_px(src, max(radius / 3.0, 1.0))
        prs = np.interp(par, np.arange(len(pr0)), pr0)
        d = np.linalg.norm(rp - q, axis=1)
        if mode == "soft":
            fall = np.clip(1.0 - d / radius, 0, 1)
            prs = prs * (1.0 - 0.35 * fall)
            keep = prs > 0.08
        else:
            keep = d >= radius
        if keep.all() and mode == "soft":
            ns = dict(s)
            ns["pts"] = np.round(to_film_arr(vp, rp[:-1] if cyc else rp), 4).tolist()
            ns["p"] = np.round(prs[:-1] if cyc else prs, 3).tolist()
            out.append(ns); continue
        runs, cur = [], []
        for i, k in enumerate(keep):
            if k:
                cur.append(i)
            elif cur:
                runs.append(cur); cur = []
        if cur:
            runs.append(cur)
        if cyc and len(runs) > 1 and keep[0] and keep[-1]:     # a closed stroke opens where it was cut
            runs[0] = runs[-1] + runs[0][1:]
            runs.pop()
        for r in runs:
            if len(r) < 2:
                continue
            ns = {k: v for k, v in s.items() if k not in ("pts", "p", "cyclic")}
            ns["pts"] = np.round(to_film_arr(vp, rp[r]), 4).tolist()
            ns["p"] = np.round(prs[r], 3).tolist()
            out.append(ns)
    strokes[:] = out


# ----------------------------------------------------------------------------- fill
def fill_at(vp, x, y):
    """Blender fill tool: the closed area under (x, y), bounded by the visible strokes of this camera, becomes a
    fill shape of the active material behind the lines. Returns the new stroke, or None (open area / on a line)."""
    from scipy import ndimage
    scene = vp.app.scene
    g = data(scene)
    lay = layer(scene)
    W, H = max(1, vp.width()), max(1, vp.height())
    sc = 0.5 if W * H > 600000 else 1.0
    Ws, Hs = max(2, int(W * sc)), max(2, int(H * sc))
    img = QtGui.QImage(Ws, Hs, QtGui.QImage.Format_Grayscale8)
    img.fill(0)
    pt = QtGui.QPainter(img)
    pt.setRenderHint(QtGui.QPainter.Antialiasing, False)
    pt.scale(sc, sc)
    pt.setPen(QtCore.Qt.NoPen)
    pt.setBrush(QtGui.QColor(255, 255, 255))
    cam = vp.cam.name
    f = int(round(scene.frame))
    for L in g["layers"]:
        if not L.get("visible", True):
            continue
        k = held_key(L, f)
        for s in (L["frames"].get(k, []) if k is not None else []):
            if s.get("cam", cam) != cam or len(s["pts"]) < 2 or not s.get("show_stroke", True):
                continue
            pp = to_panel(vp, s["pts"])
            w, _pr, _ko = stroke_widths(s, len(pp))
            pt.drawPath(_stroke_path(pp, np.maximum(w * 0.5, 1.0), s.get("cyclic", False)))
    pt.end()
    bpl = img.bytesPerLine()
    m = np.frombuffer(img.constBits(), np.uint8, count=bpl * Hs).reshape(Hs, bpl)[:, :Ws] > 127
    gap = max(0, int(round(float(g.get("fill_gap", 3.0)) * sc)))
    wall = ndimage.binary_dilation(m, iterations=gap) if gap else m
    cx, cy = int(x * sc), int(y * sc)
    if not (0 <= cx < Ws and 0 <= cy < Hs) or wall[cy, cx]:
        _msg(vp, "Fill: click inside an area, not on a line.")
        return None
    lab, _n = ndimage.label(~wall)
    reg = lab == lab[cy, cx]
    if reg[0, :].any() or reg[-1, :].any() or reg[:, 0].any() or reg[:, -1].any():
        _msg(vp, "Fill: the area is not closed (raise Gap closure or close the lines).")
        return None
    reg = ndimage.binary_dilation(reg, iterations=gap + 1)   # back under the lines (the gap closing took it away)
    reg = ndimage.binary_fill_holes(reg)
    cont = _trace(reg)
    if len(cont) < 3:
        return None
    cont = _rdp(cont.astype(float), 0.6) / sc
    mats = g.get("materials") or []
    mi = int(g.get("mat", 0)) if 0 <= int(g.get("mat", 0)) < len(mats) else None
    m_ = mats[mi] if mi is not None else None
    fcol = (m_.get("fill") if m_ and m_.get("show_fill") else
            ((m_.get("stroke") or list(lay.get("color", [1, 0.55, 0.1])) + [1.0]) if m_ else list(lay.get("color", [1, 0.55, 0.1])) + [1.0]))
    st = {"cam": cam, "pts": np.round(to_film_arr(vp, cont), 4).tolist(), "p": [1.0] * len(cont),
          "color": list(lay.get("color", [1, 0.55, 0.1])), "width": 1.0, "brush": "marker", "taper": 0.0,
          "cyclic": True, "fill": list(fcol[:3]) + [fcol[3] if len(fcol) > 3 else 1.0], "show_stroke": False}
    if mi is not None:
        st["mat"] = mi
    _draw_frame(scene, lay, f).insert(0, st)           # fills go behind the lines
    if hasattr(vp.app, "timeline"):
        vp.app.timeline.update()
    return st


_NB = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def _trace(mask):
    """Outer boundary of the largest blob of a boolean mask (Moore neighbour tracing), as (x, y) pixels."""
    from scipy import ndimage
    lab, n = ndimage.label(mask)
    if n == 0:
        return np.zeros((0, 2))
    if n > 1:
        sizes = ndimage.sum(mask, lab, range(1, n + 1))
        mask = lab == (int(np.argmax(sizes)) + 1)
    H, W = mask.shape
    M = np.zeros((H + 2, W + 2), bool)
    M[1:-1, 1:-1] = mask
    ys, xs = np.nonzero(M)
    i = int(np.lexsort((xs, ys))[0])
    start = (int(xs[i]), int(ys[i]))
    pts = [start]
    cur, back = start, 4                      # came from the left
    for _ in range(4 * M.size):
        found = False
        for k in range(8):
            d = (back + 1 + k) % 8
            nx, ny = cur[0] + _NB[d][0], cur[1] + _NB[d][1]
            if M[ny, nx]:
                back = (d + 4) % 8
                cur = (nx, ny)
                found = True
                break
        if not found or cur == start:
            break
        pts.append(cur)
    return np.asarray(pts, float) - 1.0


def _rdp(P, eps):
    """Ramer-Douglas-Peucker simplification of a closed polyline."""
    if len(P) < 4:
        return P
    keep = np.zeros(len(P), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(P) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        A, B = P[a], P[b]
        AB = B - A
        L = np.hypot(*AB)
        seg = P[a + 1:b]
        if L < 1e-9:
            d = np.linalg.norm(seg - A, axis=1)
        else:
            d = np.abs(AB[0] * (seg[:, 1] - A[1]) - AB[1] * (seg[:, 0] - A[0])) / L
        i = int(np.argmax(d))
        if d[i] > eps:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return P[keep]


# ----------------------------------------------------------------------------- edit mode
def _sel(vp):
    s = getattr(vp, "_gp_sel", None)
    if s is None:
        s = vp._gp_sel = []
    held = [x for x in _held_strokes(vp, layer(vp.app.scene))]
    ids = {id(x) for x in held}
    s[:] = [x for x in s if id(x) in ids]               # undo / another frame / another layer drop the selection
    return s


def _hit(vp, q, tol=8.0):
    lay = layer(vp.app.scene)
    cam = vp.cam.name
    best, bd = None, tol
    for s in reversed(_held_strokes(vp, lay)):
        if s.get("cam", cam) != cam:
            continue
        pp = to_panel(vp, s["pts"])
        if s.get("fill") is not None and len(pp) > 2:
            if QtGui.QPolygonF([QtCore.QPointF(*v) for v in pp]).containsPoint(QtCore.QPointF(*q), QtCore.Qt.OddEvenFill):
                if best is None:
                    best, bd = s, tol * 0.99
                continue
        d = _dist(np.vstack([pp, pp[:1]]) if s.get("cyclic") else pp, q)
        if d < bd:
            best, bd = s, d
    return best


def _edit_press(vp, e):
    sel = _sel(vp)
    p = e.position()
    q = np.array([p.x(), p.y()])
    if e.button() != QtCore.Qt.LeftButton:
        return True
    hit = _hit(vp, q)
    shift = bool(e.modifiers() & QtCore.Qt.ShiftModifier)
    if hit is not None:
        if shift:
            if any(x is hit for x in sel):
                sel[:] = [x for x in sel if x is not hit]
            else:
                sel.append(hit)
        else:
            if not any(x is hit for x in sel):
                sel[:] = [hit]
            if not layer(vp.app.scene).get("lock"):
                vp.app.scene.checkpoint()
                _sel(vp)                                   # the checkpoint copies the data, the strokes stay
                _xf_begin(vp, "G", p)
                vp._gp_drag = True
    else:
        if not shift:
            sel[:] = []
        vp._gp_box = (p, p)
    vp.update()
    return True


def _box_select(vp, add):
    a, b = vp._gp_box
    vp._gp_box = None
    r = QtCore.QRectF(a, b).normalized()
    sel = _sel(vp)
    if not add:
        sel[:] = []
    if r.width() < 3 and r.height() < 3:
        return
    cam = vp.cam.name
    for s in _held_strokes(vp, layer(vp.app.scene)):
        if s.get("cam", cam) != cam or any(x is s for x in sel):
            continue
        pp = to_panel(vp, s["pts"])
        if ((pp[:, 0] >= r.left()) & (pp[:, 0] <= r.right()) & (pp[:, 1] >= r.top()) & (pp[:, 1] <= r.bottom())).any():
            sel.append(s)


def _xf_begin(vp, kind, p):
    sel = _sel(vp)
    if not sel:
        return False
    allp = np.vstack([to_panel(vp, s["pts"]) for s in sel])
    piv = allp.mean(0)
    vp._gp_xf = {"kind": kind, "orig": [(s, [list(x) for x in s["pts"]], to_panel(vp, s["pts"])) for s in sel],
                 "start": np.array([p.x(), p.y()]), "pivot": (float(piv[0]), float(piv[1]))}
    return True


def _xf_update(vp, p):
    xf = getattr(vp, "_gp_xf", None)
    if xf is None:
        return
    q = np.array([p.x(), p.y()])
    piv = np.array(xf["pivot"])
    a, b = xf["start"] - piv, q - piv
    for s, _orig, pp in xf["orig"]:
        if xf["kind"] == "G":
            n = pp + (q - xf["start"])
        elif xf["kind"] == "R":
            ang = math.atan2(b[1], b[0]) - math.atan2(a[1], a[0])
            c, si = math.cos(ang), math.sin(ang)
            d = pp - piv
            n = piv + np.c_[d[:, 0] * c - d[:, 1] * si, d[:, 0] * si + d[:, 1] * c]
        else:
            k = float(np.hypot(*b)) / max(float(np.hypot(*a)), 1e-6)
            n = piv + (pp - piv) * k
        s["pts"] = np.round(to_film_arr(vp, n), 4).tolist()


def _xf_end(vp, ok):
    xf = vp._gp_xf
    vp._gp_xf = None
    vp._gp_drag = None
    if not ok:
        for s, orig, _pp in xf["orig"]:
            s["pts"] = orig
    vp.update()


def key(vp, e):
    """Keys of the pencil tool (Blender). Returns True when used."""
    if vp.tool != "pencil":
        return False
    g = data(vp.app.scene)
    k, mods = e.key(), e.modifiers()
    if getattr(vp, "_gp_xf", None) is not None:
        if k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            _xf_end(vp, True); return True
        if k == QtCore.Qt.Key_Escape:
            _xf_end(vp, False); return True
        return True
    if k == QtCore.Qt.Key_Tab:
        set_mode(vp.app, "draw" if g.get("mode") == "edit" else "edit"); return True
    if k == QtCore.Qt.Key_E and not mods:
        set_mode(vp.app, "draw" if g.get("mode") == "erase" else "erase"); return True
    if k in (QtCore.Qt.Key_BracketLeft, QtCore.Qt.Key_BracketRight) and not mods:
        if g.get("mode") == "erase":
            g["eraser"] = max(2.0, min(200.0, float(g.get("eraser", 14.0)) * (0.85 if k == QtCore.Qt.Key_BracketLeft else 1.18)))
        else:
            g["width"] = max(0.5, min(60.0, float(g.get("width", 3.0)) * (0.85 if k == QtCore.Qt.Key_BracketLeft else 1.18)))
        _refresh_panel(vp.app); vp.update(); return True
    if g.get("mode") != "edit":
        return False
    sel = _sel(vp)
    lay = layer(vp.app.scene)
    cur = getattr(vp, "_gp_cursor", None) or QtCore.QPointF(vp.width() / 2, vp.height() / 2)
    if k == QtCore.Qt.Key_A and not mods:
        cam = vp.cam.name
        sel[:] = [s for s in _held_strokes(vp, lay) if s.get("cam", cam) == cam]
    elif k == QtCore.Qt.Key_A and mods & QtCore.Qt.AltModifier:
        sel[:] = []
    elif lay.get("lock") and k in (QtCore.Qt.Key_G, QtCore.Qt.Key_R, QtCore.Qt.Key_S, QtCore.Qt.Key_X,
                                   QtCore.Qt.Key_Delete, QtCore.Qt.Key_D, QtCore.Qt.Key_C):
        _msg(vp, "Layer %s is locked." % lay["name"])
    elif k in (QtCore.Qt.Key_G, QtCore.Qt.Key_R, QtCore.Qt.Key_S) and not mods and sel:
        vp.app.scene.checkpoint()
        _xf_begin(vp, {QtCore.Qt.Key_G: "G", QtCore.Qt.Key_R: "R", QtCore.Qt.Key_S: "S"}[k], cur)
    elif k in (QtCore.Qt.Key_X, QtCore.Qt.Key_Delete) and sel:
        vp.app.scene.checkpoint()
        strokes = _held_strokes(vp, lay)
        ids = {id(s) for s in sel}
        strokes[:] = [s for s in strokes if id(s) not in ids]
        sel[:] = []
    elif k == QtCore.Qt.Key_D and mods & QtCore.Qt.ShiftModifier and sel:
        vp.app.scene.checkpoint()
        strokes = _draw_frame(vp.app.scene, lay, int(round(vp.app.scene.frame)))
        dup = [copy.deepcopy(s) for s in sel]
        strokes += dup
        sel[:] = dup
        _xf_begin(vp, "G", cur)
    elif k == QtCore.Qt.Key_C and mods & QtCore.Qt.AltModifier and sel:
        vp.app.scene.checkpoint()
        for s in sel:
            s["cyclic"] = not s.get("cyclic", False)
    else:
        return False
    vp.update()
    return True


def wants_key(vp, e):
    """Keys the pencil takes before the window's shortcuts (Tab, E, G, R, S, X, A, Shift+D...)."""
    if vp.tool != "pencil":
        return False
    g = data(vp.app.scene)
    k = e.key()
    if getattr(vp, "_gp_xf", None) is not None:
        return True
    if k in (QtCore.Qt.Key_Tab, QtCore.Qt.Key_BracketLeft, QtCore.Qt.Key_BracketRight) or (k == QtCore.Qt.Key_E and not e.modifiers()):
        return True
    return g.get("mode") == "edit" and k in (QtCore.Qt.Key_G, QtCore.Qt.Key_R, QtCore.Qt.Key_S, QtCore.Qt.Key_X,
                                             QtCore.Qt.Key_Delete, QtCore.Qt.Key_A, QtCore.Qt.Key_D, QtCore.Qt.Key_C)


def set_mode(app, mode):
    g = data(app.scene)
    g["mode"] = mode if mode in MODES else "draw"
    for v in getattr(app, "all_viewports", [app.viewport]):
        v._gp_box = None
        if g["mode"] != "edit":
            v._gp_sel = []
        v.update()
    _refresh_panel(app)


def _refresh_panel(app):
    gp = getattr(app, "grease_panel", None)
    if gp is not None:
        gp.refresh()


# ----------------------------------------------------------------------------- keyframes
def insert_blank_keyframe(scene, frame):
    lay = layer(scene)
    lay["frames"][int(frame)] = []
    return int(frame)


def duplicate_keyframe(scene, frame):
    """Copy the drawing held at `frame` onto it as a new keyframe (Blender: Duplicate Active Keyframe)."""
    lay = layer(scene)
    f = int(frame)
    k = held_key(lay, f)
    if k is None or k == f:
        return None
    lay["frames"][f] = copy.deepcopy(lay["frames"][k])
    return f


def delete_keyframe(scene, frame):
    lay = layer(scene)
    k = held_key(lay, int(frame))
    if k is not None:
        del lay["frames"][k]
    return k


def _resample(P, n):
    P = np.asarray(P, float).reshape(-1, 2)
    if len(P) == 1:
        return np.repeat(P, n, 0), np.zeros(n)
    seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = seg / max(seg[-1], 1e-12)
    u = np.linspace(0, 1, n)
    return np.c_[np.interp(u, t, P[:, 0]), np.interp(u, t, P[:, 1])], np.interp(u, t, np.arange(len(P)))


def _ease(u, easing):
    if easing == "ease in":
        return u * u
    if easing == "ease out":
        return 1 - (1 - u) ** 2
    if easing == "ease in out":
        return u * u * (3 - 2 * u)
    return u


def lerp_stroke(a, b, u):
    n = max(len(a["pts"]), len(b["pts"]), 2)
    pa, ia = _resample(a["pts"], n)
    pb, ib = _resample(b["pts"], n)
    ra = np.interp(ia, np.arange(len(a.get("p") or [1])), a.get("p") or [1.0])
    rb = np.interp(ib, np.arange(len(b.get("p") or [1])), b.get("p") or [1.0])
    s = copy.deepcopy(a)
    s["pts"] = np.round(pa * (1 - u) + pb * u, 4).tolist()
    s["p"] = np.round(ra * (1 - u) + rb * u, 3).tolist()
    s["width"] = float(a.get("width", 3.0)) * (1 - u) + float(b.get("width", 3.0)) * u
    return s


def interpolate_sequence(scene, frame, easing="linear", layers=None):
    """In-betweens from the drawing held at `frame` to the next drawing (Blender: Interpolate Sequence). Strokes
    pair up by order (stroke 1 with stroke 1...); extra strokes of either drawing are not carried. Returns the
    frames made."""
    g = data(scene)
    made = []
    f = int(frame)
    for li, lay in enumerate(g["layers"]):
        if layers is not None and li not in layers:
            continue
        if lay.get("lock"):
            continue
        ks = _frames(lay)
        a = held_key(lay, f)
        nxt = [k for k in ks if k > f]
        if a is None or not nxt or nxt[0] - a < 2:
            continue
        b = nxt[0]
        A, B = lay["frames"][a], lay["frames"][b]
        n = min(len(A), len(B))
        if not n:
            continue
        for fr in range(a + 1, b):
            u = _ease((fr - a) / float(b - a), easing)
            lay["frames"][fr] = [lerp_stroke(A[i], B[i], u) for i in range(n)]
            made.append(fr)
    return sorted(set(made))


# ----------------------------------------------------------------------------- Maya export data
def export_data(scene):
    """The drawings for ritmo_maya.import_grease: per layer, per drawn frame, strokes with their resolved colours
    (film-plane mm; Maya places them in front of the camera)."""
    g = getattr(scene, "grease", None)
    if not g:
        return None
    data(scene)
    out = {"start": scene.start, "end": scene.end, "layers": []}
    n = 0
    for lay in g["layers"]:
        L = {"name": lay["name"], "visible": lay.get("visible", True), "opacity": float(lay.get("opacity", 1.0)),
             "frames": {}}
        for k in _frames(lay):
            strokes = []
            for s in lay["frames"][k]:
                if len(s["pts"]) < 1:
                    continue
                col, fill = stroke_style(g, s, lay)
                w, _pr, _ko = stroke_widths(s)
                strokes.append({"cam": s.get("cam", "persp"), "pts": s["pts"], "width": float(np.mean(w)) if len(w) else 1.0,
                                "color": col, "fill": fill, "cyclic": bool(s.get("cyclic", False))})
                n += 1
            L["frames"][str(k)] = strokes
        out["layers"].append(L)
    return out if n else None


# ----------------------------------------------------------------------------- panel
def _swatch(m):
    pm = QtGui.QPixmap(18, 18)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    f = m.get("fill") or [0.5, 0.5, 0.5, 1]
    s = m.get("stroke")
    if m.get("show_fill"):
        p.fillRect(2, 2, 14, 14, QtGui.QColor.fromRgbF(*f[:3]))
    p.setPen(QtGui.QPen(QtGui.QColor.fromRgbF(*s[:3]) if s is not None else QtGui.QColor(255, 140, 30),
                        3 if m.get("show_stroke", True) else 1))
    p.drawRect(3, 3, 12, 12)
    p.end()
    return QtGui.QIcon(pm)


class GreasePanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(3)
        self.tool_b = QtWidgets.QPushButton("✎ Grease Pencil tool (Shift+D)")
        self.tool_b.setCheckable(True)
        self.tool_b.toggled.connect(lambda v: app.set_tool("pencil" if v else "rotate"))
        lay.addWidget(self.tool_b)
        # modes, like Blender's toolbar in Draw / Edit mode
        row = QtWidgets.QHBoxLayout(); row.setSpacing(2)
        self.mode_btns = {}
        grp = QtWidgets.QButtonGroup(self)
        for m, txt, tip in (("draw", "Draw", "Draw strokes (Tab: Edit)"), ("erase", "Erase", "Erase (E)"),
                            ("fill", "Fill", "Fill a closed area"), ("edit", "Edit", "Select and transform strokes (Tab)")):
            b = QtWidgets.QToolButton(); b.setText(txt); b.setToolTip(tip); b.setCheckable(True)
            b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            b.clicked.connect(lambda _c=False, m=m: self._set_mode(m))
            grp.addButton(b); row.addWidget(b); self.mode_btns[m] = b
        lay.addLayout(row)
        self.hint = QtWidgets.QLabel("")
        self.hint.setWordWrap(True); self.hint.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.hint)

        def section(title):
            h = QtWidgets.QLabel(title)
            h.setStyleSheet("font-weight: bold; color: #d8d8d8; padding-top: 6px; border-bottom: 1px solid #555;")
            lay.addWidget(h)
            f = QtWidgets.QFormLayout(); f.setContentsMargins(2, 2, 2, 2)
            lay.addLayout(f)
            return f

        # --- brush
        form = section("Brush")
        self.brush_c = QtWidgets.QComboBox()
        for key_, lab in BRUSH_LABELS:
            self.brush_c.addItem(lab, key_)
        self.brush_c.setToolTip("Pencil: pressure sets width and opacity · Ink Pen: width · Marker: constant")
        self.brush_c.currentIndexChanged.connect(lambda i: self._set("brush", self.brush_c.itemData(i)))
        form.addRow("Brush", self.brush_c)
        self.width_s = QtWidgets.QDoubleSpinBox(); self.width_s.setRange(0.5, 60); self.width_s.setSingleStep(0.5)
        self.width_s.setToolTip("Radius of the brush in pixels ([ and ] in the viewport)")
        self.width_s.valueChanged.connect(lambda v: self._set("width", float(v)))
        form.addRow("Thickness", self.width_s)
        self.stab_s = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.stab_s.setRange(0, 100)
        self.stab_s.setToolTip("Stabilize stroke: smooths the hand while drawing (0 = raw)")
        self.stab_s.valueChanged.connect(lambda v: self._set("stabilizer", v / 100.0))
        form.addRow("Stabilizer", self.stab_s)
        self.taper_s = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.taper_s.setRange(0, 100)
        self.taper_s.valueChanged.connect(lambda v: self._set("taper", v / 100.0))
        form.addRow("Taper", self.taper_s)
        self.press_c = QtWidgets.QCheckBox("Use pressure (tablet; speed with a mouse)")
        self.press_c.toggled.connect(lambda v: self._set("pressure", bool(v)))
        form.addRow(self.press_c)
        self.additive = QtWidgets.QCheckBox("Additive drawing")
        self.additive.setToolTip("A new keyframe starts from the drawing held there")
        self.additive.toggled.connect(lambda v: self._set("additive", bool(v)))
        form.addRow(self.additive)
        # --- eraser / fill
        form = section("Eraser / Fill")
        self.erase_c = QtWidgets.QComboBox(); self.erase_c.addItems(["Point", "Soft", "Stroke"])
        self.erase_c.setToolTip("Point: cuts strokes · Soft: thins them away · Stroke: whole strokes.\n"
                                "Ctrl+drag / right drag in Draw always erases whole strokes.")
        self.erase_c.currentTextChanged.connect(lambda t: self._set("erase_mode", t.lower()))
        form.addRow("Eraser", self.erase_c)
        self.eraser_s = QtWidgets.QDoubleSpinBox(); self.eraser_s.setRange(2, 200)
        self.eraser_s.valueChanged.connect(lambda v: self._set("eraser", float(v)))
        form.addRow("Eraser radius", self.eraser_s)
        self.gap_s = QtWidgets.QDoubleSpinBox(); self.gap_s.setRange(0, 30); self.gap_s.setSingleStep(1)
        self.gap_s.setToolTip("Fill: gaps in the lines up to this many pixels are closed")
        self.gap_s.valueChanged.connect(lambda v: self._set("fill_gap", float(v)))
        form.addRow("Gap closure", self.gap_s)
        # --- materials
        form = section("Material")
        self.mats = QtWidgets.QListWidget(); self.mats.setMaximumHeight(120)
        self.mats.currentRowChanged.connect(lambda r: r >= 0 and self._set("mat", int(r)))
        form.addRow(self.mats)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("+", self.add_mat), ("−", self.del_mat), ("Stroke…", lambda: self.mat_color("stroke")),
                        ("Fill…", lambda: self.mat_color("fill"))):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        form.addRow(row)
        row = QtWidgets.QHBoxLayout()
        self.show_stroke = QtWidgets.QCheckBox("Stroke"); self.show_fill = QtWidgets.QCheckBox("Fill")
        self.show_stroke.toggled.connect(lambda v: self._mat_set("show_stroke", bool(v)))
        self.show_fill.toggled.connect(lambda v: self._mat_set("show_fill", bool(v)))
        row.addWidget(self.show_stroke); row.addWidget(self.show_fill); row.addStretch(1)
        form.addRow(row)
        # --- layers
        form = section("Layers")
        self.layers = QtWidgets.QListWidget()
        self.layers.setMaximumHeight(110)
        self.layers.currentRowChanged.connect(self._pick_layer)
        self.layers.itemChanged.connect(self._layer_edited)
        form.addRow(self.layers)
        row = QtWidgets.QHBoxLayout()
        for txt, fn, tip in (("+", self.add_layer, "New layer"), ("−", self.del_layer, "Delete layer"),
                             ("▲", lambda: self.move_layer(1), "Move up"), ("▼", lambda: self.move_layer(-1), "Move down"),
                             ("Colour…", self.layer_color, "Layer colour (Layer Colour material, timeline)")):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); row.addWidget(b)
        form.addRow(row)
        row = QtWidgets.QHBoxLayout()
        self.lock_c = QtWidgets.QCheckBox("Lock"); self.lock_c.toggled.connect(lambda v: self._layer_set("lock", bool(v)))
        self.lonion_c = QtWidgets.QCheckBox("Onion"); self.lonion_c.toggled.connect(lambda v: self._layer_set("onion", bool(v)))
        row.addWidget(self.lock_c); row.addWidget(self.lonion_c); row.addStretch(1)
        form.addRow(row)
        self.lop_s = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.lop_s.setRange(0, 100)
        self.lop_s.valueChanged.connect(lambda v: self._layer_set("opacity", v / 100.0))
        form.addRow("Opacity", self.lop_s)
        # --- keyframes
        form = section("Keyframes")
        grid = QtWidgets.QGridLayout(); grid.setSpacing(2)
        for i, (txt, fn, tip) in enumerate((
                ("Insert Blank", self.insert_blank, "An empty drawing on this frame (Blender: Insert Blank Keyframe)"),
                ("Duplicate", self.duplicate_key, "Copy the held drawing onto this frame"),
                ("Delete", self.delete_key, "Delete the drawing held on this frame"),
                ("Clear Layer", self.clear_layer, "Delete every drawing of the active layer"),
                ("◀ Drawing", lambda: self.jump(-1), "Previous drawing"), ("Drawing ▶", lambda: self.jump(1), "Next drawing"))):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); grid.addWidget(b, i // 2, i % 2)
        form.addRow(grid)
        row = QtWidgets.QHBoxLayout()
        self.ease_c = QtWidgets.QComboBox(); self.ease_c.addItems(["Linear", "Ease In", "Ease Out", "Ease In Out"])
        b = QtWidgets.QPushButton("Interpolate Sequence")
        b.setToolTip("In-betweens from this drawing to the next one, stroke by stroke")
        b.clicked.connect(self.interpolate)
        row.addWidget(b, 1); row.addWidget(self.ease_c)
        form.addRow(row)
        # --- onion skin
        form = section("Onion Skinning")
        self.onion = QtWidgets.QCheckBox("Onion skin")
        self.onion.toggled.connect(lambda v: self._onion("on", bool(v)))
        self.onion_mode = QtWidgets.QComboBox(); self.onion_mode.addItems(["Keyframes", "Frames"])
        self.onion_mode.currentTextChanged.connect(lambda t: self._onion("mode", t.lower()))
        row = QtWidgets.QHBoxLayout(); row.addWidget(self.onion); row.addWidget(self.onion_mode, 1)
        form.addRow(row)
        self.before = QtWidgets.QSpinBox(); self.before.setRange(0, 20)
        self.before.valueChanged.connect(lambda v: self._onion("before", int(v)))
        self.after = QtWidgets.QSpinBox(); self.after.setRange(0, 20)
        self.after.valueChanged.connect(lambda v: self._onion("after", int(v)))
        self.bcol = QtWidgets.QPushButton(); self.bcol.setFixedWidth(28); self.bcol.clicked.connect(lambda: self.onion_color("before_color"))
        self.acol = QtWidgets.QPushButton(); self.acol.setFixedWidth(28); self.acol.clicked.connect(lambda: self.onion_color("after_color"))
        for lab, spin, cb in (("Before", self.before, self.bcol), ("After", self.after, self.acol)):
            row = QtWidgets.QHBoxLayout(); row.addWidget(spin, 1); row.addWidget(cb)
            form.addRow(lab, row)
        self.opac = QtWidgets.QDoubleSpinBox(); self.opac.setRange(0.05, 1); self.opac.setSingleStep(0.05)
        self.opac.valueChanged.connect(lambda v: self._onion("opacity", float(v)))
        form.addRow("Opacity", self.opac)
        self.inpb = QtWidgets.QCheckBox("Show in playblasts")
        self.inpb.toggled.connect(lambda v: self._set("playblast", bool(v)))
        form.addRow(self.inpb)
        tip = QtWidgets.QLabel("Exported to Maya with the animation: Paint Effects strokes on curves that ride "
                               "with the camera, fills as polygons, one group per drawing.")
        tip.setWordWrap(True); tip.setStyleSheet("color: #8a8a8a;")
        lay.addWidget(tip)
        lay.addStretch(1)
        self.refresh()

    # ---------------------------------------------------------------- helpers
    def _g(self):
        return data(self.app.scene)

    def _set(self, k, v):
        self._g()[k] = v
        self.app.viewport.update()

    def _update_all(self):
        for v in getattr(self.app, "all_viewports", [self.app.viewport]):
            v.update()
        if hasattr(self.app, "timeline"):
            self.app.timeline.update()

    def _set_mode(self, m):
        if self.app.viewport.tool != "pencil":
            self.app.set_tool("pencil")
        set_mode(self.app, m)

    def refresh(self):
        g = self._g()
        hints = {"draw": "Left drag draws · Shift: line · Ctrl / right drag: erase · Tab: Edit · [ ]: size",
                 "erase": "Drag over strokes to erase · E: back to Draw",
                 "fill": "Click inside a closed area to fill it with the material",
                 "edit": "Click / box select · drag to move · G R S · X delete · Shift+D duplicate · Alt+C close"}
        for m, b in self.mode_btns.items():
            b.setChecked(g.get("mode", "draw") == m)
        self.hint.setText(hints.get(g.get("mode", "draw"), ""))
        self.layers.blockSignals(True)
        self.layers.clear()
        for l in g["layers"]:
            it = QtWidgets.QListWidgetItem(("🔒 " if l.get("lock") else "") + l["name"])
            it.setData(QtCore.Qt.UserRole, l["name"])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if l.get("visible", True) else QtCore.Qt.Unchecked)
            c = l.get("color", [1, 0.55, 0.1])
            it.setForeground(QtGui.QColor.fromRgbF(*c[:3]))
            self.layers.addItem(it)
        self.layers.setCurrentRow(g["active"])
        self.layers.blockSignals(False)
        self.mats.blockSignals(True)
        self.mats.clear()
        for m in g["materials"]:
            self.mats.addItem(QtWidgets.QListWidgetItem(_swatch(m), m["name"]))
        self.mats.setCurrentRow(int(g.get("mat", 0)))
        self.mats.blockSignals(False)
        lay = layer(self.app.scene)
        m = g["materials"][int(g.get("mat", 0))] if 0 <= int(g.get("mat", 0)) < len(g["materials"]) else {}
        on = g["onion"]
        for wdg, val in ((self.width_s, g.get("width", 3.0)), (self.before, on.get("before", 1)),
                         (self.after, on.get("after", 1)), (self.opac, on.get("opacity", 0.35)),
                         (self.eraser_s, g.get("eraser", 14.0)), (self.gap_s, g.get("fill_gap", 3.0)),
                         (self.stab_s, int(g.get("stabilizer", 0.45) * 100)), (self.taper_s, int(g.get("taper", 0.35) * 100)),
                         (self.lop_s, int(lay.get("opacity", 1.0) * 100))):
            wdg.blockSignals(True); wdg.setValue(val); wdg.blockSignals(False)
        for wdg, val in ((self.brush_c, max(0, self.brush_c.findData(g.get("brush", "pen")))),):
            wdg.blockSignals(True); wdg.setCurrentIndex(val); wdg.blockSignals(False)
        for wdg, val in ((self.erase_c, g.get("erase_mode", "point").capitalize()),
                         (self.onion_mode, on.get("mode", "keyframes").capitalize())):
            wdg.blockSignals(True); wdg.setCurrentText(val); wdg.blockSignals(False)
        for wdg, val in ((self.onion, on.get("on", True)), (self.additive, g.get("additive", False)),
                         (self.press_c, g.get("pressure", True)), (self.inpb, g.get("playblast", True)),
                         (self.lock_c, lay.get("lock", False)), (self.lonion_c, lay.get("onion", True)),
                         (self.show_stroke, m.get("show_stroke", True)), (self.show_fill, m.get("show_fill", False))):
            wdg.blockSignals(True); wdg.setChecked(bool(val)); wdg.blockSignals(False)
        for b, k in ((self.bcol, "before_color"), (self.acol, "after_color")):
            c = QtGui.QColor.fromRgbF(*on.get(k)[:3])
            b.setStyleSheet("background: %s;" % c.name())
        self.tool_b.blockSignals(True); self.tool_b.setChecked(self.app.viewport.tool == "pencil"); self.tool_b.blockSignals(False)

    def _onion(self, k, v):
        self._g()["onion"][k] = v
        self._update_all()

    def onion_color(self, k):
        on = self._g()["onion"]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*on[k][:3]), self, "Onion skin colour")
        if q.isValid():
            on[k] = [q.redF(), q.greenF(), q.blueF()]
            self.refresh(); self._update_all()

    # ---------------------------------------------------------------- materials
    def _mat(self):
        g = self._g()
        i = int(g.get("mat", 0))
        return g["materials"][i] if 0 <= i < len(g["materials"]) else None

    def _mat_set(self, k, v):
        m = self._mat()
        if m is not None:
            m[k] = v
            self.refresh(); self._update_all()

    def add_mat(self):
        g = self._g()
        base = copy.deepcopy(self._mat() or DEFAULT_MATERIALS[1])
        base["name"] = "Material%d" % (len(g["materials"]) + 1)
        if base.get("stroke") is None:
            base["stroke"] = list(layer(self.app.scene).get("color", [1, 0.55, 0.1])[:3]) + [1.0]
        g["materials"].append(base)
        g["mat"] = len(g["materials"]) - 1
        self.refresh()

    def del_mat(self):
        g = self._g()
        i = int(g.get("mat", 0))
        if len(g["materials"]) <= 1 or not (0 <= i < len(g["materials"])):
            return
        self.app.scene.checkpoint()
        del g["materials"][i]
        for L in g["layers"]:                       # strokes keep their look: the deleted material's colours stay
            for strokes in L["frames"].values():
                for s in strokes:
                    m = s.get("mat")
                    if not isinstance(m, int):
                        continue
                    if m == i:
                        s.pop("mat")
                    elif m > i:
                        s["mat"] = m - 1
        g["mat"] = max(0, i - 1)
        self.refresh(); self._update_all()

    def mat_color(self, which):
        m = self._mat()
        if m is None:
            return
        cur = m.get(which) or list(layer(self.app.scene).get("color", [1, 0.55, 0.1])[:3]) + [1.0]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*cur[:3], cur[3] if len(cur) > 3 else 1.0), self,
                                            "%s colour" % which.capitalize(), QtWidgets.QColorDialog.ShowAlphaChannel)
        if q.isValid():
            m[which] = [q.redF(), q.greenF(), q.blueF(), q.alphaF()]
            m["show_" + which] = True
            self.refresh(); self._update_all()

    # ---------------------------------------------------------------- layers
    def _layer_set(self, k, v):
        layer(self.app.scene)[k] = v
        if k == "lock":
            self.refresh()
        self._update_all()

    def _pick_layer(self, row):
        if row >= 0:
            self._g()["active"] = row
            self.refresh()

    def _layer_edited(self, it):
        g = self._g()
        i = self.layers.row(it)
        if 0 <= i < len(g["layers"]):
            g["layers"][i]["name"] = it.text().replace("🔒 ", "").strip() or g["layers"][i]["name"]
            g["layers"][i]["visible"] = it.checkState() == QtCore.Qt.Checked
        self._update_all()

    def add_layer(self):
        g = self._g()
        cols = [[1.0, 0.55, 0.1], [0.2, 0.8, 1.0], [0.4, 1.0, 0.4], [1.0, 0.3, 0.6], [1.0, 1.0, 0.3]]
        g["layers"].append({"name": "Layer%d" % (len(g["layers"]) + 1), "color": cols[len(g["layers"]) % len(cols)],
                            "visible": True, "lock": False, "onion": True, "opacity": 1.0, "frames": {}})
        g["active"] = len(g["layers"]) - 1
        self.refresh()

    def del_layer(self):
        g = self._g()
        if len(g["layers"]) > 1:
            self.app.scene.checkpoint()
            del g["layers"][g["active"]]
            g["active"] = max(0, g["active"] - 1)
            self.refresh(); self._update_all()

    def move_layer(self, d):
        """Up = drawn later (on top), like Blender's layer list."""
        g = self._g()
        i = g["active"]
        j = i + d
        if 0 <= j < len(g["layers"]):
            g["layers"][i], g["layers"][j] = g["layers"][j], g["layers"][i]
            g["active"] = j
            self.refresh(); self._update_all()

    def layer_color(self):
        l = layer(self.app.scene)
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*l.get("color", [1, 0.55, 0.1])[:3]), self, "Layer colour")
        if q.isValid():
            l["color"] = [q.redF(), q.greenF(), q.blueF()]
            self.refresh(); self._update_all()

    # ---------------------------------------------------------------- keyframes
    def _frame(self):
        return int(round(self.app.scene.frame))

    def insert_blank(self):
        self.app.scene.checkpoint()
        insert_blank_keyframe(self.app.scene, self._frame())
        self._update_all()

    def duplicate_key(self):
        self.app.scene.checkpoint()
        if duplicate_keyframe(self.app.scene, self._frame()) is None:
            self.hint.setText("Nothing to duplicate: this frame already is a drawing, or no drawing is held.")
        self._update_all()

    def delete_key(self):
        self.app.scene.checkpoint()
        delete_keyframe(self.app.scene, self._frame())
        self._update_all()

    def interpolate(self):
        self.app.scene.checkpoint()
        made = interpolate_sequence(self.app.scene, self._frame(), self.ease_c.currentText().lower(),
                                    layers=[self._g()["active"]])
        self.hint.setText("%d in-betweens made." % len(made) if made else
                          "Interpolate: needs a drawing here and a later one with the same strokes, frames apart.")
        self._update_all()

    def jump(self, d):
        f = self.app.scene.frame
        ks = sorted({k for l in self._g()["layers"] for k in _frames(l)})
        cand = [k for k in ks if (k > f if d > 0 else k < f)]
        if cand:
            self.app.goto(cand[0] if d > 0 else cand[-1])

    def clear_frame(self):
        self.delete_key()

    def clear_layer(self):
        self.app.scene.checkpoint()
        layer(self.app.scene)["frames"] = {}
        self._update_all()
