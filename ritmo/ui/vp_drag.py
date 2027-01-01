"""Viewport: dragging with the manipulators (move / rotate / scale, components) with V snap and D pivot (Maya).
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import math

import numpy as np

from ..core import mathutil as mu
from .. import crashlog


class DragMixin:
    def _rig_mesh_points(self, ri, sn):
        """Deformed world vertices of a character's meshes (engine rigs give points, others skin palettes)."""
        rig = self.app.scene.rigs[ri].rig
        out = []
        for mi, P in enumerate(sn.get("mesh", []) or []):
            P = np.asarray(P) if P is not None else None
            if P is None or not len(P):
                continue
            if P.ndim == 2 and P.shape[1] == 3:
                out.append(P[:: max(1, len(P) // 60000)])
                continue
            m = rig.meshes[mi] if mi < len(rig.meshes) else None
            if m is None or P.ndim != 3 or m.get("points") is None:
                continue
            V = np.asarray(m["points"], float)
            step = max(1, len(V) // 60000)
            V = V[::step]
            Vh = np.c_[V, np.ones(len(V))]
            if "wIdx" in m and len(P) > 1:
                idx = np.asarray(m["wIdx"]).astype(int)[::step]
                w = np.asarray(m["wVal"], float)[::step]
                W = np.zeros((len(V), 3))
                for j in range(idx.shape[1]):
                    W += w[:, j:j + 1] * np.einsum("ni,nij->nj", Vh, P[np.clip(idx[:, j], 0, len(P) - 1)])[:, :3]
                out.append(W)
            else:
                out.append((Vh @ P[0])[:, :3])
        return out

    def _snap_points_world(self):
        """World points V snaps to: mesh vertices (characters, models, sets) and control / object pivots."""
        key = (id(self.snaps), self.app.scene.frame, len(self.app.scene.models or ()))
        memo = getattr(self, "_snap_memo", None)
        if memo is not None and memo[0] == key:
            return memo[1]
        pts = []
        moving = {(it["ri"], it["node"].name) for it in (self.drag or {}).get("items", [])}
        for ri, sn in enumerate(self.snaps or []):
            if sn is None or ri >= len(self.app.scene.rigs) or not self.app.scene.rigs[ri].visible:
                continue
            for nm, M in (sn.get("ctrl") or {}).items():
                if (ri, nm) not in moving:
                    pts.append(np.asarray(M)[3, :3][None])
            if any(r == ri for r, _n in moving) and not getattr(self.app.scene.rigs[ri].rig, "is_model_rig", False):
                continue                               # the character being moved does not snap to itself
            try:
                pts += self._rig_mesh_points(ri, sn)
            except Exception:
                crashlog.warn("snap: rig mesh points not read")
        mt = getattr(self, "model_tools", None)
        mr = self.app.scene.model_rig()
        mri = self.app.scene.rigs.index(mr) if mr is not None else -1
        for m in self.app.scene.models or []:
            if (mri, m["name"]) in moving or mt is None:
                continue
            P = np.asarray(m["mesh"]["points"], float)
            if len(P):
                pts.append((np.c_[P, np.ones(len(P))] @ mt.world(m["name"]))[:, :3])
        for g in self.mesh_gpu or []:
            if g.get("static") and g.get("bbox") is not None and g.get("set", -1) < len(self.app.scene.sets):
                B = np.asarray(g["bbox"], float).reshape(8, -1)[:, :3]
                pts.append((np.c_[B, np.ones(8)] @ self.set_matrix(g))[:, :3])
        W = np.concatenate(pts) if pts else np.zeros((0, 3))
        self._snap_memo = (key, W)
        return W

    def _curve_points_world(self):
        """Points along the control curves and NURBS curves (C snap), densified so a snap can land mid-span."""
        segs = []
        moving = {(it["ri"], it["node"].name) for it in (self.drag or {}).get("items", [])}
        for ri, inst in enumerate(self.app.scene.rigs):
            if not inst.visible:
                continue
            for n in inst.rig.nodes.values():
                if (ri, n.name) in moving:
                    continue
                sn = self.snaps[ri] if self.snaps and ri < len(self.snaps) and self.snaps[ri] else {}
                M = (sn.get("ctrl") or {}).get(n.name)
                if M is None and hasattr(n, "out"):
                    M = n.out.get("worldMatrix")
                for shp in getattr(n, "shapes", ()) or ():
                    pts = shp.get("points") or []
                    if len(pts) < 2 or M is None:
                        continue
                    P = np.asarray(pts, float)[:, :3]
                    segs.append((np.c_[P, np.ones(len(P))] @ np.asarray(M))[:, :3])
        mt = getattr(self, "model_tools", None)
        for m in self.app.scene.models or []:
            if m.get("nurbs") and mt is not None and m["nurbs"].get("kind", "curve") == "curve":
                P = np.asarray(m["mesh"]["points"], float)
                if len(P) > 1:
                    segs.append((np.c_[P, np.ones(len(P))] @ mt.world(m["name"]))[:, :3])
        out = []
        for P in segs:
            a, b = P[:-1], P[1:]
            t = np.linspace(0, 1, 9)[:-1]
            out.append((a[:, None, :] + (b - a)[:, None, :] * t[None, :, None]).reshape(-1, 3))
            out.append(P[-1:])
        return np.concatenate(out) if out else np.zeros((0, 3))

    def _grid_snap(self, p):
        cell = float(getattr(self, "_grid_cell", None) or 1.0)
        return np.round(np.asarray(p, float) / cell) * cell

    def _snap_target(self, pos, radius=30.0):
        """Closest snap point to the cursor on screen (within radius px), in front of the camera: vertices and
        pivots (V) or curves (C)."""
        W = []
        if getattr(self, "snap_points", False):
            W.append(self._snap_points_world())
        if getattr(self, "snap_curve", False):
            W.append(self._curve_points_world())
        W = np.concatenate(W) if W else np.zeros((0, 3))
        if not len(W):
            return None
        sp, ok = self.project(W)
        d = np.hypot(sp[:, 0] - pos.x(), sp[:, 1] - pos.y())
        d = np.where(ok, d, np.inf)
        k = int(np.argmin(d))
        return W[k].copy() if d[k] <= radius else None

    def _pivot_editable(self, it):
        mr = self.app.scene.model_rig()
        return mr is not None and self.app.scene.rigs[it["ri"]] is mr and self.app.scene.model(it["node"].name) is not None

    def _drag_pivot(self, pos):
        """D: the pivot follows the manipulator (snaps with V); the object does not move (Maya keeps it in place
        with rotatePivotTranslate)."""
        d = self.drag
        c, axes, size = d["gf"]
        snap = self._snap_target(pos)
        p1 = snap if snap is not None else self._move_point(d["axis"], pos, d["gf"])
        if p1 is None or d.get("p0") is None:
            return
        target = p1 if snap is not None else c + (p1 - d["p0"])
        if snap is None and getattr(self, "snap_grid", False):
            target = self._grid_snap(target)
        name = d["piv_name"]
        W = self.model_tools.world(name)
        local = np.r_[target, 1.0] @ np.linalg.inv(W)
        self.app.scene.set_model_pivot(name, local[:3].tolist())
        self.update()

    def _drag_custom_pivot(self, pos):
        """D on a rig control: the manipulator's pivot moves (stored in the control's space, so it follows it)."""
        d = self.drag
        c, axes, size = d["gf"]
        snap = self._snap_target(pos)
        p1 = snap if snap is not None else self._move_point(d["axis"], pos, d["gf"])
        if p1 is None or d.get("p0") is None:
            return
        target = p1 if snap is not None else c + (p1 - d["p0"])
        if snap is None and getattr(self, "snap_grid", False):
            target = self._grid_snap(target)
        ri, name = self.app.selection[-1]
        M = self.snaps[ri]["ctrl"].get(name)
        if M is None:
            return
        if not hasattr(self, "custom_pivots"):
            self.custom_pivots = {}
        self.custom_pivots[(ri, name)] = (np.r_[target, 1.0] @ np.linalg.inv(np.asarray(M, float)))[:3]
        self.update()

    def _mouse_ray(self, pos):
        W, H = max(1, self.width()), max(1, self.height())
        iVP = np.linalg.inv(self.view_proj())
        nx, ny = pos.x() / W * 2 - 1, 1 - pos.y() / H * 2
        a = np.array([nx, ny, -1.0, 1.0]) @ iVP; b = np.array([nx, ny, 1.0, 1.0]) @ iVP
        a = a[:3] / a[3]; b = b[:3] / b[3]
        d = b - a
        return a, d / max(np.linalg.norm(d), 1e-12)

    def _move_point(self, axis, pos, gf):
        """World point the move handle follows: on the axis line (closest to the mouse ray), on the handle's plane
        or on the view plane (Maya: the control stays under the cursor)."""
        c, axes, size = gf
        o, r = self._mouse_ray(pos)
        if axis in (0, 1, 2):
            u = axes[axis] / max(np.linalg.norm(axes[axis]), 1e-9)
            w0 = c - o
            b = float(np.dot(u, r)); dd = float(np.dot(u, w0)); e = float(np.dot(r, w0))
            den = 1.0 - b * b
            if den < 1e-6:                                  # axis pointing at the camera
                return None
            t = (b * e - dd) / den
            return c + u * t
        if axis in (5, 6, 7):
            n = axes[axis - 5]
        else:
            n = self.cam.eye() - c
        n = n / max(np.linalg.norm(n), 1e-9)
        den = float(np.dot(n, r))
        if abs(den) < 1e-6:
            return None
        t = float(np.dot(n, c - o)) / den
        return o + r * t

    def _translate_jacobian(self, it):
        """World position change per unit of each translate channel, measured on the rig (pivots, offset
        parents, controls that also drive their parent): moving by world delta dw is solving J @ dt = dw."""
        scene = self.app.scene
        inst = scene.rigs[it["ri"]]
        node = it["node"]
        keys = [k for k in ("tx", "ty", "tz") if k in it["chans"]]
        if not keys:
            return None
        prog = getattr(inst.rig, "prog", None)
        if prog is not None and prog._stop is None:         # only as far as the control itself, not the whole rig
            with prog.probing(node.name):
                if prog._stop is not None:
                    return self._translate_jacobian(it)
        pend = {cid: v for (r_, cid), v in scene.pending.items() if r_ == it["ri"]}
        base = {it["chans"][k]: it["vals"][k] for k in keys}

        def pos(vals):
            p_ = dict(pend); p_.update(vals)
            inst.apply(scene.frame, p_, False)
            W = node.out.get("worldMatrix")
            return None if W is None else np.asarray(W, float)[3, :3]
        p0 = pos(base)
        if p0 is None:
            return None
        J = np.zeros((3, 3))
        for j, k in enumerate(("tx", "ty", "tz")):
            if k not in keys:
                continue
            v = dict(base); v[it["chans"][k]] = base[it["chans"][k]] + 1.0
            p1 = pos(v)
            if p1 is None:
                return None
            J[:, j] = p1 - p0
        pos(base)
        return J

    def _drag_comps(self, pos):
        """Move / rotate / scale the selected vertices (in the model's space, about the selection centre)."""
        d = self.drag
        c, axes, size = d["gf"]
        M = d["M"]; iM = np.linalg.inv(M)
        P0 = d["P0"]; vs = d["verts"]
        W0 = (np.c_[P0[vs], np.ones(len(vs))] @ M)[:, :3]
        if self.tool == "translate":
            p1 = self._move_point(d["axis"], pos, d["gf"])
            if p1 is None or d.get("p0") is None:
                return
            W1 = W0 + (p1 - d["p0"])
        elif self.tool == "rotate":
            D, _ang = self._rotation_delta(pos)
            W1 = (W0 - c) @ D + c
        else:
            m = np.array([pos.x(), pos.y()])
            f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
            k = np.ones(3)
            if d["axis"] in (0, 1, 2):
                k[d["axis"]] = f
            elif d["axis"] in (5, 6, 7):
                k[list(self.PLANE_OF[d["axis"]])] = f
            else:
                k[:] = f
            W1 = (W0 - c) * k + c
        P = P0.copy()
        P[vs] = (np.c_[W1, np.ones(len(vs))] @ iM)[:, :3]
        mdl = self.app.scene.model(d["comps"])
        mdl["mesh"] = dict(mdl["mesh"], points=P.tolist())          # faces / UVs unchanged
        mdl["rev"] = mdl.get("rev", 0) + 1
        self.update()

    def _update_drag(self, pos):
        if "comps" in self.drag:
            return self._drag_comps(pos)
        if "set" in self.drag:
            return self._drag_set(pos)
        d = self.drag
        c, axes, size = d["gf"]
        ax = axes[min(d["axis"], 2)]
        m = np.array([pos.x(), pos.y()])
        scene = self.app.scene
        if self.tool == "scale":
            sp, _ = self.project(np.array([c, c + ax * size]))
            sdir = sp[1] - sp[0]
            L2 = float(np.dot(sdir, sdir))
            if L2 < 1e-6:
                return
            if d["axis"] == 8:                               # centre: uniform (Maya: drag right grows)
                f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
                ks = ("sx", "sy", "sz")
            elif d["axis"] in (5, 6, 7):
                f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
                ks = tuple(("sx", "sy", "sz")[i] for i in self.PLANE_OF[d["axis"]])
            else:
                f = max(0.01, 1.0 + float(np.dot(m - d["start"], sdir)) / L2)
                ks = (("sx", "sy", "sz")[d["axis"]],)
            for it in d["items"]:
                for k in ks:
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] * f)
            self.poseEdited.emit(False)
            self.update()
            return
        if self.tool == "translate" and d.get("pivot"):
            return self._drag_pivot(pos)
        if self.tool == "translate" and d.get("cpivot"):
            return self._drag_custom_pivot(pos)
        if self.tool == "translate":
            p1 = self._move_point(d["axis"], pos, d["gf"]) if d.get("p0") is not None else None
            snap = self._snap_target(pos)
            if snap is None and getattr(self, "snap_grid", False) and p1 is not None:
                snap = self._grid_snap(c + (p1 - d["p0"]))
            if snap is not None:                       # Maya V / C / X: the pivot lands on the point (along the handle)
                dw = snap - c
                if d["axis"] in (0, 1, 2):
                    u = ax / max(np.linalg.norm(ax), 1e-9); dw = u * float(np.dot(dw, u))
                elif d["axis"] in (5, 6, 7):
                    n_ = axes[d["axis"] - 5] / max(np.linalg.norm(axes[d["axis"] - 5]), 1e-9)
                    dw = dw - n_ * float(np.dot(dw, n_))
            elif p1 is not None:
                dw = p1 - d["p0"]
            else:                                           # fall back to the screen projection of the axis
                sp, _ = self.project(np.array([c, c + ax * size]))
                sdir = sp[1] - sp[0]
                L2 = float(np.dot(sdir, sdir))
                if L2 < 1e-6:
                    return
                dw = ax * (float(np.dot(m - d["start"], sdir)) / L2 * size)
            for it in d["items"]:
                J = it.get("J")
                if J is not None and np.linalg.matrix_rank(J, 1e-9) > 0:
                    cols = [j for j, k in enumerate(("tx", "ty", "tz")) if k in it["chans"]]
                    sol = np.linalg.lstsq(J[:, cols], dw, rcond=None)[0]
                    dl = np.zeros(3); dl[cols] = sol
                else:
                    dl = dw @ mu.inv(np.pad(it["A"], ((0, 1), (0, 1))) + np.diag([0, 0, 0, 1]))[:3, :3]
                for i, k in enumerate(("tx", "ty", "tz")):
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + dl[i])
        else:
            D, ang = self._rotation_delta(pos)
            if self.space == "gimbal" and d["axis"] < 3:
                k = ("rx", "ry", "rz")[d["axis"]]
                for it in d["items"]:
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + ang)
                self._custom_pivot_follow(D)
                self.poseEdited.emit(False)
                self.update()
                return
            per_item = self.space == "local" and d["axis"] < 3 and len(d["items"]) > 1
            for it in d["items"]:
                node = it["node"]
                ro = int(node.values.get("rotateOrder", 0) or 0)
                Di = D
                if per_item:
                    # Maya, Object space with several objects: each turns about its OWN axis by the same angle (two
                    # mirrored clavicles both go up), not all about the first one's axis
                    ax = np.asarray(it["world"], float)[d["axis"], :3]
                    n_ = float(np.linalg.norm(ax))
                    if n_ > 1e-9:
                        Di = mu.axis_angle_mat(ax / n_, ang)[:3, :3]
                r0 = np.array([it["vals"].get(k, 0.0) for k in ("rx", "ry", "rz")])
                R = mu.euler_to_mat(r0, ro)[:3, :3]
                JO = mu.euler_to_mat(np.asarray(node.values.get("jointOrient", [0, 0, 0]), float))[:3, :3] if node.type == "joint" else np.identity(3)
                A = mu.normalize_rows(it["A"].copy())
                Rn = R @ JO @ A @ Di @ A.T @ JO.T
                # closest to the value of the previous step (not of the drag start): a long drag goes past 180
                # degrees without the channels jumping, so keys made from it do not turn back
                e = mu.euler_closest(Rn, ro, it.get("e_prev", r0))
                it["e_prev"] = e
                for i, k in enumerate(("rx", "ry", "rz")):
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], float(e[i]))
            self._custom_pivot_follow(D)
        self.poseEdited.emit(False)
        self.update()

    def _custom_pivot_follow(self, D):
        """Rotating about a custom pivot: each control's own pivot swings around it, so its translate follows."""
        d = self.drag
        c = d.get("cpiv_c")
        if c is None:
            return
        scene = self.app.scene
        for it in d["items"]:
            J = it.get("J")
            if J is None or "rp0" not in it:
                continue
            cols = [j for j, k in enumerate(("tx", "ty", "tz")) if k in it["chans"]]
            if not cols:
                continue
            dw = (c + (it["rp0"] - c) @ D) - it["rp0"]
            sol = np.linalg.lstsq(J[:, cols], dw, rcond=None)[0]
            for j, col in enumerate(cols):
                k = ("tx", "ty", "tz")[col]
                scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + sol[j])

    def _end_drag(self):
        if getattr(self, "_geo_tool", None) is not None:          # a drag on the geometry: the tool stays as it was
            self.tool, self._geo_tool = self._geo_tool, None
        if self.drag is not None and self.drag.get("cpivot"):
            self.tool = getattr(self, "tool_before_pivot", self.tool)
            self.drag = None
            self.update()
            return
        if self.drag is not None and self.drag.get("pivot"):
            self.tool = getattr(self, "tool_before_pivot", self.tool)
            self.drag = None
            self.app.pose_changed(True)
            self.update()
            return
        if self.drag is not None and "comps" in self.drag:
            self.drag = None
            self.update()
            return
        was_set = self.drag is not None and "set" in self.drag
        self.drag = None
        if was_set:
            self.update()
            return
        self.poseEdited.emit(True)
        self.update()
