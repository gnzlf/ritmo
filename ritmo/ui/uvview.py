"""UVs of geometry read from Maya / Alembic / USD (rig meshes, environments) for the UV Editor, view only.

These meshes keep the UVs of their own file: the editor shows them (edges, UV borders, flipped faces, texture),
and a picture of the current view is cached because they can have hundreds of thousands of edges."""
import numpy as np
from PySide6 import QtCore, QtGui

from ..core import materials as mt
from .wireedges import poly_edges

MAX_EDGES = 600000


def selected(app):
    """GPU records of the selected geometry: meshes, an object / group of a set, or the mesh that was clicked to
    select its control."""
    vp = app.viewport
    sel = list(getattr(app, "selection", None) or [])
    geo = [tuple(x) for x in (getattr(app, "geo_selection", None) or [])] if getattr(app, "_last_sel_kind", "") == "geo" else []
    if not geo and not sel and vp.set_sel is not None:
        return list(vp._set_meshes(*vp.set_sel[:2]))
    if not geo and sel:
        c = getattr(app, "geo_clicked", None)
        geo = [tuple(c)] if c and c[0] == sel[-1][0] else []
    by = {(g["ri"], g["mi"]): g for g in vp.mesh_gpu if not g.get("static")}
    return [by[k] for k in geo if k in by]


def _weld(P, uv, tris):
    """Sets keep one point per face corner: corners at the same place with the same UV are one UV point."""
    k = np.c_[np.round(np.asarray(P, float), 5), np.round(np.asarray(uv, float), 6)]
    _u, first, inv = np.unique(k, axis=0, return_index=True, return_inverse=True)
    return np.asarray(uv, float)[first], inv.reshape(-1)[tris]


def _build(uv, T, face):
    T = np.asarray(T, np.int64).reshape(-1, 3)
    face = np.arange(len(T)) if face is None or len(face) != len(T) else np.asarray(face, np.int64)
    E = poly_edges(T, face)
    n = int(T.max()) + 1
    a = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    a.sort(1)
    key, cnt = np.unique(a[:, 0] * n + a[:, 1], return_counts=True)
    c = cnt[np.searchsorted(key, E[:, 0] * n + E[:, 1])]
    q = uv[T]
    area = np.cross(np.c_[q[:, 1] - q[:, 0], np.zeros(len(q))], np.c_[q[:, 2] - q[:, 0], np.zeros(len(q))])[:, 2]
    lines = lambda e: [QtCore.QLineF(*r) for r in np.c_[uv[e[:, 0]], uv[e[:, 1]]].tolist()]
    mid = q.mean(1)
    used = np.unique(np.floor(mid).astype(np.int64), axis=0)
    return {"thin": lines(E[c > 1]), "thick": lines(E[c == 1]), "tri": q, "area": area,
            "lo": uv[T].reshape(-1, 2).min(0), "hi": uv[T].reshape(-1, 2).max(0), "edges": len(E), "faces": len(np.unique(face)),
            "tiles": {1001 + int(u) + 10 * int(v) for u, v in used if 0 <= u < 10 and v >= 0}}


def of_mesh(app, g):
    """UV drawing data of a GPU mesh (computed once and kept with the mesh), or None when it has no UVs."""
    if g.get("static"):
        m = app.viewport._load_set(app.scene.sets[g["set"]]["path"])[g["mi"]]
        uv, T = m.get("uv"), m.get("tris")
        if "_uvview" not in m:
            m["_uvview"] = None
            if uv is not None and len(T) and np.ptp(np.asarray(uv), axis=0).max() > 0:
                U, W = _weld(m["points"], uv, np.asarray(T, np.int64))
                m["_uvview"] = _build(U, W, m.get("tri_face"))
        return m["_uvview"]
    m = app.scene.rigs[g["ri"]].rig.meshes[g["mi"]]
    sh = m.get("shading")
    if sh is None:
        return None
    if "_uvview" not in sh:
        sh["_uvview"] = None
        uv = np.asarray(sh["uv"], float).reshape(-1, 2)
        if len(uv) and len(sh["triUV"]) and np.ptp(uv, axis=0).max() > 0:
            sh["_uvview"] = _build(uv, sh["triUV"], m.get("tri_face"))
    return sh["_uvview"]


