"""Maya time slider: key ticks of the selection, range selection and key editing.

Mouse (as in Maya):
  LMB click / drag ............ scrub (clears the range)
  Shift + LMB drag ............ select a time range (Shift + click: one frame); double click: the whole range
  LMB drag inside the range ... move its keys (whole frames; keys under them are replaced, like Maya)
  LMB drag on a range end ..... scale its keys around the other end
  MMB drag .................... change time keeping the current pose (then S keys it there)
  RMB ......................... Set Key, Cut / Copy / Paste / Delete, Snap, tangents, playback range
Keys shown: the channels selected in the Channel Box, else every channel of the selected controls.
"""
import math

from PySide6 import QtCore, QtGui, QtWidgets

from . import theme

# colours come from the palette (Windows > Settings/Preferences > Color Settings > Animation); Maya defaults:
# key tick (204, 40, 40), key on the current frame (255, 120, 120), selected range band (190, 50, 50, 90)
TANGENTS = ("auto", "spline", "clamped", "linear", "flat", "step")


class Timeline(QtWidgets.QWidget):
    frameChanged = QtCore.Signal(float)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumHeight(46)
        self.setMouseTracking(True)
        self.dragging = False
        self.range = None          # (first, last) selected frames, inclusive
        self._op = None            # current drag: dict(kind=scrub|select|move|scale-l|scale-r|hold, ...)
        self.clipboard = None      # {(ri, cid): [(dt, value, itype, otype, islope, oslope, broken)]}

    # ------------------------------------------------------------------ mapping
    # Maya: frame f is the cell [f, f + 1); its tick, number, key and the current-frame block start at the
    # cell's left edge
    def _x(self, f):
        s = self.app.scene
        w = self.width() - 20
        return 10 + (f - s.start) / max(1, s.end + 1 - s.start) * w

    def _f(self, x):
        s = self.app.scene
        w = self.width() - 20
        return s.start + (x - 10) / max(1, w) * (s.end + 1 - s.start)

    def _frame_px(self):
        s = self.app.scene
        return (self.width() - 20) / max(1, s.end + 1 - s.start)

    def _cell(self, f):
        """Whole-pixel cell of frame f: [x0, x1). Ticks, keys, the current frame and clicks all use the same
        rounded edges, so a key always sits exactly in its frame's cell."""
        return int(round(self._x(f))), int(round(self._x(f + 1)))

    def _rf(self, x):
        s = self.app.scene
        f = math.floor(self._f(x))
        x0, x1 = self._cell(f)
        if x < x0:
            f -= 1
        elif x >= x1:
            f += 1
        return int(max(s.start, min(s.end, f)))

    # ------------------------------------------------------------------ targets
    def targets(self):
        """(rig index, channel id) pairs whose keys the slider shows and edits."""
        cb = getattr(self.app, "channelbox", None)
        sel = cb.selected_cids() if cb is not None else []
        if sel:
            return sel
        out = []
        for ri, name in self.app.selection:
            if ri < len(self.app.scene.rigs):
                out.extend((ri, cid) for cid in self.app.channels_of(ri, name))
        return out

    def _curves(self):
        s = self.app.scene
        for ri, cid in self.targets():
            c = s.rigs[ri].curves.get(cid)
            if c is not None and c.keys:
                yield ri, cid, c

    def key_times(self):
        ts = set()
        for _ri, _cid, c in self._curves():
            ts.update(k.t for k in c.keys)
        return sorted(ts)

    def _span(self):
        """Frames the edit commands act on: the selected range, else the current frame."""
        if self.range:
            return self.range
        f = self.app.scene.frame
        return (f, f)

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        s = self.app.scene
        p.fillRect(self.rect(), theme.qcolor("tl_bg"))              # Maya time slider grey
        KEY, KEY_CUR = theme.qcolor("tl_key"), theme.qcolor("tl_key_cur")
        RANGE, RANGE_EDGE = theme.qcolor("tl_range_sel", 90), theme.qcolor("tl_range_sel").lighter(125)
        TICK, NUM = theme.qcolor("tl_ticks"), theme.qcolor("ui_text")
        h = self.height()
        p.fillRect(QtCore.QRectF(self._x(s.start), 0, self._x(s.end + 1) - self._x(s.start), h),
                   theme.qcolor("tl_range"))
        cached = getattr(s, "cache", {})
        for f in range(s.start, s.end + 1):                         # cache bar
            if f in cached:
                x0 = self._x(f); x1 = self._x(f + 1)
                p.fillRect(QtCore.QRectF(x0, h - 3, x1 - x0 + 0.5, 3), QtGui.QColor(70, 150, 90))
        span = max(1, s.end - s.start)
        step = 1
        for cand in (1, 2, 5, 10, 20, 50, 100, 200, 500):
            if (self.width() - 20) / (span / cand) > 40:
                step = cand
                break
        p.setPen(TICK)
        for f in range(s.start, s.end + 1):
            x = self._cell(f)[0] + 0.5
            if (f - s.start) % step == 0 or f == s.end:
                p.drawLine(QtCore.QPointF(x, h - 14), QtCore.QPointF(x, h - 3))
                p.setPen(NUM)
                p.drawText(QtCore.QPointF(x + 2, h - 16), str(f))
                p.setPen(TICK)
            elif step <= 5 or f % max(1, step // 5) == 0:
                p.drawLine(QtCore.QPointF(x, h - 8), QtCore.QPointF(x, h - 3))
        self._draw_audio(p, s, h)
        for bm in getattr(s, "bookmarks", []) or []:                # time slider bookmarks
            c = QtGui.QColor(*bm.get("color", (90, 140, 220)))
            x0 = self._x(bm["start"]); x1 = self._x(bm.get("end", bm["start"]) + 1)
            band = QtGui.QColor(c); band.setAlpha(70)
            p.fillRect(QtCore.QRectF(x0, 0, max(3.0, x1 - x0), h), band)
            p.fillRect(QtCore.QRectF(x0, 0, max(3.0, x1 - x0), 4), c)
            p.setPen(c.lighter(150))
            p.drawText(QtCore.QPointF(x0 + 3, 15), bm.get("name", ""))
        gd = getattr(s, "grease", None)                            # grease pencil frames
        if gd:
            for lay in gd.get("layers", []):
                if not lay.get("visible", True):
                    continue
                col = QtGui.QColor.fromRgbF(*lay.get("color", [1, 0.55, 0.1])[:3])
                for k in lay.get("frames", {}):
                    x = self._x(int(float(k)))
                    p.fillRect(QtCore.QRectF(x, 0, max(3.0, self._frame_px()), 5), col)
        fpx = self._frame_px()
        if self.range:                                              # selected range (red band, Maya)
            a, b = self.range
            x0 = self._cell(a)[0]; x1 = self._cell(b)[1]
            p.fillRect(QtCore.QRectF(x0, 0, x1 - x0, h), RANGE)
            p.setPen(QtGui.QPen(RANGE_EDGE, 1))
            p.drawRect(QtCore.QRectF(x0, 0, x1 - x0, h - 1))
            self._draw_handles(p, x0, x1, h, RANGE_EDGE)
        # key ticks (Maya): they fill their frame's cell when zoomed in, a 2 px line when zoomed out; whole pixels
        cur = s.frame
        for t in self.key_times():
            if abs(t - round(t)) < 1e-6:
                x0, x1 = self._cell(int(round(t)))
                kw = x1 - x0 - 1 if x1 - x0 >= 4 else 2
            else:                                                   # a key between frames: a thin line there
                x0, kw = int(round(self._x(t))), 2
            p.fillRect(QtCore.QRect(x0, 2, max(2, kw), h - 6), KEY_CUR if abs(t - cur) < 1e-6 else KEY)
        x0, x1 = self._cell(int(cur))                               # current frame block + number
        x, bw = x0, max(3, x1 - x0)
        p.fillRect(QtCore.QRect(x, 0, bw, h), theme.qcolor("tl_cursor", 120))
        p.setPen(QtGui.QColor(240, 240, 240) if theme.qcolor("tl_cursor").lightness() < 100 else QtGui.QColor(20, 20, 20))
        f_ = p.font(); f_.setBold(True); p.setFont(f_)
        p.drawText(QtCore.QPointF(x + bw + 3, 13), str(int(cur)))
        if self.range and self.range[0] != self.range[1]:          # range frame numbers
            p.setPen(QtGui.QColor(255, 220, 220))
            f_.setBold(False); p.setFont(f_)
            p.drawText(QtCore.QPointF(self._x(self.range[0]) + 2, h - 26), str(self.range[0]))
            t = str(self.range[1])
            p.drawText(QtCore.QPointF(self._x(self.range[1] + 1) - 4 - p.fontMetrics().horizontalAdvance(t), h - 26), t)
        p.end()

    def _draw_handles(self, p, x0, x1, h, edge):
        """Maya range handles: arrows at both ends (scale), a double arrow in the middle (move)."""
        y = h * 0.42
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(edge)
        for xe, d in ((x0, -1), (x1, 1)):
            xi = xe - d * 2
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(xi + d * 5, y), QtCore.QPointF(xi, y - 4),
                                           QtCore.QPointF(xi, y + 4)]))
        if x1 - x0 > 26:
            xm = (x0 + x1) / 2
            for d in (-1, 1):
                p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(xm + d * 9, y), QtCore.QPointF(xm + d * 3, y - 4),
                                               QtCore.QPointF(xm + d * 3, y + 4)]))
        p.setBrush(QtCore.Qt.NoBrush)

    def _draw_audio(self, p, s, h):
        au = getattr(s, "audio", None)
        if not (au and au.get("_peaks") is not None):
            return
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

    # ------------------------------------------------------------------ mouse
    def _zone(self, x):
        if not self.range:
            return None
        x0 = self._cell(self.range[0])[0]; x1 = self._cell(self.range[1])[1]
        tol = 6
        if abs(x - x0) <= tol and x1 - x0 > 2 * tol:
            return "scale-l"
        if abs(x - x1) <= tol and x1 - x0 > 2 * tol:
            return "scale-r"
        if x0 <= x <= x1:
            return "move"
        return None

    def mousePressEvent(self, e):
        x = e.position().x()
        mods = e.modifiers()
        if e.button() == QtCore.Qt.RightButton:
            self._menu(e.globalPosition().toPoint())
            return
        if e.button() == QtCore.Qt.MiddleButton:
            self._begin_hold()
            return
        if e.button() != QtCore.Qt.LeftButton:
            return
        self.dragging = True
        if mods & QtCore.Qt.ShiftModifier:
            f = self._rf(x)
            self._op = {"kind": "select", "anchor": f}
            self.range = (f, f)
            self.update()
            return
        zone = self._zone(x)
        if zone and self.key_times() and any(self.range[0] <= t <= self.range[1] for t in self.key_times()):
            self._begin_edit(zone, x)
            return
        self.range = None
        self._op = {"kind": "scrub"}
        self._last_scrub = None
        self._scrub(x)

    def mouseDoubleClickEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            s = self.app.scene
            self.range = (s.start, s.end)                  # Maya: double click selects the whole time range
            self._op = None
            self.update()

    def mouseMoveEvent(self, e):
        x = e.position().x()
        op = self._op
        if op is None:
            z = self._zone(x)
            self.setCursor(QtCore.Qt.SizeHorCursor if z in ("scale-l", "scale-r") else
                           QtCore.Qt.SizeAllCursor if z == "move" else QtCore.Qt.ArrowCursor)
            return
        k = op["kind"]
        if k == "scrub":
            self._scrub(x)
        elif k == "select":
            f = self._rf(x)
            a = op["anchor"]
            self.range = (min(a, f), max(a, f))
            self.update()
        elif k == "hold":
            self._hold_to(self._rf(x))
        elif k in ("move", "scale-l", "scale-r"):
            self._drag_edit(x)

    def mouseReleaseEvent(self, e):
        op = self._op
        self._op = None
        self.dragging = False
        if op is None:
            return
        if op["kind"] in ("move", "scale-l", "scale-r"):
            self.app.pose_changed(True)
            self.app.scene.invalidate()
        elif op["kind"] == "hold":
            self.app.pose_changed(False)
            self.app.status.showMessage("Pose carried to frame %d: press S to key it" % int(self.app.scene.frame), 4000)
        self.update()

    def _scrub(self, x):
        f = self._rf(x)
        if f == int(self.app.scene.frame) and getattr(self, "_last_scrub", None) == f:
            return                                    # same frame: nothing to evaluate again (steadier scrub)
        self._last_scrub = f
        self.frameChanged.emit(f)

    # ------------------------------------------------------------------ MMB: carry the pose
    def _begin_hold(self):
        s = self.app.scene
        self._op = {"kind": "hold", "values": {(ri, cid): s.current_value(ri, cid) for ri, cid in self.targets()}}

    def _hold_to(self, f):
        s = self.app.scene
        if int(f) != int(s.frame):
            self.app.goto(f)
        for (ri, cid), v in self._op["values"].items():
            if abs(s.rigs[ri].channel_value(cid, s.frame) - v) > 1e-9:
                s.set_value(ri, cid, v, autokey=False)
        self.app.viewport.update()
        self.app.channelbox.refresh()
        self.update()

    # ------------------------------------------------------------------ move / scale keys in the range
    def _begin_edit(self, kind, x):
        s = self.app.scene
        s.checkpoint()
        a, b = self.range
        orig = []
        for ri, cid, c in self._curves():
            inside = [(k, k.t) for k in c.keys if a - 1e-6 <= k.t <= b + 1e-6]
            outside = [k for k in c.keys if not (a - 1e-6 <= k.t <= b + 1e-6)]
            if inside:
                orig.append((ri, c, inside, outside))
        self._op = {"kind": kind, "x0": x, "range0": (a, b), "orig": orig, "rigs": sorted({o[0] for o in orig})}

    def _drag_edit(self, x):
        op = self._op
        a, b = op["range0"]
        fpx = max(1e-6, self._frame_px())
        if op["kind"] == "move":
            d = int(round((x - op["x0"]) / fpx))
            fn = lambda t: t + d
            na, nb = a + d, b + d
        else:
            # scale around the other end frame; the dragged end follows the mouse (whole frames, Maya)
            if op["kind"] == "scale-r":
                piv, end0 = a, b
            else:
                piv, end0 = b, a
            if end0 == piv:
                return
            end1 = end0 + (x - op["x0"]) / fpx
            if (end1 - piv) * (end0 - piv) <= 0:
                return
            fac = (end1 - piv) / (end0 - piv)
            fn = lambda t: piv + (t - piv) * fac
            na, nb = sorted((int(round(fn(a))), int(round(fn(b)))))
        for ri, c, inside, outside in op["orig"]:
            moved = {}
            for k, t0 in inside:
                k.t = float(int(round(fn(t0))))
                moved[k.t] = k                         # two keys on one frame: the later one wins
            keep = [k for k in outside if k.t not in moved]
            c.keys = keep + list(moved.values())
            c._sync(); c.recompute()
        self.range = (na, nb)
        self.app.scene.invalidate(rigs=op["rigs"])
        self.app.pose_changed(False)
        self.update()

    # ------------------------------------------------------------------ edit commands (also on the RMB menu)
    def _finish(self, rigs=None):
        self.app.scene.invalidate(rigs=sorted(rigs) if rigs else None)
        self.app.pose_changed(True)
        self.update()

    def set_key(self):
        s = self.app.scene
        s.checkpoint()
        by = {}
        for ri, cid in self.targets():
            by.setdefault(ri, []).append(cid)
        for ri, cids in by.items():
            s.set_key(ri, cids)
        self._finish(by)

    def copy_keys(self):
        a, b = self._span()
        clip = {}
        for ri, cid, c in self._curves():
            ks = [(k.t - a, k.v, k.itype, k.otype, k.islope, k.oslope, k.broken)
                  for k in c.keys if a - 1e-6 <= k.t <= b + 1e-6]
            if ks:
                clip[(ri, cid)] = ks
        self.clipboard = clip or self.clipboard
        return len(clip)

    def delete_keys(self):
        a, b = self._span()
        s = self.app.scene
        s.checkpoint()
        rigs = set()
        for ri, cid, c in self._curves():
            n = len(c.keys)
            c.keys = [k for k in c.keys if not (a - 1e-6 <= k.t <= b + 1e-6)]
            if len(c.keys) != n:
                c._sync(); c.recompute(); rigs.add(ri)
        self._finish(rigs)

    def cut_keys(self):
        self.copy_keys()
        self.delete_keys()

    def paste_keys(self, insert=False):
        """Paste at the current frame (replacing the keys in the pasted span; insert pushes later keys)."""
        if not self.clipboard:
            return
        from ..core.animation import AnimCurve, Key
        s = self.app.scene
        s.checkpoint()
        f = s.frame
        length = max((ks[-1][0] for ks in self.clipboard.values()), default=0)
        rigs = set()
        for (ri, cid), ks in self.clipboard.items():
            if ri >= len(s.rigs) or cid not in s.rigs[ri].rig.channels:
                continue
            inst = s.rigs[ri]
            c = inst.curves.get(cid)
            if c is None:
                c = inst.curves[cid] = AnimCurve()
            if insert:
                for k in c.keys:
                    if k.t >= f - 1e-6:
                        k.t += length + 1
            else:
                c.keys = [k for k in c.keys if not (f - 1e-6 <= k.t <= f + length + 1e-6)]
            for dt, v, it, ot, isl, osl, br in ks:
                c.keys.append(Key(f + dt, v, it, ot, isl, osl, br))
            c._sync(); c.recompute()
            rigs.add(ri)
        self._finish(rigs)

    def snap_keys(self):
        a, b = self._span() if self.range else (-math.inf, math.inf)
        s = self.app.scene
        s.checkpoint()
        rigs = set()
        for ri, cid, c in self._curves():
            byt = {}
            for k in c.keys:
                if a - 1e-6 <= k.t <= b + 1e-6:
                    k.t = float(round(k.t))
                byt[k.t] = k
            c.keys = list(byt.values())
            c._sync(); c.recompute(); rigs.add(ri)
        self._finish(rigs)

    def set_tangents(self, tangent):
        a, b = self._span() if self.range else (-math.inf, math.inf)
        s = self.app.scene
        s.checkpoint()
        rigs = set()
        for ri, cid, c in self._curves():
            for k in c.keys:
                if a - 1e-6 <= k.t <= b + 1e-6:
                    k.itype = k.otype = tangent
            c.recompute(); c.rev += 1; rigs.add(ri)
        self._finish(rigs)

    def range_to_playback(self):
        if self.range and self.range[1] > self.range[0]:
            s = self.app.scene
            s.start, s.end = self.range
            for w, v in (("start_spin", s.start), ("end_spin", s.end)):
                sp = getattr(self.app, w, None)
                if sp is not None:
                    sp.setValue(v)
            self.range = None
            s.invalidate()
            self.update()

    def _menu(self, pos):
        m = QtWidgets.QMenu(self)
        m.addAction("Set Key", self.set_key)
        m.addSeparator()
        m.addAction("Cut", self.cut_keys)
        m.addAction("Copy", self.copy_keys)
        pa = m.addAction("Paste", self.paste_keys); pa.setEnabled(bool(self.clipboard))
        pi = m.addAction("Paste Insert", lambda: self.paste_keys(True)); pi.setEnabled(bool(self.clipboard))
        m.addAction("Delete", self.delete_keys)
        m.addAction("Snap", self.snap_keys)
        m.addSeparator()
        tm = m.addMenu("Tangents")
        for t in TANGENTS:
            tm.addAction(t.capitalize() if t != "step" else "Stepped", lambda t=t: self.set_tangents(t))
        m.addSeparator()
        m.addAction("Select All", lambda: (setattr(self, "range", (self.app.scene.start, self.app.scene.end)), self.update()))
        sr = m.addAction("Set Range to Selection", self.range_to_playback)
        sr.setEnabled(bool(self.range and self.range[1] > self.range[0]))
        m.exec(pos)
