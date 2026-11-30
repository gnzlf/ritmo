"""python tests/ui_collab_test.py rig.rrig.json : Collaboration panel - join the master, another animator
publishes (simulated in another scene), the panel sees it, Update brings it, claims lock the character,
conflicts dialog path, publish, merge by the owner."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.core.scene import Scene
from ritmo.core.collab import Collab
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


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
    d = tempfile.mkdtemp()
    master = os.path.join(d, "shot.toolanim")
    m = Scene(); m.add_rig(sys.argv[1], "hero"); m.add_rig(sys.argv[1], "prop"); m.save(master)
    w.open_scene(master); app.processEvents()
    cp = w.collab_panel
    cp.user.setText("ana")
    w.toggle_dock("Collaboration", True)
    cp.join()
    check("joined the master as owner", cp.collab is not None and cp.collab.is_owner() and cp.merge_b.isEnabled())
    # beto works in his own copy of the master
    sb = Scene(); sb.load(master)
    cb = Collab(sb, master, "beto"); cb.join()
    ctrl = next(n.name for n in sb.rigs[0].rig.controls if any(k == n.name + ".rotateZ" for k in sb.rigs[0].rig.channels))
    cid = ctrl + ".rotateZ"
    for f, v in ((1, 0.0), (12, 0.6)):
        sb.frame = f; sb.set_value(1, cid, v); sb.set_key(1, [cid]); sb.pending.clear()
    cb.claim("prop"); cb.publish()
    cp.poll(); app.processEvents()
    check("the panel sees beto's publish", "updates waiting" in cp.info.text() and "1 new" in cp.upd_b.text(), cp.upd_b.text())
    check("prop claimed by beto: locked here", w.scene.rigs[1].layer_locked and w.scene.rigs[1].collab_locked)
    vp = w.viewport
    vp.frame_selection(); vp.repaint(); app.processEvents()
    hit = None
    for ri, n in vp.pick_targets:
        if ri == 1:
            m4 = w.scene.snapshot(w.scene.frame)[1]["ctrl"].get(n.name)
            if m4 is not None:
                sp, ok = vp.project(m4[3:4, :3])
                h = vp.pick_curve(QtCore.QPointF(sp[0, 0], sp[0, 1]))
                if h is not None:
                    hit = h; break
    check("a locked character cannot be picked", hit is None or hit[0] != 1, str(hit))
    cp.update_scene(); app.processEvents()
    check("Update brings beto's animation", abs(w.scene.rigs[1].channel_value(cid, 12) - 0.6) < 1e-9)
    # ana animates hero and publishes; merge into master
    for f, v in ((1, 0.0), (20, -0.4)):
        w.scene.frame = f; w.scene.set_value(0, cid, v); w.scene.set_key(0, [cid]); w.scene.pending.clear()
    cp.publish()
    check("ana's delta written", "ana" in cp.collab.deltas())
    cp.merge(); app.processEvents()
    M = Scene(); M.load(master)
    check("Merge into master: both animators' work in the master v2",
          cp.collab.version == 2 and abs(M.rigs[0].channel_value(cid, 20) + 0.4) < 1e-9 and abs(M.rigs[1].channel_value(cid, 12) - 0.6) < 1e-9)
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "collab.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
