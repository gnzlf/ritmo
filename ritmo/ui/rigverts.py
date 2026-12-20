"""Vertex mode (F9) on the meshes of referenced rigs: click / box select vertices for the tools that work on them
(cluster, softMod, the studio's fix tools). The selection is the one maya.cmds sees ("hero:body.vtx[12]").
Also draws the vertex colours tools paint as feedback (polyColorPerVertex: weight maps)."""
import numpy as np
from OpenGL import GL as gl
from PySide6 import QtCore

from ..mayacompat import graphcmds as G
from ..mayacompat import graphwrap as W

VERT = (0.65, 0.1, 0.65, 1.0)
SEL = (1.0, 0.85, 0.1, 1.0)
CLICK = 12.0                        # pixels: how far from a vertex a click still takes it


def active(app):
    return bool(getattr(app, "rig_vtx", False))


def leave(app):
    if active(app):
        app.rig_vtx = False
        app.rig_vtx_mesh = None
        W.COMPONENTS[:] = []


def selected():
    """{(ri, mi): [vertex, ...]} of the component selection on rig meshes."""
    out = {}
    for c in W.COMPONENTS:
        m = G.rig_mesh(c) if ".vtx[" in c else None
        if m is not None:
            out.setdefault((m[0], m[2]), []).extend(G.comp_indices(c))
    return out


def _points(vp, key):
    if not vp.snaps or key[0] >= len(vp.snaps):
        return None
    ms = vp.snaps[key[0]]["mesh"]
    P = ms[key[1]] if key[1] < len(ms) else None
    return None if P is None else np.asarray(P, float)


def select(vp, a, b, mods):
    app = vp.app
    add = bool(mods & QtCore.Qt.ShiftModifier)
    sub = bool(mods & QtCore.Qt.ControlModifier)
    key, got = getattr(app, "rig_vtx_mesh", None), []
    if (b - a).manhattanLength() < 4:
        hit = vp.pick_geometry(a)
        if hit is not None:
            first = hit != key
            app.rig_vtx_mesh = key = hit
            P = _points(vp, key)
            if P is not None:
                s, front = vp.project(P)
                d = np.hypot(s[:, 0] - a.x(), s[:, 1] - a.y())
                d[~front] = 1e9
                near = np.flatnonzero(d <= CLICK)
                if len(near):
                    # of the vertices under the cursor, the one nearest to the camera (not the far side's)
                    w = (np.c_[P[near], np.ones(len(near))] @ vp.view_proj())[:, 3]
                    front_ones = near[w <= w.min() + 0.05 * abs(w.min())]
                    got = [int(front_ones[np.argmin(d[front_ones])])]
            if first and not got:
                app.status.showMessage("%s: click or box select its vertices" % W.mesh_name(*key), 4000)
    elif key is not None:
        P = _points(vp, key)
        if P is not None:
            r = QtCore.QRectF(a, b).normalized()
            s, front = vp.project(P)
            got = np.flatnonzero(front & (s[:, 0] >= r.left()) & (s[:, 0] <= r.right())
                                 & (s[:, 1] >= r.top()) & (s[:, 1] <= r.bottom())).tolist()
    if key is None:
        app.status.showMessage("Click the character's mesh first, then its vertices", 4000)
        return
    if add or sub:
        have = selected().get(tuple(key), [])
        if sub:
            new = [v for v in have if v not in set(got)]
        else:                                     # Maya: Shift toggles
            hs, gs = set(have), set(got)
            new = [v for v in have if v not in gs] + [v for v in got if v not in hs]
    else:
        new = got
    W.select_vertices(key[0], key[1], new)
    app.status.showMessage("%d vert%s selected" % (len(new), "ex" if len(new) == 1 else "ices"), 2000)
    from ..mayacompat import ui
    ui.fire("SelectionChanged")


def draw(vp):
    """Weight colours, then (in vertex mode) the mesh's vertices with the selected ones highlighted."""
    for key, col in list(W.COLORS.items()):
        P = _points(vp, key)
        if P is None or len(P) != len(col):
            continue
        T = np.asarray(vp.app.scene.rigs[key[0]].rig.meshes[key[1]]["tris"], np.int64).reshape(-1)
        gl.glEnable(gl.GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(-1.0, -1.0)
        vp._draw_dyn(np.c_[P[T], col[T, :3]], gl.GL_TRIANGLES, vertex_color=True)
        gl.glDisable(gl.GL_POLYGON_OFFSET_FILL)
    if not active(vp.app):
        return
    sel = selected()
    key = getattr(vp.app, "rig_vtx_mesh", None)
    if key is not None:
        P = _points(vp, key)
        if P is not None:
            gl.glPointSize(4.0)
            vp._draw_dyn(P, gl.GL_POINTS, VERT)
    gl.glDisable(gl.GL_DEPTH_TEST)
    gl.glPointSize(8.0)
    for k, vs in sel.items():
        P = _points(vp, k)
        if P is not None:
            vp._draw_dyn(P[[v for v in vs if v < len(P)]], gl.GL_POINTS, SEL)
    gl.glPointSize(1.0)
    gl.glEnable(gl.GL_DEPTH_TEST)
