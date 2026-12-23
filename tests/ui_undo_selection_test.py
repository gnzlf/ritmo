"""python tests/ui_undo_selection_test.py rig.rrig.json : selection changes are undo steps, as in Maya. Animate a
control, deselect it, Z selects it again (the animation stays); the next Z undoes the animation; Ctrl+Y / redo walks
forward the same way. Box-selecting geometry selects the meshes and the UV Editor shows their UVs.
Prints ALL OK / FAILED."""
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
    w.load_rig(sys.argv[1]); pe(10)
    s = w.scene
    inst = s.rigs[0]
    ctrls = [c.name for c in inst.rig.controls if "%s.translateY" % c.name in inst.rig.channels]
    a, b = ctrls[0], ctrls[1]
    cid = "%s.translateY" % a
    s.undo_stack.clear(); s.redo_stack.clear()
    w.set_selection([(0, a)]); pe()
    v0 = s.current_value(0, cid)
    s.checkpoint(); s.set_value(0, cid, v0 + 5.0); pe()
    w.set_selection([]); pe()
    check("deselected", w.selection == [])
    w.undo(); pe()
    check("Z selects the control again", w.selection == [(0, a)], str(w.selection))
    check("... and keeps the animation", abs(s.current_value(0, cid) - (v0 + 5.0)) < 1e-6)
    w.undo(); pe()
    check("next Z undoes the move", abs(s.current_value(0, cid) - v0) < 1e-6, "%s" % s.current_value(0, cid))
    check("... the control stays selected", w.selection == [(0, a)])
    w.redo(); w.redo(); pe()
    check("redo twice: moved and deselected again", w.selection == [] and abs(s.current_value(0, cid) - (v0 + 5.0)) < 1e-6)
    w.set_selection([(0, a)]); w.set_selection([(0, b)]); w.set_selection([(0, b)]); pe()
    w.undo(); pe()
    check("re-selecting the same thing is not a step", w.selection == [(0, a)], str(w.selection))
    n = len(s.undo_stack)
    w.select_geometry([(0, 0)]); pe()
    check("selecting geometry is a step too", len(s.undo_stack) == n + 1)
    w.undo(); pe()
    check("Z gives back the controls", w.selection == [(0, a)] and not w.geo_selection)
    # Maya's modifiers: Shift toggles, Ctrl removes, Ctrl+Shift adds (clicks and boxes alike)
    c3 = ctrls[2]
    S, C = QtCore.Qt.ShiftModifier, QtCore.Qt.ControlModifier
    w.select([(0, a)]); w.select([(0, b)], S)
    check("Shift adds what is not selected", w.selection == [(0, a), (0, b)])
    w.select([(0, a)], S)
    check("Shift removes what is selected", w.selection == [(0, b)])
    w.select([(0, b), (0, c3)], S | C)
    check("Ctrl+Shift only adds", w.selection == [(0, b), (0, c3)], str(w.selection))
    w.select([(0, b)], C)
    check("Ctrl removes", w.selection == [(0, c3)])
    w.select_geometry([(0, 0)]); w.select_geometry([(0, 0), (0, 1)], S)
    check("geometry: Shift toggles", w.geo_selection == [(0, 1)], str(w.geo_selection))
    w.select_geometry([(0, 1), (0, 2)], S | C)
    check("geometry: Ctrl+Shift adds", w.geo_selection == [(0, 1), (0, 2)], str(w.geo_selection))
    w.select_geometry([]); w.set_selection([]); pe()
    opened = []
    w.viewport.markingMenu.connect(lambda p: opened.append(p))
    QTest.mouseClick(w.viewport, QtCore.Qt.LeftButton, S | C, QtCore.QPoint(5, 5)); pe()
    check("Ctrl+Shift+left click is not the marking menu", not opened)
    # box over the body, geometry selectable only: the meshes, and the UV Editor shows them
    vp = w.viewport
    vp.sel_mask.update(geometry=True, curves=False, joints=False)
    ed = w.open_uv_editor(); pe(5)
    w.set_selection([]); pe()
    sz = vp.size()
    p0 = QtCore.QPoint(int(sz.width() * .4), int(sz.height() * .3)); p1 = QtCore.QPoint(int(sz.width() * .6), int(sz.height() * .6))
    QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p0)
    for i in range(1, 6):
        QTest.mouseMove(vp, p0 + (p1 - p0) * i / 5); pe()
    QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p1); pe(5)
    check("box over the body selects meshes", len(w.geo_selection) > 0, str(w.geo_selection))
    check("UV Editor shows their UVs", len(ed.geo) == len(w.geo_selection), ed.status.text())
    vp.sel_mask.update(geometry=False, curves=True, joints=True)


QtCore.QTimer.singleShot(500, run)
app.exec()
