"""python tests/ui_constraints_test.py rig.rrig.json : Constrain menu (Maya selection order), constraint node in the
Channel Box, undo, bake / delete from the menu and the scripting API."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def run():
    try:
        from ritmo import api as ta
        w.load_rig(sys.argv[1], namespace="hero"); w.load_rig(sys.argv[1], namespace="prop"); app.processEvents()
        s = w.scene
        names = [n.name for n in s.rigs[0].rig.controls]
        hand = next(n for n in names if n.startswith("FKWrist"))
        root = next(n for n in names if n in ("RootX_M", "Main", "Root_M"))
        menu = [a for a in w.menuBar().actions() if a.text().replace("&", "") == "Constrain"]
        check("Constrain menu", bool(menu) and any(a.text() == "Parent" for a in menu[0].menu().actions()))
        W0 = s.snapshot(s.frame)[1]["ctrl"][root].copy()
        w.set_selection([(0, hand), (1, root)])          # target first, constrained last (Maya)
        name = w.create_constraint("parent")
        check("constraint created from the selection", name is not None and len(s.constraints) == 1, str(name))
        check("no jump", np.abs(s.snapshot(s.frame)[1]["ctrl"][root] - W0).max() < 1e-4)
        check("outliner lists the constraints node", any(w.outliner.tree.topLevelItem(i).text(0).startswith("constraints")
                                                         for i in range(w.outliner.tree.topLevelItemCount())))
        w.set_selection([(1, root)]); w.select_constraint_nodes()
        w.channelbox.refresh()
        attrs = [r[2] for r in w.channelbox.rows]
        check("constraint node in the channel box (blend, weights)", "blend" in attrs and "w0" in attrs, str(attrs))
        w.undo(); app.processEvents()
        check("undo removes it", not s.constraints)
        w.redo(); app.processEvents()
        check("redo brings it back", len(s.constraints) == 1)
        w.set_selection([(1, root)]); w.delete_selected_constraints()
        check("Delete Constraints of Selected", not s.constraints)
        n2 = ta.create_constraint("orient", "hero:" + hand, "prop:" + root)
        check("API create_constraint", ta.constraints()[0]["type"] == "orient", n2)
        keys = ta.bake_constraint(n2, 1, 10)
        check("API bake_constraint", not s.constraints and len(keys) == 3, str(keys))
        w.grab().save(os.path.join(os.environ.get("TEMP", "."), "constraints.png"))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
