"""Maya's Layer Editor: Display layers (V / P / T-R, colour, members) and Animation layers (M / S / L, weight,
BaseAnimation at the bottom). Display layers can come from the Maya shot (sets / props) or be made here from the
selection (characters, controls or geometry)."""
from PySide6 import QtCore, QtGui, QtWidgets

ROW_STYLE = """
QToolButton#lyrBtn { min-width: 18px; max-width: 18px; min-height: 18px; max-height: 18px; padding: 0px; border: 1px solid #333;
    background: #3a3a3a; color: #777; font-weight: 700; font-size: 10px; border-radius: 2px; }
QToolButton#lyrBtn:checked { background: #5d5d5d; color: #f0f0f0; }
QToolButton#lyrMute:checked { background: #b03030; color: white; }
QToolButton#lyrSolo:checked { background: #c8a030; color: #111; }
QToolButton#lyrLock:checked { background: #4a78b0; color: white; }
QFrame#lyrRow { background: #3c3c3c; border-bottom: 1px solid #2a2a2a; }
QFrame#lyrRow[active="true"] { background: #5285a6; }
"""


def _btn(text, tip, checked, obj="lyrBtn"):
    b = QtWidgets.QToolButton()
    b.setText(text); b.setToolTip(tip); b.setCheckable(True); b.setChecked(bool(checked))
    b.setObjectName(obj); b.setFocusPolicy(QtCore.Qt.NoFocus)
    return b


class _Row(QtWidgets.QFrame):
    clicked = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("lyrRow")
        self.lay = QtWidgets.QHBoxLayout(self)
        self.lay.setContentsMargins(3, 2, 3, 2)
        self.lay.setSpacing(3)

    def mousePressEvent(self, e):
        self.clicked.emit()
        super().mousePressEvent(e)


class DisplayLayerEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setStyleSheet(ROW_STYLE)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(2, 2, 2, 2); lay.setSpacing(2)
        bar = QtWidgets.QHBoxLayout()
        for txt, tip, fn in (("New", "Create an empty display layer", self.new_layer),
                             ("From selection", "Create a layer with the selected controls / geometry / characters",
                              self.from_selection),
                             ("Add selected", "Add the selection to the active layer", self.add_selected),
                             ("Delete", "Delete the active layer (its members stay)", self.delete_layer)):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); bar.addWidget(b)
        lay.addLayout(bar)
        self.scroll = QtWidgets.QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        lay.addWidget(self.scroll, 1)
        self.active = None
        self.rebuild()

    # shot layers (from the Maya sets / props) and layers made here
    def _shot_layers(self):
        out = {}
        for name, l in (getattr(self.app.scene, "shot_layers", None) or {}).items():
            out[name] = [l]
        for st in self.app.scene.sets:
            for name, l in (st.get("layers") or {}).items():
                if all(x is not l for x in out.setdefault(name, [])):
                    out[name].append(l)
        return out

    def rebuild(self):
        w = QtWidgets.QWidget(); v = QtWidgets.QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        s = self.app.scene
        for i, l in enumerate(s.display_layers):
            v.addWidget(self._row(l["name"], l, ("mine", i)))
        for name, ls in sorted(self._shot_layers().items()):
            v.addWidget(self._row(name, ls[0], ("shot", name), shared=ls))
        if not s.display_layers and not self._shot_layers():
            lab = QtWidgets.QLabel("No display layers. Select controls / characters and press “From selection”.")
            lab.setWordWrap(True); lab.setStyleSheet("color: #9a9a9a; padding: 8px;")
            v.addWidget(lab)
        v.addStretch(1)
        self.scroll.setWidget(w)

    def _row(self, name, l, key, shared=None):
        row = _Row()
        row.setProperty("active", "true" if key == self.active else "false")
        targets = shared or [l]
        vb = _btn("V", "Visible", l.get("visible", True))
        pb = _btn("P", "Visible during playback", l.get("playback", True))
        disp = int(l.get("display", 0))
        tb = QtWidgets.QToolButton(); tb.setObjectName("lyrBtn"); tb.setFocusPolicy(QtCore.Qt.NoFocus)
        tb.setText(["", "T", "R"][disp]); tb.setToolTip("Display: normal / Template / Reference (not selectable)")
        tb.clicked.connect(lambda _=False, t=targets, b=tb: self._cycle_display(t, b))
        vb.toggled.connect(lambda on, t=targets: self._set(t, "visible", on))
        pb.toggled.connect(lambda on, t=targets: self._set(t, "playback", on))
        sw = QtWidgets.QToolButton(); sw.setFixedSize(16, 16); sw.setFocusPolicy(QtCore.Qt.NoFocus)
        col = l.get("color") or [0.45, 0.45, 0.45]
        sw.setStyleSheet("background: rgb(%d,%d,%d); border: 1px solid #222;" % tuple(int(c * 255) for c in col[:3]))
        sw.clicked.connect(lambda _=False, t=targets, b=sw: self._color(t, b))
        for b in (vb, pb, tb, sw):
            row.lay.addWidget(b)
        lab = QtWidgets.QLabel(name + ("" if key[0] == "mine" else "   (shot)"))
        lab.setStyleSheet("color: #e0e0e0; padding-left: 4px;")
        row.lay.addWidget(lab, 1)
        n = len(l.get("members", []))
        cnt = QtWidgets.QLabel(str(n)); cnt.setStyleSheet("color: #888;"); cnt.setToolTip("members")
        row.lay.addWidget(cnt)
        row.clicked.connect(lambda k=key: self._activate(k))
        return row

    def _activate(self, key):
        self.active = key
        self.rebuild()

    def _set(self, targets, k, v):
        for t in targets:
            t[k] = v
        self._apply()

    def _cycle_display(self, targets, b):
        d = (int(targets[0].get("display", 0)) + 1) % 3
        for t in targets:
            t["display"] = d
        b.setText(["", "T", "R"][d])
        self._apply()

    def _color(self, targets, b):
        c = targets[0].get("color") or [0.45, 0.45, 0.45]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*c[:3]), self, "Layer colour")
        if q.isValid():
            for t in targets:
                t["color"] = [q.redF(), q.greenF(), q.blueF()]
            b.setStyleSheet("background: %s; border: 1px solid #222;" % q.name())

    def _apply(self):
        self.app.scene.apply_display_layers(getattr(self.app, "playing", False))
        vp = self.app.viewport
        vp._vis_key = None; vp._vis_base_key = None; vp._cb_data_key = None
        vp._pal_layout = None if hasattr(vp, "_pal_layout") else None
        vp.update()
        self.app.outliner.rebuild()
        self.app.graph.refresh() if hasattr(self.app, "graph") else None

    def _selection_members(self):
        s = self.app.scene
        mem = []
        for ri, name in self.app.selection:
            mem.append(["ctrl", s.rigs[ri].namespace, name])
        for ri, mi in getattr(self.app, "geo_selection", []) or []:
            mem.append(["mesh", s.rigs[ri].namespace, s.rigs[ri].rig.meshes[mi].get("name", "")])
        return mem

    def new_layer(self, members=None):
        s = self.app.scene
        s.checkpoint()
        s.display_layers.append({"name": "layer%d" % (len(s.display_layers) + 1), "visible": True, "playback": True,
                                 "display": 0, "color": None, "members": members or []})
        self.active = ("mine", len(s.display_layers) - 1)
        self.rebuild(); self._apply()

    def from_selection(self):
        mem = self._selection_members()
        if not mem:
            self.app.status.showMessage("Select controls or geometry first (whole characters: Select > Controls of the Selected Characters)", 4000)
            return
        # a whole character selected -> the character itself
        s = self.app.scene
        by = {}
        for m in mem:
            by.setdefault(m[1], []).append(m)
        out = []
        for ns, ms in by.items():
            ri = next(i for i, r in enumerate(s.rigs) if r.namespace == ns)
            if sum(1 for m in ms if m[0] == "ctrl") >= len(s.rigs[ri].rig.controls):
                out.append(["rig", ns])
            else:
                out += ms
        self.new_layer(out)

    def add_selected(self):
        if not self.active or self.active[0] != "mine":
            self.app.status.showMessage("Click one of your display layers first", 3000)
            return
        l = self.app.scene.display_layers[self.active[1]]
        for m in self._selection_members():
            if m not in l["members"]:
                l["members"].append(m)
        self.rebuild(); self._apply()

    def delete_layer(self):
        if not self.active or self.active[0] != "mine":
            return
        self.app.scene.checkpoint()
        del self.app.scene.display_layers[self.active[1]]
        self.active = None
        self.rebuild(); self._apply()


