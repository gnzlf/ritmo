"""python tests/ui_manip_test.py rig.rrig.json : Maya-like rotate manipulator and Alt navigation."""
import math, os, sys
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


def run():
    w.load_rig(sys.argv[1]); app.processEvents()
    vp = w.viewport
    rig = w.scene.rigs[0].rig
    ctrl = next(n.name for n in rig.controls if all(k in w.channel_map(0, n.name) for k in ("rx", "ry", "rz")))
    w.set_selection([(0, ctrl)]); vp.tool = "rotate"; vp.space = "world"
    for _ in range(5):                                  # let the window settle its layout before measuring
        app.processEvents()
    vp.frame_selection(); vp.repaint(); app.processEvents()
    vp.snaps = w.scene.snapshot(w.scene.frame)
    gf = vp.gizmo_frame()
    geo = vp._gizmo_geometry(gf)
    # pick a front point of the X ring and click 12 px off it (outside the old 12 px band in practice)
    ring = geo[0]
    sp, _ = vp.project(ring)
    front = vp._ring_front(ring, gf[0])
    k = int(np.argmax(np.where(front, np.linalg.norm(sp - vp.project(gf[0][None])[0][0], axis=1), -1)))
    cs = vp.project(gf[0][None])[0][0]
    out = (sp[k] - cs) / np.linalg.norm(sp[k] - cs)
    click = sp[k] + out * 12.0
    check("ring picked 12 px away from the line", vp._pick_axis(P(*click)) == 0, str(vp._pick_axis(P(*click))))
    # drag along the ring tangent: the grabbed point must follow the mouse
    vp._begin_drag(0, P(*sp[k]))
    st = vp.drag["rot"]
    r_now = float(np.linalg.norm(sp[k] - cs))
    drag = max(4.0, 0.25 * r_now)                 # a small turn: the grabbed point follows almost linearly
    target = sp[k] + st["tdir"] * drag
    vp._update_drag(P(*target)); app.processEvents()
    D, ang = vp._rotation_delta(P(*target))
    newp = (ring[k] - gf[0]) @ D + gf[0]
    moved = vp.project(newp[None])[0][0] - sp[k]
    check("dragging along a ring turns it that way", float(np.dot(moved, st["tdir"])) > 0.7 * drag,
          "moved %.1f px along the drag" % float(np.dot(moved, st["tdir"])))
    vp._end_drag()
    w.undo()
    # free rotation (trackball): drag right -> the front of the control moves right
    vp._begin_drag(4, P(*cs))
    vp._update_drag(P(cs[0] + 30, cs[1])); app.processEvents()
    D = vp.drag["rot"]["D"]
    n = vp.cam.eye() - gf[0]; n /= np.linalg.norm(n)
    fp = gf[0] + n * gf[2]
    dx = vp.project(((fp - gf[0]) @ D + gf[0])[None])[0][0][0] - vp.project(fp[None])[0][0][0]
    check("trackball: drag right turns the front to the right", dx > 5.0, "%.1f px" % dx)
    check("trackball rotates several axes at once", sum(abs(w.scene.current_value(0, c)) > 1e-4
                                                        for c in w.channels_of(0, ctrl) if c.split(".")[1].startswith("rotate")) >= 1)
    vp._end_drag(); w.undo()
    r_px = vp.drag is None and np.mean(np.linalg.norm(vp.project(geo[4])[0] - cs, axis=1))
    rings2d = [vp.project(geo[i])[0] for i in range(3)]
    inside = None
    for a_ in np.linspace(0, 2 * math.pi, 24, endpoint=False):
        for rr in (0.35, 0.55, 0.75):
            q = cs + rr * r_px * np.array([math.cos(a_), math.sin(a_)])
            if all(np.min(np.linalg.norm(r2 - q, axis=1)) > 25 for r2 in rings2d):
                inside = q; break
        if inside is not None:
            break
    check("click inside the sphere (away from rings) = free rotate", inside is not None and vp._pick_axis(P(*inside)) == 4)
    check("click on the outer ring = view axis", vp._pick_axis(P(cs[0] + r_px * 1.25, cs[1])) == 3)
    vp.hover_axis = 4; vp.repaint(); app.processEvents(); vp.grabFramebuffer().save(os.path.join(os.environ.get("MANIP_OUT", "."), "manip.png"))
    # Alt + LMB drag up tumbles the world up (Maya): the camera goes down
    eye0 = vp.persp.eye().copy()
    ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, P(300, 280), P(300, 280), QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier)
    vp.last_mouse = P(300, 300)
    vp.mouseMoveEvent(ev)
    check("Alt+drag up: camera moves down (Maya)", vp.persp.eye()[1] < eye0[1], "%.2f -> %.2f" % (eye0[1], vp.persp.eye()[1]))
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
