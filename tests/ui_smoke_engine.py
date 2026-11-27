"""python tests/ui_smoke_engine.py rig.rrig.json out_dir [n_rigs]"""
import math, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

rig_path, out = sys.argv[1], sys.argv[2]
nrigs = int(sys.argv[3]) if len(sys.argv) > 3 else 1
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); fmt.setSamples(8)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1700, 1000); w.show()
t0 = time.time()
for i in range(nrigs):
    w.load_rig(rig_path)
print("load %d rig(s): %.1fs" % (nrigs, time.time() - t0))
s = w.scene
# offset extra rigs so they are visible side by side
for ri in range(1, nrigs):
    cid = [c for c in s.rigs[ri].rig.channels if c.endswith(".translateX") and "Main" in c]
    if cid:
        s.rigs[ri].static[cid[0]] = ri * 80.0


def step1():
    inst = s.rigs[0]
    chans = inst.rig.channels
    pick = [c for c in ("FKShoulder_L.rotateZ", "FKShoulder_R.rotateZ", "FKElbow_L.rotateY", "FKNeck_M.rotateY", "FKSpine1_M.rotateX")
            if c in chans]
    print("animating", pick)
    for f, sgn in ((1, 0), (12, 1), (24, -1), (36, 0)):
        s.set_frame(f)
        for ri in range(nrigs):
            for c in pick:
                if c in s.rigs[ri].rig.channels:
                    s.set_value(ri, c, math.radians(35) * sgn)
            s.set_key(ri, pick)
    s.end = 36
    s.set_frame(10)
    w.set_selection([(0, pick[0].split(".")[0])] if pick else [])
    w.ghost_act.setChecked(True)
    w.refresh_panels()
    t = time.perf_counter()
    while not s.fill_cache(5.0):
        pass
    dt = time.perf_counter() - t
    print("cache %d frames x %d rigs: %.2fs  (%.1f ms/frame)" % (s.end - s.start + 1, nrigs, dt, dt / (s.end - s.start + 1) * 1000))
    t = time.perf_counter()
    for _ in range(10):
        s.evaluate(10)
    print("live eval all rigs: %.1f ms" % ((time.perf_counter() - t) / 10 * 1000))
    sel = list(w.selection); w.set_selection([]); w.viewport.frame_selection(); w.set_selection(sel)


def step2():
    w.grab().save(os.path.join(out, "ritmo_rig_%d.png" % nrigs))
    from OpenGL import GL as gl
    vp = w.viewport
    vp.makeCurrent()
    t = time.perf_counter()
    for f in range(1, 37):
        s.set_frame(f); vp.paintGL(); gl.glFinish()
    vp.doneCurrent()
    dt = (time.perf_counter() - t) / 36
    print("cached playback draw: %.2f ms/frame (%.0f fps)" % (dt * 1000, 1 / dt))
    w.ghost_act.setChecked(False)
    vp.makeCurrent()
    t = time.perf_counter()
    for f in range(1, 37):
        s.set_frame(f); vp.paintGL(); gl.glFinish()
    vp.doneCurrent()
    dt = (time.perf_counter() - t) / 36
    print("cached playback draw, no ghosts: %.2f ms/frame (%.0f fps)" % (dt * 1000, 1 / dt))
    if os.environ.get("RITMO_PROF"):
        import cProfile, pstats
        vp.makeCurrent()
        pr = cProfile.Profile(); pr.enable()
        for f in range(1, 37):
            s.set_frame(f); vp.paintGL(); gl.glFinish()
        pr.disable(); vp.doneCurrent()
        pstats.Stats(pr).sort_stats("tottime").print_stats(12)
    print("warnings:", len(s.rigs[0].rig.warnings))
    app.quit()


QtCore.QTimer.singleShot(1500, step1)
QtCore.QTimer.singleShot(4000, step2)
app.exec()
