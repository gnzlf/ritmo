"""python tests/compare_playblast.py shot.ma rig.rrig.json out_dir [width height]   (rig is unused: the shot's references are exported)
Maya playblast (GUI Maya, shot camera) vs Ritmo playblast of the same shot -> side-by-side MP4."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo import mayashot, compare
from ritmo.ui import main_window as mw

shot, rig, out = [os.path.abspath(x) for x in sys.argv[1:4]]
W, H = (int(sys.argv[4]), int(sys.argv[5])) if len(sys.argv) > 5 else (1280, 720)
os.makedirs(out, exist_ok=True)
t0 = time.time()
res = mayashot.export_shot(shot, os.path.join(out, "export"))
cam = None
if res.get("cameras"):
    import json
    cams = [c["name"] for c in json.load(open(res["cameras"]))["cameras"]]
    cam = next((c for c in cams if "render" in c.lower()), cams[0] if cams else None)   # the shot's render camera
print("shot exported (%.0fs): frames %d-%d, camera %s" % (time.time() - t0, res["start"], res["end"], cam))

t0 = time.time()
frames = mayashot.maya_playblast(shot, out, res["start"], res["end"], W, H, camera=cam)
print("maya playblast: %d frames (%.0fs)" % (len(frames), time.time() - t0))

fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); fmt.setSamples(8)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1800, 1100); w.show()
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"


def run():
    t1 = time.time()
    # open the shot exactly like File > Open does (rigs, animation, sets, props, shot camera)
    w.import_maya_shot(shot)
    compare.ritmo_playblast(w, out, res["start"], res["end"], W, H, cam)
    print("ritmo playblast (%.0fs)" % (time.time() - t1))
    mp4 = compare.side_by_side(out, res["start"], res["fps"], os.path.join(out, "maya_vs_ritmo.mp4"))
    ious = compare.silhouette_frames(out, res["start"], res["end"])
    if ious:
        worst = min(ious, key=lambda x: x[1])
        print("silhouette overlap (IoU): mean %.4f, worst %.4f at frame %d" %
              (sum(x[1] for x in ious) / len(ious), worst[1], worst[0]))
    print("VIDEO", mp4)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
