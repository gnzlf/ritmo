"""python tests/ui_tools_test.py rig.rrig.json out_dir : layers / mirror / pose library / autosave through the UI."""
import math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_POSE_LIBRARY"] = tempfile.mkdtemp()
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

rig_path, out = sys.argv[1], sys.argv[2]
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1700, 1000); w.show()
w.load_rig(rig_path)
s = w.scene
errors = []


def check(name, cond):
    print("%-48s %s" % (name, "OK" if cond else "FAIL"))
    if not cond:
        errors.append(name)


def run():
    cid = "FKShoulder_L.rotateZ"
    # base animation
    for f, v in ((1, 0.0), (20, 0.6)):
        s.set_frame(f); s.set_value(0, cid, v); s.set_key(0, [cid])
    # layer through the panel
    w.layers_panel.add()
    check("layer created and active", len(s.layers) == 1 and s.active_layer == 1)
    s.set_frame(20)
    w.set_selection([(0, "FKShoulder_L")])
    s.set_value(0, cid, 0.9, autokey=True)
    check("layer offset keyed", abs(s.rigs[0].curves[cid].evaluate(20) - 0.3) < 1e-9)
    check("total value", abs(s.rigs[0].channel_value(cid, 20) - 0.9) < 1e-9)
    w.layers_panel.rebuild()
    check("panel rows", w.layers_panel.table.rowCount() == 2)
    # select Base row (bottom) and back
    w.layers_panel.table.selectRow(1)
    check("base active from panel", s.active_layer == 0)
    w.layers_panel.table.selectRow(0)
    # mirror
    w.mirror_selected("mirror")
    check("mirror wrote R", abs(s.current_value(0, "FKShoulder_R.rotateZ")) > 1e-6)
    # undo/redo keeps layers
    w.undo(); w.redo()
    check("undo/redo layers", len(s.layers) == 1)
    # euler filter
    w.euler_filter_selected()
    # pose library (no dialog: call tools directly + apply through the panel)
    from ritmo.core import tools
    tools.save_pose(s, 0, ["FKShoulder_L"], "test", w.poselib.folder,
                    w.viewport.grabFramebuffer().scaled(96, 96))
    w.poselib.refresh()
    check("pose listed", w.poselib.list.count() == 1)
    w.poselib.list.setCurrentRow(0)
    s.set_frame(10)
    w.poselib.apply(1.0)
    # autosave
    w.autosave()
    # merge layer
    w.layers_panel.merge("union")
    check("merged", len(s.layers) == 0 and abs(s.rigs[0].channel_value(cid, 20) - 0.9) < 1e-6)
    # picker
    w.picker.rebuild()
    check("picker body buttons", len(w.picker.buttons) > 50)
    w.picker.pick([(0, "FKShoulder_L")], QtCore.Qt.NoModifier)
    check("picker selects", w.selection == [(0, "FKShoulder_L")])
    w.picker.select_mirror()
    check("picker mirror selection", w.selection == [(0, "FKShoulder_R")])
    w.picker.page.setCurrentIndex(1)
    check("picker face buttons", len(w.picker.buttons) > 20)
    w.picker.parentWidget().raise_()
    w.goto(20)
    QtCore.QTimer.singleShot(300, finish)


def finish():
    w.grab().save(os.path.join(out, "ritmo_tools.png"))
    print("ALL OK" if not errors else "FAILURES: %s" % errors)
    app.exit(0 if not errors else 1)


QtCore.QTimer.singleShot(200, run)
sys.exit(app.exec())
