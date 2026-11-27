"""python tests/ui_sets_test.py rig.rrig.json versions_dir out_dir
Set dressing overrides survive a version update, for Alembic, USD and FBX references."""
import math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

rig, vdir, out = sys.argv[1:4]
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
w.load_rig(rig)
errors = []


def check(name, cond, info=""):
    print("%-60s %s %s" % (name, "OK" if cond else "FAIL", info))
    if not cond:
        errors.append(name)


def world_points(si, path):
    g = w.viewport._set_mesh(si, path)
    meshes = w.viewport._load_set(w.scene.sets[si]["path"])
    m = [x for x in meshes if x.get("path") == path][0]
    M = w.viewport.set_matrix(g)
    return (np.c_[m["points"], np.ones(len(m["points"]))] @ M)[:, :3]


def run():
    vp = w.viewport
    for ext in ("abc", "usda", "fbx"):
        w.scene.sets.clear(); vp.rebuild()
        w.reference_set(os.path.join(vdir, "set_v001.%s" % ext))
        si = len(w.scene.sets) - 1
        w.toggle_set_dressing(True)
        vp.set_sel = (si, "/SET_grp/ball")
        before = world_points(si, "/SET_grp/ball").mean(0)
        crate_v1 = world_points(si, "/SET_grp/crate").mean(0)
        # move the ball with the translate gizmo (X axis) and rotate it
        vp.tool = "translate"; vp.space = "world"
        gf = vp.gizmo_frame()
        sp, _ = vp.project(np.array([gf[0], gf[0] + gf[1][0] * gf[2]]))
        vp._begin_drag(0, QtCore.QPointF(*sp[0]))
        vp._update_drag(QtCore.QPointF(*(sp[0] + (sp[1] - sp[0]) * 1.5)))
        vp._end_drag()
        moved = world_points(si, "/SET_grp/ball").mean(0)
        check("[%s] ball moved by set dressing" % ext, np.linalg.norm(moved - before) > 1.0,
              "delta %s" % np.round(moved - before, 2))
        ov = dict(w.scene.sets[si]["overrides"]["/SET_grp/ball"])
        # update to v002: crate moved in the file, new lamp; the ball keeps its override
        lost = w.update_set_latest(si)
        check("[%s] updated to v002" % ext, w.scene.sets[si]["path"].endswith("set_v002.%s" % ext))
        check("[%s] no override lost" % ext, not lost)
        after = world_points(si, "/SET_grp/ball").mean(0)
        check("[%s] ball keeps its moved position after update" % ext, np.linalg.norm(after - moved) < 1e-3,
              "err %.2e" % np.linalg.norm(after - moved))
        crate_v2 = world_points(si, "/SET_grp/crate").mean(0)
        check("[%s] crate follows the new version" % ext, abs((crate_v2 - crate_v1)[0] - 20) < 1e-3,
              "dx %.3f" % (crate_v2 - crate_v1)[0])
        check("[%s] new object appears" % ext, vp._set_mesh(si, "/SET_grp/lamp") is not None)
        # undo restores the override state before the update (and the old path)
        w.undo()
        check("[%s] undo restores previous version" % ext, w.scene.sets[si]["path"].endswith("set_v001.%s" % ext))
        vp.rebuild()
        # save / load keeps overrides
        p = os.path.join(out, "sets_test_%s.ritmo" % ext)
        w.update_set_latest(si)
        w.scene.save(p)
        from ritmo.core.scene import Scene
        sc2 = Scene(); sc2.load(p)
        check("[%s] overrides saved in the scene" % ext, sc2.sets[-1]["overrides"].get("/SET_grp/ball") == ov)
    vp.set_sel = (len(w.scene.sets) - 1, "/SET_grp/ball")
    vp.cam.dist = 900; vp.cam.target[:] = (0, 40, 0); vp.update()
    QtCore.QTimer.singleShot(400, finish)


def finish():
    w.grab().save(os.path.join(out, "ritmo_sets.png"))
    print("ALL OK" if not errors else "FAILURES: %s" % errors)
    app.exit(0 if not errors else 1)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
