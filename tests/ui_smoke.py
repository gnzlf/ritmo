"""Launch the UI, exercise it programmatically, save screenshots, quit."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

out = sys.argv[2] if len(sys.argv) > 2 else "."
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); fmt.setSamples(8)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.show()
w.load_rig(sys.argv[1])

def step1():
    w.set_selection([(0, "L_foot_ctrl")])
    w.set_tool("translate")
    s = w.scene
    # pose foot over a few frames with keys
    for f, ty, tz in ((1, 0, 0), (12, 3, 2), (24, 0, 4)):
        s.set_frame(f)
        s.set_value(0, "L_foot_ctrl.translateY", ty); s.set_value(0, "L_foot_ctrl.translateZ", tz)
        s.set_key(0, ["L_foot_ctrl.translateY", "L_foot_ctrl.translateZ"])
    s.set_frame(8)
    w.ghost_act.setChecked(True)
    w.refresh_panels()
    t0 = time.perf_counter()
    while not s.fill_cache(1.0):
        pass
    print("cache full range: %.1f ms" % ((time.perf_counter() - t0) * 1000))

def step2():
    w.grab().save(os.path.join(out, "ritmo_ui.png"))
    # playback benchmark: draw 120 frames
    vp = w.viewport
    from OpenGL import GL as gl
    vp.makeCurrent()
    t0 = time.perf_counter()
    for f in range(1, 121):
        w.scene.set_frame(f); vp.paintGL(); gl.glFinish()
    vp.doneCurrent()
    dt = (time.perf_counter() - t0) / 120
    print("playback: %.2f ms/frame (%.0f fps possible)" % (dt * 1000, 1 / dt))
    # rotate-drag the elbow control 30 px through the gizmo code path
    w.set_selection([(0, "L_elbow_ctrl")]); w.set_tool("rotate"); w.scene.set_frame(30)
    vp.snaps = w.scene.evaluate()
    gf = vp.gizmo_frame(); c = vp.project(gf[0][None])[0][0]
    vp._begin_drag(2, QtCore.QPointF(c[0] + 60, c[1]))
    vp._update_drag(QtCore.QPointF(c[0], c[1] - 60))
    vp._end_drag()
    print("elbow after drag (deg):", [round(__import__('math').degrees(w.scene.current_value(0, "L_elbow_ctrl.rotate" + a)), 2) for a in "XYZ"])
    print("keys on elbow:", w.scene.key_times(0, w.channels_of(0, "L_elbow_ctrl")))
    w.undo(); print("after undo:", [round(w.scene.current_value(0, "L_elbow_ctrl.rotate" + a), 3) for a in "XYZ"], w.scene.key_times(0, w.channels_of(0, "L_elbow_ctrl")))
    w.scene.save(os.path.join(out, "shot_test.ritmo")); w.scene.export_animation(os.path.join(out, "shot_test.ranim.json"))
    print("warnings:", w.scene.rigs[0].rig.warnings)
    app.quit()

QtCore.QTimer.singleShot(800, step1)
QtCore.QTimer.singleShot(2000, step2)
app.exec()
