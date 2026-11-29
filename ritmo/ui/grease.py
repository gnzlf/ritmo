"""Grease pencil (Blender annotations, for animators): draw over the shot on frames.

* Strokes live on the camera's film plane (millimetres), so they stay on the framing when the panel is resized
  or the gates / overscan / 2D pan-zoom change, and each camera keeps its own drawings.
* A drawing holds until the next drawn frame (like Blender); onion skin shows the drawings before (red) and
  after (green). Layers have their own colour and visibility.
* Pencil tool (toolbox, Shift+D): left drag draws, Shift + left drag draws a straight line, right drag or
  Ctrl + left drag erases. Everything is undoable and saved with the scene.
* Brushes like a drawing app (Procreate): pen pressure (Wacom / Windows Ink / Linux tablets through Qt) sets the
  width (Pen, Ink) or the width and opacity (Pencil); a mouse draws with speed-based pressure. StreamLine smooths
  the hand while drawing and the finished stroke is smoothed again; strokes taper at both ends.
Data: scene.grease = {"layers": [{"name", "color", "visible", "frames": {frame: [stroke]}}], "active": i,
"onion": {"before", "after", "opacity"}, "additive": bool, "brush", "stabilizer", "taper", "pressure"};
stroke = {"cam", "pts": [[x, y] mm], "p": [pressure], "color", "width", "brush"}.
"""
import copy
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import cameramodel as cm


def data(scene):
    g = getattr(scene, "grease", None)
    if not g:
        g = scene.grease = {"layers": [{"name": "Notes", "color": [1.0, 0.55, 0.1], "visible": True, "frames": {}}],
                            "active": 0, "onion": {"before": 1, "after": 1, "opacity": 0.35, "on": True},
                            "additive": False, "width": 3.0, "playblast": True}
    for k, v in (("brush", "pen"), ("stabilizer", 0.45), ("taper", 0.35), ("pressure", True)):
        g.setdefault(k, v)
    return g


BRUSHES = {                      # width from pressure, opacity from pressure, min width share
    "pen": (1.0, 0.0, 0.15),
    "ink": (1.0, 0.0, 0.45),
    "pencil": (0.6, 0.7, 0.35),
    "marker": (0.0, 0.0, 1.0),
}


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


def neighbour_keys(lay, frame, before, after):
    ks = _frames(lay)
    cur = held_key(lay, frame)
    prev = [k for k in ks if cur is not None and k < cur][-before:] if before else []
    nxt = [k for k in ks if k > frame][:after] if after else []
    return prev, nxt


# ----------------------------------------------------------------------------- film plane <-> panel pixels
def to_film(vp, x, y):
    W, H = max(1, vp.width()), max(1, vp.height())
    cx, cy, w, h = vp.cam.region(W / H)
    return [cx + (x / W - 0.5) * w, cy - (y / H - 0.5) * h]


def to_panel(vp, pts):
    W, H = max(1, vp.width()), max(1, vp.height())
    cx, cy, w, h = vp.cam.region(W / H)
    p = np.asarray(pts, float).reshape(-1, 2)
    return np.stack([((p[:, 0] - cx) / w + 0.5) * W, (0.5 - (p[:, 1] - cy) / h) * H], 1)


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
    for lay in g["layers"]:
        if not lay.get("visible", True):
            continue
        if on.get("on", True) and not getattr(vp, "hide_overlay", False):
            prev, nxt = neighbour_keys(lay, f, int(on.get("before", 1)), int(on.get("after", 1)))
            op = float(on.get("opacity", 0.35))
            for keys, tint in ((prev, (0.95, 0.3, 0.3)), (nxt, (0.3, 0.85, 0.4))):
                for n, k in enumerate(reversed(keys) if keys is prev else keys):
                    a = op * (1.0 - n / (len(keys) + 0.5))
                    _draw_strokes(vp, painter, lay["frames"].get(k, []), cam, tint, a)
        k = held_key(lay, f)
        if k is not None:
            _draw_strokes(vp, painter, lay["frames"].get(k, []), cam, None, 1.0)
    st = getattr(vp, "_gp_stroke", None)
    if st is not None and st.get("pts"):
        _draw_strokes(vp, painter, [st], cam, None, 1.0)
    if vp.tool == "pencil" and getattr(vp, "_gp_cursor", None) is not None and getattr(vp, "_gp_erasing", False):
        painter.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1, QtCore.Qt.DashLine)); painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawEllipse(vp._gp_cursor, 14, 14)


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
    if tp > 0 and n > 2:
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