class AnimLayerEditor(QtWidgets.QWidget):
    """Maya animation layers: newest on top, BaseAnimation at the bottom; the active (blue) layer receives keys."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setStyleSheet(ROW_STYLE)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(2, 2, 2, 2); lay.setSpacing(2)
        bar = QtWidgets.QHBoxLayout()
        for txt, tip, fn in (("New", "Create an empty animation layer", self.add),
                             ("▲", "Move the active layer up", lambda: self.move(1)),
                             ("▼", "Move the active layer down", lambda: self.move(-1)),
                             ("Merge", "Merge the active layer into BaseAnimation", lambda: self.merge("union")),
                             ("Bake", "Merge with a key on every frame (exact)", lambda: self.merge("bake")),
                             ("Delete", "Delete the active layer", self.delete)):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); bar.addWidget(b)
        lay.addLayout(bar)
        self.scroll = QtWidgets.QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        lay.addWidget(self.scroll, 1)
        self.rebuild()

    def rebuild(self):
        s = self.app.scene
        w = QtWidgets.QWidget(); v = QtWidgets.QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        for li in range(len(s.layers), 0, -1):          # Maya: top of the list = top of the stack
            v.addWidget(self._row(li, s.layers[li - 1]))
        v.addWidget(self._row(0, {"name": "BaseAnimation"}))
        v.addStretch(1)
        self.scroll.setWidget(w)

    def _row(self, li, l):
        s = self.app.scene
        row = _Row()
        row.setProperty("active", "true" if s.active_layer == li else "false")
        if li > 0:
            mb = _btn("M", "Mute", l.get("mute"), "lyrMute")
            sb = _btn("S", "Solo", l.get("solo"), "lyrSolo")
            lb = _btn("L", "Lock (no keys go to this layer)", l.get("lock"), "lyrLock")
            for b, k in ((mb, "mute"), (sb, "solo"), (lb, "lock")):
                b.toggled.connect(lambda on, i=li, kk=k: self._set(i, kk, on))
                row.lay.addWidget(b)
        name = QtWidgets.QLineEdit(l["name"]); name.setFrame(False)
        name.setStyleSheet("background: transparent; color: #f0f0f0;")
        name.setReadOnly(li == 0)
        name.editingFinished.connect(lambda i=li, f=name: self._rename(i, f.text()))
        row.lay.addWidget(name, 1)
        if li > 0:
            sl = QtWidgets.QSlider(QtCore.Qt.Horizontal); sl.setRange(0, 100); sl.setValue(int(round(l.get("weight", 1.0) * 100)))
            sl.setFixedWidth(80); sl.setToolTip("Weight")
            val = QtWidgets.QLabel("%.2f" % l.get("weight", 1.0)); val.setFixedWidth(30); val.setStyleSheet("color: #ccc;")
            sl.valueChanged.connect(lambda x, i=li, lab=val: (lab.setText("%.2f" % (x / 100.0)), self._set(i, "weight", x / 100.0)))
            row.lay.addWidget(sl); row.lay.addWidget(val)
        row.clicked.connect(lambda i=li: self._activate(i))
        return row

    def _activate(self, li):
        self.app.scene.set_active_layer(li)
        self.app.status.showMessage("Active layer: %s" % ("BaseAnimation" if li == 0 else self.app.scene.layers[li - 1]["name"]), 2000)
        self.rebuild()
        self.app.refresh_panels()

    def _rename(self, li, text):
        if li > 0 and text.strip():
            self.app.scene.layers[li - 1]["name"] = text.strip()

    def _set(self, li, k, v):
        self.app.scene.layers[li - 1][k] = v
        if k != "lock":
            self.app.scene.invalidate()
        self.app.pose_changed(False)

    def add(self):
        self.app.scene.add_layer()
        self.rebuild(); self.app.refresh_panels()

    def delete(self):
        li = self.app.scene.active_layer
        if li > 0:
            self.app.scene.delete_layer(li)
            self.rebuild(); self.app.refresh_panels()

    def move(self, d):
        li = self.app.scene.active_layer
        self.app.scene.move_layer(li, d)
        self.rebuild(); self.app.refresh_panels()

    def merge(self, mode):
        li = self.app.scene.active_layer
        if li > 0:
            self.app.scene.merge_layer(li, mode)
            self.rebuild(); self.app.refresh_panels()
