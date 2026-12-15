"""Maya's Paint Skin Weights Tool: see and paint the skinCluster weights of a rig mesh.

The selected mesh (or the one clicked first) shows the weights of the current influence in grey (white = 1,
black = 0, as in Maya). LMB paints with the mode of the panel (Replace / Add / Scale / Smooth); Ctrl+LMB paints the
opposite (Replace 0 / subtract / ...); B + drag or [ ] change the brush size. Every stroke is one undo step; the
painted weights are saved with the scene and go to Maya with File > Export to Maya Scene."""
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import skinpaint as sp

GL_TRIANGLES = 0x0004


class SkinPaintState:
    """Tool state shared by the viewports (target mesh, influence, brush)."""

    def __init__(self, app):
        self.app = app
        self.target = None            # (rig index, mesh index)
        self.influence = 0
        self.mode = "replace"
        self.value = 1.0
        self.opacity = 1.0
        self.radius = 40.0
        self.locked = {}              # {(ri, skin name, gi): set(influence ids)}
        self.ramp = False             # Maya "Color ramp" display instead of greys
        self._w = None                # (key, weights) of the shown influence
        self.stroke = None
        self.listeners = []

    # ------------------------------------------------------------------ target
    def skin(self):
        if self.target is None:
            return None, None
        ri, mi = self.target
        scene = self.app.scene
        if ri >= len(scene.rigs):
            return None, None
        inst = scene.rigs[ri]
        return inst, inst.skin_for_mesh(mi)

    def set_target(self, target):
        if target == self.target:
            return
        self.target = target
        inst, sk = self.skin()
        if sk is None:
            self.target = None
        self.influence = 0
        if sk is not None:
            # Maya starts on the influence with most weight under the selection; the first used influence here
            from ..engine import skinweights as sw
            _rp, cols, vals = sw.get(inst.rig.prog, sk["start"])
            if len(cols):
                self.influence = int(np.bincount(cols, weights=vals, minlength=len(sk["influences"])).argmax())
        self._w = None
        self.changed()

    def target_from_selection(self):
        scene = self.app.scene
        for ri, mi in getattr(self.app, "geo_selection", []) or []:
            if ri < len(scene.rigs) and scene.rigs[ri].skin_for_mesh(mi) is not None:
                self.set_target((ri, mi))
                return True
        return False

    def locked_set(self):
        inst, sk = self.skin()
        if sk is None:
            return set()
        return self.locked.setdefault((self.target[0], sk["name"], sk["gi"]), set())

    def changed(self):
        for f in list(self.listeners):
            f()

    def weights(self):
        """(nv,) weights of the current influence on the target (cached until painted)."""
        inst, sk = self.skin()
        if sk is None:
            return None
        key = (self.target, self.influence, id(inst), inst.rig.prog.P[sk["start"] + 2 + 9])
        if self._w is None or self._w[0] != key:
            from ..engine import skinweights as sw
            self._w = (key, sw.influence_weights(inst.rig.prog, sk["start"], self.influence))
        return self._w[1]

    # ------------------------------------------------------------------ painting
    def begin(self, vp, pos, invert):
        inst, sk = self.skin()
        if sk is None:
            return False
        self.app.scene.checkpoint()
        self.stroke = {"invert": invert, "depth": vp.mesh_depth(), "last_eval": time.time(), "touched": False}
        self.dab(vp, pos)
        return True

    def _verts_under(self, vp, pos, P):
        VP = vp.view_proj()
        W, H = max(1, vp.width()), max(1, vp.height())
        hom = P @ VP[:3] + VP[3]
        front = hom[:, 3] > 1e-6
        ndc = np.zeros((len(P), 3))
        ndc[front] = hom[front, :3] / hom[front, 3:4]
        sx = (ndc[:, 0] * 0.5 + 0.5) * W
        sy = (1 - (ndc[:, 1] * 0.5 + 0.5)) * H
        d2 = (sx - pos.x()) ** 2 + (sy - pos.y()) ** 2
        R = self.radius
        sel = front & (d2 < R * R)
        idx = np.nonzero(sel)[0]
        depth = self.stroke.get("depth") if self.stroke else None
        if depth is not None and len(idx):
            dpr = vp.devicePixelRatioF()
            ix = np.clip((sx[idx] * dpr).astype(int), 0, depth.shape[1] - 1)
            iy = np.clip((sy[idx] * dpr).astype(int), 0, depth.shape[0] - 1)
            z = ndc[idx, 2] * 0.5 + 0.5
            idx = idx[z <= depth[iy, ix] + 2e-3]
        t = np.sqrt(d2[idx]) / R
        fall = (1.0 - t * t) ** 2                  # Maya's soft (gaussian-like) brush profile
        return idx, fall

    def dab(self, vp, pos):
        inst, sk = self.skin()
        st = self.stroke
        if sk is None or st is None:
            return
        snaps = vp.snaps or []
        ri, mi = self.target
        if ri >= len(snaps) or snaps[ri] is None:
            return
        P = np.asarray(snaps[ri]["mesh"][mi], float)
        if P.ndim != 2 or len(P) != sk["nv"]:
            return
        idx, fall = self._verts_under(vp, pos, P)
        if len(idx) == 0:
            return
        mode, value = self.mode, self.value
        if st["invert"]:                            # Ctrl: the opposite stroke
            if mode == "replace":
                value = 0.0
            elif mode == "add":
                value = -value
            elif mode == "scale":
                value = 1.0 / max(value, 1e-3) if value > 0 else 1.0
        strengths = {int(v): float(f) * self.opacity for v, f in zip(idx, fall)}
        rows = inst.skin_rows(sk, [int(v) for v in idx])
        topo = inst.topo(mi)
        new = sp.paint(rows, self.influence, mode, value, strengths, self.locked_set(),
                       neighbors=lambda v: topo.ring_dst[topo.ring_ptr[v]:topo.ring_ptr[v + 1]],
                       all_rows=lambda ids: inst.skin_rows(sk, ids))
        if not new:
            return
        inst.set_skin_rows(sk, new)
        st["touched"] = True
        self._w = None
        # the deformation follows the brush a few times a second; the colours on every dab
        if time.time() - st["last_eval"] > 0.15:
            st["last_eval"] = time.time()
            self.app.scene.invalidate(rigs=[ri])
        vp.update()

    def end(self):
        st = self.stroke
        self.stroke = None
        if st and st.get("touched") and self.target is not None:
            self.app.scene.invalidate(rigs=[self.target[0]])
            self.changed()

    def flood(self):
        inst, sk = self.skin()
        if sk is None:
            return
        self.app.scene.checkpoint()
        allv = list(range(sk["nv"]))
        topo = inst.topo(self.target[1])
        rows = inst.skin_rows(sk, allv)
        new = sp.flood(rows, self.influence, self.mode, self.value, self.locked_set(),
                       neighbors=lambda v: topo.ring_dst[topo.ring_ptr[v]:topo.ring_ptr[v + 1]],
                       all_rows=lambda ids: inst.skin_rows(sk, ids))
        inst.set_skin_rows(sk, new)
        self._w = None
        self.app.scene.invalidate(rigs=[self.target[0]])
        self.changed()

    def reset_mesh(self):
        """Back to the rig's own weights on the target mesh."""
        inst, sk = self.skin()
        if sk is None:
            return
        self.app.scene.checkpoint()
        edits = {k: v for k, v in inst.skin_edits.items() if k != (sk["name"], sk["gi"])}
        inst.apply_skin_edits(edits)
        self._w = None
        self.app.scene.invalidate(rigs=[self.target[0]])
        self.changed()

    # ------------------------------------------------------------------ drawing
    def colors(self, w):
        w = np.clip(w, 0.0, 1.0)
        if not self.ramp:
            return np.repeat(w[:, None], 3, 1)
        # Maya's color ramp: black (0) -> blue -> green -> yellow -> red (1)
        stops = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        cols = np.array([[0, 0, 0], [0, 0, 1], [0, 1, 0], [1, 1, 0], [1, 0, 0]], float)
        out = np.empty((len(w), 3))
        for c in range(3):
            out[:, c] = np.interp(w, stops, cols[:, c])
        out[w <= 0.0] = 0.0
        return out

    def draw(self, vp):
        """Weights over the target mesh (vertex colours, lit by the view direction)."""
        inst, sk = self.skin()
        if sk is None or not vp.snaps:
            return
        ri, mi = self.target
        if ri >= len(vp.snaps) or vp.snaps[ri] is None:
            return
        P = np.asarray(vp.snaps[ri]["mesh"][mi], float)
        if P.ndim != 2 or len(P) != sk["nv"]:
            return
        w = self.weights()
        topo = inst.topo(mi)
        N = topo.normals(P)
        eye = np.asarray(vp.cam.eye(), float)
        V = eye[None] - P
        V /= np.maximum(np.linalg.norm(V, axis=1), 1e-12)[:, None]
        shade = 0.35 + 0.65 * np.abs(np.einsum("ij,ij->i", N, V))
        col = self.colors(w) * shade[:, None]
        tris = np.asarray(inst.rig.meshes[mi]["tris"], np.int64).reshape(-1)
        data = np.hstack([P[tris], col[tris]]).astype(np.float32)
        import OpenGL.GL as gl
        gl.glEnable(gl.GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(-1.0, -1.0)
        gl.glDepthFunc(gl.GL_LEQUAL)
        vp._draw_dyn(data, GL_TRIANGLES, (1, 1, 1, 1), vertex_color=True)
        gl.glDisable(gl.GL_POLYGON_OFFSET_FILL)
        gl.glDepthFunc(gl.GL_LESS)

    def draw_brush(self, vp, painter, pos):
        inst, sk = self.skin()
        r = self.radius
        painter.setPen(QtGui.QPen(QtGui.QColor(255, 80, 80) if sk is not None else QtGui.QColor(180, 180, 180), 1.5))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawEllipse(pos, r, r)
        if sk is None:
            text = "Paint Skin Weights: select or click a skinned mesh"
        else:
            text = "%s  %s %.2f" % (sk["influences"][self.influence].split("|")[-1], self.mode, self.value)
        painter.drawText(pos + QtCore.QPointF(r * 0.72, -r * 0.72), text)


# ---------------------------------------------------------------------- viewport hooks
def state(app):
    st = getattr(app, "skin_paint", None)
    if st is None:
        st = app.skin_paint = SkinPaintState(app)
    return st


def press(vp, e):
    if vp.tool != "skinpaint" or e.button() != QtCore.Qt.LeftButton or (e.modifiers() & QtCore.Qt.AltModifier):
        return False
    st = state(vp.app)
    if st.target is None or (st.skin()[1] is None):
        hit = vp.pick_geometry(e.position())
        if hit is not None and vp.app.scene.rigs[hit[0]].skin_for_mesh(hit[1]) is not None:
            st.set_target(hit)
            vp.app.geo_selection = [hit]
        vp.update()
        return True
    st.begin(vp, e.position(), bool(e.modifiers() & QtCore.Qt.ControlModifier))
    return True


def move(vp, e):
    if vp.tool != "skinpaint":
        return False
    st = state(vp.app)
    vp.brush_pos = e.position()
    if st.stroke is not None and (e.buttons() & QtCore.Qt.LeftButton):
        st.dab(vp, e.position())
    else:
        vp.update()
    return True


def release(vp, e):
    if vp.tool != "skinpaint":
        return False
    st = state(vp.app)
    if st.stroke is not None:
        st.end()
        vp.poseEdited.emit(True)
        vp.update()
    return True


# ---------------------------------------------------------------------- panel
class SkinPaintPanel(QtWidgets.QWidget):
    """Maya's Paint Skin Weights tool settings: influences (with lock), paint operation, value, opacity, flood."""
    MODES = [("replace", "Replace"), ("add", "Add"), ("scale", "Scale"), ("smooth", "Smooth")]

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.st = state(app)
        self.st.listeners.append(self.refresh)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6)
        b = QtWidgets.QPushButton("Paint Skin Weights Tool"); b.setCheckable(True)
        b.setToolTip("Paint the skinCluster weights of the selected mesh (LMB paint, Ctrl+LMB opposite)")
        b.toggled.connect(lambda on: app.set_tool("skinpaint" if on else "rotate"))
        self.tool_btn = b
        lay.addWidget(b)
        self.target_lbl = QtWidgets.QLabel("No skinned mesh: select one or click it with the tool")
        self.target_lbl.setWordWrap(True)
        lay.addWidget(self.target_lbl)
        self.search = QtWidgets.QLineEdit(); self.search.setPlaceholderText("Filter influences")
        self.search.textChanged.connect(self._fill)
        lay.addWidget(self.search)
        self.list = QtWidgets.QListWidget()
        self.list.currentItemChanged.connect(self._pick)
        self.list.itemChanged.connect(self._lock_changed)
        self.list.setToolTip("Influences (joints). The check box locks the influence's weights, like Maya's lock icon.")
        lay.addWidget(self.list, 1)
        row = QtWidgets.QHBoxLayout()
        self.group = QtWidgets.QButtonGroup(self)
        self.mode_btns = {}
        for key, label in self.MODES:
            rb = QtWidgets.QRadioButton(label); rb.setChecked(key == "replace")
            rb.toggled.connect(lambda on, k=key: on and self._set("mode", k))
            self.group.addButton(rb); row.addWidget(rb)
            self.mode_btns[key] = rb
        lay.addLayout(row)
        form = QtWidgets.QFormLayout()
        self.value = QtWidgets.QDoubleSpinBox(); self.value.setRange(0, 1); self.value.setSingleStep(0.05); self.value.setValue(1.0)
        self.value.valueChanged.connect(lambda v: self._set("value", float(v)))
        form.addRow("Value", self.value)
        self.opacity = QtWidgets.QDoubleSpinBox(); self.opacity.setRange(0, 1); self.opacity.setSingleStep(0.05); self.opacity.setValue(1.0)
        self.opacity.valueChanged.connect(lambda v: self._set("opacity", float(v)))
        form.addRow("Opacity", self.opacity)
        self.radius = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.radius.setRange(3, 400); self.radius.setValue(40)
        self.radius.valueChanged.connect(lambda v: self._set("radius", float(v)))
        form.addRow("Radius", self.radius)
        self.ramp = QtWidgets.QCheckBox("Color ramp")
        self.ramp.toggled.connect(lambda on: self._set("ramp", bool(on)))
        form.addRow("Display", self.ramp)
        lay.addLayout(form)
        row = QtWidgets.QHBoxLayout()
        fl = QtWidgets.QPushButton("Flood"); fl.clicked.connect(self.st.flood)
        fl.setToolTip("Apply the operation to every vertex of the mesh")
        rs = QtWidgets.QPushButton("Reset Mesh Weights"); rs.clicked.connect(self._reset)
        rs.setToolTip("Back to the rig's own weights on this mesh")
        sel = QtWidgets.QPushButton("Use Selection"); sel.clicked.connect(self._use_selection)
        row.addWidget(sel); row.addWidget(fl); row.addWidget(rs)
        lay.addLayout(row)
        self._filling = False
        self.refresh()

    def _set(self, k, v):
        setattr(self.st, k, v)
        if k == "mode":
            self.value.setRange(0, 10 if v == "scale" else 1)
        for vp in getattr(self.app, "all_viewports", [self.app.viewport]):
            vp.update()

    def _use_selection(self):
        if not self.st.target_from_selection():
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "Select a mesh with a skinCluster (Select Geometry)")

    def _reset(self):
        self.st.reset_mesh()
        for vp in getattr(self.app, "all_viewports", [self.app.viewport]):
            vp.update()

    def refresh(self):
        self.tool_btn.blockSignals(True)
        self.tool_btn.setChecked(getattr(self.app.viewport, "tool", "") == "skinpaint")
        self.tool_btn.blockSignals(False)
        inst, sk = self.st.skin()
        if sk is None:
            self.target_lbl.setText("No skinned mesh: select one or click it with the tool")
        else:
            m = inst.rig.meshes[self.st.target[1]]["name"].split("|")[-1]
            self.target_lbl.setText("%s:%s  (%s, %d influences)" % (inst.namespace, m, sk["name"], len(sk["influences"])))
        self._fill()

    def _fill(self):
        inst, sk = self.st.skin()
        self._filling = True
        self.list.clear()
        if sk is not None:
            f = self.search.text().strip().lower()
            locked = self.st.locked_set()
            for j, n in enumerate(sk["influences"]):
                short = n.split("|")[-1]
                if f and f not in short.lower():
                    continue
                it = QtWidgets.QListWidgetItem(short)
                it.setData(QtCore.Qt.UserRole, j)
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Checked if j in locked else QtCore.Qt.Unchecked)
                self.list.addItem(it)
                if j == self.st.influence:
                    self.list.setCurrentItem(it)
        self._filling = False

    def _pick(self, cur, _prev):
        if self._filling or cur is None:
            return
        self.st.influence = int(cur.data(QtCore.Qt.UserRole))
        self.st._w = None
        for vp in getattr(self.app, "all_viewports", [self.app.viewport]):
            vp.update()

    def _lock_changed(self, it):
        if self._filling:
            return
        j = int(it.data(QtCore.Qt.UserRole))
        ls = self.st.locked_set()
        if it.checkState() == QtCore.Qt.Checked:
            ls.add(j)
        else:
            ls.discard(j)
