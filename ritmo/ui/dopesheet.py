"""Dope Sheet (Maya / Rumba): keys of the selected controls over time, one summary row per control (click its
name to expand one row per channel).

Click a key: select it (Shift: add / toggle) · drag on empty space: box select · drag selected keys: move them by
whole frames (keys underneath are replaced) · Delete: delete · wheel: zoom · middle drag: pan · click the ruler:
go to that frame · F: frame the keys.
"""
import math

from PySide6 import QtCore, QtGui, QtWidgets

from . import theme

NAME_W = 180
ROW_H = 18
HEAD_H = 22


class DopeSheet(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.setMinimumHeight(120)
        self.expanded = set()          # (ri, control)
        self.sel = set()               # (ri, cid, t)
        self.view = None               # (f0, f1) visible frames
        self.scroll = 0
        self._drag = None

    # ------------------------------------------------------------------ rows
    def rows(self):
        """[(kind, ri, name, cids)]: "ctrl" summary rows and "chan" rows under expanded controls."""
        out = []
        for ri, name in self.app.selection:
            if ri >= len(self.app.scene.rigs):
                continue
            cids = [c for c in self.app.channels_of(ri, name)]
            out.append(("ctrl", ri, name, cids))
            if (ri, name) in self.expanded:
                for c in cids:
                    cv = self.app.scene.rigs[ri].curves.get(c)
                    if cv is not None and cv.keys:
                        out.append(("chan", ri, c, [c]))
        return out

    def _range(self):
        s = self.app.scene
        if self.view is None:
            return float(s.start) - 0.5, float(s.end) + 0.5
        return self.view

    def _x(self, f):
        f0, f1 = self._range()
        return NAME_W + (f - f0) / max(f1 - f0, 1e-6) * (self.width() - NAME_W)

    def _f(self, x):
        f0, f1 = self._range()
        return f0 + (x - NAME_W) / max(self.width() - NAME_W, 1) * (f1 - f0)

    def _row_y(self, i):
        return HEAD_H + i * ROW_H - self.scroll

    def _keys_of(self, row):
        kind, ri, name, cids = row
        inst = self.app.scene.rigs[ri]
        ts = {}
        for c in cids:
            cv = inst.curves.get(c)
            if cv is None:
                continue
            for k in cv.keys:
                ts.setdefault(k.t, []).append(c)
        return ts

    # ------------------------------------------------------------------ paint
    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(43, 43, 43))
        s = self.app.scene
        f0, f1 = self._range()
        w = self.width()
        # ruler
        p.fillRect(QtCore.QRect(0, 0, w, HEAD_H), QtGui.QColor(58, 58, 58))
        span = max(f1 - f0, 1)
        step = 1
        for cand in (1, 2, 5, 10, 20, 50, 100, 200, 500):
            if (w - NAME_W) / (span / cand) > 40:
                step = cand
                break
        p.setPen(QtGui.QColor(150, 150, 150))
        for fr in range(int(math.ceil(f0)), int(f1) + 1):
            x = self._x(fr)
            if fr % step == 0:
                p.setPen(QtGui.QColor(70, 70, 70)); p.drawLine(QtCore.QPointF(x, HEAD_H), QtCore.QPointF(x, self.height()))
                p.setPen(QtGui.QColor(190, 190, 190)); p.drawText(QtCore.QPointF(x + 2, 15), str(fr))
        # rows
        rows = self.rows()
        for i, row in enumerate(rows):
            y = self._row_y(i)
            if y + ROW_H < HEAD_H or y > self.height():
                continue
            kind, ri, name, cids = row
            p.fillRect(QtCore.QRectF(0, y, w, ROW_H), QtGui.QColor(50, 50, 50) if kind == "ctrl" else QtGui.QColor(46, 46, 46))
            p.setPen(QtGui.QColor(36, 36, 36)); p.drawLine(QtCore.QPointF(0, y + ROW_H), QtCore.QPointF(w, y + ROW_H))
            p.setPen(QtGui.QColor(225, 225, 225) if kind == "ctrl" else QtGui.QColor(175, 175, 175))
            label = ("▾ " if (ri, name) in self.expanded else "▸ ") + name if kind == "ctrl" else "      " + name.split(".", 1)[1]
            p.drawText(QtCore.QRectF(4, y, NAME_W - 8, ROW_H), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft,
                       p.fontMetrics().elidedText(label, QtCore.Qt.ElideRight, NAME_W - 8))
            for t, cs in self._keys_of(row).items():
                x = self._x(t)
                if x < NAME_W - 4 or x > w + 4:
                    continue
                on = all((ri, c, t) in self.sel for c in cs)
                part = any((ri, c, t) in self.sel for c in cs)
                col = QtGui.QColor(240, 210, 60) if on else (QtGui.QColor(200, 160, 60) if part else
                                                            (QtGui.QColor(20, 20, 20) if kind == "ctrl" else QtGui.QColor(110, 110, 110)))
                if not on and not part:                  # the key's own colour (time slider > Key Color)
                    ticks = {k.tick for c in cs for k in [self.app.scene.rigs[ri].curves[c].key_at(t)] if k is not None} \
                        if any(c in self.app.scene.rigs[ri].curves for c in cs) else set()
                    tick = "yellow" if "yellow" in ticks else "green" if "green" in ticks else None
                    if tick:
                        col = theme.qcolor("tl_key_" + tick)
                r = 5.0 if kind == "ctrl" else 4.0
                cy = y + ROW_H / 2
                p.setPen(QtGui.QPen(QtGui.QColor(150, 150, 150), 1)); p.setBrush(col)
                p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, cy - r), QtCore.QPointF(x + r, cy),
                                               QtCore.QPointF(x, cy + r), QtCore.QPointF(x - r, cy)]))
        p.fillRect(QtCore.QRect(0, 0, NAME_W, HEAD_H), QtGui.QColor(58, 58, 58))
        p.setPen(QtGui.QColor(160, 160, 160)); p.drawText(QtCore.QPointF(6, 15), "Dope Sheet")
        # current frame
        x = self._x(s.frame)
        p.setPen(QtGui.QPen(QtGui.QColor(220, 60, 60), 2)); p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
        if self._drag and self._drag["kind"] == "box":
            a, b = self._drag["a"], self._drag["b"]
            p.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1, QtCore.Qt.DashLine)); p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(QtCore.QRectF(a, b).normalized())
        if not rows:
            p.setPen(QtGui.QColor(150, 150, 150))
            p.drawText(self.rect().adjusted(NAME_W, HEAD_H, 0, 0), QtCore.Qt.AlignCenter, "Select controls to see their keys")
        p.end()

    # ------------------------------------------------------------------ hit tests
    def _hit(self, pos):
        rows = self.rows()
        i = int((pos.y() - HEAD_H + self.scroll) // ROW_H)
        if i < 0 or i >= len(rows):
            return None, None
        row = rows[i]
        best = None
        for t, cs in self._keys_of(row).items():
            d = abs(self._x(t) - pos.x())
            if d <= 6 and (best is None or d < best[0]):
                best = (d, t, cs)
        return row, (None if best is None else (best[1], best[2]))

    def _keys_in_rect(self, r):
        out = set()
        rows = self.rows()
        for i, row in enumerate(rows):
            y = self._row_y(i) + ROW_H / 2
            if not (r.top() <= y <= r.bottom()):
                continue
            for t, cs in self._keys_of(row).items():
                if r.left() <= self._x(t) <= r.right():
                    out.update((row[1], c, t) for c in cs)
        return out

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, e):
        pos = e.position()
        if e.button() == QtCore.Qt.MiddleButton:
            self._drag = {"kind": "pan", "x": pos.x(), "view": self._range()}
            return
        if e.button() != QtCore.Qt.LeftButton:
            return
        if pos.y() < HEAD_H and pos.x() > NAME_W:
            self.app.goto(int(round(self._f(pos.x()))))
            self._drag = {"kind": "scrub"}
            return
        row, hit = self._hit(pos)
        if row is not None and pos.x() < NAME_W and row[0] == "ctrl":
            k = (row[1], row[2])
            self.expanded.symmetric_difference_update({k})
            self.update()
            return
        shift = bool(e.modifiers() & QtCore.Qt.ShiftModifier)
        if hit is None:
            if not shift:
                self.sel = set()
            self._drag = {"kind": "box", "a": pos, "b": pos, "add": shift}
            self.update()
            return
        t, cs = hit
        keys = {(row[1], c, t) for c in cs}
        if shift:
            if keys <= self.sel:
                self.sel -= keys
            else:
                self.sel |= keys
        elif not keys <= self.sel:
            self.sel = keys
        self.update()
        if self.sel and keys <= self.sel:
            self._begin_move(pos)

    def mouseMoveEvent(self, e):
        d = self._drag
        if d is None:
            return
        pos = e.position()
        if d["kind"] == "pan":
            f0, f1 = d["view"]
            df = (pos.x() - d["x"]) / max(self.width() - NAME_W, 1) * (f1 - f0)
            self.view = (f0 - df, f1 - df)
        elif d["kind"] == "scrub":
            self.app.goto(int(round(self._f(pos.x()))))
        elif d["kind"] == "box":
            d["b"] = pos
        elif d["kind"] == "move":
            self._move_to(pos)
        self.update()

    def mouseReleaseEvent(self, e):
        d = self._drag
        self._drag = None
        if d is None:
            return
        if d["kind"] == "box":
            r = QtCore.QRectF(d["a"], d["b"]).normalized()
            got = self._keys_in_rect(r)
            self.sel = (self.sel | got) if d.get("add") else got
        elif d["kind"] == "move" and d.get("moved"):
            self.app.pose_changed(True)
        self.update()

    def wheelEvent(self, e):
        f0, f1 = self._range()
        c = self._f(e.position().x()) if e.position().x() > NAME_W else (f0 + f1) / 2
        k = 0.85 if e.angleDelta().y() > 0 else 1 / 0.85
        self.view = (c + (f0 - c) * k, c + (f1 - c) * k)
        self.update()

    def keyPressEvent(self, e):
        if e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
        elif e.key() == QtCore.Qt.Key_F:
            self.view = None
            self.update()
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------------ edits
    def _begin_move(self, pos):
        s = self.app.scene
        s.checkpoint()
        by = {}
        for ri, cid, t in self.sel:
            by.setdefault((ri, cid), set()).add(t)
        orig = []
        for (ri, cid), ts in by.items():
            c = s.rigs[ri].curves.get(cid)
            if c is None:
                continue
            inside = [(k, k.t) for k in c.keys if any(abs(k.t - t) < 1e-6 for t in ts)]
            outside = [k for k in c.keys if not any(abs(k.t - t) < 1e-6 for t in ts)]
            orig.append((ri, cid, c, inside, outside))
        self._drag = {"kind": "move", "x": pos.x(), "orig": orig, "df": 0, "moved": False}

    def _move_to(self, pos):
        d = self._drag
        fpx = (self.width() - NAME_W) / max(self._range()[1] - self._range()[0], 1e-6)
        df = int(round((pos.x() - d["x"]) / fpx))
        if df == d["df"]:
            return
        d["df"] = df
        d["moved"] = True
        rigs = set()
        sel = set()
        for ri, cid, c, inside, outside in d["orig"]:
            moved = {}
            for k, t0 in inside:
                k.t = float(t0 + df)
                moved[k.t] = k
                sel.add((ri, cid, k.t))
            c.keys = [k for k in outside if k.t not in moved] + list(moved.values())
            c._sync(); c.recompute()
            rigs.add(ri)
        self.sel = sel
        self.app.scene.invalidate(rigs=sorted(rigs))
        self.app.pose_changed(False)

    def delete_selected(self):
        if not self.sel:
            return
        s = self.app.scene
        s.checkpoint()
        rigs = set()
        by = {}
        for ri, cid, t in self.sel:
            by.setdefault((ri, cid), set()).add(t)
        for (ri, cid), ts in by.items():
            c = s.rigs[ri].curves.get(cid)
            if c is None:
                continue
            c.keys = [k for k in c.keys if not any(abs(k.t - t) < 1e-6 for t in ts)]
            c._sync(); c.recompute()
            rigs.add(ri)
        self.sel = set()
        s.invalidate(rigs=sorted(rigs))
        self.app.pose_changed(True)
        self.update()
