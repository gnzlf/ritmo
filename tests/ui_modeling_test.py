"""python tests/ui_modeling_test.py : polygon modelling in the window - Create > Polygon Primitives, click to
select the model, F11 faces / F10 edges, Extrude + move manipulator, insert edge loop, bevel, delete faces,
smooth preview, undo, save / load, export for Maya."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.core import polymesh as pm
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []
P = lambda x, y: QtCore.QPointF(float(x), float(y))


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def click(vp, x, y, mods=QtCore.Qt.NoModifier):
    p = QtCore.QPointF(x, y)
    vp.mousePressEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonPress, p, p, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, mods))
    vp.mouseReleaseEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, p, p, QtCore.Qt.LeftButton, QtCore.Qt.NoButton, mods))


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def body():
    s = w.scene; vp = w.viewport
    vp.persp.target = np.array([0.0, 0.0, 0.0]); vp.persp.dist = 12.0
    vp.persp.yaw = 0.6; vp.persp.pitch = -0.45
    name = w.create_model("cube")
    m = s.model(name)
    check("cube created and selected", m is not None and w.selection and w.selection[0][1] == name)
    sz = float(np.ptp(np.asarray(m["mesh"]["points"]), axis=0).max())
    vp.repaint(); app.processEvents()
    # click on the model in object mode selects it
    w.set_selection([]); app.processEvents()
    c = vp.project(np.zeros(3)[None])[0][0]
    click(vp, *c)
    check("click on the model selects it", w.selection and w.selection[0][1] == name, str(w.selection))
    # W: move the whole model with the manipulator (its transform is keyable)
    w.set_tool("translate"); vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
    cs = vp.project(gf[0][None])[0][0]
    vp._begin_drag(8, P(*cs)); vp._update_drag(P(cs[0] + 30, cs[1])); vp._end_drag()
    W = vp.model_tools.world(name, s.snapshot(s.frame))
    check("move the model (transform)", np.linalg.norm(W[3, :3]) > 1e-3, str(np.round(W[3, :3], 3)))
    w.undo(); app.processEvents()
    # F11: pick the top face, extrude, drag up
    w.set_selection([(s.rigs.index(s.model_rig()), name)])
    w.set_model_mode("face")
    mesh = pm.PolyMesh.from_dict(m["mesh"])
    top = next(i for i in range(len(mesh.faces)) if mesh.face_normal(i)[1] > 0.9)
    tc = vp.project(mesh.face_center(top)[None])[0][0]
    click(vp, *tc)
    check("F11 + click selects the top face", w.model_comp["items"] == {top}, str(w.model_comp["items"]))
    w._ctrl_e()                                           # Ctrl+E on faces: extrude
    m = s.model(name)
    check("extrude: 10 faces, extruded face selected", len(m["mesh"]["faces"]) == 10 and len(w.model_comp["items"]) == 1)
    vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
    cs = vp.project(gf[0][None])[0][0]
    up = vp.project((gf[0] + np.array([0, gf[2], 0]))[None])[0][0]
    vp._begin_drag(1, P(*cs)); vp._update_drag(P(*(cs + (up - cs) * 0.8))); vp._end_drag()
    pts = np.asarray(s.model(name)["mesh"]["points"])
    check("drag the extruded face up", pts[:, 1].max() > sz * 0.5 + 1e-3, "%.3f vs %.3f" % (pts[:, 1].max(), sz * 0.5))
    mesh = pm.PolyMesh.from_dict(s.model(name)["mesh"])
    check("still a closed mesh", all(len(v) == 2 for v in mesh.edge_faces().values()))
    # F10: an edge, insert edge loop, bevel
    w.set_model_mode("edge")
    e = next(e for e in mesh.edges() if abs(mesh.points[e[0]][1] - mesh.points[e[1]][1]) > sz * 0.5 and
             min(mesh.points[e[0]][1], mesh.points[e[1]][1]) < -sz * 0.4)
    w.model_comp["items"] = {e}
    nf = len(mesh.faces)
    w.mesh_op("loop")
    check("insert edge loop adds a ring of faces", len(s.model(name)["mesh"]["faces"]) > nf)
    w.undo(); app.processEvents()
    w.set_model_mode("edge"); w.model_comp["items"] = {e}
    w.mesh_op("bevel")
    mb = pm.PolyMesh.from_dict(s.model(name)["mesh"])
    check("bevel: a strip (+ fill triangles), closed", nf + 1 <= len(mb.faces) <= nf + 3 and all(len(v) == 2 for v in mb.edge_faces().values()))
    w.undo(); w.undo(); app.processEvents()
    check("undo back to the extruded cube", len(s.model(name)["mesh"]["faces"]) == 10, str(len(s.model(name)["mesh"]["faces"])))
    # delete faces, smooth preview
    w.set_model_mode("face"); w.model_comp["items"] = {0}
    w.mesh_op("delete")
    check("delete a face", len(s.model(name)["mesh"]["faces"]) == 9)
    w.set_model_mode("object")
    w.smooth_preview(1)
    vp.repaint(); app.processEvents()
    check("smooth mesh preview (display only)", s.model(name)["smooth"] == 2 and len(s.model(name)["mesh"]["faces"]) == 9)
    w.smooth_preview(0)
    vp.grabFramebuffer().save(os.path.join(os.environ.get("TEMP", "."), "modeling.png"))
    # primitives and save / load / export
    for k in ("sphere", "cylinder", "cone", "plane", "torus"):
        w.create_model(k)
    check("every primitive", len(s.models) == 6)
    p = os.path.join(tempfile.mkdtemp(), "models.toolanim")
    s.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    check("models saved and loaded", [x["name"] for x in s2.models] == [x["name"] for x in s.models] and
          s2.model(name)["mesh"] == s.model(name)["mesh"])
    ex = s.export_models()
    check("export for Maya: points / faces / transform", ex[0]["faces"] == s.model(name)["mesh"]["faces"] and "translateX" in ex[0]["static"])
    components_like_maya()


def components_like_maya():
    """Created like Maya (origin, default size, INPUTS), F9 vertices picked where they are drawn: only the ones
    you see, and a click over the manipulator selects instead of grabbing it."""
    s = w.scene; vp = w.viewport; cb = w.channelbox
    vp.persp.target = np.array([0.0, 0.0, 0.0]); vp.persp.dist = 6.0
    vp.persp.yaw = 0.6; vp.persp.pitch = -0.45
    for m in list(s.models):
        s.delete_model(m["name"])
    name = w.create_model("cube")
    m = s.model(name)
    pts = np.asarray(m["mesh"]["points"], float)
    check("created at the origin with Maya's size", m["t"] == [0.0, 0.0, 0.0] and np.allclose(np.ptp(pts, axis=0), 1.0))
    cb.rows = []; cb.refresh()
    labels = [cb.item(i, 0).text() for i in range(cb.rowCount())]
    check("Channel Box INPUTS: polyCube1", "INPUTS" in labels and "polyCube1" in labels and "Subdivisions Width" in labels)
    row = labels.index("Subdivisions Width")
    cb.item(row, 1).setText("2"); app.processEvents()
    check("editing an INPUT rebuilds the cube", len(s.model(name)["mesh"]["faces"]) == 10, str(len(s.model(name)["mesh"]["faces"])))
    s.undo()
    check("undo the INPUT", len(s.model(name)["mesh"]["faces"]) == 6)
    w.set_selection([(s.rigs.index(s.model_rig()), name)])
    w.set_model_mode("vertex"); vp.snaps = s.snapshot(s.frame); vp.repaint(); app.processEvents()
    _m, W, T, _O = vp.model_tools._world_tris(s.model(name))
    sp, ok = vp.project(W)
    vis = vp.model_tools._visible_points(W, T)
    check("some cube corners are hidden behind it", 0 < int((~vis).sum()) < 8, str(int((~vis).sum())))
    for tool in ("select", "translate", "rotate", "scale"):
        w.set_tool(tool); app.processEvents()
        got = []
        for k in range(len(W)):
            click(vp, *sp[k])
            got.append(sorted(w.model_comp["items"]))
        want = [[k] if vis[k] else [] for k in range(len(W))]
        check("%s tool: a click selects the vertex under it" % tool, got == want, str(got))
    w.set_tool("translate")
    click(vp, *sp[int(np.nonzero(vis)[0][0])])
    w.model_comp["items"] = {int(np.nonzero(vis)[0][0])}
    gf = vp.gizmo_frame(); cs = vp.project(gf[0][None])[0][0]
    p0 = np.asarray(s.model(name)["mesh"]["points"], float).copy()
    vp.mousePressEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonPress, P(*cs), P(*cs), QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
    for dx in (5, 15, 30):
        vp.mouseMoveEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseMove, P(cs[0] + dx, cs[1]), P(cs[0] + dx, cs[1]), QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
    vp.mouseReleaseEvent(QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, P(cs[0] + 30, cs[1]), P(cs[0] + 30, cs[1]), QtCore.Qt.LeftButton, QtCore.Qt.NoButton, QtCore.Qt.NoModifier))
    moved = np.abs(np.asarray(s.model(name)["mesh"]["points"], float) - p0).max()
    check("dragging the manipulator still moves the vertex", moved > 1e-3, "%.3f" % moved)
    w.set_model_mode("object")


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
