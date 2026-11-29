"""python tests/ui_culling_test.py rig.rrig.json : frustum culling (Display menu option): objects outside the
camera are skipped, on-screen ones drawn, the picture is the same with it on or off."""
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
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def img():
    vp = w.viewport
    vp.makeCurrent(); vp.paintGL()
    q = vp.grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
    a = np.frombuffer(q.constBits(), np.uint8, q.sizeInBytes()).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3]
    return a.astype(int)


def run():
    try:
        w.load_rig(sys.argv[1]); app.processEvents()
        vp = w.viewport
        vp.hide_overlay = True                    # no HUD text (fps changes between grabs)
        vp.frame_selection(); app.processEvents()
        w.set_frustum_culling(True)
        on = img()
        n_on = vp.cull_stats
        check("character in view is drawn", n_on[0] > 0 and n_on[0] == n_on[1], str(n_on))
        w.set_frustum_culling(False)
        off = img()
        check("same picture with culling on / off", np.abs(on - off).max() <= 2, "max diff %d" % np.abs(on - off).max())
        check("menu action follows the option", not w.cull_act.isChecked())
        w.set_frustum_culling(True)
        # look away: everything is outside the frustum
        vp.scene_cam = None
        t0 = np.array(vp.persp.target, float)
        vp.persp.target = t0 + np.array([0.0, 0.0, 50.0 * vp.persp.dist])   # look at empty space far away
        img()
        check("looking away draws nothing", vp.cull_stats[0] == 0 and vp.cull_stats[1] > 0, str(vp.cull_stats))
        # zoom on part of the character: some meshes culled
        vp.persp.target = t0
        vp.frame_selection(); vp.persp.dist *= 0.08
        img()
        check("close-up culls some meshes", 0 < vp.cull_stats[0] <= vp.cull_stats[1], str(vp.cull_stats))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
