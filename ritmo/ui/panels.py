"""Timeline, channel box, outliner and graph editor widgets."""
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

KEY_RED = QtGui.QColor(225, 70, 70)
CURVE_COLORS = [QtGui.QColor(235, 80, 80), QtGui.QColor(90, 220, 90), QtGui.QColor(90, 140, 255),
                QtGui.QColor(240, 200, 80), QtGui.QColor(200, 120, 240), QtGui.QColor(80, 220, 220)]


def display_value(ch, v):
    return math.degrees(v) if ch.kind == "angle" else v


def internal_value(ch, v):
    return math.radians(v) if ch.kind == "angle" else v


# ============================================================================ timeline
class Timeline(QtWidgets.QWidget):
    frameChanged = QtCore.Signal(float)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumHeight(46)
        self.setMouseTracking(True)
        self.dragging = False

    def _x(self, f):
        s = self.app.scene
        w = self.width() - 20
        return 10 + (f - s.start) / max(1, s.end - s.start) * w

    def _f(self, x):
        s = self.app.scene
        w = self.width() - 20
        return s.start + (x - 10) / max(1, w) * (s.end - s.start)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        s = self.app.scene
        p.fillRect(self.rect(), QtGui.QColor(38, 40, 44))
        h = self.height()
        # cache bar
        for f in range(s.start, s.end + 1):
            if f in s.cache:
                x0 = self._x(f - 0.5); x1 = self._x(f + 0.5)
                p.fillRect(QtCore.QRectF(x0, h - 4, x1 - x0 + 0.5, 4), QtGui.QColor(70, 150, 90))
        span = max(1, s.end - s.start)
        step = 1
        for cand in (1, 2, 5, 10, 20, 50, 100, 200, 500):
            if (self.width() - 20) / (span / cand) > 40:
                step = cand
                break
        p.setPen(QtGui.QColor(110, 110, 115))
        for f in range(s.start, s.end + 1):
            x = self._x(f)
            if (f - s.start) % step == 0 or f == s.end:
                p.drawLine(QtCore.QPointF(x, h - 18), QtCore.QPointF(x, h - 5))
                p.drawText(QtCore.QPointF(x + 2, h - 22), str(f))
            elif step <= 5 or f % max(1, step // 5) == 0:
                p.drawLine(QtCore.QPointF(x, h - 10), QtCore.QPointF(x, h - 5))
        # audio waveform
        au = getattr(s, "audio", None)
        if au and au.get("_peaks") is not None:
            peaks, rate = au["_peaks"], au["_rate"]
            p.setPen(QtGui.QColor(90, 140, 200, 170))
            mid = h * 0.45
            amp = h * 0.32
            x0 = self._x(s.start); x1 = self._x(s.end)
            for xi in range(int(max(0, x0)), int(min(self.width(), x1))):
                f = self._f(xi)
                i = int((f - au.get("offset", 1)) / s.fps * rate)
                if 0 <= i < len(peaks):
                    a = float(peaks[i]) * amp
                    p.drawLine(QtCore.QPointF(xi, mid - a), QtCore.QPointF(xi, mid + a))
        # keys of selection
        keys = set()
        for ri, name in self.app.selection:
            keys.update(s.key_times(ri, self.app.channels_of(ri, name)))
        for t in keys:
            x = self._x(t)
            p.fillRect(QtCore.QRectF(x - 1.5, 6, 3, h - 14), KEY_RED)
        # current frame
        x = self._x(s.frame)
        p.fillRect(QtCore.QRectF(x - 1, 0, 3, h), QtGui.QColor(255, 255, 255, 140))
        p.setPen(QtGui.QColor(255, 220, 120))
        p.drawText(QtCore.QPointF(x + 4, 14), str(int(s.frame)))
        p.end()

    def mousePressEvent(self, e):
        self.dragging = True
        self._scrub(e.position().x())

    def mouseMoveEvent(self, e):
        if self.dragging:
            self._scrub(e.position().x())

    def mouseReleaseEvent(self, e):
        self.dragging = False

    def _scrub(self, x):
        s = self.app.scene
        f = int(round(self._f(x)))
        f = max(s.start, min(s.end, f))
        self.frameChanged.emit(f)


# ============================================================================ channel box
class ChannelBox(QtWidgets.QTableWidget):
    def __init__(self, app):
        super().__init__(0, 2)
        self.app = app
        self.setHorizontalHeaderLabels(["Channel", "Value"])
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked | QtWidgets.QAbstractItemView.EditKeyPressed | QtWidgets.QAbstractItemView.AnyKeyPressed)
        self.rows = []
        self._updating = False
        self.itemChanged.connect(self._edited)
        self.drag = None
        self.viewport().installEventFilter(self)

    def refresh(self):
        self._updating = True
        sel = self.app.selection
        cids = []
        if sel:
            ri, name = sel[-1]
            inst = self.app.scene.rigs[ri]
            node = inst.rig.nodes[name]
            for an in node.attrs:
                cid = "%s.%s" % (name, an)
                if cid in inst.rig.channels:
                    cids.append((ri, cid, an))
        if [r[:2] for r in self.rows] != [c[:2] for c in cids]:
            self.setRowCount(len(cids))
            for i, (ri, cid, an) in enumerate(cids):
                it = QtWidgets.QTableWidgetItem(self.app.scene.rigs[ri].rig.channels[cid].nice)
                it.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                self.setItem(i, 0, it)
                self.setItem(i, 1, QtWidgets.QTableWidgetItem(""))
            self.rows = cids
        s = self.app.scene
        for i, (ri, cid, an) in enumerate(self.rows):
            ch = s.rigs[ri].rig.channels[cid]
            v = display_value(ch, s.current_value(ri, cid))
            item = self.item(i, 1)
            if ch.kind == "enum" and ch.enum:
                txt = ch.enum[int(round(v))] if 0 <= int(round(v)) < len(ch.enum) else str(v)
            elif ch.kind == "bool":
                txt = "on" if v > 0.5 else "off"
            else:
                txt = "%.3f" % v
            if item.text() != txt:
                item.setText(txt)
            c = s.rigs[ri].curves.get(cid)
            if (ri, cid) in s.pending:
                bg = QtGui.QColor(180, 140, 40)
            elif c and c.key_at(s.frame):
                bg = QtGui.QColor(170, 50, 50)
            elif c and c.keys:
                bg = QtGui.QColor(120, 60, 70)
            else:
                bg = QtGui.QColor(0, 0, 0, 0)
            item.setBackground(bg)
        self._updating = False

    def selected_cids(self):
        rows = sorted({i.row() for i in self.selectedIndexes()})
        return [(self.rows[r][0], self.rows[r][1]) for r in rows if r < len(self.rows)]

    def _edited(self, item):
        if self._updating or item.column() != 1:
            return
        ri, cid, an = self.rows[item.row()]
        ch = self.app.scene.rigs[ri].rig.channels[cid]
        txt = item.text().strip()
        try:
            if ch.kind == "bool":
                v = 1.0 if txt.lower() in ("1", "on", "true", "yes") else 0.0
            elif ch.kind == "enum" and ch.enum and txt in ch.enum:
                v = float(ch.enum.index(txt))
            else:
                v = internal_value(ch, float(txt))
        except ValueError:
            self.refresh()
            return
        targets = self.selected_cids() or [(ri, cid)]
        if (ri, cid) not in targets:
            targets = [(ri, cid)]
        self.app.scene.checkpoint()
        for tri, tcid in targets:
            self.app.scene.set_value(tri, tcid, v, autokey=self.app.autokey)
        self.app.pose_changed(True)

    # middle-mouse virtual slider (Maya style): select channels, MMB drag in the viewport/channel box
    def eventFilter(self, obj, e):
        if e.type() == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.MiddleButton:
            cids = self.selected_cids()
            if cids:
                self.app.scene.checkpoint()
                self.drag = (e.position().x(), {c: self.app.scene.current_value(*c) for c in cids})
                return True
        if e.type() == QtCore.QEvent.MouseMove and self.drag:
            dx = e.position().x() - self.drag[0]
            for (ri, cid), v0 in self.drag[1].items():
                ch = self.app.scene.rigs[ri].rig.channels[cid]
                k = math.radians(0.5) if ch.kind == "angle" else 0.02
                self.app.scene.set_value(ri, cid, v0 + dx * k)
            self.app.pose_changed(False)
            return True
        if e.type() == QtCore.QEvent.MouseButtonRelease and self.drag:
            self.drag = None
            self.app.pose_changed(True)
            return True
        return False


