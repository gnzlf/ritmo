"""python tests/ui_move_manip_test.py rig.rrig.json : Maya move / scale manipulators - arrow cones, plane squares,
centre handle; the control stays exactly under the cursor (axis, plane, view plane), even on controls that also
drive their own parent; uniform scale from the centre; rotate drag shows the swept slice."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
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


def P(x, y):
    return QtCore.QPointF(float(x), float(y))


def drag(vp, axis, a, b, steps=6):
    vp._begin_drag(axis, P(*a))
    for k in range(1, steps + 1):
        vp._update_drag(P(*(np.asarray(a) + (np.asarray(b) - np.asarray(a)) * k / steps)))
    vp._end_drag()


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def screen_pos(vp, ri, name):
    s = w.scene
    W = s.snapshot(s.frame)[ri]["ctrl"][name]
    sp, _ = vp.project(W[3, :3])
    return sp[0]


def body():
    w.load_rig(sys.argv[1])
    for _ in range(5):
        app.processEvents()
    s = w.scene; vp = w.viewport
    names = [n.name for n in s.rigs[0].rig.controls]
    for ctrl in [n for n in ("RootX_M", "FKShoulder_L", "IKArm_L") if n in names][:2]:
        chans = w.channel_map(0, ctrl)
        if not all(k in chans for k in ("tx", "ty", "tz")):
            continue
        w.set_selection([(0, ctrl)]); w.set_tool("translate"); vp.space = "world"
        vp.frame_selection(); vp.repaint(); app.processEvents()
        vp.snaps = s.snapshot(s.frame)
        gf = vp.gizmo_frame()
        geo = vp._gizmo_geometry(gf)
        cs = vp.project(gf[0][None])[0][0]
        tip = vp.project((gf[0] + gf[1][0] * gf[2] * 1.12)[None])[0][0]
        check("%s: arrow cone picks the X axis" % ctrl, vp._pick_axis(P(*tip)) == 0, str(vp._pick_axis(P(*tip))))
        sq = vp.project(geo[7])[0].mean(0)
        check("%s: plane square picks the XY plane" % ctrl, vp._pick_axis(P(*sq)) == 7, str(vp._pick_axis(P(*sq))))
        check("%s: centre picks the view-plane handle" % ctrl, vp._pick_axis(P(*cs)) == 8)
        # view plane: the control lands exactly under the cursor
        target = cs + np.array([60.0, -35.0])
        drag(vp, 8, cs, target)
        got = screen_pos(vp, 0, ctrl)
        check("%s: centre drag keeps it under the cursor" % ctrl, np.abs(got - target).max() < 1.5,
              "%s vs %s" % (np.round(got, 1), np.round(target, 1)))
        # plane XZ (normal y): under the cursor too
        vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
        cs = vp.project(gf[0][None])[0][0]
        sq = vp.project(vp._gizmo_geometry(gf)[6])[0].mean(0)
        target = sq + np.array([-40.0, 25.0])
        grab0 = vp._move_point(6, P(*sq), gf); grab1 = vp._move_point(6, P(*target), gf)
        drag(vp, 6, sq, target)
        vp.snaps = s.snapshot(s.frame); gf2 = vp.gizmo_frame()
        # the grabbed point of the square stays under the cursor (perspective: the centre moves a bit differently)
        landed = vp.project((grab0 + (gf2[0] - gf[0]))[None])[0][0]
        check("%s: plane drag keeps the grabbed point under the cursor" % ctrl, np.abs(landed - target).max() < 1.5
              and np.abs((gf2[0] - gf[0]) - (grab1 - grab0)).max() < 1e-3 * max(1.0, np.abs(grab1 - grab0).max()),
              "%s vs %s" % (np.round(landed, 1), np.round(target, 1)))
        y0 = gf[0][1]
        check("%s: plane XZ keeps the height" % ctrl, abs(gf2[0][1] - y0) < 1e-3 * max(1.0, abs(y0)))
        # axis X: the point slides along the axis, the closest to the cursor
        vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
        cs = vp.project(gf[0][None])[0][0]
        a1 = vp.project((gf[0] + gf[1][0] * gf[2])[None])[0][0]
        target = cs + (a1 - cs) * 1.6
        drag(vp, 0, cs, target)
        vp.snaps = s.snapshot(s.frame); gf3 = vp.gizmo_frame()
        dwo = gf3[0] - gf[0]
        check("%s: axis drag moves only along X" % ctrl, abs(dwo[1]) + abs(dwo[2]) < 1e-3 * max(1.0, abs(dwo[0])) and abs(dwo[0]) > 1e-3,
              str(np.round(dwo, 4)))
        got = vp.project(gf3[0][None])[0][0]
        check("%s: axis drag lands under the cursor" % ctrl, np.abs(got - target).max() < 1.5,
              "%s vs %s" % (np.round(got, 1), np.round(target, 1)))
        w.undo(); w.undo(); w.undo()
    # uniform scale from the centre
    sc = next((n for n in names if all(k in w.channel_map(0, n) for k in ("sx", "sy", "sz"))), None)
    if sc:
        w.set_selection([(0, sc)]); w.set_tool("scale"); vp.repaint(); app.processEvents()
        vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
        cs = vp.project(gf[0][None])[0][0]
        check("scale centre handle", vp._pick_axis(P(*cs)) == 8)
        drag(vp, 8, cs, cs + np.array([60.0, 0.0]))
        v = [s.current_value(0, w.channel_map(0, sc)[k]) for k in ("sx", "sy", "sz")]
        check("centre scales uniformly", abs(v[0] - v[1]) < 1e-9 and abs(v[1] - v[2]) < 1e-9 and v[0] > 1.2, str(np.round(v, 3)))
        w.undo()
    # rotate: the swept slice is drawn while dragging
    w.set_tool("rotate"); ctrl = names[0]
    w.set_selection([(0, next(n for n in names if "FKShoulder" in n))]); vp.repaint(); app.processEvents()
    vp.snaps = s.snapshot(s.frame); gf = vp.gizmo_frame()
    ring = vp._gizmo_geometry(gf)[2]
    front = vp._ring_front(ring, gf[0]); k = int(np.argmax(front))
    p = vp.project(ring[k][None])[0][0]
    vp._begin_drag(2, P(*p))
    vp._update_drag(P(*(p + np.array([25.0, 25.0]))))
    vp.repaint(); app.processEvents()
    check("rotate drag keeps the swept angle (pie slice)", abs(vp.drag.get("last_ang") or 0.0) > 1e-3)
    vp.grabFramebuffer().save(os.path.join(os.environ.get("TEMP", "."), "rotate_slice.png"))
    vp._end_drag()
    w.set_tool("translate"); w.set_selection([(0, "FKShoulder_L")] if "FKShoulder_L" in names else [(0, names[1])])
    vp.repaint(); app.processEvents()
    vp.grabFramebuffer().save(os.path.join(os.environ.get("TEMP", "."), "move_manip.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
