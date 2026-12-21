"""python tests/ui_maya_cmds_more_test.py rig.rrig.json : more maya.cmds for animation scripts: namespace, pickWalk,
mute, progressWindow, flushUndo, getModifiers, commandEcho, ogs, lockNode, headsUpDisplay, shelfButton, selectType /
selectMode / viewFit, and the UI controls tabLayout, radioCollection / radioButton, iconTextButton, popupMenu."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
os.environ["RITMO_DEFAULT_THEME"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import extras, script_editor as se
T = tempfile.mkdtemp(prefix="cmds_test_")
se.TABS_FILE = os.path.join(T, "t.json"); se.USER_COMMANDS_FILE = os.path.join(T, "c.json")
se.USER_SHELF_FILE = os.path.join(T, "s.json"); extras.SHORTCUTS_FILE = os.path.join(T, "k.json")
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
        import traceback
        traceback.print_exc(file=sys.__stdout__)
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    from ritmo import mayacompat
    w.load_rig(sys.argv[1]); pe()
    mayacompat.install(w)
    import maya.cmds as cmds
    inst = w.scene.rigs[0]
    ns = inst.namespace
    ctrl = next(c.name for c in inst.rig.controls if "%s.translateX" % c.name in inst.rig.channels)
    node = "%s:%s" % (ns, ctrl)
    check("namespace -exists", cmds.namespace(exists=ns) and not cmds.namespace(exists="nope"))
    # pickWalk
    kids = [n for n, nd in inst.rig.nodes.items() if getattr(nd, "parent", None) is not None
            and nd.parent.name == ctrl and n in {c.name for c in inst.rig.controls}]
    cmds.select(node)
    got = cmds.pickWalk(direction="down")
    check("pickWalk -direction down", bool(got) and got != [node] if kids else True, str(got))
    # mute
    cmds.setKeyframe(node + ".tx", time=1, value=0.0); cmds.setKeyframe(node + ".tx", time=10, value=4.0)
    cmds.currentTime(5)
    v = cmds.getAttr(node + ".tx")
    cmds.mute(node + ".tx")
    cmds.currentTime(10)
    check("mute holds the value", cmds.mute(node + ".tx", q=True) and abs(cmds.getAttr(node + ".tx") - v) < 1e-6)
    cmds.mute(node + ".tx", disable=True)
    check("mute -disable", not cmds.mute(node + ".tx", q=True) and abs(cmds.getAttr(node + ".tx") - 4.0) < 1e-6)
    # progressWindow
    cmds.progressWindow(title="Baking", progress=0, status="Start", isInterruptable=True, maxValue=10)
    cmds.progressWindow(edit=True, progress=5, status="Half")
    check("progressWindow", cmds.progressWindow(q=True, progress=True) == 5 and not cmds.progressWindow(q=True, isCancelled=True))
    cmds.progressWindow(endProgress=True)
    check("flushUndo / getModifiers / ogs / dgeval", cmds.flushUndo() is None and cmds.getModifiers() == 0
          and cmds.ogs(reset=True) is None and cmds.dgeval() is None)
    cmds.commandEcho(state=True)
    check("commandEcho -state", cmds.commandEcho(q=True, state=True) is True and se.ECHO[0])
    cmds.commandEcho(state=False)
    check("lockNode -q / headsUpDisplay -exists", cmds.lockNode(node, q=True) == [True]
          and cmds.headsUpDisplay("HUDx", exists=True) is False)
    lab = cmds.shelfButton(label="MyTool", command="print('hi')", sourceType="python", parent="Custom")
    tabs = w._shelf_tabs
    check("shelfButton on the toolanim shelf", any(tabs.tabText(i) == "Custom" for i in range(tabs.count())) and lab == "MyTool")
    # selection mask / mode / frame
    cmds.selectType(polymesh=False)
    check("selectType set / query", cmds.selectType(q=True, polymesh=True) is False and not w.mask_buttons["geometry"].isChecked())
    cmds.selectType(polymesh=True)
    check("selectMode -query -object", cmds.selectMode(q=True, object=True) is True)
    cmds.viewFit(); cmds.viewFit(all=True)
    # UI controls
    win = cmds.window(title="more cmds")
    tl = cmds.tabLayout()
    c1 = cmds.columnLayout("pageA")
    col = cmds.radioCollection()
    r1 = cmds.radioButton(label="One", select=True)
    r2 = cmds.radioButton(label="Two")
    hits = []
    itb = cmds.iconTextButton(label="Go", command=lambda: hits.append(1))
    cmds.popupMenu()
    cmds.menuItem(label="From popup", command=lambda *a: hits.append(2))
    cmds.setParent("..")
    c2 = cmds.columnLayout("pageB")
    cmds.setParent("..")
    cmds.tabLayout(tl, edit=True, tabLabel=((c1, "First"), (c2, "Second")), selectTabIndex=2)
    tw = mayacompat.ui.widget(tl)
    check("tabLayout: tabs and labels", tw.count() == 2 and tw.tabText(0) == "First" and cmds.tabLayout(tl, q=True, selectTabIndex=True) == 2)
    check("radioCollection: the selected button", cmds.radioCollection(col, q=True, select=True) == r1)
    cmds.radioButton(r2, edit=True, select=True)
    check("radioButton -edit -select", cmds.radioCollection(col, q=True, select=True) == r2 and not cmds.radioButton(r1, q=True, select=True))
    mayacompat.ui.widget(itb).click()
    check("iconTextButton -command", hits == [1])
    pm = [m for m in mayacompat.ui.widget(c1).findChildren(QtWidgets.QMenu)]
    check("popupMenu on its layout with its menuItem", bool(pm) and pm[-1].actions()[0].text() == "From popup")
    cmds.deleteUI(win)
    check("nothing unsupported", not mayacompat.unsupported(), str(mayacompat.unsupported()))


QtCore.QTimer.singleShot(300, run)
app.exec()
