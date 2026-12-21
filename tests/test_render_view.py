"""Render View (Cycles): framing against the viewport, live updates, textures, sequence. Needs Blender.
usage: test_render_view.py <rig.rrig.json> <out dir> [set.abc]"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_NO_DIALOGS="1", RITMO_DEFAULT_THEME="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
fmt.setDepthBufferSize(24); QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
out = sys.argv[2]; os.makedirs(out, exist_ok=True)
w.load_rig(sys.argv[1]); w.frame_all(); app.processEvents()
w.viewport.cam.dist *= .55
s, vp, bad = w.scene, w.viewport, []


def check(n, ok, info=""):
    print("%-52s %s %s" % (n, "OK" if ok else "FAIL", info), flush=True)
    if not ok:
        bad.append(n)


def wait(cond, t=60):
    t0 = time.time()
    while not cond() and time.time() - t0 < t:
        app.processEvents(); time.sleep(.005)
    return cond()


r = w.open_render_view()
for c, i in ((r.mode, 0), (r.smooth, 1), (r.quality, 1), (r.size, 1)):
    c.setCurrentIndex(i)
log = []
t0 = time.time()
check("Cycles starts", wait(lambda: r.is_ready), r.device + " %.1f s" % (time.time() - t0))
r.client.image.connect(lambda m: log.append((m["tag"], m["samples"], round(m["time"], 2), round(m["sync"], 2), m["last"])))
settled = lambda: bool(log) and log[-1][0] == r.tag and log[-1][4] and not r.waiting
check("first picture", wait(settled), "%s  %d meshes  %d polygons" % (log, len(r.feed.sent), sum(x["topo"]["counts"][1][0] for x in r.feed.sent.values())))
r.pic.img.save(out + "/clay.png")


def gray(img):
    img = img.convertToFormat(QtGui.QImage.Format_Grayscale8)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()].astype(float)


# same framing as the viewport: project every vertex with the playblast's matrix, the silhouettes must agree
vp.cam.playblast = True
W, H = r.pic.img.width(), r.pic.img.height()
VP = vp.cam.view() @ vp.cam.proj(W / H); vp.cam.playblast = False
lo, hi = [], []
for (k, g), v in zip(enumerate(vp.mesh_gpu), vp._mesh_visibility()):
    if v and not g.get("static"):
        P = vp.snaps[g["ri"]]["mesh"][g["mi"]]; h = np.c_[P, np.ones(len(P))] @ VP; q = h[:, :2] / h[:, 3:4]
        lo.append(q.min(0)); hi.append(q.max(0))
lo, hi = np.min(lo, 0), np.max(hi, 0)
exp = np.array([(lo[0] + 1) / 2 * W, (1 - hi[1]) / 2 * H, (hi[0] + 1) / 2 * W, (1 - lo[1]) / 2 * H])
G = gray(r.pic.img); bgc = np.median(G[:8]); M = abs(G - bgc) > 4
xs, ys = np.where(M.sum(0) > 1)[0], np.where(M.sum(1) > 1)[0]
got = np.array([xs[0], ys[0], xs[-1] + 1, ys[-1] + 1])
check("framing like the viewport", np.abs(got - exp).max() < 4, "px %s vs %s" % (got, exp.round(1)))

# live: drag a control
A = next(n.name for n in s.rigs[0].rig.controls if "%s.translateY" % n.name in s.rigs[0].rig.channels)
c = [n.name for n in s.rigs[0].rig.controls if "head" in n.name.lower() and "%s.rotateY" % n.name in s.rigs[0].rig.channels]
A = c[0] if c else A
w.set_selection([(0, A)]); n0 = r.tag; t = time.time(); dl = []
while time.time() - t < 4:
    s.set_value(0, A + ".rotateY", (time.time() - t) * .2); w.pose_changed(False); app.processEvents()
    if r.tag != n0: n0 = r.tag; dl.append(getattr(r, "delay", 0))
check("live while a control moves", len(dl) > 4, "%.1f pictures/s, change to picture %.2f s" % (len(dl) / 4, np.mean(dl[2:]) if len(dl) > 2 else -1))
w.pose_changed(True); wait(settled); n = len(log); wait(lambda: False, .6); check("quiet when nothing changes", len(log) == n)
r.mode.setCurrentIndex(1); wait(lambda: r.waiting, 2); wait(settled); r.pic.img.save(out + "/objects.png")
r.mode.setCurrentIndex(2); wait(lambda: r.waiting, 2); wait(settled); r.pic.img.save(out + "/textured.png"); print("textured", log[-3:])
if len(sys.argv) > 3:
    w.reference_set(sys.argv[3]); app.processEvents(); w.create_model("cube"); r.mode.setCurrentIndex(0); r.flip.setChecked(True)
    wait(lambda: r.waiting, 3); wait(settled); r.pic.img.save(out + "/set.png"); print("with set", log[-3:])
    check("environment and model in", {"set", "model", "rig"} <= {k[0] for k in r.feed.sent})
fr = s.frame; r.render_sequence(out + "/seq", 1, 5, 8); wait(lambda: r.seq is None)
check("sequence to MP4", bool(r.result) and os.path.getsize(r.result) > 1000 and s.frame == fr and len(os.listdir(out + "/seq")) == 1, r.status.text())
r.grab().save(out + "/window.png")
p = r.client.proc; r.close(); wait(lambda: p.poll() is not None, 6)
check("closing the window ends Cycles", p.poll() is not None)
print("ALL OK" if not bad else bad); os._exit(bool(bad))
