"""Viewport: the 2D overlay drawn over the 3D view (HUD, grease pencil, marquee).
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import time

import numpy as np
from PySide6 import QtCore, QtGui


class OverlayMixin:
    def _draw_overlay(self, t0):
        gp = QtGui.QPainter(self)
        gp.setRenderHint(QtGui.QPainter.Antialiasing)
        from . import grease
        grease.draw(self, gp)                # grease pencil (also in playblasts unless turned off)
        if not getattr(self, "hide_overlay", False):
            self._draw_gates(gp)
            cd = self._crowd_drag
            if cd and "box" in cd:            # crowd agents box select
                gp.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine)); gp.setBrush(QtCore.Qt.NoBrush)
                gp.drawRect(QtCore.QRectF(cd["box"][0], cd["box"][1]).normalized())
            if self.tool == "crowd":
                st = self.crowd.stats
                gp.setPen(QtGui.QColor(150, 220, 255))
                gp.drawText(QtCore.QPointF(12, self.height() - 34), "Crowd edit: %d agents (%d drawn) · %d selected · "
                            "click / box select · drag moves · Ctrl+drag turns" % (st[1], st[0], len(getattr(self.app, "crowd_sel", []))))
        gp.end()
        if self.scene_cam is not None and not getattr(self, "hide_overlay", False):
            pg = QtGui.QPainter(self)
            pg.setPen(QtGui.QColor(255, 220, 120))
            pg.drawText(12, 40, "camera: %s   (%s)" % (self.scene_cam.name, "Alt+drag moves it" if getattr(
                self.scene_cam, "native", False) else "Alt+drag leaves the shot camera"))
            pg.end()
        if getattr(self, "hide_overlay", False):
            return
        dt = time.perf_counter() - t0
        now = time.perf_counter()
        self.fps_hist.append(now)
        self.fps_hist = [t for t in self.fps_hist if now - t < 1.0]
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtGui.QColor(220, 220, 220))
        f = painter.font(); f.setPointSize(10); painter.setFont(f)
        scene = self.app.scene
        txt = "frame %d   |   %d fps   |   draw %.1f ms   |   cache %d%%" % (
            scene.frame, len(self.fps_hist), dt * 1000, scene.cache_ratio() * 100)
        painter.drawText(12, 20, txt)
        # Maya view axis (bottom-left) and camera name (bottom-centre)
        R = self.cam.view()[:3, :3]
        o = QtCore.QPointF(34, self.height() - 34)
        for k, (lab, col) in enumerate((("X", QtGui.QColor(230, 70, 70)), ("Y", QtGui.QColor(90, 220, 90)),
                                        ("Z", QtGui.QColor(90, 140, 255)))):
            d = np.eye(3)[k] @ R
            e = o + QtCore.QPointF(d[0] * 22, -d[1] * 22)
            painter.setPen(QtGui.QPen(col, 2)); painter.drawLine(o, e)
            painter.drawText(e + QtCore.QPointF(2, 4), lab)
        cam_name = self.scene_cam.name if self.scene_cam is not None else "persp"
        fm = painter.fontMetrics()
        painter.setPen(QtGui.QColor(230, 230, 230))
        painter.drawText(QtCore.QPointF((self.width() - fm.horizontalAdvance(cam_name)) / 2, self.height() - 10), cam_name)
        painter.setPen(QtGui.QColor(150, 150, 150))
        painter.drawText(80, self.height() - 30, "%s (%s)   Alt+LMB orbit · Alt+MMB pan · Alt+RMB zoom · F frame · Ctrl+Shift+click: space" % (
            {"translate": "move", "scale": "scale", "rotate": "rotate", "select": "select"}.get(self.tool, self.tool),
            {"local": "object"}.get(self.space, self.space)))
        if self.tool == "skinpaint" and self.brush_pos is not None:
            from . import skinpaint
            skinpaint.state(self.app).draw_brush(self, painter, self.brush_pos)
        if self.tool == "sculpt" and self.brush_pos is not None:
            r = self.brush["radius"]
            col = {"push": QtGui.QColor(255, 170, 60), "inflate": QtGui.QColor(255, 120, 200), "smooth": QtGui.QColor(120, 220, 255),
                   "grab": QtGui.QColor(140, 255, 140), "erase": QtGui.QColor(230, 230, 230)}.get(self.brush["type"], QtGui.QColor(255, 255, 255))
            painter.setPen(QtGui.QPen(col, 1.5)); painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawEllipse(self.brush_pos, r, r)
            painter.drawText(self.brush_pos + QtCore.QPointF(r * 0.72, -r * 0.72), "%s %.2f" % (self.brush["type"], self.brush["strength"]))
        if self.marquee:
            a, b = self.marquee
            painter.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine))
            painter.drawRect(QtCore.QRectF(a, b).normalized())
        painter.end()
