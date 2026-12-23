"""Maya time slider: key ticks of the selection, range selection and key editing.

Mouse (as in Maya):
  LMB click / drag ............ scrub (clears the range)
  Shift + LMB drag ............ select a time range (Shift + click: one frame); double click: the whole range
  LMB drag inside the range ... move its keys (whole frames; keys under them are replaced, like Maya)
  LMB drag on a range end ..... scale its keys around the other end
  MMB drag .................... change time keeping the current pose (then S keys it there)
  RMB ......................... Set Key, Cut / Copy / Paste / Delete, Snap, key colour, tangents, playback range
Whole frames by default; holding Ctrl while dragging gives sub-frames (Preferences > Time Slider can make it the
default: then Ctrl gives whole frames). Keys of time-warped channels show where they play.
Keys shown: the channels selected in the Channel Box, else every channel of the selected controls.
"""
import math

from PySide6 import QtCore, QtGui, QtWidgets

from . import prefs, theme

# colours come from the palette (Windows > Settings/Preferences > Color Settings > Animation); Maya defaults:
# key tick (204, 40, 40), key on the current frame (255, 120, 120), selected range band (190, 50, 50, 90)
TICKS = {None: ("tl_key", "tl_key_cur"), "green": ("tl_key_green", None), "yellow": ("tl_key_yellow", None)}
TANGENTS = ("auto", "spline", "clamped", "linear", "flat", "step")


