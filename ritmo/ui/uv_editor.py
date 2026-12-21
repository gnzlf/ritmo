"""UV Editor (Maya: Windows > Modeling Editors > UV Editor).

Follows the selection: polygon models made in toolanim can be edited; rig meshes and environments show the UVs and
the texture of their file (view only, see uvview).

Shows the UVs of the selected models over the 0-1 tile (grid, checker or the material's texture), selects UVs,
edges, faces or shells (F9 / F10 / F11 / shell button, Shift toggles, Ctrl removes, drag a box), moves, rotates
and scales them (Q / W / E / R, the manipulator or the middle mouse), and runs the UV menu: Planar / Cylindrical /
Spherical / Automatic projections, Cut / Sew / Move and Sew / Merge / Create Shell, Unfold, Layout, Normalize,
Flip, Rotate. Alt + middle mouse pans, Alt + right mouse or the wheel zooms, F frames the selection, A all.
Every change is undoable (Ctrl+Z).
"""
import math
import os

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from . import uvview
from .dragfield import DragSpin
from ..core import uvs as uvm

SEL = QtGui.QColor(255, 140, 26)
EDGE = QtGui.QColor(200, 215, 235)
BORDER = QtGui.QColor(235, 245, 255)
UVPT = QtGui.QColor(190, 90, 230)
FRONT = QtGui.QColor(70, 110, 220, 70)
BACK = QtGui.QColor(220, 60, 60, 80)


