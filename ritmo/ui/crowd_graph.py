"""Crowd graph editor: the node graph of ritmo.core.crowdgraph, drawn like Maya's Node Editor.

Tab or right click on the canvas: create a node. Drag from an output port (right) to an input port (left): link.
Click a node: its parameters on the right. Delete: removes the selected nodes / link. Middle drag or Alt+drag:
pan; wheel: zoom; F: frame the graph. Cook (or Auto Cook) makes the agents.
"""
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt, DragSpin
from ..core import crowdgraph as cg
from .. import crashlog

NODE_W = 170
HEAD_H = 24
PORT_H = 18
PORT_R = 5


def _node_height(kind, renamed=False):
    t = cg.NODE_TYPES[kind]
    return HEAD_H + PORT_H * max(len(t["inputs"]), len(t["outputs"]), 1) + 6 + (14 if renamed else 0)


def _renamed(data):
    """A node the user renamed shows its type under the ports (Maya Node Editor)."""
    return not data["name"].startswith(cg.NODE_TYPES[data["type"]]["label"].replace(" ", ""))


class NodeItem(QtWidgets.QGraphicsItem):
    def __init__(self, editor, data):
        super().__init__()
        self.editor, self.data = editor, data
        self.setFlags(QtWidgets.QGraphicsItem.ItemIsMovable | QtWidgets.QGraphicsItem.ItemIsSelectable |
                      QtWidgets.QGraphicsItem.ItemSendsGeometryChanges)
        self.setPos(*data["pos"])
        self.h = _node_height(data["type"], _renamed(data))
        self.setZValue(1)

    def boundingRect(self):
        return QtCore.QRectF(-PORT_R - 2, -2, NODE_W + 2 * PORT_R + 4, self.h + 4)

    def port_pos(self, port, out):
        t = cg.NODE_TYPES[self.data["type"]]
        lst = t["outputs"] if out else t["inputs"]
        i = lst.index(port)
        return self.mapToScene(QtCore.QPointF(NODE_W if out else 0, HEAD_H + PORT_H * i + PORT_H / 2))

    def port_at(self, scene_pt):
        """(port, is_output) under a scene point, else None."""
        p = self.mapFromScene(scene_pt)
        t = cg.NODE_TYPES[self.data["type"]]
        for out, lst, x in ((False, t["inputs"], 0), (True, t["outputs"], NODE_W)):
            for i, name in enumerate(lst):
                c = QtCore.QPointF(x, HEAD_H + PORT_H * i + PORT_H / 2)
                if (p - c).manhattanLength() < PORT_R * 2.6:
                    return name, out
        return None

    def paint(self, p, opt, widget=None):
        t = cg.NODE_TYPES[self.data["type"]]
        col = QtGui.QColor(*t["color"])
        sel = self.isSelected()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        body = QtCore.QRectF(0, 0, NODE_W, self.h)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 200, 80) if sel else QtGui.QColor(25, 25, 25), 2 if sel else 1))
        p.setBrush(QtGui.QColor(58, 58, 58))
        p.drawRoundedRect(body, 5, 5)
        head = QtCore.QRectF(0, 0, NODE_W, HEAD_H)
        path = QtGui.QPainterPath(); path.addRoundedRect(head, 5, 5)
        p.fillPath(path, col)
        p.setPen(QtGui.QColor(240, 240, 240))
        f = p.font(); f.setBold(True); p.setFont(f)
        p.drawText(head.adjusted(8, 0, -4, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, self.data["name"])
        f.setBold(False); p.setFont(f)
        p.setPen(QtGui.QColor(200, 200, 200))
        for out, lst in ((False, t["inputs"]), (True, t["outputs"])):
            for i, name in enumerate(lst):
                y = HEAD_H + PORT_H * i + PORT_H / 2
                x = NODE_W if out else 0
                p.setBrush(QtGui.QColor(*_PORT_COL.get(name, (180, 180, 180))))
                p.setPen(QtGui.QColor(20, 20, 20))
                p.drawEllipse(QtCore.QPointF(x, y), PORT_R, PORT_R)
                p.setPen(QtGui.QColor(205, 205, 205))
                r = QtCore.QRectF(10, y - 8, NODE_W - 20, 16)
                p.drawText(r, (QtCore.Qt.AlignRight if out else QtCore.Qt.AlignLeft) | QtCore.Qt.AlignVCenter, name)
        sub = cg.NODE_TYPES[self.data["type"]]["label"]
        if _renamed(self.data):
            p.setPen(QtGui.QColor(150, 150, 150))
            p.drawText(QtCore.QRectF(8, self.h - 16, NODE_W - 16, 14), QtCore.Qt.AlignRight, sub)

    def itemChange(self, change, value):
        if change == QtWidgets.QGraphicsItem.ItemPositionHasChanged:
            self.data["pos"] = [float(self.pos().x()), float(self.pos().y())]
            self.editor.update_links()
        return super().itemChange(change, value)


_PORT_COL = {"variant": (100, 160, 230), "variants": (100, 160, 230), "clip": (230, 170, 80),
             "clips": (230, 170, 80), "points": (110, 200, 120), "agents": (230, 110, 110)}


class LinkItem(QtWidgets.QGraphicsPathItem):
    def __init__(self, link):
        super().__init__()
        self.link = link
        self.setFlags(QtWidgets.QGraphicsItem.ItemIsSelectable)
        self.setZValue(0)

    def set_ends(self, a, b, color):
        path = QtGui.QPainterPath(a)
        dx = max(abs(b.x() - a.x()) * 0.5, 40)
        path.cubicTo(a + QtCore.QPointF(dx, 0), b - QtCore.QPointF(dx, 0), b)
        self.setPath(path)
        self._col = QtGui.QColor(*color)
        self.setPen(QtGui.QPen(self._col, 2))

    def paint(self, p, opt, widget=None):
        self.setPen(QtGui.QPen(QtGui.QColor(255, 200, 80) if self.isSelected() else self._col, 3 if self.isSelected() else 2))
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        super().paint(p, opt, widget)

    def shape(self):
        s = QtGui.QPainterPathStroker(); s.setWidth(10)
        return s.createStroke(self.path())


class GraphView(QtWidgets.QGraphicsView):
    def __init__(self, editor):
        super().__init__(editor.gscene)
        self.editor = editor
        self.setRenderHint(QtGui.QPainter.Antialiasing)
        self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QtGui.QColor(42, 42, 42))
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self._pan = None
        self._drag = None          # (node item, port, is_output, temp path item)

    def drawBackground(self, p, rect):
        super().drawBackground(p, rect)
        p.setPen(QtGui.QPen(QtGui.QColor(50, 50, 50), 1))
        s = 20
        x0 = int(rect.left()) - int(rect.left()) % s
        y0 = int(rect.top()) - int(rect.top()) % s
        lines = [QtCore.QLineF(x, rect.top(), x, rect.bottom()) for x in range(x0, int(rect.right()) + s, s)]
        lines += [QtCore.QLineF(rect.left(), y, rect.right(), y) for y in range(y0, int(rect.bottom()) + s, s)]
        p.drawLines(lines)

    def _node_at(self, pos):
        for it in self.items(pos):
            if isinstance(it, NodeItem):
                return it
        return None

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.MiddleButton or (e.button() == QtCore.Qt.LeftButton and e.modifiers() & QtCore.Qt.AltModifier):
            self._pan = e.position().toPoint()
            self.setCursor(QtCore.Qt.ClosedHandCursor)
            return
        if e.button() == QtCore.Qt.RightButton:
            it = self._node_at(e.position().toPoint())
            if it is None:
                self.editor.create_menu(self.mapToScene(e.position().toPoint()), e.globalPosition().toPoint())
            else:
                self.editor.node_menu(it, e.globalPosition().toPoint())
            return
        if e.button() == QtCore.Qt.LeftButton:
            it = self._node_at(e.position().toPoint())
            if it is not None:
                hit = it.port_at(self.mapToScene(e.position().toPoint()))
                if hit is not None:
                    tmp = QtWidgets.QGraphicsPathItem()
                    tmp.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 2, QtCore.Qt.DashLine))
                    self.editor.gscene.addItem(tmp)
                    self._drag = (it, hit[0], hit[1], tmp)
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position().toPoint() - self._pan
            self._pan = e.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        if self._drag is not None:
            it, port, out, tmp = self._drag
            a = it.port_pos(port, out)
            b = self.mapToScene(e.position().toPoint())
            if not out:
                a, b = b, a
            path = QtGui.QPainterPath(a)
            dx = max(abs(b.x() - a.x()) * 0.5, 40)
            path.cubicTo(a + QtCore.QPointF(dx, 0), b - QtCore.QPointF(dx, 0), b)
            tmp.setPath(path)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.setCursor(QtCore.Qt.ArrowCursor)
            return
        if self._drag is not None:
            it, port, out, tmp = self._drag
            self._drag = None
            self.editor.gscene.removeItem(tmp)
            other = self._node_at(e.position().toPoint())
            if other is not None and other is not it:
                hit = other.port_at(self.mapToScene(e.position().toPoint()))
                if hit is not None and hit[1] != out:
                    if out:
                        self.editor.link(it.data["id"], port, other.data["id"], hit[0])
                    else:
                        self.editor.link(other.data["id"], hit[0], it.data["id"], port)
            return
        super().mouseReleaseEvent(e)

    def wheelEvent(self, e):
        k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(k, k)

    def keyPressEvent(self, e):
        if e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.editor.delete_selected()
            return
        if e.key() == QtCore.Qt.Key_F:
            self.editor.frame_all()
            return
        if e.key() == QtCore.Qt.Key_Tab:
            pos = self.mapFromGlobal(QtGui.QCursor.pos())
            self.editor.create_menu(self.mapToScene(pos), QtGui.QCursor.pos())
            return
        super().keyPressEvent(e)

    def focusNextPrevChild(self, nxt):
        return False                    # Tab creates nodes (Maya Node Editor), it does not move the focus


class CrowdGraphEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.gscene = QtWidgets.QGraphicsScene(self)
        self.gscene.setSceneRect(-5000, -5000, 10000, 10000)
        self.gscene.selectionChanged.connect(self._sel_changed)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(2)
        bar = QtWidgets.QHBoxLayout(); bar.setContentsMargins(4, 4, 4, 0)
        for txt, fn, tip in (("New from Scene", self.new_default, "A starting graph: the scene's characters as variants, a clip, a scatter"),
                             ("Create Node ▾", lambda: self.create_menu(self.view.mapToScene(self.view.viewport().rect().center()),
                                                                        QtGui.QCursor.pos()), "Or Tab / right click on the canvas"),
                             ("Frame (F)", self.frame_all, "Frame the whole graph")):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); bar.addWidget(b)
        bar.addStretch(1)
        self.auto = QtWidgets.QCheckBox("Auto Cook"); self.auto.setToolTip("Cook after every change of the graph")
        bar.addWidget(self.auto)
        self.cook_b = QtWidgets.QPushButton("Cook"); self.cook_b.setToolTip("Make the agents from the graph")
        self.cook_b.setStyleSheet("QPushButton { background: #5285a6; color: white; padding: 3px 14px; }")
        self.cook_b.clicked.connect(self.cook)
        bar.addWidget(self.cook_b)
        lay.addLayout(bar)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.view = GraphView(self)
        split.addWidget(self.view)
        self.params = QtWidgets.QWidget()
        self.form = QtWidgets.QFormLayout(self.params)
        self.form.setContentsMargins(6, 6, 6, 6)
        sc = QtWidgets.QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(self.params)
        sc.setMinimumWidth(230)
        split.addWidget(sc)
        split.setSizes([600, 260])
        lay.addWidget(split, 1)
        self.status = QtWidgets.QLabel("Tab or right click: create a node · drag between ports: link · Delete: remove")
        self.status.setStyleSheet("color: #9a9a9a; padding: 2px 6px;")
        lay.addWidget(self.status)
        self.items = {}
        self.link_items = []
        self.rebuild()

    # ------------------------------------------------------------------ model
    def g(self):
        return cg.graph(self.app.scene)

    def rebuild(self):
        self.gscene.blockSignals(True)
        self.gscene.clear()
        self.gscene.blockSignals(False)
        self.items = {}
        self.link_items = []
        for n in self.g()["nodes"]:
            it = NodeItem(self, n)
            self.gscene.addItem(it)
            self.items[n["id"]] = it
        self.update_links()
        self._show_params(None)

    def update_links(self):
        for li in self.link_items:
            self.gscene.removeItem(li)
        self.link_items = []
        for l in self.g()["links"]:
            a, b = self.items.get(l[0]), self.items.get(l[2])
            if a is None or b is None:
                continue
            li = LinkItem(l)
            li.set_ends(a.port_pos(l[1], True), b.port_pos(l[3], False), _PORT_COL.get(l[1], (180, 180, 180)))
            self.gscene.addItem(li)
            self.link_items.append(li)

    def changed(self):
        if self.auto.isChecked():
            self.cook()

    def _checkpoint(self):
        try:
            self.app.scene.checkpoint()
        except Exception:
            crashlog.warn("crowd graph: undo step not recorded")

    # ------------------------------------------------------------------ editing
    def create_menu(self, scene_pos, global_pos):
        m = QtWidgets.QMenu(self)
        groups = (("Inputs", ("variant", "clip")), ("Points", ("scatter", "objects", "merge", "orient", "jitter")),
                  ("Agents", ("populate", "output")))
        for title, kinds in groups:
            m.addSection(title)
            for k in kinds:
                m.addAction(cg.NODE_TYPES[k]["label"], lambda k=k: self.add(k, scene_pos))
        m.exec(global_pos)

    def node_menu(self, it, global_pos):
        m = QtWidgets.QMenu(self)
        m.addAction("Rename…", lambda: self.rename(it))
        m.addAction("Delete", lambda: (it.setSelected(True), self.delete_selected()))
        m.exec(global_pos)

    def add(self, kind, scene_pos):
        self._checkpoint()
        extra = {}
        if kind in ("variant", "clip"):
            chars = [inst for inst in self.app.scene.rigs if cg._is_character(inst)]
            sel = sorted({ri for ri, _n in getattr(self.app, "selection", [])})
            pick = self.app.scene.rigs[sel[0]] if sel else (chars[0] if chars else None)
            if pick is not None:
                extra["character"] = pick.namespace
            if kind == "clip":
                extra.update(start=int(self.app.scene.start), end=int(self.app.scene.end))
        nid = cg.add_node(self.g(), kind, (scene_pos.x(), scene_pos.y()), **extra)
        self.rebuild()
        self.items[nid].setSelected(True)
        self.changed()
        return nid

    def link(self, src, sp, dst, dp):
        try:
            self._checkpoint()
            cg.connect(self.g(), src, sp, dst, dp)
        except ValueError as e:
            self.status.setText("Cannot link: %s" % e)
            return
        self.update_links()
        self.changed()

    def delete_selected(self):
        sel = self.gscene.selectedItems()
        if not sel:
            return
        self._checkpoint()
        for it in sel:
            if isinstance(it, NodeItem):
                cg.delete_node(self.g(), it.data["id"])
            elif isinstance(it, LinkItem):
                cg.disconnect(self.g(), it.link)
        self.rebuild()
        self.changed()

    def rename(self, it):
        txt, ok = QtWidgets.QInputDialog.getText(self, "Rename node", "Name", text=it.data["name"])
        if ok and txt.strip():
            it.data["name"] = txt.strip()
            self.rebuild()

    def new_default(self):
        self._checkpoint()
        cg.default_graph(self.app.scene)
        self.rebuild()
        QtCore.QTimer.singleShot(0, self.frame_all)
        self.status.setText("Starting graph made: adjust the nodes, then Cook.")

    def frame_all(self):
        r = self.gscene.itemsBoundingRect()
        if r.isEmpty():
            return
        self.view.fitInView(r.adjusted(-40, -40, 40, 40), QtCore.Qt.KeepAspectRatio)
        t = self.view.transform()
        if t.m11() > 1.2:                       # never zoom in past 120 % on a small graph
            self.view.resetTransform(); self.view.scale(1.2, 1.2); self.view.centerOn(r.center())

    def cook(self):
        s = self.app.scene
        self._checkpoint()
        try:
            ids, report = cg.cook(s, getattr(self.app, "viewport", None))
        except Exception as e:
            self.status.setText("Cook failed: %s" % e)
            return []
        panel = getattr(self.app, "crowd_panel", None)
        if panel is not None:
            panel.ensure_baked()
            panel.refresh()
        self.app.crowd_sel = []
        self.app.viewport.update()
        self.status.setText("Cooked: " + " · ".join(report))
        return ids

    # ------------------------------------------------------------------ parameters
    def _sel_changed(self):
        sel = [it for it in self.gscene.selectedItems() if isinstance(it, NodeItem)]
        self._show_params(sel[0] if len(sel) == 1 else None)

    def _show_params(self, it):
        while self.form.rowCount():
            self.form.removeRow(0)
        if it is None:
            lab = QtWidgets.QLabel("Select a node to edit it.")
            lab.setStyleSheet("color: #9a9a9a;")
            self.form.addRow(lab)
            return
        n = it.data
        head = QtWidgets.QLabel("%s  (%s)" % (n["name"], cg.NODE_TYPES[n["type"]]["label"]))
        head.setStyleSheet("font-weight: bold; color: #e0e0e0;")
        self.form.addRow(head)
        for key, typ, _dv in cg.NODE_TYPES[n["type"]]["params"]:
            self.form.addRow(key.replace("_", " ").capitalize(), self._field(n, key, typ, it))

    def _field(self, n, key, typ, it):
        p = n["params"]
        v = p.get(key)

        def setv(val):
            p[key] = val
            it.update()
            self.changed()
        if typ == "float":
            w = DragSpin(); w.setRange(-1e7, 1e7); w.setDecimals(3); w.setValue(float(v or 0.0))
            w.setKeyboardTracking(False)
            w.valueChanged.connect(lambda x: setv(float(x)))
        elif typ == "int":
            w = DragInt(); w.setRange(-1000000, 1000000); w.setValue(int(v or 0))
            w.setKeyboardTracking(False)
            w.valueChanged.connect(lambda x: setv(int(x)))
        elif typ == "bool":
            w = QtWidgets.QCheckBox(); w.setChecked(bool(v)); w.toggled.connect(lambda x: setv(bool(x)))
        elif typ.startswith("choice:"):
            w = QtWidgets.QComboBox(); w.addItems(typ[7:].split(","))
            w.setCurrentText(str(v)); w.currentTextChanged.connect(lambda x: setv(str(x)))
        elif typ == "character":
            w = QtWidgets.QComboBox(); w.addItem("")
            w.addItems([inst.namespace for inst in self.app.scene.rigs if cg._is_character(inst)])
            w.setCurrentText(str(v or "")); w.currentTextChanged.connect(lambda x: setv(str(x)))
        elif typ == "file":
            w = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
            le = QtWidgets.QLineEdit(str(v or "")); le.setPlaceholderText("(or a character above)")
            le.editingFinished.connect(lambda: setv(le.text().strip()))
            b = QtWidgets.QPushButton("…"); b.setFixedWidth(26)

            def browse():
                path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Variant rig", "", "toolanim rigs (*.rrig.json)")
                if path:
                    le.setText(path); setv(path)
            b.clicked.connect(browse)
            h.addWidget(le, 1); h.addWidget(b)
        else:
            w = QtWidgets.QLineEdit(str(v or "")); w.editingFinished.connect(lambda: setv(w.text()))
        return w
