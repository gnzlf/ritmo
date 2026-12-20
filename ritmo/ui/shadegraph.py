"""The node graph of the Hypershade (Maya: the work area / Node Editor): nodes with their swatches, ports and wires.

Drag from a port to a port (or to a node: it asks which input) to connect; drag a wire off its input to disconnect.
Tab: create a node. 1 / 2 / 3: hide the ports, show the connected ones, show all. F / A: frame. Delete. Alt+middle or
middle drag: pan; wheel: zoom."""
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import shadeeval as ev
from ..core import shadenet as sn
from .nodeattrs import EXTRA, CreateNodeDialog, nice, type_color

W, HEAD, ROW, SW = 178, 22, 16, 44
PORT = {"color": (108, 190, 110), "float3": (110, 150, 220), "float2": (150, 120, 210), "float": (150, 175, 190), "int": (150, 175, 190),
        "enum": (150, 175, 190), "bool": (205, 120, 90), "matrix": (190, 160, 80), "string": (200, 130, 170)}


def _port_color(kind):
    return QtGui.QColor(*PORT.get(kind, (140, 140, 140)))


class NodeItem(QtWidgets.QGraphicsItem):
    def __init__(self, view, name):
        super().__init__()
        self.view, self.name = view, name
        self.mode = 1
        self.pix = None
        self.setFlags(self.GraphicsItemFlag.ItemIsMovable | self.GraphicsItemFlag.ItemIsSelectable
                      | self.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.setZValue(1)
        self.sync()

    # rows: (plug, label, kind, is output)
    def sync(self):
        s = self.view.scene_data
        self.prepareGeometryChange()
        self.typ = sn.node_type(s, self.name) or "?"
        t = sn.ntype(self.typ)
        ins = sn.inputs(s, self.name)
        used = {src.split(".", 1)[1] for _n, _p, src in self.view.links_from(self.name)}
        outs, rows = [], []
        if t is not None:
            main = sn.main_out(self.typ)
            for a in sn.out_plugs(self.typ):
                if self.mode == 2 or a.name == main or any(u.split("[")[0] == a.name or u in (a.children or ()) for u in used):
                    outs.append((a.name if not a.multi else a.name + "[0]", nice(a.name), a.kind, True))
        for u in sorted(used):
            if not any(self._covers(r[0], u) for r in outs):
                outs.append((u, u, "float", True))
        linked = set(ins)
        if t is not None and self.mode:
            for k, a in t.attrs.items():
                if "i" not in a.io or a.parent or a.kind in ("message", "other", "string"):
                    continue
                if a.multi or a.kind == "compound":
                    kids = t.kids.get(a.name, [])
                    ids = sn.elements(s, self.name, k) if a.multi else [None]
                    for i in (ids + [max(ids) + 1 if ids else 0] if self.mode == 2 and a.multi else ids):
                        e = "%s[%d]" % (k, i) if i is not None else k
                        for c in kids or [None]:
                            p = "%s.%s" % (e, c.name) if c is not None and i is not None else c.name if c is not None else e
                            kind = c.kind if c is not None else a.kind
                            if kind in PORT and (self._linked(p, c or a, linked) or self.mode == 2):
                                rows.append((p, p, kind, False))
                    continue
                if self._linked(k, a, linked) or self.mode == 2 and a.name not in EXTRA and not a.name.startswith("vr"):
                    rows.append((k, nice(a.name), a.kind, False))
        shown = {r[0] for r in rows}
        for p in sorted(linked):
            par = sn.parent_plug(self.typ, p)[0] if t is not None else p
            if par not in shown and self.mode:
                rows.append((p, p, "float", False))
                shown.add(p)
        self.rows = outs + rows
        self.h = HEAD + (SW + 8 if self.pix is not None or self.typ not in ("shadingEngine",) else 4) + ROW * len(self.rows) + 4
        self.update()

    @staticmethod
    def _covers(row, plug):
        return row == plug or plug.split("[")[0] == row.split("[")[0]

    def _linked(self, p, a, linked):
        head = p.rpartition(".")[0]
        return p in linked or any((head + "." if head else "") + c in linked for c in a.children or ())

    def boundingRect(self):
        return QtCore.QRectF(-8, -2, W + 16, self.h + 4)

    def _row_y(self, i):
        return self.h - 4 - ROW * (len(self.rows) - i) + ROW / 2

    def anchor(self, plug, out):
        """Scene position of a port (the header when its row is hidden)."""
        for i, (p, _l, _k, o) in enumerate(self.rows):
            if o == out and (p == plug or (self._covers(p, plug) if out else sn.parent_plug(self.typ, plug)[0] == p)):
                return self.mapToScene(W if out else 0, self._row_y(i))
        t = sn.ntype(self.typ)
        if out and t is not None:
            par = sn.parent_plug(self.typ, plug)[0]
            for i, r in enumerate(self.rows):
                if r[3] and r[0] == par:
                    return self.mapToScene(W, self._row_y(i))
        return self.mapToScene(W if out else 0, HEAD / 2)

    def port_at(self, pos):
        """(plug, kind, is output) under a local position."""
        for i, (p, _l, k, o) in enumerate(self.rows):
            if abs(pos.y() - self._row_y(i)) <= ROW / 2 and (pos.x() > W - 16 if o else pos.x() < 16):
                return p, k, o
        return None

    def paint(self, p, opt, widget=None):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        sel = self.isSelected()
        edited = sn.overlay(self.view.scene_data, self.name) is not None
        p.setPen(QtGui.QPen(QtGui.QColor(90, 220, 150) if sel else QtGui.QColor(25, 25, 25), 2 if sel else 1))
        p.setBrush(QtGui.QColor(62, 62, 62))
        p.drawRoundedRect(QtCore.QRectF(0, 0, W, self.h), 5, 5)
        path = QtGui.QPainterPath()
        path.setFillRule(QtCore.Qt.WindingFill)
        path.addRoundedRect(QtCore.QRectF(0.5, 0.5, W - 1, HEAD), 5, 5)
        path.addRect(QtCore.QRectF(0.5, HEAD / 2, W - 1, HEAD / 2))
        p.fillPath(path.simplified(), type_color(self.typ))
        f = p.font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor(238, 238, 238))
        fm = QtGui.QFontMetrics(f)
        p.drawText(QtCore.QRectF(8, 0, W - 16, HEAD), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                   fm.elidedText(self.name.split(":")[-1], QtCore.Qt.ElideMiddle, W - 16))
        f.setBold(False)
        f.setPixelSize(10)
        p.setFont(f)
        x = 8
        if self.pix is not None:
            p.drawPixmap(QtCore.QRectF(8, HEAD + 4, SW, SW), self.pix, QtCore.QRectF(self.pix.rect()))
            x = SW + 16
        if self.typ != "shadingEngine":
            p.setPen(QtGui.QColor(170, 170, 170))
            p.drawText(QtCore.QRectF(x, HEAD + 4, W - x - 6, SW), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft | QtCore.Qt.TextWordWrap,
                       self.typ + ("\nedited" if edited and self.name in sn.base(self.view.scene_data) else ""))
        fm = QtGui.QFontMetrics(f)
        for i, (_p, lab, k, o) in enumerate(self.rows):
            y = self._row_y(i)
            p.setPen(QtGui.QColor(205, 205, 205))
            p.drawText(QtCore.QRectF(9, y - ROW / 2, W - 18, ROW), QtCore.Qt.AlignVCenter | (QtCore.Qt.AlignRight if o else QtCore.Qt.AlignLeft),
                       fm.elidedText(lab, QtCore.Qt.ElideMiddle, W - 18))
            p.setPen(QtGui.QPen(QtGui.QColor(25, 25, 25), 1))
            p.setBrush(_port_color(k))
            p.drawEllipse(QtCore.QPointF(W if o else 0, y), 4.5, 4.5)

    def itemChange(self, change, v):
        if change == self.GraphicsItemChange.ItemPositionHasChanged:
            self.view.pos_of[self.name] = (self.pos().x(), self.pos().y())
            self.view.move_links(self.name)
        return super().itemChange(change, v)

    def hoverMoveEvent(self, e):
        pt = self.port_at(e.pos())
        self.setToolTip("%s.%s" % (self.name, pt[0]) if pt else "%s\n%s" % (self.name, self.typ))
        self.setCursor(QtCore.Qt.CrossCursor if pt else QtCore.Qt.ArrowCursor)


