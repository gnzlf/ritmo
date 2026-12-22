"""python tests/ui_free_rotate_test.py rig.rrig.json : the rotate manipulator's free rotation (inside the sphere,
off the rings) turns on and on while the button is held, like Maya, and the rotate channels stay continuous past
180 degrees (no jump back to -180, so keys made from the drag do not turn backwards)."""
import math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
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


def pe(n=2):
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
    ctrl = next(c.name for c in inst.rig.controls if all("%s.%s" % (c.name, a) in inst.rig.channels
                                                          for a in ("rotateX", "rotateY", "rotateZ")))
    w.set_selection([(0, ctrl)]); w.set_tool("rotate"); w.viewport.frame_selection(); pe(5)
    vp = w.viewport; vp.update(); pe(3)
    gf = vp.gizmo_frame()
    cs = vp.project(gf[0][None], vp.view_proj())[0][0]
    sp4, _ = vp.project(vp._gizmo_geometry(gf)[4], vp.view_proj())
    r = float(np.mean(np.linalg.norm(sp4 - cs, axis=1)))
    start = QtCore.QPoint(int(cs[0] + 0.3 * r), int(cs[1] - 0.3 * r))
    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, start); pe()
    check("a press inside the sphere is the free rotation", vp.drag is not None and vp.drag.get("axis") == 4)
    vals, x = [], start.x()
    for i in range(1, 161):
        x = start.x() + int(i * 4 * math.pi * r / 160)
        p = QtCore.QPoint(x, start.y())
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(p), QtCore.QPointF(vp.mapToGlobal(p)),
                               QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        app.sendEvent(vp, ev); pe(1)
        vals.append([math.degrees(w.scene.current_value(0, "%s.%s" % (ctrl, a))) for a in ("rotateX", "rotateY", "rotateZ")])
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(x, start.y()))
    vals = np.array(vals)
    jump = float(np.abs(np.diff(vals, axis=0)).max())
    span = float(np.abs(vals - vals[0]).max())
    check("held drag keeps turning (more than a full turn)", span > 360.0, "%.0f deg" % span)
    check("rotate channels continuous (no 360 jumps)", jump < 60.0, "largest step %.1f deg" % jump)


QtCore.QTimer.singleShot(300, run)
app.exec()
