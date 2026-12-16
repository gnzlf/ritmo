"""python tests/ui_nurbs_test.py outdir : NURBS like Maya - Create > NURBS Primitives (INPUTS in the Channel Box),
click selection of surfaces and curves, F9 Control Vertices, CV / EP Curve Tools (clicks + Enter), undo,
save / open and the export for Maya (curve / surface with Maya's knot lists)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
OUT = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TEMP", ".")
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def click(vp, x, y, mods=QtCore.Qt.NoModifier):
    p = QtCore.QPoint(int(round(x)), int(round(y)))
    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, mods, p); app.processEvents()
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, mods, p); app.processEvents()


import json, tempfile
def key(vp, k):
    QtTest.QTest.keyClick(vp, k); app.processEvents()
def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
def body():
    vp = w.viewport; s = w.scene; cb = w.channelbox
    vp.persp.target = np.array([0.0, 0.0, 0.0]); vp.persp.dist = 9.0; vp.persp.yaw = 0.6; vp.persp.pitch = -0.45
    names = [w.create_nurbs(k) for k in ("sphere", "cylinder", "cone", "plane", "torus", "circle")]
    check("every NURBS primitive", names == ["nurbsSphere1", "nurbsCylinder1", "nurbsCone1", "nurbsPlane1", "nurbsTorus1", "nurbsCircle1"], str(names))
    for i, n in enumerate(names):          # spread them out
        mr = s.model_rig(); ri = s.rigs.index(mr)
        s.set_value(ri, n + ".translateX", (i - 2.5) * 2.6)
    s.invalidate(); vp.snaps = s.snapshot(s.frame); vp.repaint(); app.processEvents()
    w.set_selection([]); app.processEvents()
    mr = s.model_rig(); ri = s.rigs.index(mr)
    # click on the sphere / on the circle line
    c = vp.project(np.array([[(0 - 2.5) * 2.6, 0, 0]]))[0][0]
    click(vp, c[0], c[1]); check("click on a NURBS surface selects it", w.selection == [(ri, "nurbsSphere1")], str(w.selection))
    W = vp.model_tools.world("nurbsCircle1")
    C = vp.model_tools.nurbs_geo(s.model("nurbsCircle1"))["curve"]
    Cw = (np.c_[C, np.ones(len(C))] @ W)[:, :3]
    cp = vp.project(Cw[5:6])[0][0]
    click(vp, cp[0], cp[1]); check("click on a curve line selects it", w.selection == [(ri, "nurbsCircle1")], str(w.selection))
    cb.rows = []; cb.refresh()
    check("circle INPUTS (makeNurbCircle1)", [cb.item(i, 0).text() for i in range(cb.rowCount())][-4:] == ["INPUTS", "makeNurbCircle1", "Radius", "Sections"])
    w.set_selection([(ri, "nurbsSphere1")]); cb.rows = []; cb.refresh()
    labels = [cb.item(i, 0).text() for i in range(cb.rowCount())]
    check("sphere INPUTS", labels[9:] == ["INPUTS", "makeNurbSphere1", "Radius", "Sections", "Spans"], str(labels[9:]))
    row = labels.index("Sections"); cb.item(row, 1).setText("12"); app.processEvents()
    check("Sections 12 rebuilds the sphere", len(s.model("nurbsSphere1")["mesh"]["points"]) == 12 * 7)
    # F9 CVs, click one, drag it with W
    w.set_model_mode("vertex"); app.processEvents(); vp.snaps = s.snapshot(s.frame); vp.repaint()
    M = vp.model_tools.world("nurbsSphere1")
    P = np.asarray(s.model("nurbsSphere1")["mesh"]["points"]); Pw = (np.c_[P, np.ones(len(P))] @ M)[:, :3]
    sp, ok = vp.project(Pw)
    k = int(np.argmax(sp[:, 0] * 0 + Pw[:, 2]))   # a CV facing the camera
    click(vp, sp[k][0], sp[k][1]); check("F9: click selects a Control Vertex", w.model_comp["items"] == {k}, str(w.model_comp["items"]))
    w.set_model_mode("edge"); check("F10 on NURBS stays on CVs", w.model_mode == "vertex")
    vp.repaint(); app.processEvents(); vp.grab().save(os.path.join(OUT, "nurbs_cv.png"))
    w.set_model_mode("object")
    # CV curve tool: 5 clicks on the ground + Enter
    w.set_selection([])
    w.set_tool("cvcurve"); app.processEvents()
    gpts = [(-3, 0, 3), (-1.5, 0, 1), (0, 0, 3), (1.5, 0, 1), (3, 0, 3)]
    for g in gpts:
        q = vp.project(np.array([g], float))[0][0]; click(vp, q[0], q[1])
    vp.repaint(); app.processEvents(); vp.grab().save(os.path.join(OUT, "nurbs_tool.png"))
    key(vp, QtCore.Qt.Key_Return)
    cv = s.model("curve1")
    check("CV Curve Tool: clicks are the CVs (cubic)", cv is not None and cv["nurbs"]["degree"] == 3 and np.allclose(np.asarray(cv["mesh"]["points"]), np.asarray(gpts, float), atol=0.05))
    w.set_tool("epcurve"); app.processEvents()
    for g in gpts:
        q = vp.project(np.array([(g[0], 0, g[2] - 5)], float))[0][0]; click(vp, q[0], q[1])
    key(vp, QtCore.Qt.Key_Backspace)
    w.set_tool("select"); app.processEvents()             # picking another tool finishes it
    ep = s.model("curve2")
    if ep:
        Cg = vp.model_tools.nurbs_geo(ep)["curve"]
        d = max(np.min(np.linalg.norm(Cg - np.array([g[0], 0, g[2] - 5]), axis=1)) for g in gpts[:4])
        check("EP Curve Tool: passes through the clicks", len(ep["mesh"]["points"]) == 6 and d < 0.06, "%.4f" % d)
    else:
        check("EP Curve Tool: finished by picking another tool", False)
    vp.repaint(); app.processEvents(); vp.grab().save(os.path.join(OUT, "nurbs_all.png"))
    s.undo(); check("undo removes the curve", s.model("curve2") is None)
    p = os.path.join(tempfile.mkdtemp(), "n.toolanim"); s.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p); check("saved and opened", [m["name"] for m in s2.models] == [m["name"] for m in s.models] and s2.model("curve1")["nurbs"] == s.model("curve1")["nurbs"])
    ex = s.export_models()
    sph = next(e for e in ex if e["name"] == "nurbsSphere1")["nurbs"]
    crv = next(e for e in ex if e["name"] == "curve1")["nurbs"]
    check("export for Maya: knot counts", len(sph["knotsU"]) == sph["nu"] + sph["degreeU"] - 1 and
          len(sph["knotsV"]) == sph["nv"] + sph["degreeV"] - 1 and len(crv["knots"]) == len(crv["cvs"]) + crv["degree"] - 1)
QtCore.QTimer.singleShot(400, run)
sys.exit(app.exec())
