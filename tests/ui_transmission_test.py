"""python tests/ui_transmission_test.py rig.rrig.json : see-through materials in the viewport, as in Maya.
Transmission, opacity and transparency give the material an alpha, and the viewport draws it blended over what is
behind it."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
os.environ["RITMO_DEFAULT_THEME"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def pe(n=5):
    for _ in range(n):
        QtWidgets.QApplication.processEvents()


def grab():
    vp = w.viewport; vp.update(); pe(5)
    img = vp.grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 3].reshape(img.height(), img.width(), 3).astype(int)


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
    from ritmo.core import materials as mt
    for typ, attrs, want in (("aiStandardSurface", {"transmission": 1.0}, 0.15), ("standardSurface", {"transmission": 0.5}, 0.575),
                             ("standardSurface", {}, 1.0), ("blinn", {"transparency": [0.5] * 3}, 0.5),
                             ("lambert", {"transparency": [0.25] * 3}, 0.75)):
        m = mt.new(w.scene, typ, None, attrs)
        a = mt.look(w.scene, m)["alpha"]
        check("alpha of %s %s" % (typ, attrs), abs(a - want) < 1e-6, "%.3f" % a)
    for m in list(w.scene.materials):
        mt.delete(w.scene, m["name"])

    w.load_rig(sys.argv[1]); pe(10)
    s = w.scene; inst = s.rigs[0]
    empty = grab()
    m = mt.new(s, "aiStandardSurface", "glass", {"baseColor": [0.9, 0.2, 0.2], "transmission": 0.0})
    for me in inst.rig.meshes:
        mt.assign(s, ["rig", inst.namespace, me.get("name")], m["name"])
    solid = grab()
    m["attrs"]["transmission"] = 1.0; mt.bump(s)
    glass = grab()
    mask = (solid[..., 0] - solid[..., 1]) > 25           # where the red surface is
    check("the surface is in view", mask.sum() > 500, str(mask.sum()))
    if mask.sum():
        red = lambda a: float((a[mask][:, 0] - a[mask][:, 1]).mean())
        check("transmission shows what is behind", red(glass) < 0.5 * red(solid), "%.1f < %.1f" % (red(glass), red(solid)))
        check("and still a trace of the surface", red(glass) > red(empty) + 2, "%.1f > %.1f" % (red(glass), red(empty)))


QtCore.QTimer.singleShot(300, run)
app.exec()
