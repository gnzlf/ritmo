"""python tests/ui_tearoff_test.py rig.rrig.json : Panels > Tear Off Copy (a viewport copy in its own window, same
camera, follows the scene, freed on close) and the Attribute Editor surviving fast select / tab / deselect clicks
(it used to rebuild inside itself and crash)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
os.environ["RITMO_DEFAULT_THEME"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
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
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def body():
    from ritmo.ui import panes
    w.load_rig(sys.argv[1]); pe(5)
    # Attribute Editor: select, switch its tab, deselect, many times
    w.toggle_dock("Attribute Editor", True); pe()
    ae = w.attr_editor
    names = [c.name for c in w.scene.rigs[0].rig.controls]
    for i in range(20):
        w.set_selection([(0, names[i % len(names)])]); pe()
        if ae.tabs.count() > 2:
            ae.tabs.setCurrentIndex(1 + i % 3); pe()
        w.set_selection([]); pe()
    check("Attribute Editor: select / tab / deselect", not ae._updating and ae.tabs.count() == 0)

    # Tear Off Copy
    src = w.viewport
    n0 = len(w.all_viewports)
    win = panes.tear_off_copy(w, src); pe(10)
    vp = win.panel.vp
    check("a new window with its own viewport", win.isWindow() and win.isVisible() and vp is not src
          and vp in w.all_viewports and len(w.all_viewports) == n0 + 1)
    check("same camera as the source", np.allclose(vp.cam.view(), src.cam.view()))
    vp.persp.dist *= 2.0
    check("its camera is its own", not np.allclose(vp.cam.view(), src.cam.view()))
    img = vp.grabFramebuffer()
    check("it draws", img.width() > 100 and img.height() > 100)
    acts = []
    win.panel.panels_menu.aboutToShow.emit()
    acts = [a.text() for a in win.panel.panels_menu.actions()]
    check("its Panels menu has Tear Off Copy", "Tear Off Copy" in acts, str(acts))
    win.close(); pe(5)
    check("closing frees its viewport", vp not in w.all_viewports and len(w.all_viewports) == n0)
    w.viewport.update(); pe(3)
    check("the main viewport still draws", w.viewport.grabFramebuffer().width() > 100)


QtCore.QTimer.singleShot(300, run)
app.exec()
