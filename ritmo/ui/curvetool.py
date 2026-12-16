"""Maya's CV Curve Tool and EP Curve Tool in the viewport.

Click to place points (CVs, or edit points the curve passes through), Backspace / Delete removes the last one,
Enter finishes the curve (the tool stays on for the next one, like Maya), Esc throws the points away. Points land
on the grid plane of the view: the ground (Y = 0) in perspective, the view plane through the origin in top /
front / side. Hold X while clicking to snap to the grid. Picking another tool also finishes the curve."""
import numpy as np
from PySide6 import QtCore
from OpenGL import GL as gl

from ..core import nurbsgeo as ng

TOOLS = ("cvcurve", "epcurve")
KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter, QtCore.Qt.Key_Backspace, QtCore.Qt.Key_Delete,
        QtCore.Qt.Key_Escape)
CURVE = (0.26, 1.0, 0.64, 1.0)
CVS = (0.65, 0.1, 0.65, 1.0)


def _state(app):
    st = getattr(app, "_curve_tool", None)
    if st is None:
        st = app._curve_tool = {"points": [], "kind": None, "snap": False}
    return st


def active(vp):
    return vp.tool in TOOLS


def plane_point(vp, x, y):
    """World point under the cursor on the view's grid plane."""
    o, r = vp._mouse_ray(QtCore.QPointF(x, y))
    cam = vp.cam
    if getattr(cam, "ortho", False):
        n = np.array(cam.VIEWS[cam.name][0], float)
    else:
        n = np.array([0.0, 1.0, 0.0])
    den = float(r @ n)
    if abs(den) < 1e-6:                      # looking along the ground: the plane facing the camera instead
        n = -r
        c = np.asarray(cam.target, float)
        den = float(r @ n)
        t = float((c - o) @ n) / den
    else:
        t = float(-(o @ n)) / den
    p = o + r * t
    if getattr(cam, "ortho", False):          # exactly on the plane
        p[np.argmax(np.abs(n))] = 0.0
    return p


def _snap(vp, p):
    cell = float(getattr(vp, "grid_cell", None) or getattr(vp, "_grid_cell", None) or 1.0)
    return np.round(p / cell) * cell


def press(vp, e):
    if not active(vp) or e.button() != QtCore.Qt.LeftButton or (e.modifiers() & QtCore.Qt.AltModifier):
        return False
    st = _state(vp.app)
    kind = "ep" if vp.tool == "epcurve" else "cv"
    if st["kind"] != kind and st["points"]:
        finish(vp.app)
    st["kind"] = kind
    p = plane_point(vp, e.position().x(), e.position().y())
    if st.get("snap"):
        p = _snap(vp, p)
    if st["points"] and np.linalg.norm(p - st["points"][-1]) < 1e-9:
        return True
    st["points"].append(p)
    vp.app.status.showMessage("%s Curve: %d point(s). Enter finishes, Backspace removes the last one"
                              % (kind.upper(), len(st["points"])), 4000)
    vp.update()
    return True


def wants_key(vp, e):
    return active(vp) and (e.key() in KEYS or e.key() == QtCore.Qt.Key_X)


def key(vp, e):
    if not active(vp):
        return False
    st = _state(vp.app)
    k = e.key()
    if k == QtCore.Qt.Key_X:
        st["snap"] = True
        return True
    if k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
        finish(vp.app)
    elif k in (QtCore.Qt.Key_Backspace, QtCore.Qt.Key_Delete):
        if st["points"]:
            st["points"].pop()
    elif k == QtCore.Qt.Key_Escape:
        st["points"] = []
    else:
        return False
    vp.update()
    return True


def key_release(vp, e):
    if active(vp) and e.key() == QtCore.Qt.Key_X and not e.isAutoRepeat():
        _state(vp.app)["snap"] = False
        return True
    return False


def preview(st):
    pts = st["points"]
    if len(pts) < 2:
        return None
    try:
        nb, cvs = (ng.ep_curve if st["kind"] == "ep" else ng.cv_curve)(pts)
    except Exception:
        return None
    return ng.curve_points(nb, cvs)


def finish(app):
    """Make the curve from the placed points (Maya: Enter)."""
    st = _state(app)
    pts, kind = st["points"], st["kind"]
    st["points"] = []
    if len(pts) < 2:
        return None
    name = app.scene.add_curve(pts, ep=(kind == "ep"))
    app._chan_cache = {}
    for v in getattr(app, "all_viewports", None) or [app.viewport]:
        v.rebuild() if hasattr(v, "rebuild") else None
        v.update()
    if hasattr(app, "outliner"):
        app.outliner.rebuild()
    mr = app.scene.model_rig()
    if mr is not None:
        app.set_selection([(app.scene.rigs.index(mr), name)])
    app.status.showMessage("%s made (%d points)" % (name, len(pts)), 4000)
    return name


def draw(vp):
    """The curve being drawn: its points and the curve so far (line program already in use)."""
    if not active(vp):
        return
    st = _state(vp.app)
    if not st["points"]:
        return
    P = np.asarray(st["points"], float)
    gl.glDisable(gl.GL_DEPTH_TEST)
    C = preview(st)
    if C is not None:
        gl.glLineWidth(1.5)
        vp._draw_dyn(np.repeat(C, 2, axis=0)[1:-1], gl.GL_LINES, CURVE)
        gl.glLineWidth(1.0)
    gl.glPointSize(7.0)
    vp._draw_dyn(P, gl.GL_POINTS, CVS)
    gl.glPointSize(1.0)
    gl.glEnable(gl.GL_DEPTH_TEST)
