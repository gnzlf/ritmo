"""python tests/ui_color_settings_test.py rig.rrig.json [outdir] : Maya's Color Settings window - presets, a colour
changed live in the interface / viewport / time slider / channel box, gradient on/off, font size, export / import,
saved between sessions. The user's own saved palette is put back at the end."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_THEME"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw, theme
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
OUT = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
_saved = QtCore.QSettings(theme.ORG, theme.APP).value("theme/json", "")     # the user's palette, restored at the end
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def vp_pixel(x_frac, y_frac):
    vp = w.viewport
    vp.makeCurrent(); vp.paintGL()
    q = vp.grabFramebuffer()
    return QtGui.QColor(q.pixel(int(q.width() * x_frac), int(q.height() * y_frac)))


def close(c, hexv, tol=6):
    e = QtGui.QColor(hexv)
    return max(abs(c.red() - e.red()), abs(c.green() - e.green()), abs(c.blue() - e.blue())) <= tol


def run():
    try:
        w.load_rig(sys.argv[1]); app.processEvents()
        vp = w.viewport
        vp.hide_overlay = True
        check("default palette is Maya's", theme.get("ui_bg") == "#444444" and theme.preset_name() == "Maya Default")
        check("menu: Windows > Settings/Preferences > Color Settings", w.color_settings_action.text() == "Color Settings…")
        w.color_settings_action.trigger(); app.processEvents()
        from ritmo.ui.color_settings import ColorSettings
        dlg = ColorSettings._instance
        check("Color Settings window opens", dlg is not None and dlg.isVisible())
        check("one row per colour, three tabs", len(dlg.rows) == len(theme.DEFAULTS) and dlg.tabs.count() == 3,
              "%d rows" % len(dlg.rows))
        w.grab().save(os.path.join(OUT, "colors_default.png"))
        dlg.grab().save(os.path.join(OUT, "color_settings_window.png"))

        # --- one colour, live everywhere
        theme.set_color("ui_highlight", "#c05020"); app.processEvents()
        check("style sheet uses the new highlight", "#c05020" in app.styleSheet())
        vpbar = [x for x in app.allWidgets() if "QMenuBar#vpMenu" in (x.property("_themeSrc") or x.styleSheet())]
        check("panel style sheets follow the palette", vpbar and all("#c05020" in x.styleSheet() for x in vpbar))
        check("palette is now Custom", theme.preset_name() == "Custom")

        # viewport background (gradient off -> solid colour)
        theme.set_option("vp_use_gradient", False); theme.set_color("vp_bg", "#203040"); app.processEvents()
        check("viewport solid background colour", close(vp_pixel(0.02, 0.5), "#203040"), vp_pixel(0.02, 0.5).name())
        theme.set_option("vp_use_gradient", True)
        theme.set_color("vp_grad_top", "#ff0000"); theme.set_color("vp_grad_bottom", "#0000ff"); app.processEvents()
        top, bot = vp_pixel(0.02, 0.01), vp_pixel(0.02, 0.99)
        check("viewport gradient follows the palette", top.red() > 200 and bot.blue() > 200, "%s %s" % (top.name(), bot.name()))

        # selected control colour
        theme.set_color("vp_sel", "#ff00ff"); app.processEvents()
        w.set_selection([(0, "L_foot_ctrl"), (0, "head_ctrl")]); vp_pixel(0.5, 0.5)
        cols = vp._cb_data[:, 3:6]
        check("selected controls use Active colour", bool(np.any(np.all(np.abs(cols - [1, 0, 1]) < 1e-3, axis=1))))

        # time slider
        theme.set_color("tl_bg", "#00ff00"); app.processEvents()
        img = w.timeline.grab().toImage()
        check("time slider background", close(QtGui.QColor(img.pixel(2, 2)), "#00ff00"), QtGui.QColor(img.pixel(2, 2)).name())

        # channel box colours come from the palette
        theme.set_color("cb_keyed", "#123456")
        check("channel box keyed colour", theme.KEYED == (0x12, 0x34, 0x56))

        # font size
        theme.set_option("ui_font_size", 14); app.processEvents()
        check("interface font size", "font-size: 14px" in app.styleSheet())

        # --- export / import / persistence
        path = os.path.join(OUT, "colors.json")
        theme.export_file(path)
        exported = json.load(open(path))
        theme.apply_preset("Maya Light"); app.processEvents()
        check("preset Maya Light applied", theme.get("ui_bg") == "#c4c4c4" and dlg.preset.currentText() == "Maya Light")
        check("rows follow the preset", dlg.rows[0].hex.text() == theme.get(dlg.rows[0].key))
        w.grab().save(os.path.join(OUT, "colors_maya_light.png"))
        theme.import_file(path); app.processEvents()
        check("import gives back the exported palette", theme.colors() == exported["colors"])
        stored = json.loads(QtCore.QSettings(theme.ORG, theme.APP).value("theme/json"))
        check("palette saved for the next session", stored["colors"]["ui_highlight"] == "#c05020")

        for name in ("Maya Dark", "High Contrast", "Maya Classic"):
            theme.apply_preset(name); app.processEvents()
            w.grab().save(os.path.join(OUT, "colors_%s.png" % name.lower().replace(" ", "_")))
        check("Maya Classic: solid viewport", not vp.bg_gradient and close(vp_pixel(0.02, 0.5), "#a0a0a0"))

        theme.reset_color("vp_bg")
        theme.apply_preset("Maya Default"); app.processEvents()
        check("back to Maya Default", theme.colors() == theme.DEFAULTS and app.styleSheet() == mw.STYLE)
        check("panel style sheets back to the originals",
              vpbar and all(x.styleSheet() == x.property("_themeSrc") for x in vpbar))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    st = QtCore.QSettings(theme.ORG, theme.APP)
    if _saved:
        st.setValue("theme/json", _saved)
    else:
        st.remove("theme/json")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
