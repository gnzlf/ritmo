"""2D picker (Rumba-like): buttons for every control, generated from the rig's rest pose (front view).

Body / Face pages, colors by side (L blue, R red, center yellow), click / Shift / Ctrl / box selection,
edit mode to move buttons; the layout is saved next to the rig as <rig>.picker.json.
"""
import copy
import json
import os

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core.tools import mirror_name
from .. import crashlog

SIDE_COLORS = {"L": QtGui.QColor(70, 140, 255), "R": QtGui.QColor(240, 80, 80), "M": QtGui.QColor(240, 210, 60)}


def side_of(name):
    m = mirror_name(name)
    if m == name:
        return "M"
    return "L" if ("_L" in name or name.startswith("L_") or "Left" in name or "_l" in name) else "R"


class PickerButton(QtWidgets.QGraphicsEllipseItem):
    def __init__(self, panel, ri, name, r):
        super().__init__(-r, -r, 2 * r, 2 * r)
        self.panel = panel; self.ri = ri; self.name = name
        self.base = SIDE_COLORS[side_of(name)]
        self.setBrush(QtGui.QBrush(self.base.darker(140)))
        self.setPen(QtGui.QPen(self.base.lighter(130), 1.2))
        self.setToolTip(name)
        self.setAcceptHoverEvents(True)
        self.setFlag(QtWidgets.QGraphicsItem.ItemIsSelectable, False)

    def set_selected(self, on):
        self.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255) if on else self.base.darker(140)))
        self.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if on else self.base.lighter(130), 2.0 if on else 1.2))

    def hoverEnterEvent(self, e):
        self.setScale(1.25)

    def hoverLeaveEvent(self, e):
        self.setScale(1.0)


class PickerView(QtWidgets.QGraphicsView):
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setRenderHint(QtGui.QPainter.Antialiasing)
        self.setBackgroundBrush(QtGui.QColor(34, 36, 40))
        self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
        self.setRubberBandSelectionMode(QtCore.Qt.IntersectsItemShape)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self._press = None
        self._moving = None

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)

    def mousePressEvent(self, e):
        self._press = e.position()
        it = self.itemAt(e.position().toPoint())
        if self.panel.edit_mode and isinstance(it, PickerButton) and e.button() == QtCore.Qt.LeftButton:
            self._moving = (it, self.mapToScene(e.position().toPoint()) - it.pos())
            return
        if e.button() == QtCore.Qt.MiddleButton:
            self.setDragMode(QtWidgets.QGraphicsView.ScrollHandDrag)
            fake = QtGui.QMouseEvent(e.type(), e.position(), e.globalPosition(), QtCore.Qt.LeftButton,
                                     QtCore.Qt.LeftButton, e.modifiers())
            super().mousePressEvent(fake)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._moving:
            it, off = self._moving
            it.setPos(self.mapToScene(e.position().toPoint()) - off)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._moving:
            self._moving = None
            self.panel.dirty = True
            return
        rb = self.rubberBandRect()
        super().mouseReleaseEvent(e)
        if self.dragMode() == QtWidgets.QGraphicsView.ScrollHandDrag:
            self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
            return
        if e.button() != QtCore.Qt.LeftButton:
            return
        mods = e.modifiers()
        moved = self._press is not None and (e.position() - self._press).manhattanLength() > 4
        if moved:
            area = self.mapToScene(QtCore.QRect(self._press.toPoint(), e.position().toPoint()).normalized()).boundingRect()
            hits = [it for it in self.scene().items(area) if isinstance(it, PickerButton)]
        else:
            it = self.itemAt(e.position().toPoint())
            hits = [it] if isinstance(it, PickerButton) else []
        self.panel.pick([(h.ri, h.name) for h in hits], mods)


class PickerPanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.edit_mode = False
        self.dirty = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        top = QtWidgets.QHBoxLayout()
        self.rig_box = QtWidgets.QComboBox()
        self.rig_box.currentIndexChanged.connect(lambda _: self.rebuild())
        top.addWidget(self.rig_box, 1)
        self.page = QtWidgets.QComboBox()
        self.page.addItems(["Body", "Face"])
        self.page.currentIndexChanged.connect(lambda _: self.rebuild())
        top.addWidget(self.page)
        self.edit_btn = QtWidgets.QPushButton("Edit")
        self.edit_btn.setCheckable(True)
        self.edit_btn.setToolTip("Move buttons; the layout is saved next to the rig")
        self.edit_btn.toggled.connect(self._edit)
        top.addWidget(self.edit_btn)
        b = QtWidgets.QPushButton("Mirror sel.")
        b.setToolTip("Select the opposite-side controls (Ctrl+Return in Rumba)")
        b.clicked.connect(self.select_mirror)
        top.addWidget(b)
        lay.addLayout(top)
        self.view = PickerView(self)
        lay.addWidget(self.view, 1)
        self.buttons = {}

    # ------------------------------------------------------------------ layout
    def _layout_path(self, ri):
        inst = self.app.scene.rigs[ri]
        p = getattr(inst.rig, "path", None) or getattr(inst, "path", None)
        return (os.path.splitext(os.path.splitext(p)[0])[0] + ".picker.json") if p else None

    def _auto_layout(self, ri):
        """Front-view projection of the controls' rest positions, split into body / face, de-overlapped."""
        rig = self.app.scene.rigs[ri].rig
        prog = getattr(rig, "prog", None)
        pos = {}
        for n in rig.controls:
            if prog is not None and n.wslot is not None:
                m = prog.V0[n.wslot:n.wslot + 16].reshape(4, 4)
            else:
                m = n.out.get("worldMatrix") if hasattr(n, "out") else None
                if m is None:
                    continue
            pos[n.name] = np.array([m[3, 0], m[3, 1]])
        if not pos:
            return {}
        ys = np.array([p[1] for p in pos.values()])
        head = [p[1] for k, p in pos.items() if "Head" in k or "Neck" in k]
        face_y = (max(head) if head else ys.min() + 0.82 * (ys.max() - ys.min()))
        pages = {"Body": {}, "Face": {}}
        for k, p in pos.items():
            face = p[1] > face_y and not k.startswith(("FK", "IK", "Main", "Root", "Pole", "Bend", "Hair", "FKHair"))
            pages["Face" if face else "Body"][k] = p.copy()
        out = {}
        for page, pts in pages.items():
            if not pts:
                continue
            names = list(pts)
            P = np.array([pts[k] for k in names])
            # robust normalisation: a few far-away controls must not shrink the rest
            lo = np.percentile(P, 4, axis=0); hi = np.percentile(P, 96, axis=0)
            span = max(hi[0] - lo[0], hi[1] - lo[1], 1e-6)
            P = (P - (lo + hi) * 0.5) / span * 520.0
            P = np.clip(P, -380.0, 380.0)
            P[:, 1] *= -1
            r = 9.0
            for _ in range(60):   # push overlapping buttons apart
                d = P[:, None, :] - P[None, :, :]
                dist = np.linalg.norm(d, axis=2) + np.eye(len(P)) * 1e9
                push = np.clip(2.3 * r - dist, 0, None)[..., None] * d / np.maximum(dist, 1e-6)[..., None]
                if push.max() < 1e-3:
                    break
                P += 0.25 * push.sum(1)
            out[page] = {k: [float(x), float(y)] for k, (x, y) in zip(names, P)}
        return out

    def _layout(self, ri):
        p = self._layout_path(ri)
        if p and os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                crashlog.warn("picker file not read: %s" % p)
        inst = self.app.scene.rigs[ri]               # same rig, same controls: the layout made before
        key = (getattr(inst, "path", None), inst.namespace, tuple(n.name for n in inst.rig.controls))
        if getattr(self, "_auto_memo", (None,))[0] != key:
            self._auto_memo = (key, self._auto_layout(ri))
        return copy.deepcopy(self._auto_memo[1])

    def rebuild(self):
        s = self.app.scene
        names = [r.namespace for r in s.rigs]
        if [self.rig_box.itemText(i) for i in range(self.rig_box.count())] != names:
            self.rig_box.blockSignals(True)
            self.rig_box.clear(); self.rig_box.addItems(names)
            self.rig_box.blockSignals(False)
        sc = self.view.scene()
        sc.clear()
        self.buttons = {}
        ri = self.rig_box.currentIndex()
        if ri < 0 or ri >= len(s.rigs):
            return
        self.layout_data = self._layout(ri)
        page = self.page.currentText()
        for name, (x, y) in self.layout_data.get(page, {}).items():
            b = PickerButton(self, ri, name, 9.0 if page == "Body" else 7.0)
            b.setPos(x, y)
            sc.addItem(b)
            self.buttons[(ri, name)] = b
        self.sync()
        self.fit()

    def fit(self):
        sc = self.view.scene()
        if sc.items():
            self.view.fitInView(sc.itemsBoundingRect().adjusted(-30, -30, 30, 30), QtCore.Qt.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def showEvent(self, e):
        super().showEvent(e)
        QtCore.QTimer.singleShot(0, self.fit)

    def _edit(self, on):
        self.edit_mode = on
        if not on and self.dirty:
            self.save_layout()

    def save_layout(self):
        ri = self.rig_box.currentIndex()
        p = self._layout_path(ri)
        if not p:
            return
        page = self.page.currentText()
        self.layout_data[page] = {name: [b.pos().x(), b.pos().y()] for (r, name), b in self.buttons.items()}
        with open(p, "w", encoding="utf-8") as f:
            json.dump(self.layout_data, f, indent=1)
        self.dirty = False
        self.app.status.showMessage("Picker layout saved: " + p, 2500)

    # ------------------------------------------------------------------ selection
    def pick(self, hits, mods):
        if self.edit_mode:
            return
        self.app.select(hits, mods)

    def select_mirror(self):
        sel = [(ri, mirror_name(n)) for ri, n in self.app.selection]
        valid = {(ri, n.name) for ri, inst in enumerate(self.app.scene.rigs) for n in inst.rig.controls}
        self.app.set_selection([x for x in sel if x in valid])

    def sync(self):
        sel = set(self.app.selection)
        for k, b in self.buttons.items():
            b.set_selected(k in sel)
