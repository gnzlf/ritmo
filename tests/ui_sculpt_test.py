"""python tests/ui_sculpt_test.py rig.rrig.json : sculpt layer (brushes, keys, undo, save / load), select visible."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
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
    vp.frame_selection(); QtWidgets.QApplication.processEvents()
    inst = s.rigs[0]
    snap0 = [np.asarray(m, float).copy() for m in s.evaluate(s.frame)[0]["mesh"]]
    # aim the brush at the centre of the first mesh
    P = snap0[0]
    sp, okp = vp.project(P.mean(0)[None])
    pos = QtCore.QPointF(float(sp[0, 0]), float(sp[0, 1]))
    w.set_tool("sculpt")
    vp.brush.update(type="push", radius=120.0, strength=0.8)
    vp._sculpt_begin(pos, False)
    for k in range(5):
        vp._sculpt_apply(pos + QtCore.QPointF(k, 0))
    shown = {mi: np.asarray(P, float).copy() for (ri, mi), (P, N) in vp.stroke["show"].items()}
    vp._sculpt_end(); w.pose_changed(True)
    snap1 = [np.asarray(m, float) for m in s.evaluate(s.frame)[0]["mesh"]]
    dshow = max(float(np.abs(snap1[mi] - P).max()) for mi, P in shown.items())
    check("stroke preview matches the evaluated rig", dshow < 1e-3, "max %.2e on %d meshes" % (dshow, len(shown)))
    cached = s.snapshot(s.frame)[0]["mesh"]
    dc = max(float(np.abs(np.asarray(cached[mi], float) - snap1[mi]).max()) for mi in shown)
    check("frame cache refreshed after the stroke", dc < 1e-3, "max %.2e" % dc)
    moved = max(float(np.abs(a - b).max()) for a, b in zip(snap0, snap1))
    check("push brush moves the surface", moved > 1e-4, "max %.4f" % moved)
    check("sculpt key created on this frame", any(s.frame in k for k in inst.sculpt.values()))
    # keyed per frame: another frame far away holds the key (single key), remove -> back to original
    w.delete_sculpt_key()
    snap2 = [np.asarray(m, float) for m in s.evaluate(s.frame)[0]["mesh"]]
    back = max(float(np.abs(a - b).max()) for a, b in zip(snap0, snap2))
    check("D removes the sculpt key", back < 1e-6, "max %.2e" % back)
    w.undo()
    snap3 = [np.asarray(m, float) for m in s.evaluate(s.frame)[0]["mesh"]]
    again = max(float(np.abs(a - b).max()) for a, b in zip(snap1, snap3))
    check("undo brings the sculpt back", again < 1e-6, "max %.2e" % again)
    # other brushes run
    for typ in ("inflate", "smooth", "grab", "erase"):
        vp.brush["type"] = typ
        vp._sculpt_begin(pos, False); vp._sculpt_apply(pos + QtCore.QPointF(6, 4)); vp._sculpt_end()
    check("all brushes run", True)
    # save / load keeps it
    path = os.path.join(tempfile.mkdtemp(), "sculpt_test.toolanim")
    s.save(path)
    before = [np.asarray(m, float).copy() for m in s.evaluate(s.frame)[0]["mesh"]]
    w.open_scene(path)
    after = [np.asarray(m, float) for m in w.scene.evaluate(w.scene.frame)[0]["mesh"]]
    d = max(float(np.abs(a - b).max()) for a, b in zip(before, after))
    check("sculpt saved and loaded", d < 1e-4, "max %.2e" % d)
    # select visible: box over the whole view picks controls (some may be hidden behind the mesh)
    vp.select_visible = True
    allc = [(ri, n.name) for ri, n in vp.pick_targets]
    vis = vp._visible_controls(allc, QtCore.QRectF(0, 0, vp.width(), vp.height()))
    check("select visible keeps a subset of controls", 0 < len(vis) <= len(allc), "%d of %d" % (len(vis), len(allc)))
    print("ALL OK" if ok else "SOME FAILED")
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
