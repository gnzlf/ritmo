"""python tests/ui_refs_test.py rig.rrig.json outdir : Reference Editor (unload / load / reload) and scene files."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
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
def run():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene
    c = ta.controls(s.rigs[1].namespace)[0]
    attr = c + "." + ta.attributes(c)[0]
    ta.set_key(attr, frame=5, value=3.0)
    w.toggle_dock("Reference Editor", True); w.ref_editor.rebuild(); app.processEvents()
    ed = w.ref_editor
    check("Reference Editor lists the rigs (Maya: flat list)", ed.tree.topLevelItemCount() == 2 and ed.tree.columnCount() == 4)
    check("columns like Maya", [ed.tree.headerItem().text(c) for c in range(4)] == ["", "Reference Node", "Namespace", "Unresolved Name"])
    check("reference node names", ed.tree.topLevelItem(1).text(1) == s.rigs[1].namespace + "RN")
    s.set_rig_loaded(1, False); w.ref_editor._after(); app.processEvents()
    check("unloaded rig: hidden and frozen", not s.rigs[1].visible and s.rigs[1]._frozen is not None)
    vp = w.viewport; vp.repaint(); app.processEvents()
    s.set_rig_loaded(1, True); w.ref_editor._after()
    check("loaded again", s.rigs[1].loaded and s.rigs[1].visible)
    ed.select(("rig", 1))
    check("details panel shows the selection", ed.d_ns.text() == s.rigs[1].namespace)
    w.ref_editor.reload(); app.processEvents()
    check("reload keeps the animation", abs(ta.get_attr(attr, frame=5) - 3.0) < 1e-6, "%.3f" % ta.get_attr(attr, frame=5))
    ed.select(("rig", 0)); ed.duplicate(); app.processEvents()
    check("Duplicate Reference adds the rig again", len(s.rigs) == 3 and s.rigs[2].namespace not in (s.rigs[0].namespace, s.rigs[1].namespace))
    ed.select(("rig", 2)); ed.remove(confirm=False); app.processEvents()
    check("Remove Reference takes it out", len(s.rigs) == 2 and ed.tree.topLevelItemCount() == 2)
    check("animation of the others kept", abs(ta.get_attr(attr, frame=5) - 3.0) < 1e-6)
    s.set_rig_loaded(0, False)
    p = os.path.join(OUT, "refs.toolanim"); s.save(p)
    with open(p, "rb") as fh:
        check("scene file is compressed", fh.read(2) == b"\x1f\x8b")
    w.open_scene(p); app.processEvents()
    check("open: rigs back, unloaded state kept", len(w.scene.rigs) == 2 and not w.scene.rigs[0].loaded)
    check("open: animation kept", abs(ta.get_attr(attr, frame=5) - 3.0) < 1e-6)
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
