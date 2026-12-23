"""python tests/ui_graph_maya_nav_test.py rig.rrig.json : the Graph Editor works like Maya's: 1 / 2 / 3 Absolute,
Stacked, Normalized views; T centres the current time; Alt+Z / Alt+Y undo / redo view changes; the time ruler and
K + drag change the time; Ctrl+Alt+LMB box zoom; Alt+RMB zoom about the point clicked; Shift+9 / Shift+0 move the
selected keys; Ctrl+Alt+. selects the next key. Prints ALL OK / FAILED."""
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
    s = w.scene; inst = s.rigs[0]; s.start, s.end = 1, 60
    ctrl = next(c.name for c in inst.rig.controls if "%s.translateY" % c.name in inst.rig.channels
                and "%s.rotateZ" % c.name in inst.rig.channels)
    for attr, vals in (("translateY", (0, 10, 0)), ("rotateZ", (0, 0.2, -0.1))):
        c = inst.layer_curves[0]["%s.%s" % (ctrl, attr)] = AnimCurve()
        for f, v in zip((1, 20, 40), vals):
            c.set_key(f, v)
        c.recompute()
    s.invalidate()
    w.set_selection([(0, ctrl)]); pe()
    ge = w.graph; cv = ge.canvas
    ge.show(); w.raise_dock(ge) if hasattr(w, "raise_dock") else None
    ge.refresh(); pe(5)
    cv.resize(900, 400) if cv.width() < 200 else None
    cv.setFocus(); pe()
    key = lambda k, m=QtCore.Qt.NoModifier: (QTest.keyClick(cv, k, m), pe())
    key(QtCore.Qt.Key_2)
    check("2: stacked view", ge.view_mode == "stacked" and ge.view_btns["stacked"].isChecked())
    cs = cv.curves()
    ys = [cv.disp(ch, c.keys[1].v) for _ri, _cid, c, ch, _col in cs]
    check("stacked: each curve in its own lane", len(ys) == 2 and abs(ys[0] - ys[1]) > 1.5, str(ys))
    key(QtCore.Qt.Key_3)
    ys = [cv.disp(ch, k.v) for _ri, _cid, c, ch, _col in cv.curves() for k in c.keys]
    check("3: normalized, all in -1..1", ge.view_mode == "normalized" and max(abs(y) for y in ys) <= 1.0 + 1e-6)
    key(QtCore.Qt.Key_1)
    check("1: absolute", ge.view_mode == "absolute")
    w.goto(30); pe()
    v0 = (cv.x0, cv.x1, cv.y0, cv.y1)
    key(QtCore.Qt.Key_T)
    check("T centres the current time", abs((cv.x0 + cv.x1) / 2 - 30) < 1e-6)
    key(QtCore.Qt.Key_Z, QtCore.Qt.AltModifier)
    check("Alt+Z undoes the view change", (cv.x0, cv.x1, cv.y0, cv.y1) == v0)
    key(QtCore.Qt.Key_Y, QtCore.Qt.AltModifier)
    check("Alt+Y redoes it", abs((cv.x0 + cv.x1) / 2 - 30) < 1e-6)
    x = int(cv.tx(12))
    QTest.mouseClick(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(x, 5)); pe()
    check("clicking the time ruler changes the time", s.frame == 12, str(s.frame))
    QTest.keyPress(cv, QtCore.Qt.Key_K); pe()
    y = cv.height() // 2
    QTest.mousePress(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(int(cv.tx(12)), y))
    QTest.mouseMove(cv, QtCore.QPoint(int(cv.tx(25)), y)); pe()
    QTest.mouseRelease(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(int(cv.tx(25)), y)); pe()
    QTest.keyRelease(cv, QtCore.Qt.Key_K); pe()
    check("K + drag scrubs the time", s.frame == 25, str(s.frame))
    span = cv.x1 - cv.x0
    a, b = QtCore.QPoint(int(cv.tx(10)), 40), QtCore.QPoint(int(cv.tx(20)), cv.height() - 40)
    ca = QtCore.Qt.ControlModifier | QtCore.Qt.AltModifier
    QTest.mousePress(cv, QtCore.Qt.LeftButton, ca, a)
    QTest.mouseMove(cv, b); pe()
    QTest.mouseRelease(cv, QtCore.Qt.LeftButton, ca, b); pe()
    check("Ctrl+Alt+LMB box zoom", abs(cv.x0 - 10) < 0.5 and abs(cv.x1 - 20) < 0.5, "%.2f %.2f" % (cv.x0, cv.x1))
    key(QtCore.Qt.Key_A)
    p0 = QtCore.QPoint(int(cv.tx(20)), y)
    t_at = cv.ft(p0.x())
    ev = lambda typ, pos, btn, btns: QtWidgets.QApplication.sendEvent(cv, __import__("PySide6.QtGui", fromlist=["QMouseEvent"]).QMouseEvent(
        typ, QtCore.QPointF(pos), QtCore.QPointF(cv.mapToGlobal(pos)), btn, btns, QtCore.Qt.AltModifier))
    ev(QtCore.QEvent.MouseButtonPress, p0, QtCore.Qt.RightButton, QtCore.Qt.RightButton)
    for i in range(1, 6):
        ev(QtCore.QEvent.MouseMove, p0 + QtCore.QPoint(-20 * i, 0), QtCore.Qt.NoButton, QtCore.Qt.RightButton)
    ev(QtCore.QEvent.MouseButtonRelease, p0 + QtCore.QPoint(-100, 0), QtCore.Qt.RightButton, QtCore.Qt.NoButton)
    pe()
    check("Alt+RMB zooms about the point clicked", abs(cv.ft(p0.x()) - t_at) < 1e-6 and (cv.x1 - cv.x0) < (span * 10))
    cid = "%s.translateY" % ctrl
    cv.sel_keys = {(0, cid, 1)}
    key(QtCore.Qt.Key_0, QtCore.Qt.ShiftModifier)
    check("Shift+0 moves the key a frame right", inst.layer_curves[0][cid].keys[1].t == 21)
    key(QtCore.Qt.Key_9, QtCore.Qt.ShiftModifier)
    check("Shift+9 moves it back", inst.layer_curves[0][cid].keys[1].t == 20)
    key(QtCore.Qt.Key_Period, ca)
    check("Ctrl+Alt+. selects the next key", cv.sel_keys == {(0, cid, 2)}, str(cv.sel_keys))
    # H / J: lock / unlock the curve of the selected keys; a locked curve's keys are not picked
    key(QtCore.Qt.Key_H)
    check("H locks the curve", (0, cid) in ge.locked_curves and not cv.sel_keys)
    k1 = inst.layer_curves[0][cid].keys[1]
    hitpos = QtCore.QPoint(int(cv.tx(k1.t)), int(cv.ty(cv.disp(inst.rig.channels[cid], k1.v))))
    check("a locked curve's keys are not picked", cv.key_at(QtCore.QPointF(hitpos)) is None)
    key(QtCore.Qt.Key_J)
    check("J unlocks it", (0, cid) not in ge.locked_curves and cv.key_at(QtCore.QPointF(hitpos)) is not None)
    # Grab: dragging the brush over a key moves its value with the mouse
    ge.set_sculpt_tool("grab"); pe()
    v0 = k1.v
    QTest.mousePress(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, hitpos)
    for i in range(1, 6):
        QTest.mouseMove(cv, hitpos + QtCore.QPoint(0, -8 * i)); pe()
    QTest.mouseRelease(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, hitpos + QtCore.QPoint(0, -40)); pe()
    check("Grab raises the key under the brush", inst.layer_curves[0][cid].keys[1].v > v0 + 1e-3,
          "%.3f -> %.3f" % (v0, inst.layer_curves[0][cid].keys[1].v))
    ge.set_sculpt_tool("smooth"); pe()
    c_ = inst.layer_curves[0][cid]
    spread0 = abs(c_.keys[1].v - 0.5 * (c_.keys[0].v + c_.keys[2].v))
    p1 = QtCore.QPoint(int(cv.tx(c_.keys[1].t)), int(cv.ty(cv.disp(inst.rig.channels[cid], c_.keys[1].v))))
    QTest.mousePress(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p1)
    for i in range(1, 8):
        QTest.mouseMove(cv, p1 + QtCore.QPoint(i % 2, 0)); pe()
    QTest.mouseRelease(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p1); pe()
    spread1 = abs(c_.keys[1].v - 0.5 * (c_.keys[0].v + c_.keys[2].v))
    check("Smooth evens the key towards its neighbours", spread1 < spread0, "%.3f -> %.3f" % (spread0, spread1))
    ge.set_sculpt_tool("smooth")
    check("the same button turns the tool off", ge.sculpt_tool is None)


QtCore.QTimer.singleShot(500, run)
app.exec()
