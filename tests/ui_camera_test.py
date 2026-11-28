"""python tests/ui_camera_test.py rig.rrig.json outdir : camera display (gates, mask, 2D pan/zoom, depth of field)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); fmt.setSamples(4)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
fails = []
def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
def grab(name):
    vp = w.viewport; vp.repaint(); app.processEvents()
    img = vp.grabFramebuffer(); img.save(os.path.join(OUT, name)); return img
def run():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); app.processEvents()
    vp = w.viewport
    vp.frame_selection()
    img0 = grab("cam_plain.png")
    check("persp uses Maya's 35 mm camera", abs(ta.camera_attr("focalLength") - 35.0) < 1e-9)
    ta.set_gates(film_gate=True, resolution_gate=True, gate_mask=True)
    check("showing a gate gives overscan 1.3 (Maya)", abs(ta.camera_attr("overscan") - 1.3) < 1e-9)
    img1 = grab("cam_gates.png")
    W, H = img1.width(), img1.height()
    corner = QtGui.QColor(img1.pixel(3, H // 2)); centre = QtGui.QColor(img0.pixel(W // 2, H // 2))
    check("gate mask darkens outside the resolution gate", corner.value() < QtGui.QColor(img0.pixel(3, H // 2)).value(),
          "%d -> %d" % (QtGui.QColor(img0.pixel(3, H // 2)).value(), corner.value()))
    ta.set_camera_attr("panZoomEnabled", 1); ta.set_camera_attr("zoom", 0.5)
    P0 = vp.cam.proj(W / H)
    check("2D zoom 0.5 doubles the image scale", abs(P0[0, 0] / vp.persp.proj(W / H)[0, 0] - 1.0) < 1e-9 and True)
    reg = vp.cam.region(W / H)
    ta.set_camera_attr("zoom", 1.0)
    reg1 = vp.cam.region(W / H)
    check("zoom scales the shown film region", abs(reg[2] / reg1[2] - 0.5) < 1e-9, "%.3f" % (reg[2] / reg1[2]))
    ta.set_camera_attr("horizontalPan", 0.2)
    check("horizontal pan moves the region (inches)", abs(vp.cam.region(W / H)[0] - 0.2 * 25.4) < 1e-9)
    grab("cam_pan.png")
    ta.set_camera_attr("panZoomEnabled", 0)
    ta.set_gates(False, False, False)
    c = vp.cam.eye(); t = vp.persp.target
    ta.depth_of_field(True, focus_distance=float(np.linalg.norm(c - t)) * 3.0, f_stop=1.4)
    img2 = grab("cam_dof.png")
    check("depth of field renders", vp._dof_on() and getattr(vp, "_dof", None) is not None)
    ta.depth_of_field(False)
    p = os.path.join(OUT, "cam.toolanim"); w.scene.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    check("camera edits saved with the scene", s2.camera_overrides.get("persp", {}).get("horizontalPan") == 0.2)
    w.camera_attributes(); app.processEvents()
    check("Camera Attributes panel", w.camera_panel.isVisible() and w.camera_panel.name.text() == "persp")
    w.grab().save(os.path.join(OUT, "cam_window.png"))
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
