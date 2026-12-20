"""python tests/test_cams.py [out.ranim.json] : cameras made in toolanim: attributes, drag fields, navigation, keys, aim,
undo, save / load, export. With a path, writes the animation file the Maya check reads (tests/maya_cams.py)."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_LAYOUT_PROFILE="toolanim_test", RITMO_NO_STARTUP_SCRIPTS="1",
                  RITMO_DEFAULT_LAYOUT="1", RITMO_NO_PRISM="1", RITMO_NO_DIALOGS="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.core import cameramodel as cm
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 900); w.show(); app.processEvents()
fails = []


def check(name, cond, extra=""):
    print("%-62s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def drag(wid, dx, mods=QtCore.Qt.NoModifier, n=10, button=QtCore.Qt.MiddleButton, start=None):
    p = QtCore.QPointF(start or wid.rect().center())
    ev = lambda t, q, b, bs: app.sendEvent(wid, QtGui.QMouseEvent(t, q, QtCore.QPointF(wid.mapToGlobal(q.toPoint())), b, bs, mods))
    ev(QtCore.QEvent.MouseButtonPress, p, button, button)
    for i in range(1, n + 1):
        ev(QtCore.QEvent.MouseMove, p + QtCore.QPointF(dx * i / n, 0), QtCore.Qt.NoButton, button)
    ev(QtCore.QEvent.MouseButtonRelease, p + QtCore.QPointF(dx, 0), button, QtCore.Qt.NoButton)
    app.processEvents()


s, vp, cp = w.scene, w.viewport, w.camera_panel
val = lambda a, c="camera1": s.current_value(s.rigs.index(s.cam_rig()), c + "." + a)
nm = w.create_camera(); app.processEvents()
check("camera created, selected, its shape in the Attribute Editor", nm == "camera1" and w.attr_editor.scroll.widget() is cp
      and cp.cam().name == nm, str([w.attr_editor.tabs.tabText(i) for i in range(w.attr_editor.tabs.count())]))
shown = set(cp.fields) | {a + x for a in cp.swatches for x in "RGB"}
check("every attribute of Maya's camera is in the panel", set(cm.CATALOG) <= shown, str(set(cm.CATALOG) - shown))
rows = [c.split(".")[1] for _r, c, _a in w.channelbox.rows if c]
check("Channel Box like Maya's (keyable only)", "focalLength" in rows and "aiExposure" not in rows, str(rows[9:]))
n0 = len(s.undo_stack)
drag(cp.fields["focalLength"].lineEdit(), 100)
v1 = val("focalLength")
drag(cp.fields["focalLength"].lineEdit(), 100, QtCore.Qt.ShiftModifier)
v2 = val("focalLength")
drag(cp.fields["focalLength"].lineEdit(), 100, QtCore.Qt.ControlModifier)
v3 = val("focalLength")
check("middle drag: normal / Shift slow / Ctrl fast", abs(v1 - 45) < .01 and abs(v2 - 46) < .01 and abs(v3 - 146) < .01, "%g %g %g" % (v1, v2, v3))
check("each drag is one undo step", len(s.undo_stack) == n0 + 3, str(len(s.undo_stack) - n0))
w.undo(); w.undo(); w.undo()
check("undo of the drags", abs(val("focalLength") - 35) < 1e-6)
w.look_through(s.camera_names().index(nm)); app.processEvents()
W0 = vp.cam.world().copy(); n0 = len(s.undo_stack)
drag(vp, 120, QtCore.Qt.AltModifier, button=QtCore.Qt.LeftButton)
W1 = vp.cam.world().copy()
check("looking through it, Alt+drag moves the camera", vp.scene_cam is not None and np.abs(W1 - W0).max() > .1 and len(s.undo_stack) == n0 + 1)
piv = lambda W: W[3, :3] - W[2, :3] * 5
check("tumble keeps the centre of interest and the horizon", np.abs(piv(W1) - piv(W0)).max() < 1e-6 and abs(W1[0, 1]) < 1e-6)
drag(vp, 60, QtCore.Qt.AltModifier, button=QtCore.Qt.RightButton)
check("dolly changes the centre of interest", abs(val("centerOfInterest") - 5) > .1, "%.3f" % val("centerOfInterest"))
w._fill_cam_menu(); check("camera in Look Through", nm in [a.text() for a in w.cam_menu.actions()])
ri = s.rigs.index(s.cam_rig())
w.goto(1); s.set_value(ri, nm + ".focalLength", 30.0); s.set_value(ri, nm + ".aiExposure", 0.5)
s.set_key(ri, [nm + ".focalLength", nm + ".aiExposure", nm + ".translateX"])
w.goto(20); s.set_value(ri, nm + ".focalLength", 60.0); s.set_value(ri, nm + ".aiExposure", 1.5); s.set_value(ri, nm + ".translateX", 7.0)
s.set_key(ri, [nm + ".focalLength", nm + ".aiExposure", nm + ".translateX"])
w.goto(10)
check("the lens is animated in the viewport", 30 < vp.cam.params()["focalLength"] < 60)
for a, v in (("filmFit", 2), ("fStop", 2.8), ("depthOfField", 1), ("filmRollValue", 12.0), ("backgroundColorG", .3), ("shutterAngle", 180.0)):
    s.set_value(ri, nm + "." + a, v)
vp.cam.overrides()["aiTranslator"] = "fisheye"
s.set_value(ri, nm + ".displayCameraFrustum", 1.0)
aim = w.create_camera("up"); app.processEvents(); ri = s.rigs.index(s.cam_rig())
s.set_value(ri, aim + "_aim.translateX", 3.0); w.goto(10)
sn = s.snapshot(10)[ri]["ctrl"]
d = sn[aim + "_aim"][3, :3] - sn[aim][3, :3]; d /= np.linalg.norm(d)
check("camera and aim looks at its aim", np.abs(-sn[aim][2, :3] - d).max() < 1e-9)
w.look_through(0); app.processEvents(); w.look_through(-1); app.processEvents(); vp.grabFramebuffer()
new = w.rename_camera(nm, "shotCam"); ri = s.rigs.index(s.cam_rig())
check("rename keeps the keys", new == "shotCam" and len(s.rigs[ri].curves["shotCam.focalLength"].keys) == 2)
w.undo(); check("undo rename", s.camera_names()[0] == nm); w.redo()
w.look_through(0); fv = w.create_camera(from_view=True); app.processEvents()
check("create camera from view", np.abs(vp.cam.world() - s.snapshot(10)[s.rigs.index(s.cam_rig())]["ctrl"]["shotCam"])[:3].max() < 1e-6)
w.delete_camera(fv); check("delete", fv not in s.camera_names() and vp.scene_cam is None)
p = os.path.join(tempfile.mkdtemp(), "c.toolanim"); s.save(p)
from ritmo.core.scene import Scene
s2 = Scene(); s2.load(p)
r2 = s2.rigs.index(s2.cam_rig())
check("save / load", s2.camera_names() == s.camera_names() and s2.cam("shotCam")["strings"] == {"aiTranslator": "fisheye"}
      and all(abs(s2.rigs[r2].channel_value(c, 10) - s.rigs[ri].channel_value(c, 10)) < 1e-9 for c in s.rigs[ri].rig.channels))
if len(sys.argv) > 1:
    s.export_animation(sys.argv[1])
    import json
    o = {str(f): {k: np.asarray(m).reshape(-1).tolist() for k, m in s.snapshot(f)[ri]["ctrl"].items()} for f in (1, 10, 20)}
    json.dump(o, open(sys.argv[1] + ".truth", "w"))
import time
w.set_selection([(ri, "shotCam")]); w.look_through(0); app.processEvents()
t = time.perf_counter()
for i in range(40):
    vp.cam.navigate("tumble", 2, 1); w.pose_changed(False); vp.makeCurrent(); vp.paintGL()
print("navigation: %.1f ms per step" % ((time.perf_counter() - t) / 40 * 1000))
w.resize(1500, 1000); app.processEvents(); w.grab().save(os.path.join(tempfile.gettempdir(), "cams.png"))
print("ALL OK" if not fails else "FAILED %s" % fails)
os._exit(bool(fails))
