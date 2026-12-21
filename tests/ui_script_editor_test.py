"""python tests/ui_script_editor_test.py : the Script Editor (Maya's): history with prints / results / errors, Python
tabs, History > Echo All Commands (buttons, menus, selection write the command that does the same), and a
command from the history made a hotkey (User Commands, Hotkey Editor) or a shelf button. User files go to a temp
folder."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
os.environ["RITMO_DEFAULT_THEME"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets, QtTest
from ritmo.ui import extras, script_editor as se
TMP = tempfile.mkdtemp(prefix="se_test_")
se.TABS_FILE = os.path.join(TMP, "tabs.json"); se.USER_COMMANDS_FILE = os.path.join(TMP, "cmds.json")
se.USER_SHELF_FILE = os.path.join(TMP, "shelf.json"); extras.SHORTCUTS_FILE = os.path.join(TMP, "shortcuts.json")
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
QtCore.QSettings("toolanim", "toolanim").setValue("scriptEditor/echoAll", False)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra), file=sys.__stdout__)
    if not cond:
        fails.append(name)


def pe(n=3):
    for _ in range(n):
        app.processEvents()


def text():
    return w.script_editor.history.toPlainText()


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc(file=sys.__stdout__)
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    print("printed before the editor opened")
    ed = w.open_console(); pe()
    check("Script Editor window: history + a Python tab (no MEL)", isinstance(ed, se.ScriptEditor)
          and [ed.tabs.tabText(i) for i in range(ed.tabs.count())] == ["Python"])
    check("the history has what was printed before", "printed before the editor opened" in text())
    check("its menus", [a.text().replace("&", "") for a in ed.menuBar().actions()] == ["File", "Edit", "History", "Command", "Help"])
    inp = ed.current(); inp.setPlainText("1 + 1")
    QtTest.QTest.keyClick(inp, QtCore.Qt.Key_Return, QtCore.Qt.ControlModifier); pe()
    check("Ctrl+Enter runs: # Result: 2 #", "# Result: 2 #" in text())
    inp.setPlainText("print('hello')\nundefined_name")
    ed.execute(); pe()
    check("prints and errors in the history", "hello" in text() and "# Error: NameError" in text())
    # Echo All Commands
    ed.history.clear()
    ed.set_echo(True)
    w.activateWindow(); pe()
    b = w.mask_buttons["geometry"]
    was = b.isChecked()
    QtTest.QTest.mouseClick(b, QtCore.Qt.LeftButton); pe()
    check("Echo: a mask button writes Maya's command", "cmds.selectType(polymesh=%s)" % (not was) in text(), text()[-200:])
    fa = next(a for m, a in extras.all_actions(w) if m == "Display" and a.text() == "Frame All")
    fa.trigger(); pe()
    check("Echo: Frame All writes Maya's cmds.viewFit(all=True)", "cmds.viewFit(all=True)" in text())
    cp = next((a for m, a in extras.all_actions(w) if m == "Edit" and a.text() == "Copy Pose"), None)
    if cp is not None:
        cp.trigger(); pe()
        check("Echo: a menu item without a Maya command writes ta.run_menu", "ta.run_menu('Edit/Copy Pose')" in text())
    w.load_rig(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "samples", "hero.rrig.json")); pe()
    c = w.scene.rigs[0].rig.controls[0].name
    w.set_selection([]); pe()
    w.set_selection([(0, c)]); pe()
    check("Echo: selections as Maya's cmds.select", "cmds.select(['%s:%s'], replace=True)" % (w.scene.rigs[0].namespace, c) in text())
    # the echoed line does the same
    se.run_code(w, "cmds.selectType(polymesh=%s)" % was); pe()
    check("the echoed Maya command does the same", b.isChecked() == was)
    se.run_code(w, "cmds.selectType(polymesh=not cmds.selectType(q=True, polymesh=True))"); pe()
    check("Maya's toggle line works (query + set)", b.isChecked() != was)
    se.run_code(w, "cmds.selectType(polymesh=not cmds.selectType(q=True, polymesh=True))"); pe()
    se.run_code(w, "cmds.selectMode(component=True)"); pe()
    check("cmds.selectMode", w.selmode_buttons["component"].isChecked() or w.model_mode != "object")
    se.run_code(w, "cmds.selectMode(object=True)"); pe()
    se.run_code(w, "ta.press_button(%r)" % b.toolTip()); pe()
    check("ta.press_button presses it", b.isChecked() != was)
    ed.set_echo(False)

    # history line -> hotkey (User Command) and shelf button
    act = se.add_user_command(w, "Surfaces On", "ta.select_mask(geometry=True)", "Ctrl+Alt+G")
    listed = [(m, a.text(), a.shortcut().toString()) for m, a in extras.all_actions(w) if a.text() == "Surfaces On"]
    check("User Command in Windows > User Commands, with its hotkey", listed == [("User Commands", "Surfaces On", "Ctrl+Alt+G")], str(listed))
    se.run_code(w, "ta.select_mask(geometry=False)"); pe()
    act.trigger(); pe()
    check("the User Command runs", w.mask_buttons["geometry"].isChecked())
    mgr = extras.ShortcutsManager(w); mgr.filter.setText("surfaces")
    check("the Hotkey Editor lists it", any(a is act for _m, a in mgr.rows)); mgr.close()
    se.add_to_shelf(w, "GeoOff", "ta.select_mask(geometry=False)"); pe()
    tabs = w._shelf_tabs
    idx = next((i for i in range(tabs.count()) if tabs.tabText(i) == "Custom"), -1)
    btn = next((x for x in tabs.widget(idx).findChildren(QtWidgets.QAbstractButton) if x.text() == "GeoOff"), None) if idx >= 0 else None
    check("Save Script to Shelf: a Custom shelf button", btn is not None and w._shelf_bar.isVisible())
    if btn is not None:
        btn.click(); pe()
        check("the shelf button runs", not w.mask_buttons["geometry"].isChecked())


QtCore.QTimer.singleShot(300, run)
app.exec()
