"""python tests/ui_grease_test.py rig.rrig.json outdir : grease pencil drawing, hold, onion, erase, undo, save."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw, grease
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
fails = []
def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
def ev(t, x, y, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    p = QtCore.QPointF(x, y)
    buttons = btn if t != QtCore.QEvent.MouseButtonRelease else QtCore.Qt.NoButton
    return QtGui.QMouseEvent(t, p, p, btn, buttons, mods)
def stroke(vp, pts, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    vp.mousePressEvent(ev(QtCore.QEvent.MouseButtonPress, *pts[0], btn, mods))
    for p in pts[1:]:
        vp.mouseMoveEvent(ev(QtCore.QEvent.MouseMove, *p, btn, mods))
    vp.mouseReleaseEvent(ev(QtCore.QEvent.MouseButtonRelease, *pts[-1], btn, mods))
def run():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); app.processEvents()
    vp = w.viewport
    ta.grease_tool(True)
    check("pencil tool on", vp.tool == "pencil" and w.grease_panel.tool_b.isChecked())
    ta.set_frame(5)
    stroke(vp, [(300 + i * 10, 300 + (i % 3) * 8) for i in range(20)])
    check("stroke drawn on frame 5", ta.grease_frames() == [5])
    lay = grease.layer(w.scene)
    pts = lay["frames"][5][0]["pts"]
    back = grease.to_panel(vp, [pts[0]])[0]
    check("stroke stored on the film plane (round trip)", abs(back[0] - 300) < 0.6 and abs(back[1] - 300) < 0.6, str(back))
    ta.set_frame(9)
    check("drawing holds on later frames", grease.held_key(lay, 9) == 5)
    stroke(vp, [(500, 200), (650, 260)], mods=QtCore.Qt.ShiftModifier)
    check("Shift: straight line (2 points) on a new frame", len(lay["frames"][9][0]["pts"]) == 2)
    prev, nxt = grease.neighbour_keys(lay, 7, 1, 1)
    check("onion skin neighbours", prev == [] and nxt == [9] and grease.neighbour_keys(lay, 9, 1, 1)[0] == [5])
    ta.set_frame(7); vp.repaint(); app.processEvents(); vp.grabFramebuffer().save(os.path.join(OUT, "grease.png"))
    ta.set_frame(9)
    stroke(vp, [(560, 220), (590, 235)], btn=QtCore.Qt.RightButton)
    check("right drag erases the stroke under the cursor", lay["frames"][9] == [])
    w.undo()
    check("undo brings the erased stroke back", len(grease.layer(w.scene)["frames"][9]) == 1)
    p = os.path.join(OUT, "grease.toolanim"); w.scene.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    lay2 = grease.layer(s2)
    check("drawings saved with the scene", grease.held_key(lay2, 7) == 5 and len(lay2["frames"][9]) == 1)
    ta.clear_grease(5)
    check("clear_grease(frame)", ta.grease_frames() == [9])
    ta.grease_tool(False)
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