class Timeline(QtWidgets.QWidget):
    frameChanged = QtCore.Signal(float)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumHeight(prefs.get("time/height"))
        prefs.changed.connect(self._pref)
        self.setMouseTracking(True)
        self.dragging = False
        self.range = None          # (first, last) selected frames, inclusive
        self._op = None            # current drag: dict(kind=scrub|select|move|scale-l|scale-r|hold, ...)
        self.clipboard = None      # {(ri, cid): [(dt, value, itype, otype, islope, oslope, broken)]}

    def _pref(self, key):
        if key == "time/height":
            h = prefs.get(key)
            self.setMinimumHeight(h)
            for w in (self.parentWidget(), self.parentWidget() and self.parentWidget().parentWidget()):
                if w is not None:
                    w.setMinimumHeight(h + 2)
        self.update()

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

    def _tf(self, x, mods=QtCore.Qt.NoModifier):
        """Frame under x: whole, or with tenths when sub-frames are on (Ctrl swaps them)."""
        sub = bool(mods & QtCore.Qt.ControlModifier) == bool(prefs.get("time/snap"))
        if not sub:
            return self._rf(x)
        s = self.app.scene
        f = round(max(s.start, min(s.end, self._f(x))), 1)
        return int(f) if f == int(f) else f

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
        return sorted(self.key_ticks())

    def _at(self, ri, cid, t):
        """Where a key shows (a time warp moves it)."""
        return self.app.scene.rigs[ri].unwt(t, cid)

    def key_ticks(self):
        """{frame: colour} of the keys shown; with several colours on a frame yellow wins, then green."""
        ts = {}
        rigs = self.app.scene.rigs
        for ri, cid, c in self._curves():
            r = rigs[ri]
            for k in c.keys:
                t = k.t if r.warp is None else r.unwt(k.t, cid)
                if k.tick and ts.get(t) != "yellow":
                    ts[t] = k.tick
                else:
                    ts.setdefault(t, None)
        return ts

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
        numbers = []
        p.setPen(TICK)
        for f in range(s.start, s.end + 1):
            x = self._cell(f)[0] + 0.5
            if (f - s.start) % step == 0 or f == s.end:
                p.drawLine(QtCore.QPointF(x, h - 14), QtCore.QPointF(x, h - 3))
                numbers.append((x + 2, str(f)))
            elif step <= 5 or f % max(1, step // 5) == 0:
                p.drawLine(QtCore.QPointF(x, h - 8), QtCore.QPointF(x, h - 3))
        if not prefs.get("time/numbersOnTop"):
            self._draw_numbers(p, numbers, h, NUM, None)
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
        width = prefs.get("time/keyWidth")
        under = []
        for t, tick in sorted(self.key_ticks().items()) if prefs.get("time/keyTicks") else ():
            if abs(t - round(t)) < 1e-6:
                x0, x1 = self._cell(int(round(t)))
                kw = x1 - x0 - 1 if x1 - x0 >= 4 else 2
            else:                                                   # a key between frames: a thin line there
                x0, kw = int(round(self._x(t))), 2
            if width:
                kw = min(kw, width)
            here = abs(t - cur) < 1e-6
            if tick:
                col = theme.qcolor(TICKS[tick][0])
                col = col.lighter(135) if here else col
            else:
                col = KEY_CUR if here else KEY
            kw = max(2, kw)
            p.fillRect(QtCore.QRect(x0, 2, kw, h - 6), col)
            under.append((x0, x0 + kw))
        if prefs.get("time/numbersOnTop"):
            self._draw_numbers(p, numbers, h, NUM, under)
        x0, x1 = self._cell(int(cur))                               # current frame block + number
        x, bw = x0, max(3, x1 - x0)
        p.fillRect(QtCore.QRect(x, 0, bw, h), theme.qcolor("tl_cursor", 120))
        if cur != int(cur):                                         # between frames: the exact place
            p.fillRect(QtCore.QRect(int(round(self._x(cur))), 0, 2, h), theme.qcolor("tl_cursor"))
        p.setPen(QtGui.QColor(240, 240, 240) if theme.qcolor("tl_cursor").lightness() < 100 else QtGui.QColor(20, 20, 20))
        f_ = p.font(); f_.setBold(True); p.setFont(f_)
        p.drawText(QtCore.QPointF(x + bw + 3, 13), "%g" % cur)
        if self.range and self.range[0] != self.range[1]:          # range frame numbers
            p.setPen(QtGui.QColor(255, 220, 220))
            f_.setBold(False); p.setFont(f_)
            p.drawText(QtCore.QPointF(self._x(self.range[0]) + 2, h - 26), "%g" % self.range[0])
            t = "%g" % self.range[1]
            p.drawText(QtCore.QPointF(self._x(self.range[1] + 1) - 4 - p.fontMetrics().horizontalAdvance(t), h - 26), t)
        p.end()

    def _draw_numbers(self, p, numbers, h, col, under):
        """Frame numbers. under: the key marks they sit on; there the number gets a dark outline to stay readable."""
        fm = p.fontMetrics()
        p.setPen(col)
        for x, t in numbers:
            w = fm.horizontalAdvance(t)
            if under and any(a < x + w and b > x for a, b in under):
                path = QtGui.QPainterPath()
                path.addText(QtCore.QPointF(x, h - 16), p.font(), t)
                p.setRenderHint(QtGui.QPainter.Antialiasing, True)
                p.strokePath(path, QtGui.QPen(QtGui.QColor(0, 0, 0, 210), 3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                p.fillPath(path, QtGui.QColor(255, 255, 255))
                p.setRenderHint(QtGui.QPainter.Antialiasing, False)
            else:
                p.drawText(QtCore.QPointF(x, h - 16), t)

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
            sc = self.app.scene
            self._op = {"kind": "select", "anchor": f, "frame": sc.frame, "pending": dict(sc.pending)}
            self.range = (f, f)
            self._last_scrub = None
            self._scrub(x)                                 # the shot follows the mouse, to see where to stop
            self.update()
            return
        zone = self._zone(x)
        if zone and self.key_times() and any(self.range[0] <= t <= self.range[1] for t in self.key_times()):
            self._begin_edit(zone, x)
            return
        self.range = None
        self._op = {"kind": "scrub"}
        self._last_scrub = None
        self._scrub(x, mods)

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
            self._scrub(x, e.modifiers())
        elif k == "select":
            f = self._rf(x)
            a = op["anchor"]
            self.range = (min(a, f), max(a, f))
            self._scrub(x)
            self.update()
        elif k == "hold":
            self._hold_to(self._tf(x, e.modifiers()))
        elif k in ("move", "scale-l", "scale-r"):
            self._drag_edit(x, e.modifiers())

    def mouseReleaseEvent(self, e):
        op = self._op
        self._op = None
        self.dragging = False
        if op is None:
            return
        if op["kind"] in ("move", "scale-l", "scale-r"):
            self.app.pose_changed(True)
            self.app.scene.invalidate()
        elif op["kind"] == "select" and op["pending"]:
            # a pose that is not keyed yet: selecting keys does not lose it
            s = self.app.scene
            self.app.goto(op["frame"])
            for (ri, cid), v in op["pending"].items():
                s.set_value(ri, cid, v, autokey=False)
            self.app.pose_changed(False)
        elif op["kind"] == "hold":
            self._end_hold(op)
            self.app.pose_changed(False)
            self.app.status.showMessage("Pose carried to frame %g: press S to key it" % self.app.scene.frame, 4000)
        self.update()

    def _scrub(self, x, mods=QtCore.Qt.NoModifier):
        f = self._tf(x, mods)
        if f == self.app.scene.frame and getattr(self, "_last_scrub", None) == f:
            return                                    # same frame: nothing to evaluate again (steadier scrub)
        self._last_scrub = f
        self.frameChanged.emit(f)

    # ------------------------------------------------------------------ MMB: carry the pose
    def _begin_hold(self):
        """Maya: middle-drag on the time slider changes the time without evaluating the animation. The whole pose
        stays (every animated channel of every rig, not only the selection) and S keys it on the new frame."""
        s = self.app.scene
        held = dict(s.pending)
        for ri, inst in enumerate(s.rigs):
            cids = set()
            for lc in inst.layer_curves:
                cids.update(cid for cid, c in lc.items() if c.keys)
            for cid in cids:
                if (ri, cid) not in held and cid in inst.rig.channels:
                    held[(ri, cid)] = s.current_value(ri, cid)
        self._op = {"kind": "hold", "values": held, "from": s.frame}

    def _hold_to(self, f):
        s = self.app.scene
        if f != s.frame:
            self.app.goto(f)                      # clears the unkeyed values: the held pose goes back in at once
        s.pending.update(self._op["values"])    # unkeyed values: the display evaluates them live, no cache to drop
        self.app.viewport.update()
        self.app.channelbox.refresh()
        self.update()

    def _end_hold(self, op):
        """Keep as unkeyed edits only what differs from the new frame's animation (the Channel Box shows those)."""
        s = self.app.scene
        held = op["values"]
        s.pending.clear()
        for (ri, cid), v in held.items():
            if abs(s.rigs[ri].channel_value(cid, s.frame) - v) > 1e-9:
                s.pending[(ri, cid)] = v

    # ------------------------------------------------------------------ move / scale keys in the range
    def _begin_edit(self, kind, x):
        s = self.app.scene
        s.checkpoint()
        a, b = self.range
        orig = []
        for ri, cid, c in self._curves():
            at = [(k, self._at(ri, cid, k.t)) for k in c.keys]
            last = b + (0.999 if b == int(b) else 0.0)               # the cell of the last frame, sub-frames included
            inside = [(k, t) for k, t in at if a - 1e-6 <= t <= last]
            outside = [k for k, t in at if not (a - 1e-6 <= t <= last)]
            if inside:
                orig.append((ri, cid, c, inside, outside))
        self._op = {"kind": kind, "x0": x, "range0": (a, b), "orig": orig, "rigs": sorted({o[0] for o in orig})}

    def _drag_edit(self, x, mods=QtCore.Qt.NoModifier):
        op = self._op
        sub = bool(mods & QtCore.Qt.ControlModifier) == bool(prefs.get("time/snap"))
        rnd = (lambda t: round(t, 1)) if sub else (lambda t: int(round(t)))
        a, b = op["range0"]
        fpx = max(1e-6, self._frame_px())
        if op["kind"] == "move":
            d = rnd((x - op["x0"]) / fpx)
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
            na, nb = sorted((rnd(fn(a)), rnd(fn(b))))
        rigs = self.app.scene.rigs
        for ri, cid, c, inside, outside in op["orig"]:
            moved = {}
            for k, t0 in inside:
                k.t = float(rigs[ri].wt(rnd(fn(t0)), cid))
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
            ks = [(self._at(ri, cid, k.t) - a, k.v, k.itype, k.otype, k.islope, k.oslope, k.broken, k.tick)
                  for k in self._within(ri, cid, c, a, b)]
            if ks:
                clip[(ri, cid)] = ks
        self.clipboard = clip or self.clipboard
        return len(clip)

    def _within(self, ri, cid, c, a, b):
        """Keys of a curve that show in [a, b]; a whole frame includes its sub-frames when it is a range end."""
        hi = b + (0.999 if self.range and b == int(b) else 1e-6)
        return [k for k in c.keys if a - 1e-6 <= self._at(ri, cid, k.t) <= hi]

    def color_keys(self, tick):
        """Colour of the keys of the selected range (or the current frame): None red, "green", "yellow". Maya gets
        them as breakdown (green) and special (yellow) keys."""
        s = self.app.scene
        s.checkpoint()
        a, b = self._span()
        n = 0
        for ri, cid, c in self._curves():
            for k in self._within(ri, cid, c, a, b):
                k.tick = tick
                n += 1
                c.rev += 1
        self._finish()
        if not n:
            self.app.status.showMessage("No keys here: select controls with keys on this frame or Shift + drag a range", 4000)
        return n

    def delete_keys(self):
        a, b = self._span()
        s = self.app.scene
        s.checkpoint()
        rigs = set()
        for ri, cid, c in self._curves():
            n = len(c.keys)
            gone = {id(k) for k in self._within(ri, cid, c, a, b)}
            c.keys = [k for k in c.keys if id(k) not in gone]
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
            at = {id(k): inst.unwt(k.t, cid) for k in c.keys}
            if insert:
                for k in c.keys:
                    if at[id(k)] >= f - 1e-6:
                        k.t = float(inst.wt(at[id(k)] + length + 1, cid))
            else:
                c.keys = [k for k in c.keys if not (f - 1e-6 <= at[id(k)] <= f + length + 1e-6)]
            for dt, v, it, ot, isl, osl, br, tick in ks:
                c.keys.append(Key(inst.wt(f + dt, cid), v, it, ot, isl, osl, br, tick=tick))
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
                t = self._at(ri, cid, k.t)
                if a - 1e-6 <= t <= b + 0.999:
                    k.t = float(s.rigs[ri].wt(int(round(t)), cid))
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
                if a - 1e-6 <= self._at(ri, cid, k.t) <= b + 0.999:
                    k.itype = k.otype = tangent
            c.recompute(); c.rev += 1; rigs.add(ri)
        self._finish(rigs)

    def range_to_playback(self):
        if self.range and self.range[1] > self.range[0]:
            s = self.app.scene
            s.start, s.end = int(self.range[0]), int(self.range[1])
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
        m.addAction("Snap (keys to whole frames)", self.snap_keys)
        m.addSeparator()
        cm = m.addMenu("Key Color")
        for tick, label in ((None, "Red (key)"), ("green", "Green (Maya breakdown)"), ("yellow", "Yellow (Maya special)")):
            px = QtGui.QPixmap(12, 12); px.fill(theme.qcolor(TICKS[tick][0]))
            cm.addAction(QtGui.QIcon(px), label, lambda t=tick: self.color_keys(t))
        if hasattr(self.app, "timewarp_menu"):
            self.app.timewarp_menu(m.addMenu("Time Warp"))
        tm = m.addMenu("Tangents")
        for t in TANGENTS:
            tm.addAction(t.capitalize() if t != "step" else "Stepped", lambda t=t: self.set_tangents(t))
        m.addSeparator()
        m.addAction("Select All", lambda: (setattr(self, "range", (self.app.scene.start, self.app.scene.end)), self.update()))
        sr = m.addAction("Set Range to Selection", self.range_to_playback)
        sr.setEnabled(bool(self.range and self.range[1] > self.range[0]))
        if hasattr(self.app, "open_preferences"):
            m.addSeparator()
            m.addAction("Preferences…", lambda: self.app.open_preferences("Time Slider"))
        m.exec(pos)
