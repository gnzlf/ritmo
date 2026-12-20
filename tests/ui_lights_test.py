"""python tests/ui_lights_test.py rig.rrig.json : lights (Create > Lights), Use All Lights shading, intensity /
colour / direction, spot cone, shadows, undo, save / load and export for Maya."""
import os, sys, tempfile, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def mean_rgb(vp):
    vp.makeCurrent(); vp.paintGL()
    img = vp.grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
    a = a.reshape(img.height(), img.width(), 3).astype(float)
    h, w_ = a.shape[:2]
    bg = a[2, 2]                                     # the character only: the size of the pane does not matter
    a = a[h // 4: 3 * h // 4, w_ // 3: 2 * w_ // 3].reshape(-1, 3)
    on = np.abs(a - bg).sum(1) > 8
    return a[on].mean(0) if on.any() else bg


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
    vp.show_curves = False; vp.bg_gradient = False; vp.show_grid = False
    w.set_selection([]); w.frame_all(); app.processEvents()
    base = mean_rgb(vp)
    name = w.create_light("directional")
    lr = s.light_rig(); li = s.rigs.index(lr)
    check("light created and selected (lights rig)", w.selection == [(li, name)] and vp.use_all_lights)
    tops = [w.outliner.tree.topLevelItem(i).text(0) for i in range(w.outliner.tree.topLevelItemCount())]
    check("outliner lists the light at the top (Maya)", name in tops and "lights" not in tops, str(tops))
    w.set_selection([]); app.processEvents()
    lit1 = mean_rgb(vp)
    s.set_value(li, name + ".intensity", 0.0); app.processEvents()
    dark = mean_rgb(vp)
    check("intensity 0 darkens the character", dark.sum() < lit1.sum() - 20, "%.0f -> %.0f" % (lit1.sum(), dark.sum()))
    s.set_value(li, name + ".intensity", 1.0); s.set_value(li, name + ".colorG", 0.0); s.set_value(li, name + ".colorB", 0.0)
    red = mean_rgb(vp)
    check("a red light keeps red, loses green / blue", abs(red[0] - lit1[0]) < 4 and red[1] < lit1[1] - 6 and red[2] < lit1[2] - 6,
          "%s vs %s" % (np.round(red), np.round(lit1)))
    s.set_value(li, name + ".colorG", 1.0); s.set_value(li, name + ".colorB", 1.0)
    s.set_value(li, name + ".rotateX", np.radians(135.0)); app.processEvents()      # light from below / behind
    turned = mean_rgb(vp)
    check("rotating the light changes the shading", np.abs(turned - lit1).sum() > 15, "%s vs %s" % (np.round(turned), np.round(lit1)))
    s.pending.clear(); s.invalidate()
    w.set_use_all_lights(False)
    back = mean_rgb(vp)
    check("Use Default Lighting goes back", np.abs(back - base).max() < 3, "%s vs %s" % (np.round(back), np.round(base)))
    w.set_use_all_lights(True)
    # shadows from the light
    vp.shadows = True; vp.floor = True
    sh = mean_rgb(vp)
    check("shadows on with scene lights draw", sh.sum() > 10)
    vp.shadows = False; vp.floor = False
    sp = w.create_light("spot")
    check("spot light has cone / penumbra", (sp + ".coneAngle") in s.light_rig().rig.channels)
    w.undo(); app.processEvents()
    check("undo removes the spot", [L["name"] for L in s.lights] == [name])
    p = os.path.join(tempfile.mkdtemp(), "lights.toolanim")
    s.frame = 1; li = s.rigs.index(s.light_rig())
    s.set_value(li, name + ".intensity", 0.5); s.set_key(li, [name + ".intensity"]); s.pending.clear()
    s.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    check("lights saved and loaded", [L["name"] for L in s2.lights] == [name] and
          abs(s2.light_rig().channel_value(name + ".intensity", 1) - 0.5) < 1e-9)
    ex = s.export_lights()[0]
    check("exported for Maya (keys, degrees)", ex["type"] == "directional" and "intensity" in ex["curves"]
          and abs(ex["static"]["rotateX"] - 135.0) < 1e-6, str(ex["static"].get("rotateX")))
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "lights.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
