"""python tests/ui_panes_independent_test.py rig.rrig.json : Maya four view, every pane on its own.
F / A frame the pane they are pressed in, tumble / wheel move only that pane's camera, a pane switched to
perspective gets its own camera, a click on a pane's tool bar makes it the active pane, and moving one
pane's camera repaints only that pane."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
from ritmo.ui import main_window as mw
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1600, 1000); w.show()
w.load_rig(sys.argv[1])
errors = []
def check(name, cond, info=""):
    print("%-58s %s %s" % (name, "OK" if cond else "FAIL", info))
    if not cond: errors.append(name)
def camstate(vp):
    c = vp.cam
    return (tuple(np.round(c.target, 6)), round(c.dist, 6), round(getattr(c, "yaw", 0), 6), round(getattr(c, "pitch", 0), 6), getattr(c, "name", ""))
def pump(n=6):
    for _ in range(n):
        app.processEvents(); time.sleep(0.03)
def run():
    H = w.panes
    H.set_layout("four"); pump(20)
    vps = {s: H.panel(s).vp for s in (0, 1, 2, 3)}
    check("four panes: persp / top / front / side", [vps[s].cam.name for s in (0, 1, 2, 3)] == ["persp", "top", "front", "side"],
          str([vps[s].cam.name for s in (0, 1, 2, 3)]))
    # select the control so F has something to frame
    c0 = w.scene.rigs[0].rig.controls[0]; w.set_selection([(0, getattr(c0, "name", c0))]); pump()
    # --- F in pane 2 (front) frames pane 2 only
    before = {s: camstate(v) for s, v in vps.items()}
    QtTest.QTest.mouseMove(vps[2], QtCore.QPoint(100, 100)); pump()
    w.activateWindow(); w.raise_(); pump(); vps[2].setFocus(); pump()
    QtTest.QTest.keyClick(vps[2], QtCore.Qt.Key_F); pump()
    after = {s: camstate(v) for s, v in vps.items()}
    check("F in front pane frames the front pane", after[2] != before[2])
    check("F in front pane leaves the other panes", all(after[s] == before[s] for s in (0, 1, 3)))
    check("front pane became the active pane", w.viewport is vps[2])
    # --- A in pane 3 (side)
    vps[3].cam.target = vps[3].cam.target + 50; vps[3].cam.dist *= 3
    before = {s: camstate(v) for s, v in vps.items()}
    w.activateWindow(); w.raise_(); pump(); vps[3].setFocus(); pump()
    QtTest.QTest.keyClick(vps[3], QtCore.Qt.Key_A); pump()
    after = {s: camstate(v) for s, v in vps.items()}
    check("A in side pane frames only the side pane", after[3] != before[3] and all(after[s] == before[s] for s in (0, 1, 2)))
    # --- Alt+drag tumble in persp moves only persp
    before = after
    v0 = vps[0]
    QtTest.QTest.mousePress(v0, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, QtCore.QPoint(200, 200)); pump(2)
    for i in range(1, 6):
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(200 + 15 * i, 200 + 5 * i), QtCore.QPointF(200 + 15 * i, 200 + 5 * i),
                               QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier)
        app.sendEvent(v0, ev)
    QtTest.QTest.mouseRelease(v0, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, QtCore.QPoint(275, 225)); pump()
    after = {s: camstate(v) for s, v in vps.items()}
    check("tumble in persp moves only persp", after[0] != before[0] and all(after[s] == before[s] for s in (1, 2, 3)))
    check("persp pane active after clicking it", w.viewport is v0)
    # --- wheel in top pane
    before = after
    ev = QtGui.QWheelEvent(QtCore.QPointF(100, 100), QtCore.QPointF(100, 100), QtCore.QPoint(0, 0), QtCore.QPoint(0, 120),
                           QtCore.Qt.NoButton, QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False)
    app.sendEvent(vps[1], ev); pump()
    after = {s: camstate(v) for s, v in vps.items()}
    check("wheel in top pane zooms only top", after[1] != before[1] and all(after[s] == before[s] for s in (0, 2, 3)))
    # --- Panels > Perspective in pane 3 (side), then the others still work
    H.set_content(3, "persp"); pump(10)
    vps = {s: H.panel(s).vp for s in (0, 1, 2, 3)}
    check("side pane switched to perspective", vps[3].cam.name == "persp" and not getattr(vps[3].cam, "ortho", False))
    check("persp pane 0 and pane 3 have separate cameras", vps[0].persp is not vps[3].persp)
    before = {s: camstate(v) for s, v in vps.items()}
    w.activateWindow(); w.raise_(); pump(); vps[0].setFocus(); pump()
    QtTest.QTest.keyClick(vps[0], QtCore.Qt.Key_F); pump()
    after = {s: camstate(v) for s, v in vps.items()}
    check("F still works in pane 0 after pane 3 became persp", after[0] != before[0] and all(after[s] == before[s] for s in (1, 2, 3)))
    # --- toolbar button of a pane acts on that pane: Look Through > default perspective from pane 2's bar
    p2 = H.panel(2)
    btn = [b for b in p2.findChildren(QtWidgets.QToolButton) if b.isVisible()]
    if btn:
        QtTest.QTest.mousePress(btn[0], QtCore.Qt.LeftButton); QtTest.QTest.mouseRelease(btn[0], QtCore.Qt.LeftButton); pump()
        app.activePopupWidget() and app.activePopupWidget().close(); pump()
        check("clicking pane 2's tool bar makes pane 2 active", w.viewport is vps[2])
    # --- repaints: tumbling one pane repaints only that pane
    counts = {s: 0 for s in vps}
    for s, v in vps.items():
        f = v.paintGL
        def pg(_f=f, _s=s):
            counts[_s] += 1; return _f()
        v.paintGL = pg
    pump(10)
    for s in counts: counts[s] = 0
    v0 = vps[0]
    QtTest.QTest.mousePress(v0, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, QtCore.QPoint(200, 200)); pump(2)
    t = time.time()
    for i in range(1, 21):
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(200 + 5 * i, 200), QtCore.QPointF(200 + 5 * i, 200),
                               QtCore.Qt.LeftButton, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier)
        app.sendEvent(v0, ev); app.processEvents()
    QtTest.QTest.mouseRelease(v0, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier, QtCore.QPoint(300, 200)); pump(4)
    check("tumbling persp repaints only persp", counts[0] >= 15 and all(counts[s] <= 1 for s in (1, 2, 3)), str(counts))
    print("ALL OK" if not errors else "FAILED: %s" % errors)
    app.exit(0)
QtCore.QTimer.singleShot(500, run)
sys.exit(app.exec())
