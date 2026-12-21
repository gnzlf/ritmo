"""Viewport: crowd edit (Crowd panel: Edit agents).
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import numpy as np
from PySide6 import QtCore

from ..core import mathutil as mu


class CrowdEditMixin:
    def _ground_hit(self, x, y, height):
        """Point under the cursor on the horizontal plane y = height."""
        W, H = max(1, self.width()), max(1, self.height())
        iVP = np.linalg.inv(self.view_proj())
        nx, ny = x / W * 2 - 1, 1 - y / H * 2
        a = np.array([nx, ny, -1.0, 1.0]) @ iVP; b = np.array([nx, ny, 1.0, 1.0]) @ iVP
        a = a[:3] / a[3]; b = b[:3] / b[3]
        d = b - a
        if abs(d[1]) < 1e-9:
            return None
        t = (height - a[1]) / d[1]
        return a + d * t if t > 0 else None

    def _crowd_press(self, e):
        app = self.app
        p = e.position()
        hit = self.crowd.pick(p.x(), p.y())
        sel = list(getattr(app, "crowd_sel", []))
        if e.modifiers() & QtCore.Qt.ShiftModifier:
            if hit is not None:
                sel = [x for x in sel if x != hit] if hit in sel else sel + [hit]
        elif hit is not None and hit not in sel:
            sel = [hit]
        elif hit is None:
            sel = []
            self._crowd_drag = {"box": (p, p)}
            app.crowd_sel = sel
            self.update()
            return
        app.crowd_sel = sel
        if hit is not None:
            from ..core import crowd as cr
            c = cr.data(app.scene)
            ag = {a["id"]: a for a in c["agents"]}
            M0 = {i: np.asarray(ag[i]["M"], float).reshape(4, 4) for i in sel if i in ag}
            y0 = M0[hit][3, 1]
            app.scene.checkpoint()
            self._crowd_drag = {"ids": sel, "M0": M0, "start": self._ground_hit(p.x(), p.y(), y0), "y0": y0,
                                "rotate": bool(e.modifiers() & QtCore.Qt.ControlModifier), "x0": p.x()}
        if hasattr(app, "crowd_panel"):
            app.crowd_panel.refresh_selection()
        self.update()

    def _crowd_move(self, e):
        d = self._crowd_drag
        p = e.position()
        if "box" in d:
            d["box"] = (d["box"][0], p)
            self.update()
            return
        from ..core import crowd as cr
        c = cr.data(self.app.scene)
        ag = {a["id"]: a for a in c["agents"]}
        if d["rotate"]:                              # Ctrl + drag: turn the agents around their own position
            ang = (p.x() - d["x0"]) * 0.01
            R = mu.compose((0, 0, 0), (0, ang, 0), (1, 1, 1), 0)
            for i, M in d["M0"].items():
                M2 = M.copy(); t = M[3, :3].copy()
                M2[3, :3] = 0; M2 = M2 @ R; M2[3, :3] = t
                ag[i]["M"] = M2.reshape(-1).tolist()
        else:
            q = self._ground_hit(p.x(), p.y(), d["y0"])
            if q is None or d["start"] is None:
                return
            dv = q - d["start"]
            for i, M in d["M0"].items():
                M2 = M.copy(); M2[3, :3] += dv
                ag[i]["M"] = M2.reshape(-1).tolist()
        self.update()

    def _crowd_release(self, e):
        d = self._crowd_drag
        self._crowd_drag = None
        if "box" in d:
            a, b = d["box"]
            r = QtCore.QRectF(a, b).normalized()
            if r.width() > 3 and r.height() > 3:
                self.app.crowd_sel = self.crowd.pick_rect(r)
                if hasattr(self.app, "crowd_panel"):
                    self.app.crowd_panel.refresh_selection()
        self.update()