def _draw_strokes(vp, painter, strokes, cam, tint, alpha):
    painter.setPen(QtCore.Qt.NoPen)
    for s in strokes:
        if s.get("cam", cam) != cam or len(s["pts"]) < 1:
            continue
        col = tint or s.get("color", (1, 0.55, 0.1))
        pp = to_panel(vp, s["pts"])
        w, pr, ko = stroke_widths(s, len(pp))
        a = alpha * (1.0 - ko + ko * float(np.clip(pr.mean(), 0.05, 1.0))) if len(pr) else alpha
        painter.setBrush(QtGui.QColor.fromRgbF(col[0], col[1], col[2], a))
        # one filled outline: the union of round dabs and segment quads, every piece wound the same way so the
        # winding fill joins them (no holes, no darker overlaps with transparency)
        path = QtGui.QPainterPath()
        path.setFillRule(QtCore.Qt.WindingFill)
        r = np.maximum(w * 0.5, 0.35)
        for (x, y), rr in zip(pp, r):
            k = 10 if rr < 4 else 16
            path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(x + rr * c, y + rr * sn) for c, sn in _circle(k)]))
        if len(pp) > 1:
            d = np.diff(pp, axis=0)
            ln = np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
            nrm = np.c_[-d[:, 1], d[:, 0]] / ln
            for i in range(len(d)):
                n0 = nrm[i] * r[i]; n1 = nrm[i] * r[i + 1]
                a0, a1 = pp[i], pp[i + 1]
                q = [a0 - n0, a1 - n1, a1 + n1, a0 + n0]       # same turning direction as the circles
                path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(*v) for v in q]))
        painter.drawPath(path)


# ----------------------------------------------------------------------------- input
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
    st["pts"] = np.round(P, 4).tolist()
    st["p"] = np.round(pr, 3).tolist()


def press(vp, e):
    """Returns True when the pencil took the click."""
    if vp.tool != "pencil" or e.modifiers() & QtCore.Qt.AltModifier:
        return False
    scene = vp.app.scene
    g = data(scene)
    erase = e.button() == QtCore.Qt.RightButton or (e.button() == QtCore.Qt.LeftButton and e.modifiers() & QtCore.Qt.ControlModifier)
    if e.button() not in (QtCore.Qt.LeftButton, QtCore.Qt.RightButton):
        return False
    scene.checkpoint()
    lay = layer(scene)
    f = int(round(scene.frame))
    if f not in lay["frames"]:
        held = held_key(lay, f)
        # a new drawing on this frame (Blender); additive drawing starts from the held one
        lay["frames"][f] = copy.deepcopy(lay["frames"][held]) if (g.get("additive") and held is not None) else []
    vp._gp_erasing = bool(erase)
    p = e.position()
    if erase:
        vp._gp_stroke = None
        _erase(vp, lay["frames"][f], p)
    else:
        vp._gp_stroke = None
        pr0 = _pressure(vp, e, g)
        vp._gp_stroke = {"cam": vp.cam.name, "pts": [to_film(vp, p.x(), p.y())], "p": [pr0],
                         "color": list(lay.get("color", [1, 0.55, 0.1])), "width": float(g.get("width", 3.0)),
                         "brush": g.get("brush", "pen"), "taper": float(g.get("taper", 0.35)),
                         "line": bool(e.modifiers() & QtCore.Qt.ShiftModifier), "_frame": f,
                         "_raw": (p.x(), p.y()), "_sm": (p.x(), p.y()), "_stab": float(g.get("stabilizer", 0.45))}
    vp._gp_cursor = p
    vp.update()
    return True


def move(vp, e):
    if vp.tool != "pencil":
        return False
    p = e.position()
    vp._gp_cursor = p
    st = getattr(vp, "_gp_stroke", None)
    if getattr(vp, "_gp_erasing", False) and e.buttons():
        lay = layer(vp.app.scene)
        f = int(round(vp.app.scene.frame))
        _erase(vp, lay["frames"].setdefault(f, []), p)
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
        lay["frames"].setdefault(f, []).append(st)
    vp._gp_stroke = None
    vp._gp_erasing = False
    vp.update()
    if hasattr(vp.app, "timeline"):
        vp.app.timeline.update()
    return True


