"""Viewport: editable motion trails.
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import math

import numpy as np


class MotionTrailMixin:
    def _trail_press(self, e):
        if not self.show_trails or not getattr(self, "_trail_keys", None):
            return False
        p = e.position()
        best = None
        cur = int(round(self.app.scene.frame))
        for ri, name, f, W in self._trail_keys:
            if f == cur:                      # the control itself is there: its manipulator wins
                continue
            sp, ok = self.project(W[3, :3])
            if not ok[0]:
                continue
            d = math.hypot(sp[0, 0] - p.x(), sp[0, 1] - p.y())
            if d < 9 and (best is None or d < best[0]):
                best = (d, ri, name, f, W)
        if best is None:
            return False
        _d, ri, name, f, W = best
        inst = self.app.scene.rigs[ri]
        tcs = ["%s.translate%s" % (name, a) for a in "XYZ"]
        if not any(c in inst.rig.channels for c in tcs):
            return False
        hom = np.r_[W[3, :3], 1.0] @ self.view_proj()
        self.app.scene.checkpoint()
        if int(self.app.scene.frame) != f:
            self.app.goto(f)
        self._trail_drag = {"ri": ri, "name": name, "f": f, "W": W, "z": hom[2] / hom[3], "p": W[3, :3].copy()}
        return True

    def _trail_move(self, e):
        d = self._trail_drag
        scene = self.app.scene
        p = e.position()
        W_, H_ = max(1, self.width()), max(1, self.height())
        ndc = np.array([p.x() / W_ * 2 - 1, 1 - p.y() / H_ * 2, d["z"], 1.0]) @ np.linalg.inv(self.view_proj())
        q = ndc[:3] / ndc[3]
        ri, name, f = d["ri"], d["name"], d["f"]
        inst = scene.rigs[ri]
        ch = inst.rig.channels
        cids = ["%s.translate%s" % (name, a) for a in "XYZ"]
        live = [k for k, c in enumerate(cids) if c in ch]
        t0 = np.array([inst.channel_value(c, f) if c in ch else 0.0 for c in cids])

        def pos(tv):                          # the control's world position with these translate values
            inst.apply(f, {cids[k]: float(tv[k]) for k in live}, True)
            node = inst.rig.nodes.get(name)
            W = node.out.get("worldMatrix") if node is not None else None
            return np.asarray(W, float)[3, :3] if W is not None else np.zeros(3)
        # Newton steps with a finite-difference Jacobian: works whatever the rig does with its translate
        # (pivots, offset parents, controls that also drive their own parent)
        p0 = pos(t0)
        h = 1.0
        J = np.zeros((3, len(live)))
        for j, k in enumerate(live):
            tv = t0.copy(); tv[k] += h
            J[:, j] = (pos(tv) - p0) / h
        tl = t0.copy()
        for _ in range(2):
            pc = pos(tl)
            dt = np.linalg.lstsq(J, q - pc, rcond=None)[0]
            for j, k in enumerate(live):
                tl[k] += dt[j]
        from ..core.animation import AnimCurve
        for k, a in enumerate("XYZ"):
            cid = "%s.translate%s" % (name, a)
            if cid not in ch:
                continue
            c = inst.curves.get(cid)
            if c is None:
                c = inst.curves[cid] = AnimCurve()
            c.set_key(f, inst.to_layer_value(cid, f, float(tl[k])))
        d["p"] = q
        # the trail between the neighbouring keys follows while dragging
        ts = sorted(scene.key_times(ri, self.app.channels_of(ri, name)))
        i = ts.index(f) if f in ts else 0
        a0 = int(ts[max(0, i - 2)]) if ts else scene.start
        a1 = int(ts[min(len(ts) - 1, i + 2)]) if ts else scene.end
        if i - 2 < 0:
            a0 = scene.start
        if i + 2 >= len(ts):
            a1 = scene.end
        frames = list(range(max(scene.start, a0), min(scene.end, a1) + 1))
        scene.invalidate(frames=frames, rigs=[ri])
        for fr in frames:
            scene.snapshot(fr)
        self.app.pose_changed(False)
        self.update()

    def _trail_release(self, e):
        self._trail_drag = None
        self.app.pose_changed(True)
        self.update()