# ============================================================================ outliner
class Outliner(QtWidgets.QTreeWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setHeaderHidden(True)
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.itemSelectionChanged.connect(self._sel)
        self._updating = False
        self.items = {}

    def rebuild(self):
        self._updating = True
        self.clear()
        self.items = {}
        for ri, inst in enumerate(self.app.scene.rigs):
            top = QtWidgets.QTreeWidgetItem([inst.namespace])
            top.setData(0, QtCore.Qt.UserRole, None)
            self.addTopLevelItem(top)
            parents = {}
            rig = inst.rig
            def ctl_parent(n):
                p = n.parent
                while p is not None and not p.is_control:
                    p = p.parent
                return p
            for n in rig.controls:
                it = QtWidgets.QTreeWidgetItem([n.name])
                it.setData(0, QtCore.Qt.UserRole, (ri, n.name))
                self.items[(ri, n.name)] = it
            for n in rig.controls:
                p = ctl_parent(n)
                (self.items[(ri, p.name)] if p is not None and (ri, p.name) in self.items else top).addChild(self.items[(ri, n.name)])
            top.setExpanded(True)
        self.expandAll()
        self._updating = False

    def sync(self):
        self._updating = True
        sel = set(self.app.selection)
        for k, it in self.items.items():
            it.setSelected(k in sel)
        self._updating = False

    def _sel(self):
        if self._updating:
            return
        res = [it.data(0, QtCore.Qt.UserRole) for it in self.selectedItems() if it.data(0, QtCore.Qt.UserRole)]
        self.app.set_selection([tuple(r) for r in res], from_outliner=True)


# ============================================================================ graph editor
class GraphCanvas(QtWidgets.QWidget):
    def __init__(self, editor):
        super().__init__()
        self.ed = editor
        self.app = editor.app
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.x0, self.x1 = 0.0, 120.0
        self.y0, self.y1 = -2.0, 2.0
        self.sel_keys = set()   # (ri, cid, key index)
        self.drag = None
        self.box = None
        self.last = None

    def tx(self, t):
        return (t - self.x0) / (self.x1 - self.x0) * self.width()

    def ty(self, v):
        return self.height() - (v - self.y0) / (self.y1 - self.y0) * self.height()

    def ft(self, x):
        return self.x0 + x / max(1, self.width()) * (self.x1 - self.x0)

    def fv(self, y):
        return self.y0 + (self.height() - y) / max(1, self.height()) * (self.y1 - self.y0)

    def curves(self):
        res = []
        s = self.app.scene
        for i, (ri, cid) in enumerate(self.ed.visible_cids()):
            c = s.rigs[ri].curves.get(cid)
            if c and c.keys:
                ch = s.rigs[ri].rig.channels[cid]
                res.append((ri, cid, c, ch, CURVE_COLORS[i % len(CURVE_COLORS)]))
        return res

    def disp(self, ch, v):
        return display_value(ch, v)

    def frame_all(self):
        cs = self.curves()
        if not cs:
            return
        ts = [k.t for _, _, c, _, _ in cs for k in c.keys]
        vs = [self.disp(ch, k.v) for _, _, c, ch, _ in cs for k in c.keys]
        if self.sel_keys:
            ts2, vs2 = [], []
            for ri, cid, c, ch, _ in cs:
                for i, k in enumerate(c.keys):
                    if (ri, cid, i) in self.sel_keys:
                        ts2.append(k.t); vs2.append(self.disp(ch, k.v))
            if ts2:
                ts, vs = ts2, vs2
        t0, t1 = min(ts), max(ts)
        v0, v1 = min(vs), max(vs)
        if t1 - t0 < 1: t0 -= 5; t1 += 5
        if v1 - v0 < 1e-3: v0 -= 1; v1 += 1
        pt = (t1 - t0) * 0.08; pv = (v1 - v0) * 0.12
        self.x0, self.x1, self.y0, self.y1 = t0 - pt, t1 + pt, v0 - pv, v1 + pv
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(42, 44, 48))
        # grid
        p.setPen(QtGui.QColor(60, 62, 68))
        def nice(span, px):
            raw = span / max(1, px / 60)
            mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
            for m in (1, 2, 5, 10):
                if raw <= m * mag:
                    return m * mag
            return 10 * mag
        st = nice(self.x1 - self.x0, self.width())
        t = math.floor(self.x0 / st) * st
        while t <= self.x1:
            x = self.tx(t)
            p.setPen(QtGui.QColor(60, 62, 68)); p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
            p.setPen(QtGui.QColor(120, 120, 125)); p.drawText(QtCore.QPointF(x + 2, self.height() - 4), "%g" % t)
            t += st
        sv = nice(self.y1 - self.y0, self.height())
        v = math.floor(self.y0 / sv) * sv
        while v <= self.y1:
            y = self.ty(v)
            p.setPen(QtGui.QColor(60, 62, 68)); p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
            p.setPen(QtGui.QColor(120, 120, 125)); p.drawText(QtCore.QPointF(2, y - 2), "%g" % round(v, 6))
            v += sv
        # current frame
        s = self.app.scene
        p.setPen(QtGui.QPen(QtGui.QColor(255, 220, 120, 160), 2))
        p.drawLine(QtCore.QPointF(self.tx(s.frame), 0), QtCore.QPointF(self.tx(s.frame), self.height()))
        # curves
        for ri, cid, c, ch, col in self.curves():
            path = QtGui.QPainterPath()
            n = max(2, self.width() // 3)
            for i in range(n + 1):
                t = self.x0 + (self.x1 - self.x0) * i / n
                y = self.ty(self.disp(ch, c.evaluate(t)))
                if i == 0:
                    path.moveTo(self.tx(t), y)
                else:
                    path.lineTo(self.tx(t), y)
            p.setPen(QtGui.QPen(col, 1.5))
            p.drawPath(path)
            for i, k in enumerate(c.keys):
                x, y = self.tx(k.t), self.ty(self.disp(ch, k.v))
                selected = (ri, cid, i) in self.sel_keys
                if selected:
                    # tangent handles (drag them to edit the slope; broken tangents are drawn in two colours)
                    for side in ("i", "o"):
                        hx, hy = self.handle_pos(ch, k, side)
                        col_h = QtGui.QColor(120, 200, 255) if (k.broken and side == "o") else QtGui.QColor(210, 210, 210)
                        p.setPen(QtGui.QPen(col_h, 1))
                        p.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(hx, hy))
                        p.setBrush(col_h)
                        p.drawEllipse(QtCore.QPointF(hx, hy), 3.5, 3.5)
                        p.setBrush(QtCore.Qt.NoBrush)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(255, 240, 80) if selected else QtGui.QColor(20, 20, 20))
                p.drawRect(QtCore.QRectF(x - 3, y - 3, 6, 6))
                p.setBrush(QtCore.Qt.NoBrush)
        if self.box:
            p.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine))
            p.drawRect(QtCore.QRectF(self.box[0], self.box[1]).normalized())
        p.end()

    HANDLE_PX = 45.0

    def handle_pos(self, ch, k, side):
        """Screen position of a key's tangent handle (fixed on-screen length)."""
        slope = k.islope if side == "i" else k.oslope
        sg = -1.0 if side == "i" else 1.0
        sx = self.width() / max(1e-9, self.x1 - self.x0)          # px per frame
        sy = self.height() / max(1e-9, self.y1 - self.y0)         # px per display unit
        dslope = slope * (57.29577951308232 if ch.kind == "angle" else 1.0)
        vx, vy = sx, -dslope * sy
        n = math.hypot(vx, vy) or 1.0
        x, y = self.tx(k.t), self.ty(self.disp(ch, k.v))
        return x + sg * vx / n * self.HANDLE_PX, y + sg * vy / n * self.HANDLE_PX

    def handle_at(self, pos):
        s = self.app.scene
        for ri, cid, i in self.sel_keys:
            c = s.rigs[ri].curves.get(cid)
            if c is None or i >= len(c.keys):
                continue
            ch = s.rigs[ri].rig.channels[cid]
            for side in ("i", "o"):
                hx, hy = self.handle_pos(ch, c.keys[i], side)
                if abs(hx - pos.x()) < 6 and abs(hy - pos.y()) < 6:
                    return (ri, cid, i, side)
        return None

    def key_at(self, pos):
        for ri, cid, c, ch, col in self.curves():
            for i, k in enumerate(c.keys):
                if abs(self.tx(k.t) - pos.x()) < 6 and abs(self.ty(self.disp(ch, k.v)) - pos.y()) < 6:
                    return (ri, cid, i)
        return None

    def mousePressEvent(self, e):
        self.last = e.position()
        if e.modifiers() & QtCore.Qt.AltModifier:
            return
        if e.button() == QtCore.Qt.LeftButton:
            h = self.handle_at(e.position())
            if h:
                self.app.scene.checkpoint()
                self.drag = {"handle": h}
                return
        if e.button() in (QtCore.Qt.LeftButton, QtCore.Qt.MiddleButton):
            hit = self.key_at(e.position()) if e.button() == QtCore.Qt.LeftButton else None
            if hit:
                if e.modifiers() & QtCore.Qt.ShiftModifier:
                    self.sel_keys ^= {hit}
                elif hit not in self.sel_keys:
                    self.sel_keys = {hit}
            if (hit or e.button() == QtCore.Qt.MiddleButton) and self.sel_keys:
                self.app.scene.checkpoint()
                s = self.app.scene
                orig = {}
                for ri, cid, i in self.sel_keys:
                    k = s.rigs[ri].curves[cid].keys[i]
                    orig[(ri, cid, i)] = (k.t, k.v)
                self.drag = {"start": e.position(), "orig": orig, "axis": None}
            else:
                if not (e.modifiers() & QtCore.Qt.ShiftModifier):
                    self.sel_keys = set()
                self.box = [e.position(), e.position()]
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = pos - (self.last or pos)
        self.last = pos
        if e.modifiers() & QtCore.Qt.AltModifier and e.buttons():
            if e.buttons() & QtCore.Qt.MiddleButton or e.buttons() & QtCore.Qt.LeftButton:
                dt = -d.x() / max(1, self.width()) * (self.x1 - self.x0)
                dv = d.y() / max(1, self.height()) * (self.y1 - self.y0)
                self.x0 += dt; self.x1 += dt; self.y0 += dv; self.y1 += dv
            elif e.buttons() & QtCore.Qt.RightButton:
                fx = 1 - d.x() * 0.006; fy = 1 + d.y() * 0.006
                cx = (self.x0 + self.x1) / 2; cy = (self.y0 + self.y1) / 2
                self.x0 = cx + (self.x0 - cx) * fx; self.x1 = cx + (self.x1 - cx) * fx
                self.y0 = cy + (self.y0 - cy) * fy; self.y1 = cy + (self.y1 - cy) * fy
            self.update()
            return
        if self.drag and "handle" in self.drag:
            s = self.app.scene
            ri, cid, i, side = self.drag["handle"]
            c = s.rigs[ri].curves[cid]
            ch = s.rigs[ri].rig.channels[cid]
            k = c.keys[i]
            dt = self.ft(pos.x()) - k.t
            dv = self.fv(pos.y()) - self.disp(ch, k.v)
            if side == "i":
                dt = min(dt, -1e-3)
            else:
                dt = max(dt, 1e-3)
            slope = dv / dt / (57.29577951308232 if ch.kind == "angle" else 1.0)
            if side == "i" or not k.broken:
                k.islope = slope; k.itype = "fixed"
            if side == "o" or not k.broken:
                k.oslope = slope; k.otype = "fixed"
            s.invalidate()
            self.app.pose_changed(False)
            self.update()
            return
        if self.drag:
            s = self.app.scene
            tot = pos - self.drag["start"]
            if self.drag["axis"] is None and tot.manhattanLength() > 5 and e.modifiers() & QtCore.Qt.ShiftModifier:
                self.drag["axis"] = "t" if abs(tot.x()) > abs(tot.y()) else "v"
            dt = tot.x() / max(1, self.width()) * (self.x1 - self.x0)
            dv = -tot.y() / max(1, self.height()) * (self.y1 - self.y0)
            if self.drag["axis"] == "t": dv = 0
            if self.drag["axis"] == "v": dt = 0
            dt = round(dt)
            touched = set()
            for (ri, cid, i), (t0, v0) in self.drag["orig"].items():
                c = s.rigs[ri].curves[cid]
                ch = s.rigs[ri].rig.channels[cid]
                k = c.keys[i]
                k.t = t0 + dt
                k.v = v0 + (math.radians(dv) if ch.kind == "angle" else dv)
                touched.add((ri, cid))
            for ri, cid in touched:
                c = s.rigs[ri].curves[cid]
                c._times = [k.t for k in c.keys]
                c.recompute()
            s.invalidate()
            self.app.pose_changed(False)
            self.update()
            return
        if self.box:
            self.box[1] = pos
            self.update()

    def mouseReleaseEvent(self, e):
        if self.drag and "handle" in self.drag:
            self.drag = None
            self.app.pose_changed(True)
            self.update()
            return
        if self.drag:
            s = self.app.scene
            # re-sort keys if order changed, keep selection consistent
            newsel = set()
            for ri, cid, i in self.sel_keys:
                newsel.add((ri, cid, s.rigs[ri].curves[cid].keys[i]))
            for ri, cid in {(a, b) for a, b, _ in self.sel_keys}:
                c = s.rigs[ri].curves[cid]
                c._sync(); c.recompute()
            self.sel_keys = {(ri, cid, s.rigs[ri].curves[cid].keys.index(k)) for ri, cid, k in newsel}
            self.drag = None
            self.app.pose_changed(True)
        if self.box:
            r = QtCore.QRectF(self.box[0], self.box[1]).normalized()
            for ri, cid, c, ch, col in self.curves():
                for i, k in enumerate(c.keys):
                    if r.contains(QtCore.QPointF(self.tx(k.t), self.ty(self.disp(ch, k.v)))):
                        self.sel_keys.add((ri, cid, i))
            self.box = None
        self.update()

    def wheelEvent(self, e):
        f = 0.85 if e.angleDelta().y() > 0 else 1 / 0.85
        mx = self.ft(e.position().x()); my = self.fv(e.position().y())
        if not (e.modifiers() & QtCore.Qt.ShiftModifier):
            self.x0 = mx + (self.x0 - mx) * f; self.x1 = mx + (self.x1 - mx) * f
        if not (e.modifiers() & QtCore.Qt.ControlModifier):
            self.y0 = my + (self.y0 - my) * f; self.y1 = my + (self.y1 - my) * f
        self.update()

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_F:
            self.frame_all()
        elif e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
        elif e.key() == QtCore.Qt.Key_B:
            self.set_broken(True)
        elif e.key() == QtCore.Qt.Key_U:
            self.set_broken(False)
        else:
            super().keyPressEvent(e)

    def delete_selected(self):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        by = {}
        for ri, cid, i in self.sel_keys:
            by.setdefault((ri, cid), []).append(i)
        for (ri, cid), idx in by.items():
            c = s.rigs[ri].curves[cid]
            for i in sorted(idx, reverse=True):
                del c.keys[i]
            c._sync(); c.recompute()
            if not c.keys:
                del s.rigs[ri].curves[cid]
        self.sel_keys = set()
        s.invalidate()
        self.app.pose_changed(True)

    def set_broken(self, broken):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        for ri, cid, i in self.sel_keys:
            k = s.rigs[ri].curves[cid].keys[i]
            k.broken = broken
            if not broken:     # unify: average the two slopes
                m = 0.5 * (k.islope + k.oslope)
                k.islope = k.oslope = m
                k.itype = k.otype = "fixed"
        s.invalidate()
        self.app.pose_changed(True)
        self.update()

    def set_tangent(self, typ):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        touched = set()
        for ri, cid, i in self.sel_keys:
            k = s.rigs[ri].curves[cid].keys[i]
            k.itype = k.otype = typ
            touched.add((ri, cid))
        for ri, cid in touched:
            s.rigs[ri].curves[cid].recompute()
        s.invalidate()
        self.app.pose_changed(True)
        self.update()


class GraphEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        left = QtWidgets.QVBoxLayout()
        self.list = QtWidgets.QListWidget()
        self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.list.itemSelectionChanged.connect(lambda: self.canvas.update())
        self.list.setMaximumWidth(230)
        left.addWidget(self.list)
        bar = QtWidgets.QHBoxLayout()
        for name in ("auto", "spline", "linear", "flat", "step"):
            b = QtWidgets.QPushButton(name)
            b.setToolTip("Set %s tangents on selected keys" % name)
            b.clicked.connect(lambda _=None, n=name: self.canvas.set_tangent(n))
            bar.addWidget(b)
        left.addLayout(bar)
        bar2 = QtWidgets.QHBoxLayout()
        for name, tip, fn in (("break", "Break tangents (in / out independent) - B", lambda: self.canvas.set_broken(True)),
                              ("unify", "Unify tangents - U", lambda: self.canvas.set_broken(False))):
            b = QtWidgets.QPushButton(name); b.setToolTip(tip); b.clicked.connect(fn)
            bar2.addWidget(b)
        left.addLayout(bar2)
        w = QtWidgets.QWidget(); w.setLayout(left); w.setMaximumWidth(260)
        lay.addWidget(w)
        self.canvas = GraphCanvas(self)
        lay.addWidget(self.canvas, 1)
        self.cids = []

    def refresh(self):
        s = self.app.scene
        cids = []
        for ri, name in self.app.selection:
            for cid in self.app.channels_of(ri, name):
                c = s.rigs[ri].curves.get(cid)
                if c and c.keys:
                    cids.append((ri, cid))
        if cids != self.cids:
            self.cids = cids
            self.list.clear()
            for ri, cid in cids:
                self.list.addItem(cid)
            self.canvas.sel_keys = set()
            self.canvas.frame_all()
        self.canvas.update()

    def visible_cids(self):
        rows = [self.list.row(i) for i in self.list.selectedItems()]
        if rows:
            return [self.cids[r] for r in sorted(rows)]
        return self.cids
