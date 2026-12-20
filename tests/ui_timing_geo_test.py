"""python tests/ui_timing_geo_test.py rig.rrig.json [outdir] : sub-frames, snap, key colours, time warps (scene,
character, controls; undo, save, bake), the Preferences window and Animate on Geometry (the joint under the mouse
follows it, in whatever FK / IK state the rig is)."""
import os, sys, tempfile, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_LAYOUT_PROFILE="toolanim_test", RITMO_NO_STARTUP_SCRIPTS="1",
                  RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1", RITMO_DEFAULT_LAYOUT="1", RITMO_NO_DIALOGS="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest
from ritmo.ui import main_window as mw, prefs, theme
from ritmo.core import timewarp as tw
from ritmo.core.scene import Scene
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
OUT = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-64s %s %s" % (name, "OK" if cond else "FAIL", extra), flush=True)
    if not cond:
        fails.append(name)


def mouse(wd, typ, pos, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    btns = QtCore.Qt.NoButton if typ == QtCore.QEvent.MouseButtonRelease or btn == QtCore.Qt.NoButton else btn
    p = QtCore.QPointF(*pos)
    QtWidgets.QApplication.sendEvent(wd, QtGui.QMouseEvent(typ, p, QtCore.QPointF(wd.mapToGlobal(p.toPoint())), btn, btns, mods))


P, M, R = QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseMove, QtCore.QEvent.MouseButtonRelease


def run():
    s = None
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; tl = w.timeline
    s.start, s.end = 1, 41
    w.start_spin.setValue(1); w.end_spin.setValue(41)
    inst = s.rigs[0]
    cands = [n.name for n in inst.rig.controls if all("%s.rotate%s" % (n.name, x) in inst.rig.channels and
             inst.is_keyable("%s.rotate%s" % (n.name, x)) for x in "XYZ")]
    a, b = cands[0], cands[1]
    ca, cb = a + ".rotateX", b + ".rotateX"
    for f, v in ((1, 0.0), (11, 1.0), (21, 0.3), (41, 0.8)):
        for cid in (ca, cb):
            inst.curves.setdefault(cid, __import__("ritmo.core.animation", fromlist=["x"]).AnimCurve()).set_key(f, v)
    s.invalidate(); w.set_selection([(0, a), (0, b)])
    # --- sub-frames and snap
    y = tl.height() / 2
    mouse(tl, P, (tl._x(8.4), y)); mouse(tl, R, (tl._x(8.4), y))
    check("a click goes to a whole frame", s.frame == 8, str(s.frame))
    mouse(tl, P, (tl._x(8.4), y), mods=QtCore.Qt.ControlModifier); mouse(tl, R, (tl._x(8.4), y))
    check("Ctrl: between frames", abs(s.frame - 8.4) < 0.11 and s.frame != int(s.frame), str(s.frame))
    v = s.snapshot(s.frame)[0]["ctrl"][a]
    v8, v9 = (s.snapshot(f)[0]["ctrl"][a] for f in (8, 9))
    check("the pose is evaluated there", np.abs(v - v8).max() > 1e-5 and np.abs(v - v9).max() > 1e-5)
    w.step(1); check("next frame leaves the sub-frame", s.frame == 9)
    s.set_key(0, [ca], 14.5)
    check("a key between frames", inst.curves[ca].key_at(14.5) is not None)
    tl.range = None; tl.snap_keys()
    check("Snap puts it on a whole frame", inst.curves[ca].key_at(14.5) is None and inst.curves[ca].key_at(14.0) is not None)
    # --- colours
    w.goto(11); tl.color_keys("yellow"); w.goto(21); tl.color_keys("green")
    check("key colours", tl.key_ticks().get(11.0) == "yellow" and tl.key_ticks().get(21.0) == "green" and tl.key_ticks()[1.0] is None)
    app.processEvents(); img = tl.grab().toImage()
    k = img.devicePixelRatio()
    px = lambda f: QtGui.QColor(img.pixel(int((tl._cell(f)[0] + 1) * k), int(6 * k))).name()
    check("drawn in their colour", px(11) == theme.get("tl_key_yellow"), px(11))
    w.undo(); check("undo gives the colour back", tl.key_ticks()[21.0] is None); w.redo()
    inst = s.rigs[0]
    tl.grab().save(os.path.join(OUT, "timeline.png"))
    # --- time warps
    ev = lambda cid, f: s.rigs[0].channel_value(cid, f)
    base = {c: [ev(c, f / 2.0) for f in range(2, 83)] for c in (ca, cb)}
    at = lambda c, f: base[c][int(round(f * 2)) - 2]
    w.set_selection([(0, a)])
    from ritmo.ui import timewarp_ui as ui
    n1 = ui.add(w, "controls")
    c = tw.warp_rig(s).layer_curves[0][n1 + ".timewarp"]
    check("a new warp changes nothing", abs(ev(ca, 15) - at(ca, 15)) < 1e-12)
    c.keys[1].t, c.keys[1].v = 21.0, 41.0; c._sync(); c.recompute(); s.invalidate()        # twice as fast
    check("controls: only the selection is warped", abs(ev(ca, 6) - at(ca, 11)) < 1e-9 and abs(ev(cb, 6) - at(cb, 6)) < 1e-9)
    w.set_selection([(0, a)])
    check("its keys show where they play", 6.0 in tl.key_times() and 11.0 in tl.key_times(), str(tl.key_times()))
    n2 = ui.add(w, "scene")
    c2 = tw.warp_rig(s).layer_curves[0][n2 + ".timewarp"]
    c2.keys[0].v, c2.keys[1].v = 41.0, 1.0; c2.recompute(); s.invalidate()                  # backwards
    check("scene warp: everything", abs(ev(cb, 1) - at(cb, 41)) < 1e-9 and abs(ev(ca, 37) - at(ca, 9)) < 1e-9)
    W37 = s.snapshot(37)[0]["ctrl"][b].copy()
    p = os.path.join(OUT, "warp.toolanim"); s.save(p); t = Scene(); t.load(p)
    check("saved and loaded", len(t.timewarps) == 2 and np.abs(t.snapshot(37)[0]["ctrl"][b] - W37).max() < 1e-9 and
          t.rigs[0].curves[ca].key_at(11).tick == "yellow")
    ui.delete(w, n2)
    check("deleted: time runs as before", abs(ev(cb, 6) - at(cb, 6)) < 1e-9 and len(s.timewarps) == 1)
    w.undo(); check("undo brings it back", len(s.timewarps) == 2 and abs(ev(cb, 1) - at(cb, 41)) < 1e-9)
    w.redo(); check("redo", len(s.timewarps) == 1)
    w.set_selection([(0, a)]); w.goto(8)
    s.set_value(0, ca, 0.77, autokey=True)
    check("keying on a warped control: the value stays at that frame", abs(ev(ca, 8) - 0.77) < 1e-9)
    c = tw.warp_rig(s).layer_curves[0][n1 + ".timewarp"]; c.set_key(11, 15.0); s.invalidate()
    want = [ev(ca, f) for f in range(1, 22)]
    ui.bake(w, n1)
    e = max(abs(ev(ca, f) - x) for f, x in zip(range(1, 22), want))
    check("applied to the keys: same motion, no warp", not s.timewarps and e < 0.02, "max %.4f" % e)
    # --- preferences
    d = w.open_preferences("Time Slider"); app.processEvents()
    d.grab().save(os.path.join(OUT, "preferences.png"))
    check("Preferences: every category", d.list.count() == 10 and d.isVisible())
    for i in range(d.list.count()):
        d.list.setCurrentRow(i); app.processEvents()
    prefs.set_("time/keyWidth", 0); prefs.set_("time/height", 70); app.processEvents()
    check("time slider height", tl.height() >= 70, str(tl.height()))
    prefs.P.reset(); d.close()
    # --- animate on the geometry
    w.new_scene(); w.load_rig(sys.argv[1]); w.frame_all(); app.processEvents()
    s = w.scene; vp = w.viewport; w.set_geo_anim(True); vp.repaint(); app.processEvents()
    W, H = vp.width(), vp.height()
    m = vp._geo_map()
    ys, xs = np.nonzero(np.asarray(m[0])[:, :, :3].any(2))
    check("skin under the mouse", len(xs) > 200, "%d px" % len(xs))
    vp.grab().save(os.path.join(OUT, "geo.png"))
    dpr = vp.devicePixelRatioF()
    rng = np.random.RandomState(3)
    import time
    good = tried = 0; worst = []; seen = {}
    for i in rng.permutation(len(xs))[:14]:
        pos = (xs[i] / dpr, ys[i] / dpr)
        w.set_selection([]); w.set_tool("select")
        t0 = time.perf_counter(); hit = vp.geo_hit(QtCore.QPointF(*pos)); dt = time.perf_counter() - t0
        if hit is None or hit[2] is None:
            continue
        tried += 1
        seen[hit[1]] = hit[2]
        before = s.snapshot(s.frame)[0]
        B = [np.asarray(x).copy() for x in before["mesh"]]
        mouse(vp, P, pos); mouse(vp, M, (pos[0] + 8, pos[1] - 6)); mouse(vp, M, (pos[0] + 22, pos[1] - 16))
        A = s.snapshot(s.frame, live=True)[0]["mesh"]
        # the skin point that was grabbed: how far from the mouse is it now
        mi, vi, dd = min(((mi, int(np.argmin(((P0 - hit[3]) ** 2).sum(1))), float(((P0 - hit[3]) ** 2).sum(1).min()))
                          for mi, P0 in enumerate(B) if P0.ndim == 2 and len(P0)), key=lambda z: z[2])
        sp = vp.project(np.array([B[mi][vi], np.asarray(A[mi])[vi]]))[0]
        mv = sp[1] - sp[0]
        # (a finger 5 px long cannot follow 27 px: there it is enough that it turns, and not the other way)
        ok = float(np.dot(mv, (22, -16))) > -1 and max(np.abs(np.asarray(x) - y).max() for x, y in zip(A, B) if len(y)) > 1e-3
        good += ok; worst.append("%s/%s (%.0f,%.0f) %.0fms%s" % (hit[1], hit[2], mv[0], mv[1], dt * 1000, "" if ok else " <-"))
        mouse(vp, R, (pos[0] + 22, pos[1] - 16)); app.processEvents()
        check("selected " + hit[1], w.selection and w.selection[-1] == (0, hit[1]) and vp.tool == "select")
        w.undo(); app.processEvents()
    print("\n".join(worst))
    check("the skin follows the mouse", tried and good >= 0.8 * tried, "%d of %d" % (good, tried))


def main():
    try:
        run()
    except Exception:
        traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED: %s" % fails, flush=True)
    os._exit(1 if fails else 0)


QtCore.QTimer.singleShot(800, main)
app.exec()