class UVCanvas(QtWidgets.QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMinimumSize(420, 420)
        self.zoom = 380.0                 # pixels per UV unit
        self.pan = QtCore.QPointF(0.5, 0.5)
        self.drag = None
        self.hover = None
        self._img = (None, None)
        self.geo_painter = uvview.Painter()

    # -------------------------------------------------------------- coordinates
    def to_px(self, u, v):
        return QtCore.QPointF(self.width() / 2 + (u - self.pan.x()) * self.zoom,
                              self.height() / 2 - (v - self.pan.y()) * self.zoom)

    def to_uv(self, p):
        return np.array([self.pan.x() + (p.x() - self.width() / 2) / self.zoom,
                         self.pan.y() - (p.y() - self.height() / 2) / self.zoom])

    def px_array(self, U):
        return np.c_[self.width() / 2 + (U[:, 0] - self.pan.x()) * self.zoom,
                     self.height() / 2 - (U[:, 1] - self.pan.y()) * self.zoom]

    def frame(self, sel_only=False):
        pts = []
        for name, md in self.ed.meshes():
            U, fuv = uvm.arrays(md)
            ids = self.ed.sel_ids(name, md) if sel_only else range(len(U))
            ids = list(ids)
            if ids:
                pts.append(U[ids])
        for _n, d in self.ed.geo:                       # geometry of a file: no UV selection, always whole
            pts.append(np.array([d["lo"], d["hi"]]))
        if not pts:
            self.pan, self.zoom = QtCore.QPointF(0.5, 0.5), min(self.width(), self.height()) * 0.85
        else:
            P = np.vstack(pts)
            lo, hi = P.min(0), P.max(0)
            if sel_only is False:
                lo, hi = np.minimum(lo, 0), np.maximum(hi, 1)
            c = (lo + hi) / 2
            span = max(float((hi - lo).max()), 1e-3)
            self.pan = QtCore.QPointF(*c)
            self.zoom = min(self.width(), self.height()) * 0.85 / span
        self.update()

    # -------------------------------------------------------------- background image
    def _texture_image(self, tile=1001):
        """The image of one UDIM tile (tex.<UDIM>.png or tex.1001.png with its sibling tiles), cached."""
        path, dirs = self.ed.image_source()
        if self._img[0] != (path, tuple(dirs)):
            self._img = ((path, tuple(dirs)), {})
        cache = self._img[1]
        if tile in cache:
            return cache[tile]
        img = None
        if path:
            from .textures import resolve_path, udim_pattern
            p = resolve_path(path, dirs)
            if p:
                p = udim_pattern(p) if tile != 1001 else p
                p = p.replace("<UDIM>", str(tile))
                q = QtGui.QImage(p) if os.path.exists(p) else QtGui.QImage()
                if not q.isNull():
                    if max(q.width(), q.height()) > 1024:
                        q = q.scaled(1024, 1024, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                    img = q
        cache[tile] = img
        return img

    def _visible_tiles(self):
        lo, hi = self.to_uv(QtCore.QPointF(0, self.height())), self.to_uv(QtCore.QPointF(self.width(), 0))
        out = []
        for tv in range(max(0, int(math.floor(lo[1]))), min(99, int(math.floor(hi[1]))) + 1):
            for tu in range(max(0, int(math.floor(lo[0]))), min(9, int(math.floor(hi[0]))) + 1):
                out.append((tu, tv))
        return out[:200]

    # -------------------------------------------------------------- paint
    def paintEvent(self, ev):
        ed = self.ed
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(43, 43, 43))
        o, one = self.to_px(0, 0), self.to_px(1, 1)
        tile = QtCore.QRectF(QtCore.QPointF(o.x(), one.y()), QtCore.QPointF(one.x(), o.y()))
        used = set()
        for _n, md in ed.meshes():
            used |= uvm.tiles_used(md)
        for _n, d in ed.geo:
            used |= d["tiles"]
        if ed.show_image:
            p.setOpacity(ed.image_dim)
            for tu, tv in self._visible_tiles():
                num = 1001 + tu + 10 * tv
                img = self._texture_image(num) if (num == 1001 or num in used) else None
                if img is not None:
                    a, b = self.to_px(tu, tv + 1), self.to_px(tu + 1, tv)
                    p.drawImage(QtCore.QRectF(a, b), img)
            p.setOpacity(1.0)
        if ed.show_checker:
            p.setPen(QtCore.Qt.NoPen)
            n = 8
            for i in range(n):
                for j in range(n):
                    if (i + j) % 2:
                        a, b = self.to_px(i / n, (j + 1) / n), self.to_px((i + 1) / n, j / n)
                        p.fillRect(QtCore.QRectF(a, b), QtGui.QColor(255, 255, 255, 45))
        # grid (Maya: every 0.1, the 0-1 tile darker, UDIM tiles around)
        if ed.show_grid:
            lo, hi = self.to_uv(QtCore.QPointF(0, self.height())), self.to_uv(QtCore.QPointF(self.width(), 0))
            step = 0.1 if self.zoom > 120 else 1.0
            p.setPen(QtGui.QPen(QtGui.QColor(70, 70, 70), 1))
            u = math.floor(lo[0] / step) * step
            while u <= hi[0]:
                x = self.to_px(u, 0).x()
                p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
                u += step
            v = math.floor(lo[1] / step) * step
            while v <= hi[1]:
                y = self.to_px(0, v).y()
                p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
                v += step
            p.setPen(QtGui.QPen(QtGui.QColor(105, 105, 105), 1))
            for k in range(int(math.floor(lo[0])), int(math.ceil(hi[0])) + 1):
                x = self.to_px(k, 0).x()
                p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
            for k in range(int(math.floor(lo[1])), int(math.ceil(hi[1])) + 1):
                y = self.to_px(0, k).y()
                p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
        p.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20), 2))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(tile)
        p.setPen(QtGui.QColor(150, 150, 150))
        for tu, tv in self._visible_tiles():             # UDIM numbers (tiles with UVs brighter)
            num = 1001 + tu + 10 * tv
            if num == 1001 or num in used or self.zoom > 60:
                p.setPen(QtGui.QColor(230, 200, 90) if num in used else QtGui.QColor(130, 130, 130))
                p.drawText(self.to_px(tu, tv) + QtCore.QPointF(3, -4), str(num))
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        if ed.geo:
            self.geo_painter.paint(p, self, ed.geo, ed.shade)
        for name, md in ed.meshes():
            self._paint_mesh(p, name, md)
        self._paint_manip(p)
        if self.drag and self.drag.get("kind") == "box":
            p.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1, QtCore.Qt.DashLine))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawRect(QtCore.QRectF(self.drag["p0"], self.drag["p1"]).normalized())
        p.setPen(QtGui.QColor(200, 200, 200))
        names = [n for n, _ in ed.meshes()] + ["%s (view only)" % n for n, _ in ed.geo]
        names = ", ".join(names[:4]) + (" + %d more" % (len(names) - 4) if len(names) > 4 else "") or "select a geometry"
        p.drawText(8, 16, "%s   |   %s mode   %s tool" % (names, ed.mode.upper(), ed.tool.capitalize()))
        p.end()

    def _paint_mesh(self, p, name, md):
        ed = self.ed
        U, fuv = uvm.arrays(md)
        X = self.px_array(U)
        sel_f = ed.sel_faces(name, md)
        if ed.shade:
            p.setPen(QtCore.Qt.NoPen)
            for fi, f in enumerate(fuv):
                poly = QtGui.QPolygonF([QtCore.QPointF(*X[i]) for i in f])
                a = uvm.face_uv_area(U, f)
                p.setBrush(FRONT if a >= 0 else BACK)
                p.drawPolygon(poly)
        if sel_f:
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(255, 140, 26, 90))
            for fi in sel_f:
                p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(*X[i]) for i in fuv[fi]]))
        # edges: UV borders thicker (Maya: texture borders)
        cnt = {}
        for f in fuv:
            for k in range(len(f)):
                e = (min(f[k], f[(k + 1) % len(f)]), max(f[k], f[(k + 1) % len(f)]))
                cnt[e] = cnt.get(e, 0) + 1
        thin, thick = [], []
        for e, c in cnt.items():
            (thick if c == 1 else thin).append(QtCore.QLineF(QtCore.QPointF(*X[e[0]]), QtCore.QPointF(*X[e[1]])))
        p.setPen(QtGui.QPen(EDGE, 1))
        p.drawLines(thin)
        p.setPen(QtGui.QPen(BORDER, 2))
        p.drawLines(thick)
        if ed.mode == "edge":
            se = [QtCore.QLineF(QtCore.QPointF(*X[a]), QtCore.QPointF(*X[b])) for a, b in ed.sel_edges_uv(name, md)]
            if se:
                p.setPen(QtGui.QPen(SEL, 3))
                p.drawLines(se)
        if ed.mode == "uv":
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(UVPT)
            for x, y in X:
                p.drawEllipse(QtCore.QPointF(x, y), 2.5, 2.5)
            p.setBrush(SEL)
            for i in ed.sel_ids(name, md):
                p.drawEllipse(QtCore.QPointF(*X[i]), 3.5, 3.5)

    # -------------------------------------------------------------- manipulator
    def manip_center(self):
        pts = []
        for name, md in self.ed.meshes():
            ids = list(self.ed.sel_ids(name, md))
            if ids:
                U, _ = uvm.arrays(md)
                pts.append(U[ids])
        if not pts:
            return None
        P = np.vstack(pts)
        return (P.min(0) + P.max(0)) / 2

    def _paint_manip(self, p):
        if self.ed.tool == "select":
            return
        c = self.manip_center()
        if c is None:
            return
        o = self.to_px(*c)
        L = 70
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        if self.ed.tool == "rotate":
            p.setPen(QtGui.QPen(QtGui.QColor(80, 120, 255), 2))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawEllipse(o, L * 0.8, L * 0.8)
            return
        for d, col in (((1, 0), QtGui.QColor(230, 60, 60)), ((0, -1), QtGui.QColor(60, 200, 80))):
            e = o + QtCore.QPointF(d[0] * L, d[1] * L)
            p.setPen(QtGui.QPen(col, 2))
            p.drawLine(o, e)
            p.setBrush(col)
            if self.ed.tool == "scale":
                p.drawRect(QtCore.QRectF(e.x() - 5, e.y() - 5, 10, 10))
            else:
                p.drawEllipse(e, 5, 5)
        p.setPen(QtGui.QPen(QtGui.QColor(240, 220, 60), 2))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(QtCore.QRectF(o.x() - 8, o.y() - 8, 16, 16))

    def _manip_hit(self, pos):
        if self.ed.tool == "select":
            return None
        c = self.manip_center()
        if c is None:
            return None
        o = self.to_px(*c)
        d = pos - o
        L = 70
        if self.ed.tool == "rotate":
            r = math.hypot(d.x(), d.y())
            return "free" if abs(r - L * 0.8) < 10 or r < L * 0.8 else None
        if abs(d.x()) <= 10 and abs(d.y()) <= 10:
            return "free"
        if -6 <= d.y() <= 6 and 0 < d.x() <= L + 8:
            return "u"
        if -6 <= d.x() <= 6 and -L - 8 <= d.y() < 0:
            return "v"
        return None

    # -------------------------------------------------------------- mouse
    def mousePressEvent(self, ev):
        pos = ev.position()
        alt = ev.modifiers() & QtCore.Qt.AltModifier
        if alt or (ev.button() == QtCore.Qt.MiddleButton and self.ed.tool == "select"):
            kind = "zoom" if ev.button() == QtCore.Qt.RightButton else "pan"
            self.drag = {"kind": kind, "p0": pos, "pan": QtCore.QPointF(self.pan), "zoom": self.zoom}
            return
        if ev.button() == QtCore.Qt.RightButton:
            self.ed.context_menu(ev.globalPosition().toPoint())
            return
        if ev.button() == QtCore.Qt.MiddleButton:
            self._start_xform(pos, "free")
            return
        if ev.button() == QtCore.Qt.LeftButton:
            h = self._manip_hit(pos)
            if h is not None:
                self._start_xform(pos, h)
                return
            self.drag = {"kind": "box", "p0": pos, "p1": pos, "mods": ev.modifiers()}

    def _start_xform(self, pos, axis):
        c = self.manip_center()
        if c is None:
            return
        self.ed.begin_edit()
        self.drag = {"kind": "xform", "p0": pos, "axis": axis, "c": c,
                     "orig": {name: uvm.arrays(md)[0].copy() for name, md in self.ed.meshes()},
                     "ids": {name: sorted(self.ed.sel_ids(name, md)) for name, md in self.ed.meshes()}}

    def mouseMoveEvent(self, ev):
        d = self.drag
        pos = ev.position()
        if not d:
            return
        if d["kind"] == "pan":
            dp = pos - d["p0"]
            self.pan = QtCore.QPointF(d["pan"].x() - dp.x() / self.zoom, d["pan"].y() + dp.y() / self.zoom)
            self.update()
        elif d["kind"] == "zoom":
            dp = pos - d["p0"]
            self.zoom = max(5.0, d["zoom"] * math.exp((dp.x() - dp.y()) / 200.0))
            self.update()
        elif d["kind"] == "box":
            d["p1"] = pos
            self.update()
        elif d["kind"] == "xform":
            self._apply_xform(d, pos)

    def _apply_xform(self, d, pos):
        tool = self.ed.tool if self.ed.tool != "select" else "move"
        c = d["c"]
        a0, a1 = self.to_uv(d["p0"]), self.to_uv(pos)
        if tool == "move":
            dl = a1 - a0
            if d["axis"] == "u":
                dl[1] = 0
            elif d["axis"] == "v":
                dl[0] = 0
            fn = lambda U: U + dl
        elif tool == "rotate":
            ang = math.atan2(*(a1 - c)[::-1]) - math.atan2(*(a0 - c)[::-1])
            if QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.ShiftModifier:
                ang = round(math.degrees(ang) / 15.0) * math.radians(15.0)
            R = np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]])
            fn = lambda U: (U - c) @ R + c
        else:
            k = math.exp((pos.x() - d["p0"].x() - (pos.y() - d["p0"].y())) / 150.0)
            s = np.array([k if d["axis"] in ("u", "free") else 1.0, k if d["axis"] in ("v", "free") else 1.0])
            fn = lambda U: (U - c) * s + c
        for name, md in self.ed.meshes():
            ids = d["ids"].get(name)
            if not ids:
                continue
            U = d["orig"][name].copy()
            U[ids] = fn(U[ids])
            md["uvs"] = U.tolist()
            self.ed.touch(name, live=True)
        self.update()

    def mouseReleaseEvent(self, ev):
        d, self.drag = self.drag, None
        if not d:
            return
        if d["kind"] == "box":
            r = QtCore.QRectF(d["p0"], ev.position()).normalized()
            self.ed.pick(r, d["mods"], click=r.width() < 4 and r.height() < 4)
        elif d["kind"] == "xform":
            self.ed.end_edit()
        self.update()

    def wheelEvent(self, ev):
        k = math.exp(ev.angleDelta().y() / 600.0)
        before = self.to_uv(ev.position())
        self.zoom = max(5.0, min(self.zoom * k, 200000.0))
        after = self.to_uv(ev.position())
        self.pan = QtCore.QPointF(self.pan.x() + before[0] - after[0], self.pan.y() + before[1] - after[1])
        self.update()

    def keyPressEvent(self, ev):
        k = ev.key()
        ctrl = ev.modifiers() & QtCore.Qt.ControlModifier
        if ctrl and k == QtCore.Qt.Key_Z:
            self.ed.undo(ev.modifiers() & QtCore.Qt.ShiftModifier)
        elif ctrl and k == QtCore.Qt.Key_Y:
            self.ed.undo(True)
        elif k == QtCore.Qt.Key_F:
            self.frame(sel_only=True)
        elif k == QtCore.Qt.Key_A and not ctrl:
            self.frame()
        elif ctrl and k == QtCore.Qt.Key_A:
            self.ed.select_all()
        elif k in (QtCore.Qt.Key_Q, QtCore.Qt.Key_W, QtCore.Qt.Key_E, QtCore.Qt.Key_R):
            self.ed.set_tool({QtCore.Qt.Key_Q: "select", QtCore.Qt.Key_W: "move",
                              QtCore.Qt.Key_E: "rotate", QtCore.Qt.Key_R: "scale"}[k])
        elif k == QtCore.Qt.Key_F9:
            self.ed.set_mode("uv")
        elif k == QtCore.Qt.Key_F10:
            self.ed.set_mode("edge")
        elif k == QtCore.Qt.Key_F11:
            self.ed.set_mode("face")
        else:
            super().keyPressEvent(ev)