def _erase(vp, strokes, p, radius=14.0):
    """Remove the strokes that pass within `radius` pixels of the cursor (Blender stroke eraser)."""
    cam = vp.cam.name
    keep = []
    for s in strokes:
        if s.get("cam", cam) == cam:
            pp = to_panel(vp, s["pts"])
            q = np.array([p.x(), p.y()])
            if len(pp) == 1:
                d = float(np.hypot(*(pp[0] - q)))
            else:                                    # distance to the stroke's segments
                a_, b_ = pp[:-1], pp[1:]
                ab = b_ - a_
                t = np.clip(((q - a_) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-9), 0, 1)
                d = float(np.min(np.linalg.norm(a_ + ab * t[:, None] - q, axis=1)))
            if d < radius:
                continue
        keep.append(s)
    strokes[:] = keep


# ----------------------------------------------------------------------------- panel
class GreasePanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.tool_b = QtWidgets.QPushButton("✎ Draw (pencil tool, Shift+D)")
        self.tool_b.setCheckable(True)
        self.tool_b.toggled.connect(lambda v: app.set_tool("pencil" if v else "rotate"))
        lay.addWidget(self.tool_b)
        tip = QtWidgets.QLabel("Left drag draws · Shift+drag straight line · Right drag / Ctrl+drag erases. "
                               "A drawing holds until the next drawn frame.")
        tip.setWordWrap(True); tip.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(tip)
        self.layers = QtWidgets.QListWidget()
        self.layers.setMaximumHeight(110)
        self.layers.currentRowChanged.connect(self._pick_layer)
        self.layers.itemChanged.connect(self._layer_edited)
        lay.addWidget(self.layers)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("+", self.add_layer), ("−", self.del_layer), ("Colour…", self.layer_color)):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        form = QtWidgets.QFormLayout()
        self.width_s = QtWidgets.QDoubleSpinBox(); self.width_s.setRange(0.5, 30); self.width_s.setSingleStep(0.5)
        self.width_s.valueChanged.connect(lambda v: data(self.app.scene).__setitem__("width", float(v)))
        form.addRow("Thickness", self.width_s)
        self.brush_c = QtWidgets.QComboBox(); self.brush_c.addItems(["Pen", "Ink", "Pencil", "Marker"])
        self.brush_c.setToolTip("Pen / Ink: pressure sets the width · Pencil: width and opacity · Marker: constant")
        self.brush_c.currentTextChanged.connect(lambda t: data(self.app.scene).__setitem__("brush", t.lower()))
        form.addRow("Brush", self.brush_c)
        self.stab_s = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.stab_s.setRange(0, 100)
        self.stab_s.setToolTip("StreamLine: smooths the hand while drawing (0 = raw)")
        self.stab_s.valueChanged.connect(lambda v: data(self.app.scene).__setitem__("stabilizer", v / 100.0))
        form.addRow("StreamLine", self.stab_s)
        self.taper_s = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.taper_s.setRange(0, 100)
        self.taper_s.valueChanged.connect(lambda v: data(self.app.scene).__setitem__("taper", v / 100.0))
        form.addRow("Taper", self.taper_s)
        self.press_c = QtWidgets.QCheckBox("Pen pressure (tablet; speed with a mouse)")
        self.press_c.toggled.connect(lambda v: data(self.app.scene).__setitem__("pressure", bool(v)))
        form.addRow(self.press_c)
        self.onion = QtWidgets.QCheckBox("Onion skin")
        self.onion.toggled.connect(lambda v: self._onion("on", bool(v)))
        form.addRow(self.onion)
        self.before = QtWidgets.QSpinBox(); self.before.setRange(0, 10)
        self.before.valueChanged.connect(lambda v: self._onion("before", int(v)))
        self.after = QtWidgets.QSpinBox(); self.after.setRange(0, 10)
        self.after.valueChanged.connect(lambda v: self._onion("after", int(v)))
        form.addRow("Drawings before", self.before)
        form.addRow("Drawings after", self.after)
        self.opac = QtWidgets.QDoubleSpinBox(); self.opac.setRange(0.05, 1); self.opac.setSingleStep(0.05)
        self.opac.valueChanged.connect(lambda v: self._onion("opacity", float(v)))
        form.addRow("Onion opacity", self.opac)
        self.additive = QtWidgets.QCheckBox("Additive drawing (new frames start from the held drawing)")
        self.additive.toggled.connect(lambda v: data(self.app.scene).__setitem__("additive", bool(v)))
        form.addRow(self.additive)
        self.inpb = QtWidgets.QCheckBox("Show in playblasts")
        self.inpb.toggled.connect(lambda v: data(self.app.scene).__setitem__("playblast", bool(v)))
        form.addRow(self.inpb)
        lay.addLayout(form)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("◀ drawing", lambda: self.jump(-1)), ("drawing ▶", lambda: self.jump(1))):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("Clear frame", self.clear_frame), ("Clear layer", self.clear_layer)):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        lay.addStretch(1)
        self.refresh()

    def refresh(self):
        g = data(self.app.scene)
        self.layers.blockSignals(True)
        self.layers.clear()
        for l in g["layers"]:
            it = QtWidgets.QListWidgetItem(l["name"])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if l.get("visible", True) else QtCore.Qt.Unchecked)
            c = l.get("color", [1, 0.55, 0.1])
            it.setForeground(QtGui.QColor.fromRgbF(*c[:3]))
            self.layers.addItem(it)
        self.layers.setCurrentRow(g["active"])
        self.layers.blockSignals(False)
        for wdg, val in ((self.width_s, g.get("width", 3.0)), (self.before, g["onion"].get("before", 1)),
                         (self.after, g["onion"].get("after", 1)), (self.opac, g["onion"].get("opacity", 0.35))):
            wdg.blockSignals(True); wdg.setValue(val); wdg.blockSignals(False)
        self.brush_c.blockSignals(True); self.brush_c.setCurrentText(g.get("brush", "pen").capitalize()); self.brush_c.blockSignals(False)
        for wdg, val in ((self.stab_s, int(g.get("stabilizer", 0.45) * 100)), (self.taper_s, int(g.get("taper", 0.35) * 100))):
            wdg.blockSignals(True); wdg.setValue(val); wdg.blockSignals(False)
        for wdg, val in ((self.onion, g["onion"].get("on", True)), (self.additive, g.get("additive", False)),
                         (self.press_c, g.get("pressure", True)),
                         (self.inpb, g.get("playblast", True))):
            wdg.blockSignals(True); wdg.setChecked(bool(val)); wdg.blockSignals(False)
        self.tool_b.blockSignals(True); self.tool_b.setChecked(self.app.viewport.tool == "pencil"); self.tool_b.blockSignals(False)

    def _onion(self, k, v):
        data(self.app.scene)["onion"][k] = v
        self.app.viewport.update()

    def _pick_layer(self, row):
        if row >= 0:
            data(self.app.scene)["active"] = row

    def _layer_edited(self, it):
        g = data(self.app.scene)
        i = self.layers.row(it)
        if 0 <= i < len(g["layers"]):
            g["layers"][i]["name"] = it.text()
            g["layers"][i]["visible"] = it.checkState() == QtCore.Qt.Checked
        self.app.viewport.update()

    def add_layer(self):
        g = data(self.app.scene)
        cols = [[1.0, 0.55, 0.1], [0.2, 0.8, 1.0], [0.4, 1.0, 0.4], [1.0, 0.3, 0.6], [1.0, 1.0, 0.3]]
        g["layers"].append({"name": "Layer%d" % (len(g["layers"]) + 1), "color": cols[len(g["layers"]) % len(cols)],
                            "visible": True, "frames": {}})
        g["active"] = len(g["layers"]) - 1
        self.refresh()

    def del_layer(self):
        g = data(self.app.scene)
        if len(g["layers"]) > 1:
            self.app.scene.checkpoint()
            del g["layers"][g["active"]]
            g["active"] = max(0, g["active"] - 1)
            self.refresh(); self.app.viewport.update()

    def layer_color(self):
        l = layer(self.app.scene)
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*l.get("color", [1, 0.55, 0.1])[:3]), self, "Layer colour")
        if q.isValid():
            l["color"] = [q.redF(), q.greenF(), q.blueF()]
            self.refresh()

    def jump(self, d):
        f = self.app.scene.frame
        ks = sorted({k for l in data(self.app.scene)["layers"] for k in _frames(l)})
        cand = [k for k in ks if (k > f if d > 0 else k < f)]
        if cand:
            self.app.goto(cand[0] if d > 0 else cand[-1])

    def clear_frame(self):
        s = self.app.scene
        s.checkpoint()
        l = layer(s)
        k = held_key(l, int(round(s.frame)))
        if k is not None:
            del l["frames"][k]
        self.app.viewport.update(); self.app.timeline.update()

    def clear_layer(self):
        self.app.scene.checkpoint()
        layer(self.app.scene)["frames"] = {}
        self.app.viewport.update(); self.app.timeline.update()
