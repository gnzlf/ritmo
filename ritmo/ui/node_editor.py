"""Maya-like Node Editor: the dependency graph of a character around the selected node.

Shows the node, its input and / or output connections (as deep as asked), one box per node coloured by type with
the connected plugs, curves from output plug to input plug. Click a node: the Attribute Editor shows all of its
attributes (live values) and connections; double click: graph around that node. Middle drag / Alt+drag pans,
the wheel zooms, F frames. The graph of a referenced Maya rig is read-only (its nodes are compiled), like a
referenced file in Maya.
"""
import math

from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt
TYPE_COLORS = {
    "transform": (70, 110, 160), "joint": (150, 120, 60), "control": (60, 140, 90), "mesh": (120, 120, 120),
    "nurbsCurve": (110, 90, 140), "skinCluster": (160, 80, 80), "blendShape": (160, 90, 120),
    "multiplyDivide": (80, 120, 120), "plusMinusAverage": (80, 120, 120), "multMatrix": (90, 100, 140),
    "decomposeMatrix": (90, 100, 140), "animCurveU": (140, 110, 70), "unitConversion": (90, 90, 90),
    "parentConstraint": (150, 70, 140), "pointConstraint": (150, 70, 140), "orientConstraint": (150, 70, 140),
}
NODE_W = 190
ROW_H = 16
HEAD_H = 34


def graph_data(inst):
    """{nodes: {name: type}, ins: {node: [(src, src_plug, dst_plug)]}, outs: {node: [(dst, dst_plug, src_plug)]}}
    of a rig (cached on the rig instance)."""
    g = inst.__dict__.get("_node_graph")
    if g is not None:
        return g
    data = getattr(getattr(inst.rig, "prog", None), "data", None) or {}
    nodes = {n["name"]: ("control" if n.get("isControl") else n["type"]) for n in data.get("nodes", [])}
    ins, outs = {}, {}
    for c in data.get("connections", []):
        sn, sp, _sc, dn, dp, _dc = c[:6]
        ins.setdefault(dn, []).append((sn, sp, dp))
        outs.setdefault(sn, []).append((dn, dp, sp))
    if not nodes:                                     # v1 rigs: their node tree, no connections
        for n in inst.rig.nodes.values():
            nodes[n.name] = "control" if getattr(n, "is_control", False) else getattr(n, "type", "transform")
    for nm in nodes:                                  # DAG parenting shown as a connection (Maya: hierarchy)
        pass
    g = inst._node_graph = {"nodes": nodes, "ins": ins, "outs": outs,
                            "data": {n["name"]: n for n in data.get("nodes", [])}}
    return g


def node_attributes(inst, name):
    """[(attr, value text, source)] for every attribute of a rig node: live values of compiled plugs, authored
    values, and where connected plugs come from."""
    g = graph_data(inst)
    nd = g["data"].get(name, {})
    out = []
    prog = getattr(inst.rig, "prog", None)
    comp = getattr(prog, "compiler", None)
    V = getattr(prog, "V", None)
    seen = set()
    con = {dp: "%s.%s" % (sn, sp) for sn, sp, dp in g["ins"].get(name, [])}

    def fmt(v):
        try:
            import numpy as np
            a = np.asarray(v, float).reshape(-1)
            if a.size == 1:
                return "%.4g" % a[0]
            if a.size == 16:
                return "matrix [%s]" % ", ".join("%.3g" % x for x in a[12:15])
            return "(%s)" % ", ".join("%.4g" % x for x in a[:6]) + (" …" if a.size > 6 else "")
        except Exception:
            return str(v)[:60]
    if comp is not None and V is not None:
        for key, val in list(getattr(comp, "vslots", {}).items()) + list(getattr(comp, "oslots", {}).items()):
            if not isinstance(key, tuple) or len(key) != 2 or key[0] != name or key[1] in seen:
                continue
            plug = key[1]
            slot, size = val[0], val[1]
            seen.add(plug)
            out.append((plug, fmt(V[slot:slot + size]), con.get(plug, "")))
    for k, v in (nd.get("values") or {}).items():
        if k not in seen:
            seen.add(k)
            out.append((k, fmt(v) if not isinstance(v, dict) else "{…}", con.get(k, "")))
    for dp, src in con.items():
        if dp not in seen:
            out.append((dp, "", src))
    out.sort(key=lambda x: x[0].lower())
    return out


