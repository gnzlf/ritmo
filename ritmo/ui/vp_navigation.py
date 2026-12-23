"""Viewport: camera navigation and framing (wheel zoom, F to frame, the scene camera's view) and pen tablet input.
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import math
import time

import numpy as np
from PySide6 import QtCore


class NavigationMixin:
    def tabletEvent(self, e):
        """Pen tablets (Wacom, Windows Ink, Linux evdev through Qt): the pencil gets real pressure; other tools
        take the synthesized mouse events Qt sends when the tablet event is not accepted."""
        if self.tool != "pencil":
            e.ignore()
            return
        from . import grease
        self._gp_tablet = True
        t = e.type()
        if t == QtCore.QEvent.TabletPress:
            ok = grease.press(self, e)
        elif t == QtCore.QEvent.TabletMove:
            ok = grease.move(self, e)
        elif t == QtCore.QEvent.TabletRelease:
            ok = grease.release(self, e)
            self._gp_tablet = False
        else:
            ok = False
        if ok:
            e.accept()
        else:
            e.ignore()

    def _persp_from_scene_cam(self):
        sc = self.scene_cam
        eye = sc.eye()
        fwd = -sc.view()[:3, 2]          # camera looks down -Z
        fwd = -np.linalg.inv(sc.view())[2, :3]
        d = max(np.linalg.norm(eye - (self.persp.target if self.persp.target is not None else eye)), 100.0)
        self.persp.target = eye + fwd * d
        self.persp.dist = d
        self.persp.yaw = math.atan2(-fwd[0], -fwd[2])
        self.persp.pitch = -math.asin(max(-1.0, min(1.0, -fwd[1])))
        self.scene_cam = None
        if hasattr(self.app, "_cam_changed"):
            self.app._cam_changed()

    def wheelEvent(self, e):
        if self._bslash:                     # \ + wheel: 2D zoom
            ov = self.cam.overrides(); ov["panZoomEnabled"] = 1
            ov["zoom"] = max(0.01, self.cam.params()["zoom"] * (0.9 if e.angleDelta().y() > 0 else 1.1))
            self.update()
            return
        if getattr(self.scene_cam, "native", False):
            now = time.perf_counter()
            if now - self._cam_wheel > 1.0:               # a run of wheel notches is one undo step
                self.app.scene.checkpoint()
            self._cam_wheel = now
            self.scene_cam.navigate("dolly", 0.9 if e.angleDelta().y() > 0 else 1.1, 0)
            self.app.pose_changed(True)
            return
        if self.scene_cam is not None:
            self._persp_from_scene_cam()
        self._dolly(0.9 if e.angleDelta().y() > 0 else 1.1)
        self.redraw()

    def _dolly(self, factor):
        new = self.cam.dist * factor
        if factor < 1.0 and new < self.MIN_DOLLY * 10:
            # near the centre of interest: step forward by what the dolly would have moved
            step = max(self.cam.dist - new, self.MIN_DOLLY)
            fwd = self.cam.target - self.cam.eye()
            n = float(np.linalg.norm(fwd)) or 1.0
            self.cam.target = self.cam.target + fwd / n * step
            new = max(new, self.MIN_DOLLY * 10)
        self.cam.dist = max(self.MIN_DOLLY, new)

    def _selection_points(self):
        """World points that outline what is selected: control curve shapes, set objects, mesh components."""
        comp = getattr(self.app, "model_comp", None)
        if comp and getattr(self.app, "model_mode", "object") != "object":
            vs = self.model_tools.comp_vertices()
            m = self.app.scene.model(comp["name"])
            if vs and m is not None:
                M = self.model_tools.world(comp["name"], self.snaps)
                return (np.c_[np.asarray(m["mesh"]["points"], float)[vs], np.ones(len(vs))] @ M)[:, :3]
        if self.set_sel is not None and not self.app.selection:
            pts = []
            for g in self._set_meshes(*self.set_sel):
                B = np.asarray(g["bbox"], float)
                B = B[:, :3] if B.ndim == 2 else B.reshape(-1, 3)     # box corners are stored (8, 4) homogeneous
                pts.append((np.c_[B, np.ones(len(B))] @ self.set_matrix(g))[:, :3])
            if pts:
                return np.concatenate(pts)
        if not self.snaps or not self.app.selection:
            return None
        pts = []
        rigs = self.app.scene.rigs
        for ri, name in self.app.selection:
            if ri >= len(self.snaps):
                continue
            m = self.snaps[ri]["ctrl"].get(name)
            if m is None:
                continue
            pts.append(m[3:4, :3])
            node = getattr(rigs[ri].rig, "nodes", {}).get(name) if ri < len(rigs) else None
            for shp in getattr(node, "shapes", None) or []:
                sp = np.asarray(shp.get("points") or [], float)
                if sp.ndim == 2 and len(sp):
                    pts.append((np.c_[sp, np.ones(len(sp))] @ m)[:, :3])
        return np.vstack(pts) if pts else None

    def _frame_cam(self, c, dist):
        """F looking through a camera made here: the camera moves back or forward, without turning."""
        self.app.scene.checkpoint()
        self.scene_cam.frame(np.asarray(c, float), max(self.MIN_DOLLY, float(dist)))
        self.app.pose_changed(True)

    def frame_selection(self):
        """F (Maya): frame exactly what is selected, keeping the view direction; nothing selected frames all."""
        if not self.snaps and self.app.scene.rigs:
            self.snaps = self.app.scene.snapshot(self.app.scene.frame)
        pts = self._selection_points()
        if pts is None or not len(pts):
            if not (self.mesh_gpu or self.snaps or getattr(self.app.scene, "models", None)):
                return
            c, r, _ = self._scene_bounds(self.snaps or [])
            if getattr(self.scene_cam, "native", False):
                self._frame_cam(c, r * 1.15 / math.tan(math.radians(self.cam.fov / 2)))
                return
            if self.scene_cam is not None:
                self._persp_from_scene_cam()
            self.cam.target = np.array(c, float)
            self.cam.dist = max(self.MIN_DOLLY, r * 1.15 / math.tan(math.radians(self.cam.fov / 2)))
            self.redraw()
            return
        if self.scene_cam is not None and not getattr(self.scene_cam, "native", False):       # the locked shot camera does not move: continue in persp
            self._persp_from_scene_cam()
        lo, hi = pts.min(0), pts.max(0)
        c = (lo + hi) * 0.5
        r = max(float(np.linalg.norm(hi - lo)) * 0.5, 0.05)
        # bounding sphere fully in view (the narrower of the two fields of view), a little margin like Maya
        fov = math.radians(self.cam.fov)
        aspect = getattr(self.cam, "_aspect", 16 / 9.0) or 1.0
        half = min(fov, 2 * math.atan(math.tan(fov / 2) * aspect)) / 2 if aspect < 1 else fov / 2
        if getattr(self.scene_cam, "native", False):
            self._frame_cam(c, r * 1.1 / math.sin(half))
            return
        self.cam.target = c
        self.cam.dist = max(self.MIN_DOLLY, r * 1.1 / math.sin(half))
        self.redraw()
