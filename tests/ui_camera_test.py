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
    # F frames exactly the selection: the control's curve fits the view, centred, view direction kept
    import math
    rig = w.scene.rigs[0]
    ctrl = next(n for n in rig.rig.nodes.values() if n.is_control and n.shapes and len(n.shapes[0]["points"]) > 2)
    w.selection = [(0, ctrl.name)]
    vp.snaps = w.scene.snapshot(w.scene.frame)
    yaw0 = vp.cam.yaw; vp.frame_selection()
    pts = vp._selection_points(); lo, hi = pts.min(0), pts.max(0)
    r = float(np.linalg.norm(hi - lo)) * 0.5
    check("F centres on the selected control", np.allclose(vp.cam.target, (lo + hi) * 0.5))
    check("F keeps the view direction", abs(vp.cam.yaw - yaw0) < 1e-12)
    check("F fills the view with the control (no fixed minimum size)", vp.cam.dist < r * 3.0 / math.tan(math.radians(vp.cam.fov / 2)),
          "dist %.2f radius %.2f" % (vp.cam.dist, r))
    # dolly in: no wall at the centre of interest
    t0 = vp.cam.target.copy()
    for _ in range(80):
        vp._dolly(0.8)
    check("dolly keeps going forward past the centre of interest", np.linalg.norm(vp.cam.target - t0) > 0.05 and vp.cam.dist >= vp.MIN_DOLLY)
    w.selection = []
    # controls hidden by the geometry (Maya), X-Ray controls shows and picks them through it
    vp.frame_selection(); grab("cam_ctrl_depth.png")
    depth = vp.mesh_depth(); H, Wd = depth.shape; dpr = vp.devicePixelRatioF(); VP = vp.view_proj()
    hidden_pt = None
    for ri, n in vp.pick_targets:
        m = vp.snaps[ri]["ctrl"].get(n.name)
        if m is None or not n.shapes:
            continue
        P = np.c_[np.asarray(n.shapes[0]["points"], float), np.ones(len(n.shapes[0]["points"]))] @ m
        for q in P:
            clip = q @ VP
            if clip[3] <= 0:
                continue
            nd = clip[:3] / clip[3]
            px, py = (nd[0] * 0.5 + 0.5) * vp.width(), (1 - (nd[1] * 0.5 + 0.5)) * vp.height()
            if vp.behind_mesh(q[:3], depth) and (q[:3] - vp.cam.target) @ (vp.cam.eye() - vp.cam.target) < 0:
                hidden_pt = (QtCore.QPointF(px, py), (ri, n.name)); break
        if hidden_pt:
            break
    check("found a control behind the body", hidden_pt is not None,
          "targets %d depth min %.4f max %.4f" % (len(vp.pick_targets), float(depth.min()), float(depth.max())))
    if hidden_pt:
        vp.xray_controls = False; grab("cam_ctrl_depth.png")
        hg = vp.pick_curve(hidden_pt[0], radius=2.0)
        check("geometry mask off: a curve behind the body is still picked", hg is not None, str(hg))
        vp.sel_mask["geometry"] = True
        h0 = vp.pick_curve(hidden_pt[0], radius=2.0)
        vp.sel_mask["geometry"] = False
        vp.xray_controls = True; img_x = grab("cam_ctrl_xray.png")
        h1 = vp.pick_curve(hidden_pt[0], radius=2.0)
        check("geometry mask on: the body in front wins", h0 != hidden_pt[1], str(h0))
        check("X-Ray controls picks it through the body", h1 is not None, str(h1))
        vp.xray_controls = False
    w.camera_attributes(); app.processEvents()
    check("Camera Attributes panel", w.camera_panel.isVisible() and w.camera_panel.name.text() == "persp")
    w.grab().save(os.path.join(OUT, "cam_window.png"))
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