class _NodeItem(QtWidgets.QGraphicsItem):
    def __init__(self, ed, name, typ, plugs_in, plugs_out):
        super().__init__()
        self.ed = ed
        self.name = name
        self.typ = typ
        self.pin = plugs_in
        self.pout = plugs_out
        self.h = HEAD_H + ROW_H * max(len(plugs_in), len(plugs_out), 1) + 6
        self.setFlag(QtWidgets.QGraphicsItem.ItemIsMovable)
        self.setFlag(QtWidgets.QGraphicsItem.ItemIsSelectable)
        self.setFlag(QtWidgets.QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.edges = []

    def boundingRect(self):
        return QtCore.QRectF(-2, -2, NODE_W + 4, self.h + 4)

    def port(self, plug, out):
        lst = self.pout if out else self.pin
        i = lst.index(plug) if plug in lst else 0
        y = HEAD_H + ROW_H * i + ROW_H / 2
        return self.mapToScene(QtCore.QPointF(NODE_W if out else 0, y))

    def paint(self, p, opt, w=None):
        col = QtGui.QColor(*TYPE_COLORS.get(self.typ, (85, 85, 95)))
        sel = self.isSelected() or self.name == self.ed.focus
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if sel else QtGui.QColor(20, 20, 20), 2 if sel else 1))
        p.setBrush(QtGui.QColor(58, 58, 58))
        p.drawRoundedRect(QtCore.QRectF(0, 0, NODE_W, self.h), 6, 6)
        p.setBrush(col)
        p.setPen(QtCore.Qt.NoPen)
        p.drawRoundedRect(QtCore.QRectF(1, 1, NODE_W - 2, HEAD_H - 4), 5, 5)
        p.setPen(QtGui.QColor(240, 240, 240))
        f = p.font(); f.setBold(True); f.setPointSizeF(8.5); p.setFont(f)
        p.drawText(QtCore.QRectF(8, 2, NODE_W - 16, 16), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                   p.fontMetrics().elidedText(self.name, QtCore.Qt.ElideMiddle, NODE_W - 16))
        f.setBold(False); f.setPointSizeF(7.5); p.setFont(f)
        p.setPen(QtGui.QColor(215, 215, 215))
        p.drawText(QtCore.QRectF(8, 16, NODE_W - 16, 14), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, self.typ)
        p.setPen(QtGui.QColor(200, 200, 200))
        for i, pl in enumerate(self.pin):
            y = HEAD_H + ROW_H * i
            p.setBrush(QtGui.QColor(90, 170, 220)); p.drawEllipse(QtCore.QPointF(0, y + ROW_H / 2), 3.5, 3.5)
            p.drawText(QtCore.QRectF(8, y, NODE_W / 2 - 8, ROW_H), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                       p.fontMetrics().elidedText(pl, QtCore.Qt.ElideRight, NODE_W / 2 - 10))
        for i, pl in enumerate(self.pout):
            y = HEAD_H + ROW_H * i
            p.setBrush(QtGui.QColor(230, 180, 80)); p.drawEllipse(QtCore.QPointF(NODE_W, y + ROW_H / 2), 3.5, 3.5)
            p.drawText(QtCore.QRectF(NODE_W / 2, y, NODE_W / 2 - 8, ROW_H), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight,
                       p.fontMetrics().elidedText(pl, QtCore.Qt.ElideLeft, NODE_W / 2 - 10))

    def itemChange(self, change, value):
        if change == QtWidgets.QGraphicsItem.ItemPositionHasChanged:
            for e in self.edges:
                e.update_path()
        return super().itemChange(change, value)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        self.ed.inspect(self.name)

    def mouseDoubleClickEvent(self, e):
        self.ed.show_node(self.name)


class _Edge(QtWidgets.QGraphicsPathItem):
    def __init__(self, a, ap, b, bp):
        super().__init__()
        self.a, self.ap, self.b, self.bp = a, ap, b, bp
        self.setPen(QtGui.QPen(QtGui.QColor(150, 190, 220, 200), 1.4))
        self.setZValue(-1)
        a.edges.append(self); b.edges.append(self)
        self.update_path()

    def update_path(self):
        p0 = self.a.port(self.ap, True); p1 = self.b.port(self.bp, False)
        dx = max(40.0, abs(p1.x() - p0.x()) * 0.5)
        path = QtGui.QPainterPath(p0)
        path.cubicTo(p0 + QtCore.QPointF(dx, 0), p1 - QtCore.QPointF(dx, 0), p1)
        self.setPath(path)


class _View(QtWidgets.QGraphicsView):
    def __init__(self, ed):
        super().__init__(ed.scene_)
        self.ed = ed
        self.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.TextAntialiasing)
        self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QtGui.QColor(42, 42, 42))
        self._pan = None

    def drawBackground(self, p, rect):
        super().drawBackground(p, rect)
        p.setPen(QtGui.QPen(QtGui.QColor(50, 50, 50), 1))
        step = 40
        x0 = int(math.floor(rect.left() / step) * step); y0 = int(math.floor(rect.top() / step) * step)
        for x in range(x0, int(rect.right()) + step, step):
            p.drawLine(x, int(rect.top()), x, int(rect.bottom()))
        for y in range(y0, int(rect.bottom()) + step, step):
            p.drawLine(int(rect.left()), y, int(rect.right()), y)

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.MiddleButton or (e.button() == QtCore.Qt.LeftButton and e.modifiers() & QtCore.Qt.AltModifier):
            self._pan = e.position()
            self.setCursor(QtCore.Qt.ClosedHandCursor)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.unsetCursor()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_F:
            self.ed.frame()
            return
        super().keyPressEvent(e)


class NodeEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.ri = None
        self.focus = None
        self.items = {}
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(2, 2, 2, 2); lay.setSpacing(2)
        bar = QtWidgets.QHBoxLayout()
        self.mode = QtWidgets.QComboBox(); self.mode.addItems(["Input and Output Connections", "Input Connections",
                                                               "Output Connections"])
        self.depth = DragInt(); self.depth.setRange(1, 6); self.depth.setValue(2); self.depth.setPrefix("depth ")
        b = QtWidgets.QPushButton("Graph Selection"); b.clicked.connect(self.graph_selection)
        self.mode.currentIndexChanged.connect(lambda _i: self.show_node(self.focus))
        self.depth.valueChanged.connect(lambda _v: self.show_node(self.focus))
        self.search = QtWidgets.QLineEdit(); self.search.setPlaceholderText("node name… (Enter)")
        self.search.returnPressed.connect(lambda: self.show_node(self.search.text().strip()))
        for wdg in (b, self.mode, self.depth):
            bar.addWidget(wdg)
        bar.addWidget(self.search, 1)
        lay.addLayout(bar)
        self.scene_ = QtWidgets.QGraphicsScene(self)
        self.view = _View(self)
        lay.addWidget(self.view, 1)
        self.info = QtWidgets.QLabel("Select a control and press Graph Selection (or double click a node).")
        self.info.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.info)

    def graph_selection(self):
        sel = self.app.selection
        if not sel:
            return
        self.ri = sel[-1][0]
        self.show_node(sel[-1][1])

    def show_node(self, name):
        if self.ri is None and self.app.selection:
            self.ri = self.app.selection[-1][0]
        if self.ri is None or not name or self.ri >= len(self.app.scene.rigs):
            return
        inst = self.app.scene.rigs[self.ri]
        g = graph_data(inst)
        if name not in g["nodes"]:
            self.info.setText("No node %r in %s" % (name, inst.namespace))
            return
        self.focus = name
        mode = self.mode.currentIndex()
        depth = self.depth.value()
        cols = {name: 0}
        frontier = [name]
        for d in range(1, depth + 1):            # inputs to the left (negative columns), outputs to the right
            nxt = []
            for n in frontier:
                if mode in (0, 1) and cols[n] <= 0:
                    for sn, _sp, _dp in g["ins"].get(n, []):
                        if sn not in cols and len(cols) < 120:
                            cols[sn] = cols[n] - 1; nxt.append(sn)
                if mode in (0, 2) and cols[n] >= 0:
                    for dn, _dp, _sp in g["outs"].get(n, []):
                        if dn not in cols and len(cols) < 120:
                            cols[dn] = cols[n] + 1; nxt.append(dn)
            frontier = nxt
        self.scene_.clear()
        self.items = {}
        shown = set(cols)
        plugs_in = {n: [] for n in shown}; plugs_out = {n: [] for n in shown}
        edges = []
        for n in shown:
            for sn, sp, dp in g["ins"].get(n, []):
                if sn in shown:
                    edges.append((sn, sp, n, dp))
                    if dp not in plugs_in[n]:
                        plugs_in[n].append(dp)
                    if sp not in plugs_out[sn]:
                        plugs_out[sn].append(sp)
        by_col = {}
        for n, c in cols.items():
            by_col.setdefault(c, []).append(n)
        for c, ns in by_col.items():
            y = 0.0
            ns.sort()
            for n in ns:
                it = _NodeItem(self, n, g["nodes"][n], plugs_in[n], plugs_out[n])
                it.setPos(c * (NODE_W + 90), y)
                y += it.h + 24
                self.scene_.addItem(it)
                self.items[n] = it
            off = -y / 2
            for n in ns:
                self.items[n].moveBy(0, off)
        for sn, sp, dn, dp in edges:
            self.scene_.addItem(_Edge(self.items[sn], sp, self.items[dn], dp))
        self.info.setText("%s:%s — %d nodes, %d connections (read-only: compiled from the Maya rig)"
                          % (inst.namespace, name, len(shown), len(edges)))
        self.frame()
        self.inspect(name)

    def frame(self):
        r = self.scene_.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        if r.isValid():
            self.view.fitInView(r, QtCore.Qt.KeepAspectRatio)
            t = self.view.transform()
            if t.m11() > 1.2:
                self.view.resetTransform(); self.view.centerOn(r.center())

    def inspect(self, name):
        if self.ri is None:
            return
        self.app.inspect_node(self.ri, name)
