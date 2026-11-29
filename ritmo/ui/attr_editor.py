"""Attribute Editor (Maya): every attribute of the selected control, its shape's drawing-override colour and
the materials of its character (colour, texture, weight). Tabbed with the Channel Box like in Maya."""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from .panels import display_value, internal_value

ORDER_NAMES = ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"]


class Section(QtWidgets.QWidget):
    """Maya frameLayout: a title bar with an arrow that folds its content."""

    def __init__(self, title, expanded=True):
        super().__init__()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 2)
        lay.setSpacing(0)
        self.head = QtWidgets.QToolButton()
        self.head.setText(title)
        self.head.setCheckable(True)
        self.head.setChecked(expanded)
        self.head.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.head.setArrowType(QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow)
        self.head.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.head.setObjectName("aeSection")
        self.body = QtWidgets.QWidget()
        self.form = QtWidgets.QGridLayout(self.body)
        self.form.setContentsMargins(8, 4, 6, 4)
        self.form.setHorizontalSpacing(6)
        self.form.setVerticalSpacing(3)
        self.form.setColumnStretch(1, 1)
        self.body.setVisible(expanded)
        self.head.toggled.connect(self._fold)
        lay.addWidget(self.head)
        lay.addWidget(self.body)
        self.row = 0

    def _fold(self, on):
        self.body.setVisible(on)
        self.head.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)

    def add(self, label, widget):
        lab = QtWidgets.QLabel(label)
        lab.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.form.addWidget(lab, self.row, 0)
        self.form.addWidget(widget, self.row, 1)
        self.row += 1
        return widget


def _swatch(color):
    b = QtWidgets.QPushButton()
    b.setFixedSize(56, 18)
    _paint_swatch(b, color)
    return b


def _paint_swatch(b, color):
    c = [max(0, min(255, int(round(x * 255)))) for x in (color or [0.5, 0.5, 0.5])[:3]]
    b.setStyleSheet("background: rgb(%d,%d,%d); border: 1px solid #222;" % tuple(c))


class AttributeEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        top = QtWidgets.QHBoxLayout()
        self.kind = QtWidgets.QLabel("")
        self.kind.setStyleSheet("color: #9a9a9a;")
        self.name = QtWidgets.QLineEdit(); self.name.setReadOnly(True)
        top.addWidget(QtWidgets.QLabel("transform:"))
        top.addWidget(self.name, 1)
        lay.addLayout(top)
        self.tabs = QtWidgets.QTabBar()
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)              # tabs never widen the dock (Maya's AE scrolls them)
        self.tabs.setElideMode(QtCore.Qt.ElideRight)
        self.tabs.setExpanding(False)
        self.tabs.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        lay.addWidget(self.tabs)
        self.scroll = QtWidgets.QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        lay.addWidget(self.scroll, 1)
        self.fields = {}            # cid -> (widget, kind)
        self._key = None
        self._updating = False
        self.tabs.currentChanged.connect(lambda _i: self.rebuild(force=True))

    # ------------------------------------------------------------------ build
    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_dirty", False):
            self._dirty = False
            self.refresh()

    def refresh(self, force=False):
        if not self.isVisible():                 # behind another tab: catch up when shown
            self._dirty = True
            return
        sel = self.app.selection
        geo = list(getattr(self.app, "geo_selection", []) or [])
        ins = getattr(self.app, "_inspected", None)
        if ins is not None and ins[0] < len(self.app.scene.rigs):
            key = ("node",) + tuple(ins)
        else:
            key = ("geo", tuple(geo[-1])) if geo and getattr(self.app, "_last_sel_kind", "") == "geo" else \
                (tuple(sel[-1]) if sel else None)
        if force or key != self._key:
            self._key = key
            self.rebuild(force=True)
        else:
            self.refresh_values()

    def rebuild(self, force=False):
        self._updating = True
        self.fields = {}
        sel = self.app.selection
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        if isinstance(self._key, tuple) and self._key and self._key[0] == "node":
            ri, nm = self._key[1], self._key[2]
            self.name.setText(nm)
            while self.tabs.count():
                self.tabs.removeTab(0)
            self._node_view(lay, ri, nm)
            lay.addStretch(1)
            self.scroll.setWidget(w)
            self._updating = False
            return
        if isinstance(self._key, tuple) and self._key and self._key[0] == "geo":
            self._geometry_view(lay, *self._key[1])
            lay.addStretch(1)
            self.scroll.setWidget(w)
            self._updating = False
            return
        if not sel:
            self.name.setText("")
            while self.tabs.count():
                self.tabs.removeTab(0)
            lab = QtWidgets.QLabel("Select a control to see its attributes.")
            lab.setStyleSheet("color: #9a9a9a; padding: 10px;")
            lay.addWidget(lab)
            lay.addStretch(1)
            self.scroll.setWidget(w)
            self._updating = False
            return
        ri, name = sel[-1]
        inst = self.app.scene.rigs[ri]
        node = inst.rig.nodes[name]
        self.name.setText(name)
        names = [name, name + "Shape", "materials", "all attributes"]
        self.tabs.blockSignals(True)
        if [self.tabs.tabText(i) for i in range(self.tabs.count())] != names:
            cur = self.tabs.currentIndex()
            while self.tabs.count():
                self.tabs.removeTab(0)
            for n in names:
                self.tabs.addTab(n)
            self.tabs.setCurrentIndex(max(0, min(cur, 3)))
        self.tabs.blockSignals(False)
        tab = self.tabs.currentIndex()
        if tab == 0:
            self._transform_tab(lay, ri, inst, node)
        elif tab == 1:
            self._shape_tab(lay, ri, inst, node)
        elif tab == 2:
            self._materials_tab(lay, ri, inst)
        else:
            self._node_view(lay, ri, name)
        lay.addStretch(1)
        self.scroll.setWidget(w)
        self._updating = False
        self.refresh_values()

    def _node_view(self, lay, ri, name):
        """Every attribute of a rig node (live values of compiled plugs, authored values) and its connections;
        connected plugs jump to their source node."""
        from .node_editor import node_attributes, graph_data
        inst = self.app.scene.rigs[ri]
        g = graph_data(inst)
        typ = g["nodes"].get(name, "?")
        head = QtWidgets.QLabel("%s  —  %s   (%s)" % (name, typ, inst.namespace))
        head.setStyleSheet("color: #dcdcdc; font-weight: bold; padding: 4px;")
        lay.addWidget(head)
        b = QtWidgets.QPushButton("Show in Node Editor")
        b.clicked.connect(lambda: (self.app.toggle_dock("Node Editor", True),
                                   setattr(self.app.node_editor, "ri", ri), self.app.node_editor.show_node(name)))
        lay.addWidget(b)
        rows = node_attributes(inst, name)
        sec = Section("Attributes (%d)" % len(rows))
        for attr, val, src in rows:
            row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
            v = QtWidgets.QLineEdit(val); v.setReadOnly(True)
            h.addWidget(v, 1)
            if src:
                sb = QtWidgets.QToolButton(); sb.setText("← " + src); sb.setToolTip("connected from %s (click: go there)" % src)
                sb.setStyleSheet("color: #e8c070;")
                sb.clicked.connect(lambda _=False, n=src.split(".")[0]: self.app.inspect_node(ri, n))
                h.addWidget(sb)
            sec.add(attr, row)
        lay.addWidget(sec)
        outs = g["outs"].get(name, [])
        if outs:
            sec2 = Section("Outgoing connections (%d)" % len(outs), expanded=len(outs) < 40)
            for dn, dp, sp in outs[:400]:
                bt = QtWidgets.QToolButton(); bt.setText("→ %s.%s" % (dn, dp))
                bt.clicked.connect(lambda _=False, n=dn: self.app.inspect_node(ri, n))
                sec2.add(sp, bt)
            lay.addWidget(sec2)

    def _chan(self, inst, cid):
        return inst.rig.channels.get(cid)

    def _field(self, ri, cid, ch):
        if ch.kind == "bool":
            f = QtWidgets.QCheckBox()
            f.toggled.connect(lambda v, r=ri, c=cid: self._set(r, c, 1.0 if v else 0.0))
        elif ch.kind == "enum" and ch.enum:
            f = QtWidgets.QComboBox(); f.addItems(list(ch.enum))
            f.currentIndexChanged.connect(lambda i, r=ri, c=cid: self._set(r, c, float(i)))
        else:
            f = QtWidgets.QDoubleSpinBox()
            f.setDecimals(3); f.setRange(-1e7, 1e7); f.setKeyboardTracking(False)
            f.setObjectName("noArrows")
            f.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            # share the row width (the size hint of a wide range would push the panel sideways)
            f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            f.setMinimumWidth(44)
            if ch.minv is not None:
                f.setMinimum(display_value(ch, ch.minv))
            if ch.maxv is not None:
                f.setMaximum(display_value(ch, ch.maxv))
            f.valueChanged.connect(lambda v, r=ri, c=cid, h=ch: self._set(r, c, internal_value(h, v)))
        self.fields[(ri, cid)] = (f, ch)
        return f

    def _transform_tab(self, lay, ri, inst, node):
        name = node.name
        sec = Section("Transform Attributes")
        for label, attr in (("Translate", "translate"), ("Rotate", "rotate"), ("Scale", "scale")):
            row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(3)
            any_ = False
            for ax in "XYZ":
                cid = "%s.%s%s" % (name, attr, ax)
                ch = self._chan(inst, cid)
                if ch is None:
                    f = QtWidgets.QLineEdit("locked"); f.setEnabled(False)
                    f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed); f.setMinimumWidth(44)
                else:
                    f = self._field(ri, cid, ch); any_ = True
                h.addWidget(f)
            if any_:
                sec.add(label, row)
        ro = QtWidgets.QComboBox(); ro.addItems(ORDER_NAMES)
        ro.setCurrentIndex(int(node.values.get("rotateOrder", 0) or 0))
        ro.setToolTip("Changing it converts the rotation keys so the pose stays the same (Animation > Rotate order switch)")
        ro.currentIndexChanged.connect(lambda i, r=ri, n=name: self._rotate_order(r, n, i))
        sec.add("Rotate Order", ro)
        lay.addWidget(sec)
        extra = [(cid, ch) for cid, ch in inst.rig.channels.items()
                 if cid.startswith(name + ".") and not any(cid.endswith("." + a + x) for a in ("translate", "rotate", "scale") for x in "XYZ")]
        if extra:
            sec = Section("Extra Attributes")
            for cid, ch in extra:
                sec.add(ch.nice, self._field(ri, cid, ch))
            lay.addWidget(sec)
        lim = [(cid, ch) for cid, ch in inst.rig.channels.items() if cid.startswith(name + ".") and (ch.minv is not None or ch.maxv is not None)]
        sec = Section("Limit Information", expanded=False)
        if not lim:
            sec.add("", QtWidgets.QLabel("no limits"))
        for cid, ch in lim:
            txt = "%s  …  %s" % ("%.3f" % display_value(ch, ch.minv) if ch.minv is not None else "-",
                                 "%.3f" % display_value(ch, ch.maxv) if ch.maxv is not None else "-")
            sec.add(ch.nice, QtWidgets.QLabel(txt))
        lay.addWidget(sec)
        sec = Section("Node", expanded=False)
        sec.add("Type", QtWidgets.QLabel(node.type))
        sec.add("Parent", QtWidgets.QLabel(node.parent.name if node.parent is not None else "(world)"))
        sec.add("Rig", QtWidgets.QLabel(inst.namespace))
        lay.addWidget(sec)

    def _shape_tab(self, lay, ri, inst, node):
        sec = Section("Object Display: Drawing Overrides")
        shapes = [s for s in node.shapes if s.get("points")]
        if not shapes:
            sec.add("", QtWidgets.QLabel("this control has no curve shape"))
        for k, shp in enumerate(shapes):
            b = _swatch(shp.get("color"))
            b.clicked.connect(lambda _=False, s=shp, bb=b, n=node.name, r=ri: self._pick_curve_color(r, n, s, bb))
            sec.add("Color" if len(shapes) == 1 else "Color %d" % (k + 1), b)
        lay.addWidget(sec)
        sec = Section("Shape", expanded=False)
        for k, shp in enumerate(shapes):
            sec.add("CVs" if len(shapes) == 1 else "CVs %d" % (k + 1), QtWidgets.QLabel(str(len(shp.get("points") or []))))
        lay.addWidget(sec)

    def _geometry_view(self, lay, ri, mi):
        """A rig mesh (Maya: the shape's Attribute Editor): name, vertex count, visibility, its materials."""
        inst = self.app.scene.rigs[ri]
        m = inst.rig.meshes[mi]
        self.name.setText(m.get("name", "mesh"))
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.tabs.addTab(m.get("name", "mesh"))
        self.tabs.blockSignals(False)
        sec = Section("Mesh")
        sec.add("Rig", QtWidgets.QLabel(inst.namespace))
        sec.add("Vertices", QtWidgets.QLabel(str(m.get("n", 0))))
        tris = m.get("tris")
        import numpy as _np
        ta = _np.asarray(tris) if tris is not None else _np.zeros(0)
        sec.add("Triangles", QtWidgets.QLabel(str(ta.size // 3)))
        vis = QtWidgets.QCheckBox(); vis.setChecked(m.get("visible", True) is not False)

        def set_vis(v, mm=m):
            mm["visible"] = bool(v)
            self.app.viewport._vis_key = None; self.app.viewport._vis_base_key = None
            self.app.viewport.update()
        vis.toggled.connect(set_vis)
        sec.add("Visibility", vis)
        lay.addWidget(sec)
        sh = m.get("shading") or (m.get("src") or {}).get("shading")
        mats = (sh or {}).get("materials", []) if isinstance(sh, dict) else []
        sec = Section("Materials")
        if not mats:
            sec.add("", QtWidgets.QLabel("no material information"))
        for md in mats:
            b = _swatch(md.get("color"))
            b.clicked.connect(lambda _=False, r=ri, n=md.get("name", "material"), bb=b: self._pick_mat_color(r, n, bb))
            sec.add(md.get("name", "material"), b)
        lay.addWidget(sec)

    def _materials(self, inst):
        """name -> (material dicts sharing that name across the character's meshes, mesh names)."""
        out = {}
        for m in inst.rig.meshes:
            sh = m.get("shading") or (m.get("src") or {}).get("shading")
            for md in (sh or {}).get("materials", []) if isinstance(sh, dict) else []:
                e = out.setdefault(md.get("name", "material"), ([], []))
                e[0].append(md)
                e[1].append(m.get("name", ""))
        return out

    def _materials_tab(self, lay, ri, inst):
        mats = self._materials(inst)
        if not mats:
            lab = QtWidgets.QLabel("This character has no material information (re-open the Maya scene to export it).")
            lab.setWordWrap(True); lab.setStyleSheet("color: #9a9a9a; padding: 8px;")
            lay.addWidget(lab)
            return
        for mname in sorted(mats):
            mds, meshes = mats[mname]
            md = mds[0]
            sec = Section(mname, expanded=len(mats) <= 6)
            b = _swatch(md.get("color"))
            b.clicked.connect(lambda _=False, r=ri, n=mname, bb=b: self._pick_mat_color(r, n, bb))
            sec.add("Color", b)
            row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
            t = QtWidgets.QLineEdit(md.get("texture") or ""); t.setPlaceholderText("(no texture)")
            t.editingFinished.connect(lambda r=ri, n=mname, tt=t: self._set_mat(r, n, "texture", tt.text().strip() or None))
            br = QtWidgets.QPushButton("…"); br.setFixedWidth(26)
            br.clicked.connect(lambda _=False, r=ri, n=mname, tt=t: self._browse_tex(r, n, tt))
            h.addWidget(t, 1); h.addWidget(br)
            sec.add("Texture", row)
            wsp = QtWidgets.QDoubleSpinBox(); wsp.setRange(0, 4); wsp.setDecimals(3); wsp.setSingleStep(0.05)
            wsp.setValue(float(md.get("weight", 1.0) or 1.0)); wsp.setKeyboardTracking(False)
            wsp.valueChanged.connect(lambda v, r=ri, n=mname: self._set_mat(r, n, "weight", float(v)))
            sec.add("Diffuse weight", wsp)
            lab = QtWidgets.QLabel(", ".join(sorted(set(meshes)))[:200]); lab.setWordWrap(True)
            lab.setStyleSheet("color: #9a9a9a;")
            sec.add("Meshes", lab)
            lay.addWidget(sec)

    # ------------------------------------------------------------------ values
    def refresh_values(self):
        if not self.fields:
            return
        self._updating = True
        s = self.app.scene
        from .theme import KEYED_ON, KEYED, CHANGED
        for (ri, cid), (f, ch) in self.fields.items():
            if ri >= len(s.rigs):
                continue
            v = s.current_value(ri, cid)
            f.blockSignals(True)
            if isinstance(f, QtWidgets.QCheckBox):
                f.setChecked(v > 0.5)
            elif isinstance(f, QtWidgets.QComboBox):
                f.setCurrentIndex(int(round(v)))
            else:
                f.setValue(display_value(ch, v))
                c = s.rigs[ri].curves.get(cid)
                if (ri, cid) in s.pending:
                    col = CHANGED
                elif c and c.key_at(s.frame):
                    col = KEYED_ON
                elif c and c.keys:
                    col = KEYED
                else:
                    col = None
                css = "" if col is None else "background: rgb(%d,%d,%d); color: #141414;" % col
                if f.styleSheet() != css:
                    f.setStyleSheet(css)
            f.blockSignals(False)
        self._updating = False

    def _set(self, ri, cid, v):
        if self._updating:
            return
        s = self.app.scene
        s.checkpoint()
        s.set_value(ri, cid, v, autokey=self.app.autokey)
        self.app.pose_changed(True)

    def _rotate_order(self, ri, name, ro):
        if self._updating:
            return
        from ..core import tools
        self.app.scene.checkpoint()
        tools.rotate_order_switch(self.app.scene, ri, name, ro)
        self.app.pose_changed(True)

    # ------------------------------------------------------------------ colours / materials
    def _pick_curve_color(self, ri, name, shp, b):
        c = shp.get("color") or [0.0, 0.016, 0.376]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*c[:3]), self, "Control colour")
        if not q.isValid():
            return
        col = [q.redF(), q.greenF(), q.blueF()]
        inst = self.app.scene.rigs[ri]
        inst.look.setdefault("curves", {})[name] = col
        inst.apply_look()
        _paint_swatch(b, col)
        self.app.viewport.rebuild()
        self.app.viewport.update()

    def _pick_mat_color(self, ri, mname, b):
        inst = self.app.scene.rigs[ri]
        md = self._materials(inst)[mname][0][0]
        c = md.get("color") or [0.5, 0.5, 0.5]
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*[min(1.0, max(0.0, x)) for x in c[:3]]), self, mname)
        if not q.isValid():
            return
        self._set_mat(ri, mname, "color", [q.redF(), q.greenF(), q.blueF()])
        _paint_swatch(b, [q.redF(), q.greenF(), q.blueF()])

    def _browse_tex(self, ri, mname, field):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Texture", os.path.dirname(field.text() or ""),
                                                     "Images (*.png *.jpg *.jpeg *.tif *.tiff *.tga *.exr *.bmp)")
        if p:
            field.setText(p)
            self._set_mat(ri, mname, "texture", p)

    def _set_mat(self, ri, mname, key, value):
        if self._updating:
            return
        inst = self.app.scene.rigs[ri]
        inst.look.setdefault("materials", {}).setdefault(mname, {})[key] = value
        inst.apply_look()
        for g in self.app.viewport.mesh_gpu:          # draw lists are rebuilt with the new material
            g.pop("_dl", None)
        self.app.viewport.update()
