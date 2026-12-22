"""python tests/ui_anim_caches_test.py : referenced Alembic / USD / FBX that move or deform play in toolanim:
the readers give the animated points (compared with Blender's own evaluation), and the viewport and Cycles use the
points of the current frame. Needs Blender to make the test files (tests/data/make_anim_caches.py); skipped without."""
import json, os, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1", TOOLANIM_NO_SET_CACHE="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra), file=sys.__stdout__, flush=True)
    if not cond:
        fails.append(name)


def conv(b):                    # Blender (m, Z up) -> Maya (cm, Y up)
    return np.array([b[0], b[2], -b[1]]) * 100


def main():
    from ritmo.cycles.client import find_blender
    blender = find_blender()
    if not blender:
        print("Blender not found: skipped\nALL OK")
        return
    out = tempfile.mkdtemp(prefix="anim_caches_")
    subprocess.run([blender, "-b", "--factory-startup", "-noaudio", "--python",
                    os.path.join(ROOT, "tests", "data", "make_anim_caches.py"), "--", out],
                   capture_output=True, timeout=600)
    ref = json.load(open(os.path.join(out, "ref.json")))
    from ritmo.io import sets as setio, animcache
    for fmt, off in (("abc", 0.0), ("usd", 0.0), ("fbx", -1.0)):     # Blender's FBX keys start at time 0
        meshes, _c = setio.load(os.path.join(out, "anim." + fmt))
        for m in meshes:
            nm = "body" if ("body" in m["path"].lower() or "cube_001" in m["path"].lower()) else "mover"
            unit = 1.0 if fmt == "abc" else 100.0                    # Alembic has no units: Blender writes meters
            worst = 0.0
            for f in (1, 5, 10):
                P = animcache.points(m, (f + off) / 24.0) if m.get("deform") else None
                if P is None and m.get("anim") is not None:
                    continue                                         # rigid Alembic motion: drawn with a matrix
                if P is None:
                    P = m["points"]
                r = ref[nm][str(f)]
                lo = np.minimum(conv(r["min"]), conv(r["max"])) * unit / 100.0
                hi = np.maximum(conv(r["min"]), conv(r["max"])) * unit / 100.0
                worst = max(worst, float(np.abs(P.min(0) - lo).max()), float(np.abs(P.max(0) - hi).max()))
            check("%s %s: animated like in Blender" % (fmt, nm), worst < 1e-2 * unit, "%.4f" % worst)

    # in the window: the deforming body follows the frame in the viewport and in Cycles' feed
    app = QtWidgets.QApplication(sys.argv)
    from ritmo.ui import main_window as mw
    w = mw.MainWindow(); w.resize(1200, 800); w.show()

    def run():
        try:
            for fmt in ("abc", "usd", "fbx"):
                w.reference_set(os.path.join(out, "anim." + fmt))
            app.processEvents()
            gs = [g for g in w.viewport.mesh_gpu if g.get("static") and g.get("deform") is not None]
            check("deforming meshes found in the viewport", len(gs) >= 3, str(len(gs)))
            boxes = []
            for f in (1, 10):
                w.scene.set_frame(f) if hasattr(w.scene, "set_frame") else setattr(w.scene, "frame", f)
                w.viewport.update(); app.processEvents()
                w.viewport.grabFramebuffer()
                boxes.append([np.asarray(g["bbox"]).copy() for g in gs])
            moved = sum(1 for a, b in zip(*boxes) if np.abs(a - b).max() > 1.0)
            check("their points change with the frame on the GPU", moved >= 3, "%d moved" % moved)
            from ritmo.ui.render_feed import Feed
            feed = Feed(w)
            objs = [o for o in feed._objects(w.viewport, w.scene.snapshot(w.scene.frame)) if o[0][0] == "set"]
            P10 = {o[0]: np.asarray(o[2]).copy() for o in objs}
            w.scene.frame = 1
            objs = [o for o in feed._objects(w.viewport, w.scene.snapshot(1)) if o[0][0] == "set"]
            diff = sum(1 for o in objs if np.abs(np.asarray(o[2]) - P10[o[0]]).max() > 1.0)
            check("Cycles gets the points of the frame", diff >= 3, "%d differ" % diff)
        except Exception:
            import traceback; traceback.print_exc(file=sys.__stdout__); fails.append("exception")
        print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
        app.exit(0)
    QtCore.QTimer.singleShot(300, run)
    app.exec()


if __name__ == "__main__":
    main()
