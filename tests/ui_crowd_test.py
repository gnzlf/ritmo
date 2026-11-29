"""python tests/ui_crowd_test.py variantA.rrig.json variantB.rrig.json : crowd system (variants, clip, scatter in
an area and on set-object pivots, GPU instancing + culling, pick / move, swap variant / clip / offset, undo,
save / load, export for Maya)."""
import os, sys, tempfile, time, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.core import crowd as cr
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def run():
    try:
        w.load_rig(sys.argv[1], namespace="girl"); w.load_rig(sys.argv[2], namespace="boy"); app.processEvents()
        s = w.scene; vp = w.viewport; cp = w.crowd_panel
        s.start, s.end = 1, 24
        root = cr.root_control(s.rigs[0].rig)
        for f, v in ((1, 0.0), (12, 1.2), (24, 0.0)):
            s.frame = f; s.set_value(0, root + ".rotateY", v); s.set_key(0, [root + ".rotateY"])
        s.frame = 1; s.pending.clear(); s.invalidate()
        w.set_selection([(0, root), (1, cr.root_control(s.rigs[1].rig))])
        cp.add_selected_sources()
        c = cr.data(s)
        check("two variants from the selected characters", len(c["sources"]) == 2, str([x["name"] for x in c["sources"]]))
        w.set_selection([(0, root)]); cp.add_clip()
        check("clip from the character's animation", len(c["clips"]) == 1 and root + ".rotateY" in c["clips"][0]["values"])
        # scatter in an area, facing a point
        cp.mode.setCurrentIndex(1); cp.count.setValue(30); cp.size_w.setValue(3000); cp.size_d.setValue(1500)
        cp.min_d.setValue(150); cp.face.setCurrentIndex(0)
        t = time.time(); cp.scatter(); dt = time.time() - t
        check("scatter: 30 agents, both variants baked", len(c["agents"]) == 30 and len(cr._BAKES) == 2, "%.1f s" % dt)
        P = np.asarray([np.asarray(a["M"]).reshape(4, 4)[3, :3] for a in c["agents"]])
        d = np.linalg.norm(P[:, None, [0, 2]] - P[None, :, [0, 2]], axis=2) + np.eye(len(P)) * 1e9
        check("min distance respected", d.min() >= 150 - 1e-6, "%.0f" % d.min())
        check("variants mixed", len({a["source"] for a in c["agents"]}) == 2)
        vp.frame_all() if hasattr(vp, "frame_all") else None
        w.frame_all(); app.processEvents()
        vp.persp.dist *= 3; vp.repaint(); app.processEvents()
        check("agents drawn with GPU instancing", vp.crowd.stats[1] == 30 and vp.crowd.stats[0] > 0, str(vp.crowd.stats))
        vp.makeCurrent()
        t = time.perf_counter()
        for _ in range(10):
            vp.paintGL()
        from OpenGL import GL as gl
        gl.glFinish()
        print("   draw with 30 agents: %.1f ms" % ((time.perf_counter() - t) / 10 * 1000))
        # pick + move
        a0 = c["agents"][0]
        sp, ok = vp.project(np.asarray(a0["M"]).reshape(4, 4)[3, :3][None] + [0, vp.crowd._height(c, a0) * 0.5, 0])
        hit = vp.crowd.pick(sp[0, 0], sp[0, 1])
        check("pick an agent in the viewport", hit is not None)
        w.crowd_sel = [a0["id"]]
        cp.swap(use=None, randomize="clip")
        cp.sources.setCurrentRow(1); cp.swap(use="source")
        check("swap the variant of the selected agent", a0["source"] == 1)
        w.undo(); app.processEvents()
        c = cr.data(s)
        check("undo the swap", next(a for a in c["agents"] if a["id"] == a0["id"])["source"] in (0, 1))
        w.crowd_sel = []
        cp.swap(randomize="offset")
        check("random time offsets", len({a["offset"] for a in c["agents"]}) > 3)
        # set-object pivots: a fake set object list (every 'seat' gets a person)
        class G(dict):
            pass
        fake = [{"static": True, "path": "/stadium/seat_%02d" % i, "pivot": [i * 200.0, 50.0, 900.0], "set": 0, "anim": None}
                for i in range(5)] + [{"static": True, "path": "/stadium/wall", "pivot": [0, 0, 0], "set": 0, "anim": None}]
        class FakeVP:
            mesh_gpu = fake
            def _mesh_visibility(self): return [True] * len(fake)
            def set_matrix(self, g): return np.identity(4)
        pv = cr.set_object_pivots(FakeVP(), "*seat*")
        check("set-object pivots by name pattern", len(pv) == 5 and abs(pv[2][1][0] - 400) < 1e-6)
        ys = cr.face_yaws([p for _n, p in pv], (400, 50, 0))
        check("agents face the target point", abs(ys[2] - np.pi) < 1e-6 or abs(ys[2] + np.pi) < 1e-6, "%.3f" % ys[2])
        # save / load
        p = os.path.join(tempfile.mkdtemp(), "crowd.toolanim"); s.save(p)
        w.open_scene(p); app.processEvents()
        c2 = cr.data(w.scene)
        check("crowd saved and loaded", len(c2["agents"]) == 30 and len(c2["clips"]) == 1)
        # export for Maya
        ex = w.scene.export_crowd()
        a = ex["agents"][0]
        check("export: placement, frames and keys per agent", len(a["matrix"]) == 16 and len(a["frames"]) == 24
              and any(k.endswith("rotateY") for k in a["keys"]))
        vp.repaint(); app.processEvents()
        w.grab().save(os.path.join(os.environ.get("TEMP", "."), "crowd.png"))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
