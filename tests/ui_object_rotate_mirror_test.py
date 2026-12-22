"""python tests/ui_object_rotate_mirror_test.py engine_rig.rrig.json : rotate in Object space with several controls
selected (two mirrored clavicles): each turns about its own axis by the same angle, as in Maya, so both go up (or
both down) instead of both turning the same way in the world. Uses FKScapula_L / FKScapula_R (an Advanced Skeleton
rig); skipped when the rig has no such pair."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra), file=sys.__stdout__)
    if not cond:
        fails.append(name)


def pe(n=3):
    for _ in range(n):
        app.processEvents()


def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc(file=sys.__stdout__); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    w.load_rig(sys.argv[1]); pe(5)
    inst = w.scene.rigs[0]
    L, R = "FKScapula_L", "FKScapula_R"
    if L not in inst.rig.nodes or R not in inst.rig.nodes:
        print("no FKScapula_L / _R: skipped", file=sys.__stdout__)
        return
    vp = w.viewport
    w.set_tool("rotate"); w.set_space("local") if hasattr(w, "set_space") else setattr(vp, "space", "local")
    w.set_selection([(0, L), (0, R)]); vp.frame_selection(); pe(5)
    vp.update(); pe(3)

    def tips():
        sn = w.scene.snapshot(w.scene.frame, live=True)[0]["ctrl"]
        return {n: np.asarray(sn[n])[3, :3].copy() for n in ("FKShoulder_L", "FKShoulder_R")}
    from PySide6 import QtTest
    moved = 0
    for axis in (0, 1, 2):
        w.set_selection([(0, L), (0, R)]); pe()
        before = tips()
        gf = vp.gizmo_frame()
        ring = vp._gizmo_geometry(gf)[axis]
        sp, ok = vp.project(ring, vp.view_proj())
        front = vp._ring_front(ring, gf[0])
        cs = vp.project(gf[0][None], vp.view_proj())[0][0]
        dist = np.where(front & ok, np.linalg.norm(sp - cs, axis=1), -1)
        k0 = int(np.argmax(dist))                                   # a ring point far from the centre
        p0 = QtCore.QPoint(int(sp[k0, 0]), int(sp[k0, 1]))
        QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p0); pe()
        got = vp.drag.get("axis") if vp.drag else None
        tdir = vp.drag["rot"].get("tdir") if vp.drag and "rot" in vp.drag else np.array([1.0, 0.0])
        for k in range(1, 21):
            p = QtCore.QPoint(int(p0.x() + 4 * k * tdir[0]), int(p0.y() + 4 * k * tdir[1]))
            ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                                   QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            app.sendEvent(vp, ev); pe(1)
        QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p); pe(3)
        after = tips()
        dl = after["FKShoulder_L"] - before["FKShoulder_L"]; dr = after["FKShoulder_R"] - before["FKShoulder_R"]
        mir = np.array([-dr[0], dr[1], dr[2]])                     # the right side seen in the mirror (X)
        big = float(max(np.abs(dl).max(), np.abs(dr).max()))
        check("ring %d: both move as mirror images (like Maya)" % axis,
              got == axis and (big < 0.05 or float(np.abs(dl - mir).max()) < 0.1 * big + 1e-3),
              "L %s  R %s" % (np.round(dl, 2), np.round(dr, 2)))
        moved += big > 0.05                                         # (the twist ring does not move the tip)
        w.undo(); pe()
    check("the rings move the shoulders", moved >= 2, str(moved))

QtCore.QTimer.singleShot(300, run)
app.exec()
