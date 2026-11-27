"""python tests/render_shot.py rig out_dir : close-up renders of the lighting modes."""
import math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); fmt.setSamples(8)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 1000); w.show()
w.load_rig(sys.argv[1]); out = sys.argv[2]
if len(sys.argv) > 3:
    w.reference_set(sys.argv[3])
vp = w.viewport
vp.show_curves = False; vp.show_trails = False
s = w.scene
for c, v in (("FKShoulder_L.rotateZ", -0.9), ("FKShoulder_R.rotateZ", -0.9), ("FKElbow_L.rotateY", 0.6), ("FKNeck_M.rotateY", 0.3)):
    if c in s.rigs[0].rig.channels:
        s.set_value(0, c, v)
modes = [("wide", dict(lit=True, shadows=True, ssao=True, _wide=True)), ("close", dict(lit=True, shadows=True, ssao=True, _close=True)), ("full", dict(lit=True, shadows=True, ssao=True)), ("noao", dict(lit=True, shadows=True, ssao=False)),
         ("flat", dict(lit=False, shadows=False, ssao=False))]
i = [0]
def shot():
    if i[0] >= len(modes):
        app.exit(0); return
    name, kw = modes[i[0]]
    close = kw.pop("_close", False); wide = kw.pop("_wide", False)
    for k, v in kw.items(): setattr(vp, k, v)
    cx, cy, r = vp._scene_bounds(vp.snaps)[0][0], vp._scene_bounds(vp.snaps)[0][1], vp._scene_bounds(vp.snaps)[1]
    vp.cam.target[:] = vp._scene_bounds(vp.snaps)[0] + (np.array([0, r * 0.45, 0]) if close else 0); vp.cam.dist = r * (0.7 if close else (9.0 if wide else 2.6)); vp.cam.yaw = math.radians(30); vp.cam.pitch = math.radians(-10)
    vp.update()
    QtCore.QTimer.singleShot(400, lambda: (vp.grabFramebuffer().save(os.path.join(out, "render_%s.png" % name)), i.__setitem__(0, i[0] + 1), shot()))
QtCore.QTimer.singleShot(500, lambda: (vp.update(), QtCore.QTimer.singleShot(300, shot)))
sys.exit(app.exec())
