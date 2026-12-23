"""python tests/ui_timeslider_hold_test.py rig.rrig.json : Maya's middle-drag on the time slider changes the time
and keeps the whole pose (every animated channel, selected or not); S keys it on the new frame. Also Display >
X-Ray Opacity changes the see-through amount. Prints ALL OK / FAILED."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest
from ritmo.ui import main_window as mw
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
    from ritmo.core.animation import AnimCurve
    w.load_rig(sys.argv[1]); pe(10)
    s = w.scene; inst = s.rigs[0]
    s.start, s.end = 1, 20
    ctrls = [c.name for c in inst.rig.controls if "%s.translateY" % c.name in inst.rig.channels]
    a, b = ctrls[0], ctrls[1]
    for n, (v1, v2) in ((a, (0.0, 5.0)), (b, (1.0, -3.0))):
        c = inst.layer_curves[0]["%s.translateY" % n] = AnimCurve(); c.set_key(1, v1); c.set_key(10, v2); c.recompute()
    s.invalidate()
    w.set_selection([]); w.goto(1); pe()
    tl = w.timeline
    y = tl.height() // 2
    p1 = QtCore.QPoint(int(tl._x(1) + 2), y); p10 = QtCore.QPoint(int(tl._x(10) + 2), y)
    QTest.mousePress(tl, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, p1)
    for i in range(1, 6):
        QTest.mouseMove(tl, p1 + (p10 - p1) * i / 5); pe()
    QTest.mouseRelease(tl, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, p10); pe()
    check("time moved to 10", s.frame == 10, str(s.frame))
    va, vb = s.current_value(0, "%s.translateY" % a), s.current_value(0, "%s.translateY" % b)
    check("pose of frame 1 kept, nothing selected", abs(va) < 1e-6 and abs(vb - 1.0) < 1e-6, "%s %s" % (va, vb))
    snap = s.snapshot(10)[0]["ctrl"][a]
    s.pending.clear(); ref = s.snapshot(1)[0]["ctrl"][a]
    check("the viewport shows the held pose", float(abs(snap - ref).max()) < 1e-6)
    # again, then S on the selected control keys the held value
    w.goto(1); pe(); w.set_selection([(0, a)]); pe()
    QTest.mousePress(tl, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, p1)
    QTest.mouseMove(tl, p10); pe()
    QTest.mouseRelease(tl, QtCore.Qt.MiddleButton, QtCore.Qt.NoModifier, p10); pe()
    check("no key made by the drag", inst.layer_curves[0]["%s.translateY" % a].keys[-1].v == 5.0)
    w.key_selected(); pe()
    k = inst.layer_curves[0]["%s.translateY" % a].key_at(10)
    check("S keys the held pose on frame 10", k is not None and abs(k.v) < 1e-6, str(k and k.v))
    w.goto(11); w.goto(10); pe()
    vb = s.current_value(0, "%s.translateY" % b); cb = inst.layer_curves[0]["%s.translateY" % b]
    check("the other control's animation is untouched", abs(vb + 3.0) < 1e-6, "%s keys %s" % (vb, [(k.t, k.v) for k in cb.keys]))
    tl.range = (3, 8); tl.update()
    QTest.mouseClick(w.viewport, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(5, 5)); pe()
    check("a click in the viewport drops the time range", tl.range is None)
    from ritmo.ui import prefs
    d = w.xray_opacity_dialog(); pe()
    sl = d.findChild(QtWidgets.QSlider); sl.setValue(80); pe()
    check("X-Ray opacity slider", prefs.get("viewport/xrayOpacity") == 80 and w.viewport.xray)
    sl.setValue(60); d.hide()


QtCore.QTimer.singleShot(500, run)
app.exec()