class LinkItem(QtWidgets.QGraphicsPathItem):
    def __init__(self, view, src, sp, dst, dp, kind):
        super().__init__()
        self.view, self.src, self.sp, self.dst, self.dp = view, src, sp, dst, dp
        self.col = _port_color(kind)
        self.setFlag(self.GraphicsItemFlag.ItemIsSelectable)
        self.setToolTip("%s.%s  →  %s.%s" % (src, sp, dst, dp))
        self.route()

    def route(self):
        a = self.view.items_by.get(self.src)
        b = self.view.items_by.get(self.dst)
        if a is not None and b is not None:
            self.setPath(wire(a.anchor(self.sp, True), b.anchor(self.dp, False)))

    def shape(self):
        s = QtGui.QPainterPathStroker()
        s.setWidth(9)
        return s.createStroke(self.path())

    def paint(self, p, opt, widget=None):
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 235, 120) if self.isSelected() else self.col, 2.4 if self.isSelected() else 1.6))
        p.drawPath(self.path())


def wire(a, b):
    path = QtGui.QPainterPath(a)
    d = max(30.0, abs(b.x() - a.x()) * 0.45)
    path.cubicTo(a + QtCore.QPointF(d, 0), b - QtCore.QPointF(d, 0), b)
    return path


class ShadeGraph(QtWidgets.QGraphicsView):
    picked = QtCore.Signal(str)            # a node was selected
    changed = QtCore.Signal()              # the network changed (connections, nodes)
    assign = QtCore.Signal(str)
    select_objects = QtCore.Signal(str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.sc = QtWidgets.QGraphicsScene(self)
        self.sc.setItemIndexMethod(QtWidgets.QGraphicsScene.NoIndex)
        self.setScene(self.sc)
        self.setRenderHint(QtGui.QPainter.Antialiasing)
        self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.SmartViewportUpdate)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QtGui.QColor(43, 43, 43))
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.items_by, self.links, self.pos_of = {}, [], {}
        self.members = []                  # names in the graph, in the order they came
        self.roots = []
        self._feeds = {}
        self._drag = None
        self._pan = None
        self._quiet = False
        self._thumbs = []
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._next_thumb)
        self.sc.selectionChanged.connect(self._selection)

    @property
    def scene_data(self):
        return self.app.scene

    # ------------------------------------------------------------------ content
    def links_from(self, name):
        return self._feeds.get(name, [])

    def show_network(self, names, frame=True):
        """Graph these materials: their shading groups, themselves and everything that feeds them."""
        s = self.scene_data
        self.roots = [n for n in names if sn.exists(s, n)]
        mem = {}
        for n in self.roots:
            for g in (sn.shading_groups(s, n) if sn.node_type(s, n) != "shadingEngine" else ()):
                mem[g] = 1
                for src in sn.inputs(s, g).values():
                    mem.update(dict.fromkeys(sn.upstream(s, src.split(".")[0], 400)))
            mem.update(dict.fromkeys(sn.upstream(s, n, 400)))
        self.members = list(mem)
        self.pos_of = {}
        self.rebuild()
        self.arrange(frame)

    def add(self, name, pos=None):
        new = [n for n in sn.upstream(self.scene_data, name, 400) if n not in self.members]
        self.members += new
        if pos is None:
            c = self.mapToScene(self.viewport().rect().center())
            pos = QtCore.QPointF(c.x() - W / 2, c.y() - 50)
            if self.items_by:                             # free room: left of what is there (textures feed to the right)
                r = QtCore.QRectF()
                for it in self.items_by.values():
                    r = r.united(it.sceneBoundingRect())
                if r.intersects(QtCore.QRectF(pos.x() - (W + 50) * (len(new) - 1), pos.y(), (W + 50) * len(new), 160)):
                    pos = QtCore.QPointF(r.left() - W - 60, r.top())
        for i, n in enumerate(new):
            self.pos_of[n] = (pos.x() - i * (W + 50), pos.y() + (i % 2) * 30)
        self.rebuild()
        self.select(name)
        it = self.items_by.get(name)
        if it is not None and not self.mapToScene(self.viewport().rect()).boundingRect().contains(it.sceneBoundingRect()):
            self.frame()

    def rebuild(self):
        """Items and wires from the scene's networks (positions and port modes kept)."""
        s = self.scene_data
        modes = {n: it.mode for n, it in self.items_by.items()}
        pix = {n: it.pix for n, it in self.items_by.items()}
        cur = [n for n, it in self.items_by.items() if it.isSelected()]
        self._quiet = True
        self.sc.clear()
        self.items_by, self.links, self._feeds = {}, [], {}
        self.members = [n for n in self.members if sn.exists(s, n)]
        mem = set(self.members)
        con = []
        for n in self.members:
            for p, src in sn.inputs(s, n).items():
                sn_, sp = src.split(".", 1)
                if sn_ in mem:
                    con.append((sn_, sp, n, p))
                    self._feeds.setdefault(sn_, []).append((n, p, src))
        for n in self.members:
            it = NodeItem(self, n)
            it.mode = modes.get(n, 1)
            it.pix = pix.get(n)
            it.sync()
            it.setPos(*self.pos_of.get(n, (0, 0)))
            self.sc.addItem(it)
            self.items_by[n] = it
        for a, sp, b, dp in con:
            at = sn.attr(sn.node_type(s, a), sp)
            lk = LinkItem(self, a, sp, b, dp, "float" if at[0] is None or at[1] is not None else at[0].kind)
            self.sc.addItem(lk)
            self.links.append(lk)
        for n in cur:
            if n in self.items_by:
                self.items_by[n].setSelected(True)
        self._quiet = False
        self._fit_rect()
        self.refresh_thumbs()

    def _fit_rect(self):
        self.sc.setSceneRect(self.sc.itemsBoundingRect().adjusted(-3000, -3000, 3000, 3000))

    def refresh_thumbs(self, names=None):
        self._thumbs = [n for n in (names or self.members) if n in self.items_by]
        self._timer.start()

    def _next_thumb(self):
        if not self._thumbs:
            self._timer.stop()
            return
        n = self._thumbs.pop(0)
        it = self.items_by.get(n)
        if it is None:
            return
        s = self.scene_data
        typ = sn.node_type(s, n)
        try:
            a = ev.thumb(s, n, res=48, dirs=self.dirs())
        except Exception as e:
            print("swatch %s: %s" % (n, e))
            a = None
        if a is None:
            return
        mat = sn.is_material(typ)
        if mat:                                           # materials: the Hypershade's ball
            x = (np.arange(48) + .5) / 24 - 1
            X, Y = np.meshgrid(x, -x)
            r2 = X * X + Y * Y
            z = np.sqrt(np.clip(1 - r2, 0, 1))
            sh = np.clip(.15 + .95 * (X * -.4 + Y * .5 + z * .77), 0, 1.2)[..., None]
            a = np.where((r2 < 1)[..., None], np.clip(a * sh, 0, 1), np.array([62, 62, 62]) / 255.0)
        b = np.ascontiguousarray(np.dstack([(a * 255).astype(np.uint8), np.full((48, 48, 1), 255, np.uint8)]))
        it.pix = QtGui.QPixmap.fromImage(QtGui.QImage(b.data, 48, 48, 192, QtGui.QImage.Format_RGBA8888).copy())
        it.update()

    def dirs(self):
        for g in getattr(self.app.viewport, "mesh_gpu", None) or ():
            if g.get("base_dirs"):
                return g["base_dirs"]
        return ()

    def node_changed(self, name):
        """A value changed: the swatches of the node and of what it feeds."""
        down, todo = [], [name]
        while todo:
            n = todo.pop()
            if n not in down:
                down.append(n)
                todo += [x[0] for x in self._feeds.get(n, [])]
        s = self.scene_data
        cur = {(lk.src, lk.sp, lk.dst, lk.dp) for lk in self.links if lk.dst == name}
        now = {(src.split(".")[0], src.split(".", 1)[1], name, p) for p, src in sn.inputs(s, name).items()}
        if cur != now:                                    # connections made in the attribute editor
            for src, _sp, _d, _p in now:
                for k, n in enumerate(x for x in sn.upstream(s, src, 400) if x not in self.members):
                    x, y = self.pos_of.get(name, (0, 0))
                    self.members.append(n)
                    self.pos_of[n] = (x - (W + 60) * (k + 1), y + 40 * k)
            self.rebuild()
            return
        self.refresh_thumbs(down)

    def move_links(self, name):
        for lk in self.links:
            if lk.src == name or lk.dst == name:
                lk.route()

    def arrange(self, frame=True):
        """Maya: Rearrange Graph. Shading groups on the right, what feeds them to the left."""
        depth = {}

        def walk(n, d, path=()):
            if n in path or d <= depth.get(n, -1):
                return
            depth[n] = d
            for lk in self.links:
                if lk.dst == n:
                    walk(lk.src, d + 1, path + (n,))
        for n in self.members:
            if not self._feeds.get(n):
                walk(n, 0)
        for n in self.members:
            depth.setdefault(n, 0)
        cols = {}
        for n in self.members:
            cols.setdefault(depth[n], []).append(n)
        centre = {}
        for d in sorted(cols):
            col = cols[d]
            if d:                                         # near what they feed
                col.sort(key=lambda n: np.mean([centre.get(x[0], 0) for x in self._feeds.get(n, [])] or [0]))
            h = sum(self.items_by[n].h + 18 for n in col)
            want = np.mean([np.mean([centre.get(x[0], 0) for x in self._feeds.get(n, [])] or [0]) for n in col]) if d else 0
            y = want - h / 2
            for n in col:
                it = self.items_by[n]
                it.setPos(-d * (W + 70), y)
                centre[n] = y + it.h / 2
                y += it.h + 18
        self._fit_rect()
        if frame:
            self.frame()

    def frame(self, selected=False):
        its = [it for it in self.items_by.values() if it.isSelected() or not selected] or list(self.items_by.values())
        if not its:
            return
        r = QtCore.QRectF()
        for it in its:
            r = r.united(it.sceneBoundingRect())
        self.resetTransform()
        vw, vh = max(50, self.viewport().width() - 40), max(50, self.viewport().height() - 40)
        k = min(1.0, vw / max(1.0, r.width()), vh / max(1.0, r.height()))
        self.scale(max(.12, k), max(.12, k))
        self.centerOn(r.center())

    # ------------------------------------------------------------------ selection
    def select(self, name):
        it = self.items_by.get(name)
        if it is None:
            return False
        self._quiet = True
        self.sc.clearSelection()
        self._quiet = False
        it.setSelected(True)
        return True

    def selected(self):
        return [n for n, it in self.items_by.items() if it.isSelected()]

    def _selection(self):
        if self._quiet:
            return
        s = self.selected()
        if s:
            self.picked.emit(s[-1])

    # ------------------------------------------------------------------ editing
    def _edit(self, fn):
        self.scene_data.checkpoint()
        r = fn()
        self.app.viewport.update()
        self.rebuild()
        self.changed.emit()
        return r

    def create(self, typ, pos=None):
        n = self._edit(lambda: sn.create(self.scene_data, typ))
        self.add(n, pos)
        return n

    def connect_ports(self, src, sp, dst, dp):
        ok = self._edit(lambda: sn.connect(self.scene_data, src, sp, dst, dp))
        if not ok:
            self.app.status.showMessage("%s.%s cannot be connected to %s.%s" % (src, sp, dst, dp), 4000)
        else:
            self.picked.emit(dst)
        return ok

    def delete_selected(self):
        links = [(lk.dst, lk.dp) for lk in self.links if lk.isSelected()]
        nodes = self.selected()
        if not links and not nodes:
            return
        s = self.scene_data
        kept = [n for n in nodes if n in sn.base(s)]

        def run():
            for d, p in links:
                sn.disconnect(s, d, p)
            for n in nodes:
                sn.delete(s, n)
        self._edit(run)
        if kept:
            self.app.status.showMessage("Nodes of the Maya scene stay (like referenced nodes): %s" % ", ".join(kept[:3]), 5000)

    def duplicate_selected(self, network=False):
        sel = self.selected()
        new = self._edit(lambda: [sn.duplicate(self.scene_data, n, network) for n in sel])
        for n in new:
            if n:
                self.add(n)

    # ------------------------------------------------------------------ mouse / keys
    def _node_at(self, pos):
        it = self.itemAt(pos)
        return it if isinstance(it, NodeItem) else next((x for x in self.items(QtCore.QRect(pos.x() - 5, pos.y() - 5, 10, 10))
                                                         if isinstance(x, NodeItem)), None)

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if e.button() == QtCore.Qt.MiddleButton or (e.modifiers() & QtCore.Qt.AltModifier and e.button() == QtCore.Qt.LeftButton):
            self._pan = pos
            self.setCursor(QtCore.Qt.ClosedHandCursor)
            return
        if e.button() == QtCore.Qt.LeftButton:
            it = self._node_at(pos)
            port = it.port_at(it.mapFromScene(self.mapToScene(pos))) if it is not None else None
            if port is not None:
                plug, kind, out = port
                old = None
                if not out:                               # grabbing a connected input: its wire comes off
                    old = next((lk for lk in self.links if lk.dst == it.name and sn.parent_plug(it.typ, lk.dp)[0] == sn.parent_plug(it.typ, plug)[0]), None)
                tmp = QtWidgets.QGraphicsPathItem()
                tmp.setPen(QtGui.QPen(QtGui.QColor(255, 235, 120), 1.6, QtCore.Qt.DashLine))
                tmp.setZValue(5)
                self.sc.addItem(tmp)
                if old is not None:
                    self._drag = {"node": old.src, "plug": old.sp, "out": True, "tmp": tmp, "off": old,
                                  "at": self.items_by[old.src].anchor(old.sp, True)}
                    old.setVisible(False)
                else:
                    self._drag = {"node": it.name, "plug": plug, "out": out, "tmp": tmp, "off": None, "at": it.anchor(plug, out)}
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._pan is not None:
            d = pos - self._pan
            self._pan = pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        if self._drag is not None:
            p = self.mapToScene(pos)
            self._drag["tmp"].setPath(wire(self._drag["at"], p) if self._drag["out"] else wire(p, self._drag["at"]))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.unsetCursor()
            return
        if self._drag is not None:
            d, self._drag = self._drag, None
            self.sc.removeItem(d["tmp"])
            self._drop(d, e.position().toPoint(), e.globalPosition().toPoint())
            return
        super().mouseReleaseEvent(e)

    def _drop(self, d, pos, glob):
        old = d["off"]
        it = self._node_at(pos)
        port = it.port_at(it.mapFromScene(self.mapToScene(pos))) if it is not None else None
        if old is not None:
            if it is not None and it.name == old.dst and (port is None or sn.parent_plug(it.typ, port[0])[0] == sn.parent_plug(it.typ, old.dp)[0]):
                old.setVisible(True)                      # put back where it was
                self.picked.emit(it.name)
                return
            off = [(lk.dst, lk.dp) for lk in self.links if lk.dst == old.dst and lk.src == old.src
                   and sn.parent_plug(sn.node_type(self.scene_data, old.dst), lk.dp)[0] == sn.parent_plug(sn.node_type(self.scene_data, old.dst), old.dp)[0]]
            if it is None:
                self._edit(lambda: [sn.disconnect(self.scene_data, a, b) for a, b in off])
                return
            old.setVisible(True)
        if it is None or it.name == d["node"]:
            return
        if port is not None and port[2] != d["out"]:
            a = (d["node"], d["plug"], it.name, port[0]) if d["out"] else (it.name, port[0], d["node"], d["plug"])
            if old is not None:
                for x, y in off:
                    sn.disconnect(self.scene_data, x, y)
            self.connect_ports(*a)
            return
        self._ask_plug(d, it, glob)

    def _ask_plug(self, d, it, glob):
        """Dropped on a node: which of its attributes (Maya's Node Editor asks the same)."""
        s = self.scene_data
        if not d["out"]:
            self.connect_ports(it.name, sn.main_out(it.typ) or "", d["node"], d["plug"])
            return
        m = QtWidgets.QMenu(self)
        for p, lab in self.compatible(d["node"], d["plug"], it.name):
            m.addAction(lab, lambda p=p: self.connect_ports(d["node"], d["plug"], it.name, p))
        if m.isEmpty():
            m.addAction("No compatible attribute").setEnabled(False)
        m.exec(glob)

    def compatible(self, src, sp, dst):
        s = self.scene_data
        typ = sn.node_type(s, dst)
        t = sn.ntype(typ)
        out = []
        for k, a in (t.attrs.items() if t is not None else ()):
            if "i" not in a.io or a.parent or a.name in EXTRA or a.name.startswith("vr"):
                continue
            if a.multi:
                i = max(sn.elements(s, dst, k) or [-1]) + 1
                kids = t.kids.get(a.name, [])
                for c in kids or [None]:
                    p = "%s[%d]%s" % (k, i, "." + c.name if c is not None else "")
                    if sn.pairs(s, src, sp, dst, p):
                        out.append((p, p))
            elif sn.pairs(s, src, sp, dst, k):
                out.append((k, nice(a.name)))
        return out

    def wheelEvent(self, e):
        k = 1.0015 ** e.angleDelta().y()
        z = self.transform().m11() * k
        if .08 < z < 4:
            self.scale(k, k)

    def event(self, e):
        if e.type() == QtCore.QEvent.KeyPress and e.key() == QtCore.Qt.Key_Tab:
            self.create_dialog()
            return True
        if e.type() == QtCore.QEvent.ShortcutOverride and e.key() in (QtCore.Qt.Key_F, QtCore.Qt.Key_A, QtCore.Qt.Key_1, QtCore.Qt.Key_2,
                                                                      QtCore.Qt.Key_3, QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            e.accept()
            return True
        return super().event(e)

    def create_dialog(self):
        at = self.mapToScene(self.mapFromGlobal(QtGui.QCursor.pos()))
        d = CreateNodeDialog(self)
        d.move(QtGui.QCursor.pos())
        if d.exec() and d.typ:
            self.create(d.typ, at if self.sceneRect().contains(at) else None)

    def set_mode(self, mode):
        for n in self.selected() or self.members:
            self.items_by[n].mode = mode
            self.items_by[n].sync()
            self.move_links(n)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
        elif k == QtCore.Qt.Key_F:
            self.frame(True)
        elif k == QtCore.Qt.Key_A:
            self.frame()
        elif k in (QtCore.Qt.Key_1, QtCore.Qt.Key_2, QtCore.Qt.Key_3):
            self.set_mode(k - QtCore.Qt.Key_1)
        elif k == QtCore.Qt.Key_D and e.modifiers() & QtCore.Qt.ControlModifier:
            self.duplicate_selected(bool(e.modifiers() & QtCore.Qt.ShiftModifier))
        elif k == QtCore.Qt.Key_Z and e.modifiers() & QtCore.Qt.ControlModifier:
            self.app.undo()
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        it = self.itemAt(e.pos())
        m = QtWidgets.QMenu(self)
        if isinstance(it, LinkItem):
            m.addAction("Disconnect", lambda: self._edit(lambda: sn.disconnect(self.scene_data, it.dst, it.dp)))
        elif isinstance(it, NodeItem):
            if not it.isSelected():
                self.select(it.name)
            if sn.is_material(it.typ):
                m.addAction("Assign Material to Selection", lambda: self.assign.emit(it.name))
                m.addAction("Select Objects with Material", lambda: self.select_objects.emit(it.name))
                m.addSeparator()
            m.addAction("Graph Network", lambda: self.show_network([it.name]))
            m.addAction("Show Connected Attributes", lambda: self.set_mode(1))
            m.addAction("Show All Attributes", lambda: self.set_mode(2))
            m.addSeparator()
            m.addAction("Duplicate", self.duplicate_selected)
            m.addAction("Duplicate Shading Network", lambda: self.duplicate_selected(True))
            m.addAction("Remove from Graph", lambda: self._remove(self.selected()))
            m.addAction("Delete", self.delete_selected)
        else:
            m.addAction("Create Node…  (Tab)", self.create_dialog)
            m.addAction("Rearrange Graph", self.arrange)
            m.addAction("Frame All  (A)", self.frame)
            m.addAction("Clear Graph", lambda: self._remove(list(self.members)))
        m.exec(e.globalPos())

    def _remove(self, names):
        self.members = [n for n in self.members if n not in names]
        self.rebuild()
