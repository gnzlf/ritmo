"""python tests/ui_select_mask_test.py rig.rrig.json outdir : Maya selection mask (controls / joints / geometry / sets),
Create > Polygon Primitives from the menu."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []
def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
def click(pt, mods=QtCore.Qt.NoModifier):
    vp = w.viewport
    vp.marquee = (pt, pt)
    ev = QtGui.QMouseEvent(QtCore.QEvent.MouseButtonRelease, pt, pt, QtCore.Qt.LeftButton, QtCore.Qt.NoButton, mods)
    vp.mouseReleaseEvent(ev); app.processEvents()
def run():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); app.processEvents()
    vp = w.viewport; vp.frame_selection(); vp.repaint(); app.processEvents()
    check("status line has the mask buttons", set(w.mask_buttons) == {"curves", "joints", "geometry", "sets"})
    check("Maya default: controls and joints selectable", vp.sel_mask["curves"] and vp.sel_mask["joints"] and not vp.sel_mask["geometry"])
    # a point on a control curve
    ri, n = next((ri, n) for ri, n in vp.pick_targets if n.shapes and len(n.shapes[0]["points"]) > 3
                 and vp.mask_allows(n))
    m = vp.snaps[ri]["ctrl"][n.name]
    vp.xray_controls = True; vp.repaint(); app.processEvents()
    q = np.r_[np.asarray(n.shapes[0]["points"][0], float), 1.0] @ m
    sp, ok = vp.project(q[None, :3]); pt = QtCore.QPointF(*sp[0])
    click(pt)
    check("click selects the control", (ri, n.name) in w.selection, str(w.selection))
    w.mask_buttons["curves"].setChecked(False); app.processEvents()
    check("button turns the control mask off", not vp.sel_mask["curves"])
    w.selection = []
    click(pt)
    check("controls not selectable with the mask off", (ri, n.name) not in w.selection, str(w.selection))
    w.mask_buttons["curves"].setChecked(True)
    r = ta.select_mask(geometry=True)
    check("api select_mask turns geometry on, menu follows", r["geometry"] and w.geo_select_act.isChecked() and w.mask_buttons["geometry"].isChecked())
    ta.select_mask(geometry=False)
    w.mask_buttons["sets"].setChecked(True); app.processEvents()
    check("set mask = set dressing", vp.set_dressing and w.dressing_act.isChecked())
    w.mask_buttons["sets"].setChecked(False); app.processEvents()
    check("set mask off locks the sets", not vp.set_dressing)
    # joints: a joint control is picked at its point only with joints shown and the joint mask on
    jc = [(ri, n) for ri, n in vp.pick_targets if n.type == "joint" and not n.shapes]
    print("joint controls:", len(jc))
    # Create > Polygon Primitives > Sphere from the menu (QAction.triggered passes checked=False)
    pp = next(a.menu() for a in w.create_menu.actions() if a.menu() and "Polygon" in a.text())
    sph = next(a for a in pp.actions() if a.text() == "Sphere")
    n0 = len(getattr(w.scene, "models", []) or [])
    sph.trigger(); app.processEvents()
    check("Create > Polygon Primitives > Sphere makes a sphere", len(w.scene.models) == n0 + 1,
          str([m["name"] for m in w.scene.models]))
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
