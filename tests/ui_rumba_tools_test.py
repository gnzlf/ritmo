"""python tests/ui_rumba_tools_test.py rig.rrig.json : stepped preview, progressive offset (overlap), smooth /
simplify curves, editable motion trails, dope sheet (select / move / delete) and image planes."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def mev(t, x, y, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    p = QtCore.QPointF(x, y)
    return QtGui.QMouseEvent(t, p, p, btn, btn if t != QtCore.QEvent.MouseButtonRelease else QtCore.Qt.NoButton, mods)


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
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; vp = w.viewport
    s.start, s.end = 1, 30
    names = [n.name for n in s.rigs[0].rig.controls]
    root = next(n for n in names if n in ("RootX_M", "Main", "Root_M"))
    fk = [n for n in names if n.startswith("FKShoulder_L") or n.startswith("FKElbow_L") or n.startswith("FKWrist_L")]
    cid = root + ".translateX"
    for f, v in ((1, 0.0), (11, 20.0), (21, 5.0)):
        s.frame = f; s.set_value(0, cid, v); s.set_key(0, [cid])
    s.frame = 1; s.pending.clear(); s.invalidate()
    # stepped preview
    w.set_stepped_preview(True)
    check("stepped preview holds the previous key", abs(s.rigs[0].all_values(8)[cid] - 0.0) < 1e-9 and
          abs(s.rigs[0].all_values(15)[cid] - 20.0) < 1e-9)
    check("tangents untouched", s.rigs[0].curves[cid].keys[1].otype != "step")
    w.set_stepped_preview(False)
    check("back to splines", abs(s.rigs[0].all_values(8)[cid]) > 1e-3)
    # progressive offset over a chain
    for n in fk:
        c = n + ".rotateZ"
        for f, v in ((1, 0.0), (10, 0.5)):
            s.frame = f; s.set_value(0, c, v); s.set_key(0, [c])
    s.frame = 1; s.pending.clear()
    w.set_selection([(0, n) for n in fk])
    w.offset_progressive(2)
    starts = [s.rigs[0].curves[n + ".rotateZ"].keys[0].t for n in fk]
    check("offset progressive (overlap) 0, 2, 4...", starts == [1.0 + 2 * i for i in range(len(fk))], str(starts))
    # smooth / simplify
    c = s.rigs[0].curves[cid]
    for f in range(1, 31):
        c.set_key(f, 10 * np.sin(f / 5.0) + (0.8 if f % 2 else -0.8))
    w.set_selection([(0, root)]); w.channelbox.refresh()
    row = [i for i, r in enumerate(w.channelbox.rows) if r[1] == cid][0]
    w.channelbox.clearSelection(); w.channelbox.selectRow(row)
    jit0 = np.abs(np.diff([k.v for k in c.keys], 2)).mean()
    w.smooth_keys(0.8)
    jit1 = np.abs(np.diff([k.v for k in c.keys], 2)).mean()
    check("smooth keys removes jitter", jit1 < jit0 * 0.6, "%.2f -> %.2f" % (jit0, jit1))
    n0 = len(c.keys)
    w.smooth_keys(1.0)
    w.smooth_keys(1.0)
    removed = w.simplify_curves(1.0)
    check("simplify removes keys within tolerance", removed > 5 and len(c.keys) < n0, "%d -> %d" % (n0, len(c.keys)))
    w.channelbox.clearSelection()
    # editable motion trail: drag the key at frame 21
    for f, v in ((1, 0.0), (11, 20.0), (21, 5.0)):
        c.set_key(f, v)
    c.keys = [k for k in c.keys if k.t in (1.0, 11.0, 21.0)]
    c._sync(); c.recompute()
    s.invalidate()
    for f in range(s.start, s.end + 1):
        s.snapshot(f)
    w.set_selection([(0, root)]); w.goto(1)
    vp.show_trails = True; vp.frame_selection(); vp.persp.dist *= 2.5; vp.repaint(); app.processEvents()
    keys = [k for k in vp._trail_keys if k[2] == 21]
    check("trail keys known", bool(keys), "%d trail keys" % len(vp._trail_keys))
    W21 = keys[0][3]
    sp, _ = vp.project(W21[3, :3])
    x, y = float(sp[0, 0]), float(sp[0, 1])
    vp.mousePressEvent(mev(QtCore.QEvent.MouseButtonPress, x, y))
    check("press on a trail key starts a trail drag at its frame",
          getattr(vp, "_trail_drag", None) is not None and int(s.frame) == 21)
    for i in range(1, 6):
        vp.mouseMoveEvent(mev(QtCore.QEvent.MouseMove, x + i * 8, y))
    vp.mouseReleaseEvent(mev(QtCore.QEvent.MouseButtonRelease, x + 40, y))
    W21b = s.snapshot(21)[0]["ctrl"][root]
    sp2, _ = vp.project(W21b[3, :3])
    check("the control moved with the trail key", abs(sp2[0, 0] - (x + 40)) < 2.0 and abs(sp2[0, 1] - y) < 2.0,
          "%.1f, %.1f vs %.1f, %.1f" % (sp2[0, 0], sp2[0, 1], x + 40, y))
    check("key kept at that frame", any(abs(k.t - 21) < 1e-6 for k in s.rigs[0].curves[cid].keys))
    w.undo(); app.processEvents()
    check("undo the trail edit", np.abs(s.snapshot(21)[0]["ctrl"][root] - W21).max() < 1e-4)
    # dope sheet
    w.toggle_dock("Dope Sheet", True); app.processEvents()
    ds = w.dopesheet
    ds.resize(900, 200); w.set_selection([(0, root)]); app.processEvents()
    y0 = 22 + 9
    x11 = ds._x(11)
    ds.mousePressEvent(mev(QtCore.QEvent.MouseButtonPress, x11, y0))
    check("dope sheet: click selects the key's channels", any(t == 11 for _r, _c, t in ds.sel))
    for i in range(1, 4):
        ds.mouseMoveEvent(mev(QtCore.QEvent.MouseMove, x11 + (ds._x(14) - x11) * i / 3, y0))
    ds.mouseReleaseEvent(mev(QtCore.QEvent.MouseButtonRelease, ds._x(14), y0))
    ts = [k.t for k in s.rigs[0].curves[cid].keys]
    check("dope sheet: drag moves the keys 3 frames", 14.0 in ts and 11.0 not in ts, str(ts))
    ds.delete_selected()
    check("dope sheet: delete", 14.0 not in [k.t for k in s.rigs[0].curves[cid].keys])
    # image plane: a sequence in front of the camera follows the frame and holds past its end
    d = tempfile.mkdtemp()
    for i, col in ((1, "red"), (2, "blue"), (3, "green")):
        im = QtGui.QImage(64, 36, QtGui.QImage.Format_RGB32); im.fill(QtGui.QColor(col))
        im.save(os.path.join(d, "ref.%04d.png" % i))
    from ritmo import api as ta
    ta.add_image_plane(os.path.join(d, "ref.0001.png"), camera="*", depth="front", opacity=1.0, offset=0)
    vp.show_mesh = False; vp.show_curves = False

    def sample():
        vp.makeCurrent(); vp.paintGL()
        q = vp.grabFramebuffer()
        r = vp.image_planes.rect(64, 36)
        c_ = q.pixelColor(int(r[0] + r[2] * 0.3), int(r[1] + r[3] * 0.3))
        return c_.red(), c_.green(), c_.blue()
    w.goto(2); app.processEvents()
    rgb2 = sample()
    w.goto(3); app.processEvents()
    rgb3 = sample()
    check("image plane drawn, sequence follows the frame", rgb2[2] > 200 and rgb2[0] < 60 and rgb3[1] > 100 and rgb3[2] < 60,
          "%s %s" % (rgb2, rgb3))
    w.goto(9); app.processEvents()
    check("past the last image the sequence holds", sample()[1] > 100)
    vp.show_mesh = True; vp.show_curves = True
    ta.remove_image_planes()


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