def texture(app, g):
    """(path, folders) of the texture on a GPU mesh: of the material with most faces that has one."""
    s, vp = app.scene, app.viewport
    dirs = [d for d in (g.get("base_dirs") or ()) if d]
    over = vp._assigned_view(g)
    if over is not None:
        return over.get("texture"), dirs
    tgt = vp.mat_target(g)
    size = {}
    for grp in g.get("groups") or []:
        size[grp[2]] = size.get(grp[2], 0) + grp[1]
    mats = g.get("materials") or []
    for i in sorted(size, key=size.get, reverse=True) or range(len(mats)):
        if 0 <= i < len(mats):
            t = mt.resolve(s, mats[i], tgt[1] if tgt else None, dirs).get("texture")
            if t:
                return t, dirs
    return None, dirs


class Painter:
    """Draws the geometry's UVs through a cached picture of the current view."""

    def __init__(self):
        self.key = self.pix = None

    def paint(self, p, canvas, items, shade):
        dpr = canvas.devicePixelRatioF()
        key = (canvas.width(), canvas.height(), dpr, canvas.zoom, canvas.pan.x(), canvas.pan.y(), shade,
               tuple(id(d) for _n, d in items))
        if key != self.key:
            pm = QtGui.QPixmap(int(canvas.width() * dpr), int(canvas.height() * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QtCore.Qt.transparent)
            q = QtGui.QPainter(pm)
            total = sum(d["edges"] for _n, d in items)
            q.setRenderHint(QtGui.QPainter.Antialiasing, total < 40000)
            if shade:
                q.drawImage(0, 0, self._shade(canvas, items))
            q.translate(canvas.width() / 2, canvas.height() / 2)
            q.scale(canvas.zoom, -canvas.zoom)
            q.translate(-canvas.pan.x(), -canvas.pan.y())
            for k, col, w in (("thin", QtGui.QColor(200, 215, 235, 190), 1), ("thick", QtGui.QColor(235, 245, 255), 2)):
                pen = QtGui.QPen(col, w)
                pen.setCosmetic(True)
                q.setPen(pen)
                for _n, d in items:
                    if d[k]:
                        q.drawLines(d[k])
            q.end()
            self.key, self.pix = key, pm
        p.drawPixmap(0, 0, self.pix)

    @staticmethod
    def _shade(canvas, items):
        """Faces blue, flipped ones red (Maya's Shade UVs)."""
        img = QtGui.QImage(canvas.width(), canvas.height(), QtGui.QImage.Format_ARGB32_Premultiplied)
        img.fill(QtCore.Qt.transparent)
        q = QtGui.QPainter(img)
        q.setPen(QtCore.Qt.NoPen)
        q.setCompositionMode(QtGui.QPainter.CompositionMode_Source)      # overlaps do not add up
        lo, hi = canvas.to_uv(QtCore.QPointF(0, canvas.height())), canvas.to_uv(QtCore.QPointF(canvas.width(), 0))
        for _n, d in items:
            T = d["tri"]
            see = ((T.max(1) >= lo) & (T.min(1) <= hi)).all(1)
            X = canvas.px_array(T.reshape(-1, 2)).reshape(-1, 3, 2)
            for mask, col in ((d["area"] >= 0, QtGui.QColor(70, 110, 220, 70)), (d["area"] < 0, QtGui.QColor(220, 60, 60, 80))):
                q.setBrush(col)
                for a, b, c in X[mask & see].tolist():
                    q.drawPolygon([QtCore.QPointF(*a), QtCore.QPointF(*b), QtCore.QPointF(*c)])
        q.end()
        return img
