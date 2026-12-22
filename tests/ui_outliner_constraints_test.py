"""python tests/ui_outliner_constraints_test.py rig.rrig.json [engine_rig.rrig.json] : the Outliner's "Cns" filter
lists only the constraints made in the scene (toolanim's and the ones scripts add on a rig), not the rigs' own;
selecting one shows its keyable weights / blend in the Channel Box."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
from PySide6 import QtCore, QtGui, QtWidgets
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


def names():
    t = w.outliner.tree
    return [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount())]


def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc(file=sys.__stdout__); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    from ritmo import api as ta
    rig = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]
    w.load_rig(rig); pe(5)
    inst = w.scene.rigs[0]; ns = inst.namespace
    ctrls = [c.name for c in inst.rig.controls if "%s.rotateX" % c.name in inst.rig.channels]
    w.outliner.only_cons.setChecked(True); pe()
    check("no constraints made yet: an empty list", names() == ["(no constraints made in this scene)"], str(names()[:3]))
    cn = ta.create_constraint("orient", "%s:%s" % (ns, ctrls[1]), "%s:%s" % (ns, ctrls[0])).split(":")[-1]
    script_con = None
    if getattr(inst.rig, "prog", None) is not None:
        from ritmo import mayacompat
        mayacompat.install(w)
        import maya.cmds as cmds
        loc = cmds.spaceLocator(n="cns_loc")[0]
        script_con = cmds.parentConstraint(loc, "%s:%s" % (ns, ctrls[2]), mo=True)[0]
        pe(5)
    w.outliner.rebuild(); pe()
    got = names()
    check("toolanim's constraint listed", cn in got, str(got))
    if script_con:
        check("a script's constraint on the rig listed", script_con in got, str(got))
    data = inst.rig.prog.data if getattr(inst.rig, "prog", None) else {}
    rig_cons = [r[0] for r in (data.get("outliner") or []) if r[2] == "constraint"]
    check("the rig's own constraints are not", not (set(rig_cons) & set(got)), "%d in the rig" % len(rig_cons))
    t = w.outliner.tree
    item = next(t.topLevelItem(i) for i in range(t.topLevelItemCount()) if t.topLevelItem(i).text(0) == cn)
    t.setCurrentItem(item); item.setSelected(True); pe()
    sel = w.selection[-1] if w.selection else None
    cr = w.scene.constraint_rig()
    check("selecting it selects the constraint", sel is not None and w.scene.rigs[sel[0]] is cr and sel[1] == cn, str(sel))
    w.channelbox.refresh(); pe()
    rows = [r[1] for r in w.channelbox.rows if r[1]]
    check("its weights / blend in the Channel Box", any(r.endswith(".blend") or ".w" in r for r in rows), str(rows[:6]))
    w.outliner.only_cons.setChecked(False); pe()
    check("off: the whole scene again", ns in names() and "(no constraints made in this scene)" not in names(), str(names()[:4]))


QtCore.QTimer.singleShot(300, run)
app.exec()
