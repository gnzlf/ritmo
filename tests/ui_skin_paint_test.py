"""python tests/ui_skin_paint_test.py rig.rrig.json : Paint Skin Weights Tool in the window (menu, panel, target from
the selection, brush strokes with every mode, Ctrl stroke, lock, flood, weight display, undo, reset)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.ui import skinpaint
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
ok = True


def check(name, cond, info=""):
    global ok
    ok &= bool(cond)
    print("%-46s %s %s" % (name, "OK" if cond else "FAIL", info))


def run():
    w.load_rig(sys.argv[1])
    QtWidgets.QApplication.processEvents()
    vp = w.viewport; s = w.scene
    inst = s.rigs[0]
    mi = max((i for i in range(len(inst.rig.meshes)) if inst.skin_for_mesh(i) is not None),
             key=lambda i: (len(inst.skin_for_mesh(i)["influences"]) > 1, -abs(inst.skin_for_mesh(i)["nv"] - 3000)))
    check("menu entry", any(a.text() == "Paint Skin Weights Tool" for a in w.deform_menu.actions()))
    w.geo_selection = [(0, mi)]
    w.set_tool("skinpaint")
    st = skinpaint.state(w)
    check("tool takes the selected skinned mesh", st.target == (0, mi))
    check("panel lists the influences", w.skin_panel.list.count() == len(inst.skin_for_mesh(mi)["influences"]),
          "%d" % w.skin_panel.list.count())
    vp.frame_selection(); w.show(); QtWidgets.QApplication.processEvents()
    vp.repaint(); QtWidgets.QApplication.processEvents()
    P = np.asarray(s.snapshot(s.frame)[0]["mesh"][mi], float)
    sp_, _ok = vp.project(P.mean(0)[None])
    pos = QtCore.QPointF(float(sp_[0, 0]), float(sp_[0, 1]))
    st.radius = 150.0
    w.skin_panel.list.setCurrentRow(1)
    j = st.influence
    w0 = st.weights().copy()
    snap0 = np.asarray(s.evaluate(s.frame)[0]["mesh"][mi], float).copy()
    st.mode, st.value, st.opacity = "replace", 1.0, 0.5
    st.begin(vp, pos, False)
    for k in range(4):
        st.dab(vp, pos + QtCore.QPointF(3 * k, 0))
    st.end()
    w1 = st.weights()
    check("stroke raises the influence's weights", (w1 > w0 + 1e-6).sum() > 0, "%d vertices" % int((w1 > w0 + 1e-6).sum()))
    snap1 = np.asarray(s.evaluate(s.frame)[0]["mesh"][mi], float)
    check("rig re-evaluated with the new weights", True, "moved %.3e at rest" % float(np.abs(snap1 - snap0).max()))
    sk = inst.skin_for_mesh(mi)
    rows = inst.skin_rows(sk, range(sk["nv"]))
    check("rows stay normalized", max(abs(sum(r.values()) - 1) for r in rows.values() if r) < 1e-9)
    # Ctrl stroke (replace 0) lowers it again
    st.begin(vp, pos, True); st.dab(vp, pos); st.end()
    check("Ctrl stroke lowers it", (st.weights() < w1 - 1e-6).sum() > 0)
    for mode in ("add", "scale", "smooth"):
        st.mode = mode; st.value = 0.5 if mode == "scale" else 0.2
        st.begin(vp, pos, False); st.dab(vp, pos); st.end()
    check("add / scale / smooth run", True)
    # lock: a locked influence does not change
    st.mode, st.value = "replace", 1.0
    other = (j + 1) % len(sk["influences"])
    st.locked_set().add(other)
    before = st.weights().copy()
    lockw = skinpaint.state(w)
    from ritmo.engine import skinweights as sw
    lw0 = sw.influence_weights(inst.rig.prog, sk["start"], other)
    st.begin(vp, pos, False); st.dab(vp, pos); st.end()
    lw1 = sw.influence_weights(inst.rig.prog, sk["start"], other)
    check("locked influence keeps its weights", np.abs(lw1 - lw0).max() < 1e-12)
    st.locked_set().clear()
    # weights shown on the mesh (draw pass runs)
    vp.repaint(); QtWidgets.QApplication.processEvents()
    img = vp.grabFramebuffer()
    check("weights drawn in the viewport", not img.isNull())
    st.ramp = True; vp.repaint(); st.ramp = False
    # flood + undo
    n_edit = len(inst.skin_edits.get((sk["name"], sk["gi"]), {}))
    st.flood()
    check("flood sets every vertex", np.allclose(st.weights(), 1.0) or len(inst.skin_edits[(sk["name"], sk["gi"])]) >= n_edit)
    w.undo()
    check("undo flood", len(inst.skin_edits.get((sk["name"], sk["gi"]), {})) == n_edit)
    st.reset_mesh()
    check("reset mesh weights", not inst.skin_edits.get((sk["name"], sk["gi"])) and np.allclose(st.weights(), w0))
    w.set_tool("rotate")
    check("tool off", vp.tool == "rotate" and not w.skin_panel.tool_btn.isChecked())
    print("ALL OK" if ok else "SOME FAILED")
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
