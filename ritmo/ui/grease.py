"""Grease pencil (Blender annotations, for animators): draw over the shot on frames.

* Strokes live on the camera's film plane (millimetres), so they stay on the framing when the panel is resized
  or the gates / overscan / 2D pan-zoom change, and each camera keeps its own drawings.
* A drawing holds until the next drawn frame (like Blender); onion skin shows the drawings before (red) and
  after (green). Layers have their own colour and visibility.
* Pencil tool (toolbox, Shift+D): left drag draws, Shift + left drag draws a straight line, right drag or
  Ctrl + left drag erases. Everything is undoable and saved with the scene.
Data: scene.grease = {"layers": [{"name", "color", "visible", "frames": {frame: [stroke]}}], "active": i,
"onion": {"before", "after", "opacity"}, "additive": bool}; stroke = {"cam", "pts": [[x, y] mm], "color", "width"}.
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
    return g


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


def _draw_strokes(vp, painter, strokes, cam, tint, alpha):
    for s in strokes:
        if s.get("cam", cam) != cam or len(s["pts"]) < 1:
            continue
        col = tint or s.get("color", (1, 0.55, 0.1))
        pen = QtGui.QPen(QtGui.QColor.fromRgbF(col[0], col[1], col[2], alpha), float(s.get("width", 3.0)))
        pen.setCapStyle(QtCore.Qt.RoundCap); pen.setJoinStyle(QtCore.Qt.RoundJoin)
        painter.setPen(pen); painter.setBrush(QtCore.Qt.NoBrush)
        pp = to_panel(vp, s["pts"])
        if len(pp) == 1:
            painter.drawPoint(QtCore.QPointF(*pp[0]))
            continue
        path = QtGui.QPainterPath(QtCore.QPointF(*pp[0]))
        for p in pp[1:]:
            path.lineTo(QtCore.QPointF(*p))
        painter.drawPath(path)


# ----------------------------------------------------------------------------- input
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
        vp._gp_stroke = {"cam": vp.cam.name, "pts": [to_film(vp, p.x(), p.y())], "color": list(lay.get("color", [1, 0.55, 0.1])),
                         "width": float(g.get("width", 3.0)), "line": bool(e.modifiers() & QtCore.Qt.ShiftModifier),
                         "_frame": f}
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
        q = to_film(vp, p.x(), p.y())
        if st["line"]:
            st["pts"] = [st["pts"][0], q]
        else:
            last = to_panel(vp, [st["pts"][-1]])[0]
            if math.hypot(last[0] - p.x(), last[1] - p.y()) >= 1.5:
                st["pts"].append(q)
    vp.update()
    return True


def release(vp, e):
    if vp.tool != "pencil":
        return False
    st = getattr(vp, "_gp_stroke", None)
    if st is not None and st["pts"]:
        lay = layer(vp.app.scene)
        f = st.pop("_frame")
        st.pop("line", None)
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
        for wdg, val in ((self.onion, g["onion"].get("on", True)), (self.additive, g.get("additive", False)),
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