class UVEditor(QtWidgets.QDialog):
    MODES = ("uv", "edge", "face", "shell")

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("UV Editor")
        self.setWindowFlag(QtCore.Qt.Window, True)
        self.resize(820, 760)
        self.mode, self.tool = "face", "move"
        self.sel = {}                   # model -> set of items (uv ids / (face, corner) edges / faces)
        self.show_grid, self.show_checker, self.show_image, self.shade = True, False, True, True
        self.image_dim = 0.85
        self.image_override = None
        self._editing = False
        self.geo = []                   # [(name, UV drawing data)] of rig meshes / environments, view only
        self._subject = None
        self._image_src = (None, ())
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        lay.setMenuBar(self._menus())
        lay.addWidget(self._toolbar())
        self.canvas = UVCanvas(self)
        lay.addWidget(self.canvas, 1)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color:#aaa; padding:2px 4px")
        lay.addWidget(self.status)
        self.refresh()

    # -------------------------------------------------------------- UI
    def _menus(self):
        mb = QtWidgets.QMenuBar(self)

        def act(menu, text, fn, sc=None, check=None):
            a = menu.addAction(text)
            a.triggered.connect(lambda *_: fn())
            if sc:
                a.setShortcut(QtGui.QKeySequence(sc))
                a.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
                self.addAction(a)
            if check is not None:
                a.setCheckable(True)
                a.setChecked(check)
            return a
        ed = mb.addMenu("Edit")
        act(ed, "Undo", lambda: self.undo(False))
        act(ed, "Redo", lambda: self.undo(True))
        ed.addSeparator()
        act(ed, "Select All", self.select_all)
        act(ed, "Select Shell (convert selection)", self.select_shell)
        act(ed, "Invert Selection", self.invert)
        act(ed, "Clear Selection", self.clear_sel)
        cr = mb.addMenu("Create")
        pl = cr.addMenu("Planar")
        act(pl, "Best Plane", lambda: self.project("planar", "best"))
        for ax in "xyz":
            act(pl, "%s Axis" % ax.upper(), lambda ax=ax: self.project("planar", ax))
        act(cr, "Cylindrical", lambda: self.project("cylindrical"))
        act(cr, "Spherical", lambda: self.project("spherical"))
        act(cr, "Automatic", lambda: self.project("automatic"))
        cr.addSeparator()
        act(cr, "Default UVs (primitive)", self.default_uvs)
        cs = mb.addMenu("Cut/Sew")
        act(cs, "Cut (selected edges)", self.cut)
        act(cs, "Sew (selected edges)", lambda: self.sew(False))
        act(cs, "Move and Sew", lambda: self.sew(True))
        act(cs, "Create UV Shell (cut around faces)", self.split)
        act(cs, "Merge UVs (distance 0.01)", self.merge)
        md = mb.addMenu("Modify")
        act(md, "Unfold", self.unfold)
        act(md, "Layout (keep UDIM tiles)", self.layout)
        act(md, "Layout (all in 1001)", self.layout_1001)
        act(md, "Move to UDIM Tile…", self.to_tile)
        act(md, "Normalize", self.normalize)
        md.addSeparator()
        act(md, "Flip U", lambda: self.flip(0))
        act(md, "Flip V", lambda: self.flip(1))
        act(md, "Rotate +90", lambda: self.rotate(90))
        act(md, "Rotate -90", lambda: self.rotate(-90))
        vw = mb.addMenu("View")
        act(vw, "Frame All", self.canvas_frame_all)
        act(vw, "Frame Selection", lambda: self.canvas.frame(sel_only=True))
        vw.addSeparator()
        act(vw, "Grid", lambda: self._toggle("show_grid"), check=self.show_grid)
        act(vw, "Checker", lambda: self._toggle("show_checker"), check=self.show_checker)
        act(vw, "Texture Image", lambda: self._toggle("show_image"), check=self.show_image)
        act(vw, "Shade UVs (red = flipped)", lambda: self._toggle("shade"), check=self.shade)
        im = mb.addMenu("Image")
        act(im, "Load Image…", self.load_image)
        act(im, "Use Material Texture", self.material_image)
        act(im, "Dim Image", self.toggle_dim)
        return mb

    def canvas_frame_all(self):
        self.canvas.frame()

    def _toolbar(self):
        w = QtWidgets.QWidget(self)
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(2)
        self.mode_btns, self.tool_btns = {}, {}

        def btn(text, tip, fn, group=None, key=None):
            b = QtWidgets.QToolButton(w)
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(lambda *_: fn())
            if group is not None:
                b.setCheckable(True)
                group[key] = b
            h.addWidget(b)
            return b

        def sep():
            f = QtWidgets.QFrame(w)
            f.setFrameShape(QtWidgets.QFrame.VLine)
            f.setStyleSheet("color:#555")
            h.addWidget(f)
        for m, t, tip in (("uv", "UV", "UV (F9)"), ("edge", "Edge", "Edge (F10)"), ("face", "Face", "Face (F11)"),
                          ("shell", "Shell", "UV Shell")):
            btn(t, tip, lambda m=m: self.set_mode(m), self.mode_btns, m)
        sep()
        for t, k in (("select", "Q"), ("move", "W"), ("rotate", "E"), ("scale", "R")):
            btn(t.capitalize(), "%s tool (%s)" % (t.capitalize(), k), lambda t=t: self.set_tool(t), self.tool_btns, t)
        sep()
        btn("Planar", "Planar projection (best plane) of the selected faces / whole model",
            lambda: self.project("planar", "best"))
        btn("Auto", "Automatic projection", lambda: self.project("automatic"))
        btn("Cut", "Cut UVs along the selected edges", self.cut)
        btn("Sew", "Move and Sew the selected edges", lambda: self.sew(True))
        btn("Unfold", "Unfold the selected shells", self.unfold)
        btn("Layout", "Layout the shells, each in its UDIM tile", self.layout)
        btn("Tile…", "Move the selection to a UDIM tile", self.to_tile)
        sep()
        btn("Flip U", "Flip U", lambda: self.flip(0))
        btn("Rot 90", "Rotate +90", lambda: self.rotate(90))
        sep()
        h.addWidget(QtWidgets.QLabel(" U", w))
        self.du = DragSpin(w)
        self.dv = DragSpin(w)
        for s in (self.du, self.dv):
            s.setRange(-100, 100)
            s.setDecimals(3)
            s.setSingleStep(0.1)
        h.addWidget(self.du)
        h.addWidget(QtWidgets.QLabel("V", w))
        h.addWidget(self.dv)
        btn("Move", "Move the selection by U / V", self.move_by)
        h.addStretch(1)
        self._sync_buttons()
        return w

    def _sync_buttons(self):
        for k, b in self.mode_btns.items():
            b.setChecked(k == self.mode)
        for k, b in self.tool_btns.items():
            b.setChecked(k == self.tool)

    def _toggle(self, attr):
        setattr(self, attr, not getattr(self, attr))
        self.canvas.update()

    def toggle_dim(self):
        self.image_dim = 0.45 if self.image_dim > 0.6 else 0.85
        self.canvas.update()

    def set_mode(self, m):
        if m == self.mode:
            return
        # Maya converts the selection to the new component type
        conv = {}
        for name, md in self.meshes():
            F = md["fuv"]
            ids = self.sel_ids(name, md)
            if m == "uv":
                conv[name] = set(ids)
            elif m == "edge":
                conv[name] = {(fi, k) for fi, f in enumerate(F) for k in range(len(f))
                              if f[k] in ids and f[(k + 1) % len(f)] in ids}
            else:
                fs = {fi for fi, f in enumerate(F) if all(i in ids for i in f)}
                if m == "shell":
                    fs = self._grow_shells(md, fs)
                conv[name] = fs
        self.mode = m
        self.sel = conv
        self._sync_buttons()
        self.canvas.update()

    def set_tool(self, t):
        self.tool = t
        self._sync_buttons()
        self.canvas.update()

    def context_menu(self, gpos):
        m = QtWidgets.QMenu(self)
        for k in self.MODES:
            a = m.addAction({"uv": "UV", "edge": "Edge", "face": "Face", "shell": "UV Shell"}[k])
            a.triggered.connect(lambda *_, k=k: self.set_mode(k))
        m.addSeparator()
        for t, fn in (("Planar (best plane)", lambda: self.project("planar", "best")),
                      ("Automatic", lambda: self.project("automatic")), ("Cut", self.cut),
                      ("Move and Sew", lambda: self.sew(True)), ("Create UV Shell", self.split),
                      ("Unfold", self.unfold), ("Layout", self.layout), ("Normalize", self.normalize)):
            m.addAction(t).triggered.connect(lambda *_, fn=fn: fn())
        m.exec(gpos)

    # -------------------------------------------------------------- data
    def model_names(self):
        app, s = self.app, self.app.scene
        names = []
        comp = getattr(app, "model_comp", None)
        if comp and getattr(app, "model_mode", "object") != "object":
            names.append(comp["name"])
        mr = s.model_rig()
        if mr is not None:
            ri = s.rigs.index(mr)
            for r, n in app.selection:
                if r == ri and n not in names:
                    names.append(n)
        return [n for n in names if (s.model(n) or {}).get("mesh", {}).get("faces") and not s.model(n).get("nurbs")]

    def meshes(self):
        out = []
        for n in self._names:
            m = self.app.scene.model(n)
            if m is not None and uvm.valid(m["mesh"]):
                out.append((n, m["mesh"]))
        return out

    def refresh(self):
        s = self.app.scene
        self._names = self.model_names()
        for n in self._names:                          # models from older files: give them UVs
            m = s.model(n)
            if not uvm.valid(m["mesh"]):
                uvm.ensure(m["mesh"])
                m["rev"] = m.get("rev", 0) + 1
        self.sel = {n: v for n, v in self.sel.items() if n in self._names}
        comp = getattr(self.app, "model_comp", None)
        if comp and getattr(self.app, "model_mode", "") == "face" and comp.get("items") and comp["name"] in self._names:
            self.mode = "face"
            self.sel = {comp["name"]: set(comp["items"])}
            self._sync_buttons()
        note = self._read_geometry()
        self.status.setText(note or ("%d model(s). Faces drawn red are flipped. Undo: Ctrl+Z" % len(self._names)
                                     if self._names else "Select a geometry to see its UVs."))
        subject = (tuple(self._names), tuple(id(d) for _n, d in self.geo))
        if subject != self._subject:
            self._subject = subject
            if any(subject):
                self.canvas.frame()
        self.canvas.update()

    def _read_geometry(self):
        """The selected rig meshes / environment objects. Returns the text for the status line."""
        self.geo, self._image_src = [], (None, ())
        if self._names:
            return ""
        recs, none, edges, skipped = uvview.selected(self.app), [], 0, 0
        for g in recs:
            name = (self.app.viewport.mat_target(g) or ["", "", "mesh"])[2] or "mesh"
            name = name.rstrip("/").rpartition("/")[2].rpartition("|")[2]
            if edges > uvview.MAX_EDGES:
                skipped += 1
                continue
            d = uvview.of_mesh(self.app, g)
            if d is None:
                none.append(name)
                continue
            edges += d["edges"]
            self.geo.append((name, d))
            if not self._image_src[0]:
                self._image_src = uvview.texture(self.app, g)
        if not recs:
            return ""
        if not self.geo:
            return "%s: no UVs in its file" % ", ".join(none[:4])
        t = "%d mesh(es), %d faces, UVs of the file (view only: edit them in Maya). Red faces are flipped." % (
            len(self.geo), sum(d["faces"] for _n, d in self.geo))
        if none:
            t += "  %d without UVs." % len(none)
        if skipped:
            t += "  %d more not shown: select fewer objects." % skipped
        return t

    def sel_ids(self, name, md):
        it = self.sel.get(name, set())
        F = md["fuv"]
        if self.mode == "uv":
            return {i for i in it if i < len(md["uvs"])}
        if self.mode == "edge":
            out = set()
            for fi, k in it:
                if fi < len(F):
                    f = F[fi]
                    out.update((f[k % len(f)], f[(k + 1) % len(f)]))
            return out
        return {i for fi in it if fi < len(F) for i in F[fi]}

    def sel_faces(self, name, md):
        if self.mode in ("face", "shell"):
            return {fi for fi in self.sel.get(name, set()) if fi < len(md["fuv"])}
        return set()

    def sel_edges_uv(self, name, md):
        F = md["fuv"]
        return [(F[fi][k % len(F[fi])], F[fi][(k + 1) % len(F[fi])]) for fi, k in self.sel.get(name, set())
                if fi < len(F)]

    def sel_mesh_edges(self, name, md):
        F = md["faces"]
        if self.mode == "edge":
            return {uvm.mesh_edge(F, fi, k) for fi, k in self.sel.get(name, set()) if fi < len(F)}
        ids = self.sel_ids(name, md)
        return {uvm.mesh_edge(F, fi, k) for fi, f in enumerate(md["fuv"]) for k in range(len(f))
                if f[k] in ids and f[(k + 1) % len(f)] in ids}

    def target_faces(self, name, md):
        """Faces an operation acts on: the selected ones (any mode), or all."""
        if not self.sel.get(name):
            return None
        if self.mode in ("face", "shell"):
            return sorted(self.sel[name])
        ids = self.sel_ids(name, md)
        fs = [fi for fi, f in enumerate(md["fuv"]) if any(i in ids for i in f)]
        return fs or None

    def _grow_shells(self, md, faces):
        out = set()
        for _ids, fs in uvm.shells(md):
            if set(fs) & set(faces):
                out.update(fs)
        return out

    def image_source(self):
        """(texture path, folders to look for it) behind the UVs."""
        if not self.image_override and self.geo:
            return self._image_src
        return self.image_path(), ()

    def image_path(self):
        if self.image_override:
            return self.image_override
        from ..core import materials as mt
        s = self.app.scene
        for n in self._names:
            whole, faces = mt.assigned(s, ["model", n])
            for name in [whole] + list(faces.values()):
                mm = mt.get(s, name) if name else None
                if mm is not None:
                    t = mt.look(s, mm).get("texture")
                    if t:
                        return t
        return None

    # -------------------------------------------------------------- picking
    def pick(self, rect, mods, click):
        shift = bool(mods & QtCore.Qt.ShiftModifier)
        ctrl = bool(mods & QtCore.Qt.ControlModifier)
        hits = {}
        cv = self.canvas
        for name, md in self.meshes():
            U, F = uvm.arrays(md)
            X = cv.px_array(U)
            h = set()
            if self.mode == "uv":
                if click:
                    c = np.array([rect.center().x(), rect.center().y()])
                    d = np.linalg.norm(X - c, axis=1)
                    if len(d) and d.min() < 8:
                        h = {int(np.argmin(d))}
                else:
                    h = {i for i, (x, y) in enumerate(X) if rect.contains(QtCore.QPointF(x, y))}
            elif self.mode == "edge":
                c = np.array([rect.center().x(), rect.center().y()])
                best, bd = None, 7.0
                for fi, f in enumerate(F):
                    for k in range(len(f)):
                        a, b = X[f[k]], X[f[(k + 1) % len(f)]]
                        if click:
                            ab = b - a
                            t = np.clip(((c - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
                            dd = np.linalg.norm(a + t * ab - c)
                            if dd < bd:
                                best, bd = (fi, k), dd
                        elif rect.contains(QtCore.QPointF(*a)) and rect.contains(QtCore.QPointF(*b)):
                            h.add((fi, k))
                if click and best is not None:
                    h = self._edge_twins(md, best)
                elif not click:
                    h = {x for e in h for x in self._edge_twins(md, e)}
            else:
                if click:
                    pt = QtCore.QPointF(rect.center())
                    for fi in range(len(F) - 1, -1, -1):
                        if QtGui.QPolygonF([QtCore.QPointF(*X[i]) for i in F[fi]]).containsPoint(pt, QtCore.Qt.OddEvenFill):
                            h = {fi}
                            break
                else:
                    h = {fi for fi, f in enumerate(F) if rect.contains(QtCore.QPointF(*X[f].mean(0)))}
                if self.mode == "shell" and h:
                    h = self._grow_shells(md, h)
            hits[name] = h
        if click and not any(hits.values()) and not (shift or ctrl):
            self.sel = {}
        for name, h in hits.items():
            cur = set(self.sel.get(name, set()))
            if shift and ctrl:
                cur |= h
            elif shift:
                cur ^= h
            elif ctrl:
                cur -= h
            else:                                       # plain click / box replaces the selection
                cur = h
            self.sel[name] = cur
        self._push_face_selection()
        self.canvas.update()

    def _edge_twins(self, md, e):
        """An edge selected in the UV editor: the mesh edge's sides that share UVs (inside a shell) together."""
        fi, k = e
        F, fuv = md["faces"], md["fuv"]
        me = uvm.mesh_edge(F, fi, k)
        a, b = fuv[fi][k], fuv[fi][(k + 1) % len(fuv[fi])]
        out = {e}
        for fj, f in enumerate(F):
            if fj == fi:
                continue
            for kk in range(len(f)):
                if uvm.mesh_edge(F, fj, kk) == me and {fuv[fj][kk], fuv[fj][(kk + 1) % len(f)]} == {a, b}:
                    out.add((fj, kk))
        return out

    def _push_face_selection(self):
        """Faces picked here are the viewport's face selection too (Maya keeps them in sync)."""
        app = self.app
        comp = getattr(app, "model_comp", None)
        if self.mode in ("face", "shell") and comp and getattr(app, "model_mode", "") == "face" \
                and comp["name"] in self.sel:
            comp["items"] = set(self.sel[comp["name"]])
            app.viewport.update()

    def select_all(self):
        for name, md in self.meshes():
            F = md["fuv"]
            if self.mode == "uv":
                self.sel[name] = set(range(len(md["uvs"])))
            elif self.mode == "edge":
                self.sel[name] = {(fi, k) for fi, f in enumerate(F) for k in range(len(f))}
            else:
                self.sel[name] = set(range(len(F)))
        self.canvas.update()

    def clear_sel(self):
        self.sel = {}
        self.canvas.update()

    def invert(self):
        cur = self.sel
        self.select_all()
        self.sel = {n: s - cur.get(n, set()) for n, s in self.sel.items()}
        self.canvas.update()

    def select_shell(self):
        for name, md in self.meshes():
            ids = self.sel_ids(name, md)
            fs = {fi for fi, f in enumerate(md["fuv"]) if any(i in ids for i in f)}
            self.sel[name] = self._grow_shells(md, fs)
        self.mode = "shell"
        self._sync_buttons()
        self.canvas.update()

    # -------------------------------------------------------------- edits
    def begin_edit(self):
        if not self._editing:
            self.app.scene.checkpoint()
            self._editing = True

    def end_edit(self):
        self._editing = False
        self.app.viewport.update()

    def touch(self, name, live=False):
        m = self.app.scene.model(name)
        m["rev"] = m.get("rev", 0) + 1
        if not live:
            self.app.viewport.update()
        else:
            self.app.viewport.update()

    def _each(self, fn, need_sel=False, label=""):
        ms = self.meshes()
        if not ms:
            self.status.setText("These UVs belong to the file: edit them in Maya" if self.geo
                                else "Select a polygon model first")
            return
        if need_sel and not any(self.sel.get(n) for n, _ in ms):
            self.status.setText("%s: select %s first" % (label, "edges" if "Cut" in label or "Sew" in label else "UVs"))
            return
        self.app.scene.checkpoint()
        for name, md in ms:
            nf = len(md["fuv"])
            fn(name, md)
            self.touch(name)
            if len(md["fuv"]) != nf:
                self.sel.pop(name, None)
        if self.mode == "uv":                          # UV ids are renumbered by most operations
            self.sel = {}
        self.status.setText(label + " done")
        self.canvas.update()
        self.app.viewport.update()

    def project(self, kind, axis="best"):
        def fn(name, md):
            faces = self.target_faces(name, md)
            uvm.in_tile(md, faces, lambda: _project(md, kind, faces, axis))     # stays in its UDIM tile
        self._each(fn, label="%s projection" % kind.capitalize())

    def default_uvs(self):
        def fn(name, md):
            m = self.app.scene.model(name)
            uvm.default_for(m.get("kind") if m.get("kind") in ("cube", "plane", "cylinder", "cone", "sphere", "torus")
                            else "auto", md)
        self._each(fn, label="Default UVs")

    def cut(self):
        self._each(lambda n, md: uvm.rebuild(md, cut=self.sel_mesh_edges(n, md)), True, "Cut")

    def sew(self, move):
        self._each(lambda n, md: uvm.rebuild(md, sew=self.sel_mesh_edges(n, md), move_sew=move), True,
                   "Move and Sew" if move else "Sew")

    def split(self):
        self._each(lambda n, md: uvm.split_faces(md, self.target_faces(n, md) or []), True, "Create UV Shell")

    def merge(self):
        self._each(lambda n, md: uvm.merge(md, self.sel_ids(n, md)), True, "Merge UVs")

    def unfold(self):
        def fn(name, md):
            ids = self.sel_ids(name, md)
            uvm.unfold(md, ids or None)
        self._each(fn, label="Unfold")

    def layout(self):
        """Layout keeping UDIM tiles (each shell packed in the tile it is in)."""
        def fn(n, md):
            fs = self.target_faces(n, md) if self.mode in ("face", "shell") else None
            uvm.layout_tiles(md, fs)
        self._each(fn, label="Layout")

    def layout_1001(self):
        self._each(lambda n, md: uvm.layout(md, None), label="Layout (all in 1001)")

    def to_tile(self):
        num, ok = QtWidgets.QInputDialog.getInt(self, "Move to UDIM tile", "Tile (1001, 1002, 1011…):", 1002, 1001, 1999)
        if not ok:
            return
        k = num - 1001
        target = np.array([k % 10, k // 10], float)

        def fn(name, md):
            faces = self.target_faces(name, md)
            o = uvm.tile_origin(md, faces)
            if o is not None:
                uvm.shift_faces(md, faces, target - o)
        keep = self.sel
        self._each(fn, label="Move to %d" % num)
        self.sel = keep
        self.canvas.update()

    def normalize(self):
        def fn(name, md):
            ids = self.sel_ids(name, md) or set(range(len(md["uvs"])))
            uvm.normalize(md, ids)
        self._each(fn, label="Normalize")

    def _xform_sel(self, f, label):
        c = self.canvas.manip_center()
        all_ids = c is None
        if all_ids:
            pts = [uvm.arrays(md)[0] for _, md in self.meshes()]
            if not pts:
                return
            P = np.vstack(pts)
            c = (P.min(0) + P.max(0)) / 2

        def fn(name, md):
            U, F = uvm.arrays(md)
            ids = sorted(range(len(U))) if all_ids else sorted(self.sel_ids(name, md))
            if ids:
                U[ids] = f(U[ids], c)
                md["uvs"] = U.tolist()
        keep = self.sel
        self._each(fn, label=label)
        self.sel = keep
        self.canvas.update()

    def flip(self, axis):
        def f(U, c):
            U = U.copy()
            U[:, axis] = 2 * c[axis] - U[:, axis]
            return U
        self._xform_sel(f, "Flip %s" % "UV"[axis])

    def rotate(self, deg):
        a = math.radians(deg)
        R = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
        self._xform_sel(lambda U, c: (U - c) @ R + c, "Rotate")

    def move_by(self):
        d = np.array([self.du.value(), self.dv.value()])
        self._xform_sel(lambda U, c: U + d, "Move")

    def undo(self, redo=False):
        app = self.app
        (app.redo if redo else app.undo)()
        self.sel = {} if self.mode == "uv" else self.sel
        self.refresh()
        app.viewport.update()

    def load_image(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Image for the UV Editor", "",
                                                     "Images (*.png *.jpg *.jpeg *.tif *.tiff *.tga *.bmp *.exr)")
        if p:
            self.image_override = p
            self.show_image = True
            self.canvas.update()

    def material_image(self):
        self.image_override = None
        self.canvas.update()

    def showEvent(self, ev):
        super().showEvent(ev)
        QtCore.QTimer.singleShot(0, self.canvas.frame)


def _project(md, kind, faces, axis="best"):
    if kind == "planar":
        uvm.planar(md, faces, axis)
    elif kind == "cylindrical":
        uvm.cylindrical(md, faces)
    elif kind == "spherical":
        uvm.spherical(md, faces)
    else:
        uvm.automatic(md, faces)


def open_uv_editor(app):
    ed = getattr(app, "_uv_editor", None)
    if ed is None:
        ed = app._uv_editor = UVEditor(app)
    else:
        ed.refresh()
    ed.show()
    ed.raise_()
    ed.activateWindow()
    return ed


def apply_to_selection(app, kind, axis="best"):
    """Main window UV menu: projections / unfold / layout on the selected models (faces in face mode)."""
    s = app.scene
    ed = UVEditor.__new__(UVEditor)            # only its selection helpers, no window
    ed.app = app
    names = UVEditor.model_names(ed)
    if not names:
        app.status.showMessage("UV: select polygon models made in toolanim", 3000)
        return
    s.checkpoint()
    comp = getattr(app, "model_comp", None)
    for n in names:
        m = s.model(n)
        md = m["mesh"]
        uvm.ensure(md)
        faces = None
        if comp and comp.get("name") == n and getattr(app, "model_mode", "") == "face" and comp.get("items"):
            faces = sorted(comp["items"])
        if kind in ("planar", "cylindrical", "spherical", "automatic"):
            uvm.in_tile(md, faces, lambda: _project(md, kind, faces, axis))
        elif kind == "unfold":
            uvm.unfold(md, {i for fi in faces for i in md["fuv"][fi]} if faces else None)
        elif kind == "layout":
            uvm.layout_tiles(md, None)
        m["rev"] = m.get("rev", 0) + 1
    app.viewport.update()
    ed2 = getattr(app, "_uv_editor", None)
    if ed2 is not None and ed2.isVisible():
        ed2.refresh()
    app.status.showMessage("UV: %s on %s" % (kind, ", ".join(names)), 3000)
