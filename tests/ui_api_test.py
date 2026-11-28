"""python tests/ui_api_test.py rig.rrig.json : the scripting API inside the window (console, shelf, refresh)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw, extras
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []
def check(name, cond, extra=""):
    print("%-50s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
def run():
    w.load_rig(sys.argv[1]); app.processEvents()
    con = extras.ScriptConsole(w)
    ns = w.scene.rigs[0].namespace
    ctrl = w.scene.rigs[0].rig.controls[0].name
    con.execute("import toolanim as ta\nta.select('%s:%s')\nta.set_frame(7)\nta.set_key(value=None)" % (ns, ctrl))
    check("console: import toolanim, select, set_key", w.selection == [(0, ctrl)] and w.scene.frame == 7 and
          7 in w.scene.key_times(0, w.channels_of(0, ctrl)), con.out.toPlainText().strip()[-60:])
    con.execute("ta.help('set_key')")
    check("console: ta.help", "set_key" in con.out.toPlainText())
    from ritmo import api as ta
    b = ta.add_shelf_button("Off+1", "import toolanim as ta; ta.shift_keys(offset=1)", shelf="Custom")
    b.click(); app.processEvents()
    check("shelf button runs its code", 8 in w.scene.key_times(0, w.channels_of(0, ctrl)))
    w.undo(); app.processEvents()
    check("undo after a shelf command", 7 in w.scene.key_times(0, w.channels_of(0, ctrl)))
    ta.show_panel("Attribute Editor"); app.processEvents()
    check("show_panel", w.attr_editor.isVisible())
    w.cmd_line.setText("ta.current_frame()"); w.cmd_line.returnPressed.emit()
    check("command line uses ta", w.cmd_result.text() == "7", w.cmd_result.text())
    # Maya conveniences
    rig = w.scene.rigs[0].rig
    child = next(n for n in rig.controls if w._control_parent(0, n) is not None)
    par = w._control_parent(0, child)
    w.set_selection([(0, child.name)]); w.pickwalk("up")
    check("pickwalk up selects the parent control", w.selection == [(0, par.name)], "%s -> %s" % (child.name, w.selection[-1][1]))
    w.pickwalk("down")
    check("pickwalk down selects a child control", w._control_parent(0, rig.nodes[w.selection[-1][1]]) is par)
    w.isolate_select(); app.processEvents()
    check("isolate select hides the sets", not w.viewport.show_sets)
    w.isolate_select()
    check("isolate select again restores", w.viewport.show_sets)
    ta.add_bookmark("contact", 10, 14, (220, 80, 80))
    check("bookmark added", ta.bookmarks()[0]["name"] == "contact")
    w.timeline.repaint()
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
