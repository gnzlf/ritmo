"""Maya-like look, customisable like Maya's Color Settings (Windows > Settings/Preferences > Color Settings).

Every colour of the interface, the 3D views, the time slider and the channel box has a key here. The default
palette is Autodesk Maya's (greys, fields, selection blue); presets and the user's own changes are kept in
QSettings and applied live: `apply()` rebuilds the style sheet, restyles open widgets and tells the viewports,
the time slider and the channel box to repaint (`notifier.changed`).

Module attributes (BG, SEL, KEYED_ON, STYLE...) are kept for older code; they follow the current palette.
"""
import json
import os

from PySide6 import QtCore, QtGui, QtWidgets
from .. import crashlog

ORG, APP = "toolanim", "toolanim"

# key -> (label, default). Grouped like Maya's Color Settings window.
GROUPS = [
    ("Interface", [
        ("ui_bg", "Background", "#444444"),
        ("ui_dark", "Menus / Docks", "#373737"),
        ("ui_header", "Panel Titles", "#3d3d3d"),
        ("ui_field", "Fields / Lists", "#2b2b2b"),
        ("ui_alt", "Alternate Rows", "#303030"),
        ("ui_button", "Buttons", "#5d5d5d"),
        ("ui_hover", "Button Hover", "#6a6a6a"),
        ("ui_border", "Borders", "#2a2a2a"),
        ("ui_line", "Separators", "#555555"),
        ("ui_text", "Text", "#c8c8c8"),
        ("ui_text_dim", "Text (dim)", "#9a9a9a"),
        ("ui_highlight", "Highlight / Selection", "#5285a6"),
        ("ui_highlight_text", "Highlight Text", "#ffffff"),
        ("ui_shelf", "Shelf Buttons", "#4f4f4f"),
        ("ui_autokey", "Auto Key On", "#b03030"),
    ]),
    ("3D Views", [
        ("vp_grad_top", "Background Gradient Top", "#707882"),
        ("vp_grad_bottom", "Background Gradient Bottom", "#333638"),
        ("vp_bg", "Background (solid)", "#454545"),
        ("vp_grid", "Grid Lines", "#949494"),
        ("vp_grid_major", "Grid Divisions", "#808080"),
        ("vp_grid_axes", "Grid Axes", "#0d0d0d"),
        ("vp_sel", "Active (selected) Controls", "#42ffa3"),
        ("vp_lead", "Lead Selection", "#ffffff"),
    ]),
    ("Animation", [
        ("tl_bg", "Time Slider Background", "#444444"),
        ("tl_range", "Playback Range", "#525252"),
        ("tl_ticks", "Time Slider Ticks", "#1e1e1e"),
        ("tl_key", "Key Ticks", "#cc2828"),
        ("tl_key_cur", "Key on Current Frame", "#ff7878"),
        ("tl_key_green", "Green Keys (Maya breakdown)", "#3fae4a"),
        ("tl_key_yellow", "Yellow Keys (Maya special)", "#e0bd1e"),
        ("tl_cursor", "Current Time", "#c8c8c8"),
        ("tl_range_sel", "Selected Range", "#be3232"),
        ("ge_bg", "Graph Editor Background", "#393939"),
        ("cb_text", "Channel Box: Values", "#dcdcdc"),
        ("cb_keyed_on", "Channel Box: Key Here", "#dd727a"),
        ("cb_keyed", "Channel Box: Animated", "#b04c56"),
        ("cb_changed", "Channel Box: Changed", "#e8b755"),
        ("cb_locked", "Channel Box: Locked", "#5c6874"),
    ]),
]
DEFAULTS = {k: d for _, rows in GROUPS for k, _, d in rows}
LABELS = {k: l for _, rows in GROUPS for k, l, _ in rows}

# settings that are not colours (Maya: Display > Use gradient, Interface > font size)
OPTION_DEFAULTS = {"vp_use_gradient": True, "ui_font_size": 12}

PRESETS = {
    "Maya Default": {},
    "Maya Dark": {
        "ui_bg": "#333333", "ui_dark": "#2a2a2a", "ui_header": "#2e2e2e", "ui_field": "#1f1f1f", "ui_alt": "#252525",
        "ui_button": "#4a4a4a", "ui_hover": "#575757", "ui_border": "#1a1a1a", "ui_line": "#444444", "ui_shelf": "#3d3d3d",
        "vp_grad_top": "#4f555c", "vp_grad_bottom": "#1c1d1f", "vp_bg": "#2e2e2e",
        "vp_grid": "#6e6e6e", "vp_grid_major": "#5e5e5e",
        "tl_bg": "#333333", "tl_range": "#3f3f3f", "ge_bg": "#2b2b2b",
    },
    "Maya Light": {
        "ui_bg": "#c4c4c4", "ui_dark": "#b4b4b4", "ui_header": "#aeaeae", "ui_field": "#e6e6e6", "ui_alt": "#dcdcdc",
        "ui_button": "#a6a6a6", "ui_hover": "#b8b8b8", "ui_border": "#8a8a8a", "ui_line": "#9a9a9a", "ui_text": "#1e1e1e",
        "ui_text_dim": "#4a4a4a", "ui_highlight": "#4f8fc0", "ui_shelf": "#b0b0b0",
        "vp_grad_top": "#a9b3bf", "vp_grad_bottom": "#6b7178", "vp_bg": "#a0a0a0",
        "vp_grid": "#5e5e5e", "vp_grid_major": "#4e4e4e", "vp_sel": "#00b35c", "vp_lead": "#ffffff",
        "tl_bg": "#b8b8b8", "tl_range": "#cdcdcd", "tl_ticks": "#2a2a2a", "tl_cursor": "#3a3a3a", "cb_text": "#1e1e1e",
    },
    "Maya Classic": {            # the old solid light-grey viewport (Maya before the gradient)
        "vp_bg": "#a0a0a0", "vp_grid": "#5a5a5a", "vp_grid_major": "#4a4a4a",
        "vp_sel": "#43ffa3", "vp_lead": "#ffffff",
    },
    "High Contrast": {
        "ui_bg": "#262626", "ui_dark": "#1a1a1a", "ui_header": "#202020", "ui_field": "#000000", "ui_alt": "#111111",
        "ui_button": "#3c3c3c", "ui_hover": "#505050", "ui_border": "#707070", "ui_line": "#909090", "ui_text": "#ffffff",
        "ui_text_dim": "#d0d0d0", "ui_highlight": "#e08a1e", "ui_shelf": "#333333",
        "vp_grad_top": "#3a3a3a", "vp_grad_bottom": "#000000", "vp_bg": "#000000",
        "vp_grid": "#8a8a8a", "vp_grid_major": "#b0b0b0", "vp_grid_axes": "#ffffff", "vp_sel": "#00ff66",
        "tl_bg": "#1a1a1a", "tl_range": "#333333", "ge_bg": "#000000", "cb_text": "#ffffff", "tl_ticks": "#e0e0e0", "tl_key": "#ff3030", "tl_cursor": "#ffffff",
    },
}
PRESET_OPTIONS = {"Maya Classic": {"vp_use_gradient": False}}

STYLE = ""            # filled by _update_module() with the current palette
_cur = dict(DEFAULTS)
_opt = dict(OPTION_DEFAULTS)
_preset = "Maya Default"


class _Notifier(QtCore.QObject):
    changed = QtCore.Signal()


notifier = _Notifier()


# ------------------------------------------------------------------ access
def get(key):
    return _cur.get(key, DEFAULTS.get(key, "#ff00ff"))


def rgb(key):
    c = QtGui.QColor(get(key))
    return (c.red(), c.green(), c.blue())


def rgbf(key):
    r, g, b = rgb(key)
    return (r / 255.0, g / 255.0, b / 255.0)


def qcolor(key, alpha=None):
    c = QtGui.QColor(get(key))
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def option(key):
    return _opt.get(key, OPTION_DEFAULTS.get(key))


def preset_name():
    return _preset


def colors():
    return dict(_cur)


def is_light():
    return QtGui.QColor(get("ui_bg")).lightness() > 128


# ------------------------------------------------------------------ changing
def set_color(key, value, save=True):
    global _preset
    if key not in DEFAULTS:
        raise KeyError(key)
    _cur[key] = QtGui.QColor(value).name()
    _preset = "Custom" if _cur != _preset_colors(_preset) else _preset
    _changed(save)


def set_option(key, value, save=True):
    if key not in OPTION_DEFAULTS:
        raise KeyError(key)
    _opt[key] = type(OPTION_DEFAULTS[key])(value)
    _changed(save)


def reset_color(key, save=True):
    set_color(key, _preset_colors(_preset if _preset in PRESETS else "Maya Default")[key], save)


def _preset_colors(name):
    d = dict(DEFAULTS)
    d.update(PRESETS.get(name, {}))
    return d


def apply_preset(name, save=True):
    global _preset
    if name not in PRESETS:
        raise KeyError(name)
    _cur.clear(); _cur.update(_preset_colors(name))
    _opt.clear(); _opt.update(OPTION_DEFAULTS); _opt.update(PRESET_OPTIONS.get(name, {}))
    _preset = name
    _changed(save)


def to_dict():
    return {"preset": _preset, "colors": dict(_cur), "options": dict(_opt)}


def from_dict(d, save=True):
    global _preset
    _cur.clear(); _cur.update(DEFAULTS)
    _cur.update({k: QtGui.QColor(v).name() for k, v in d.get("colors", {}).items() if k in DEFAULTS})
    _opt.clear(); _opt.update(OPTION_DEFAULTS)
    _opt.update({k: type(OPTION_DEFAULTS[k])(v) for k, v in d.get("options", {}).items() if k in OPTION_DEFAULTS})
    _preset = d.get("preset", "Custom")
    _changed(save)


def export_file(path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(to_dict(), f, indent=2)


def import_file(path):
    with open(path, "r", encoding="utf-8") as f:
        from_dict(json.load(f))


# ------------------------------------------------------------------ persistence
def load():
    """Read the saved palette (QSettings works before the QApplication exists)."""
    st = QtCore.QSettings(ORG, APP)
    raw = st.value("theme/json", "")
    if raw:
        try:
            from_dict(json.loads(raw), save=False)
            return
        except Exception:
            crashlog.warn("saved colors not read")
    _update_module()


def save():
    QtCore.QSettings(ORG, APP).setValue("theme/json", json.dumps(to_dict()))


# ------------------------------------------------------------------ style sheet
_STYLE = """
QWidget { background: %(ui_bg)s; color: %(ui_text)s; font-family: "Segoe UI", "Arial"; font-size: %(font)dpx; }
QMainWindow::separator { background: %(ui_dark)s; width: 5px; height: 5px; }
QMainWindow::separator:hover { background: %(ui_highlight)s; }
QMenuBar { background: %(ui_bg)s; border-bottom: 1px solid %(ui_border)s; }
QMenuBar::item { padding: 3px 8px; background: transparent; }
QMenuBar::item:selected { background: %(ui_highlight)s; color: %(ui_highlight_text)s; }
QMenu { background: %(ui_dark)s; border: 1px solid %(ui_border)s; padding: 2px; }
QMenu::item { padding: 3px 24px 3px 20px; }
QMenu::item:selected { background: %(ui_highlight)s; color: %(ui_highlight_text)s; }
QMenu::item:disabled { color: %(ui_text_dim)s; }
QMenu::separator { height: 1px; background: %(ui_line)s; margin: 3px 6px; }
QToolBar { background: %(ui_bg)s; border: none; spacing: 3px; padding: 2px; }
QToolButton { padding: 3px 7px; border: 1px solid transparent; border-radius: 2px; background: transparent; }
QToolButton:hover { border: 1px solid %(ui_hover)s; }
QToolButton:checked { background: %(ui_highlight)s; color: %(ui_highlight_text)s; }
QPushButton { background: %(ui_button)s; border: 1px solid %(ui_border)s; padding: 3px 9px; border-radius: 2px; }
QPushButton:hover { background: %(ui_hover)s; }
QPushButton:pressed, QPushButton:checked { background: %(ui_highlight)s; color: %(ui_highlight_text)s; }
QPushButton:disabled { color: %(ui_text_dim)s; }
QTableWidget, QTreeWidget, QListWidget, QTreeView, QListView, QTableView {
    background: %(ui_field)s; alternate-background-color: %(ui_alt)s; border: 1px solid %(ui_border)s;
    selection-background-color: %(ui_highlight)s; selection-color: %(ui_highlight_text)s; outline: none; }
QHeaderView::section { background: %(ui_bg)s; color: %(ui_text)s; border: none; border-right: 1px solid %(ui_border)s; padding: 3px; }
QDockWidget { color: %(ui_text)s; }
QDockWidget::title { background: %(ui_header)s; padding: 3px 6px; text-align: left; border-top: 1px solid %(ui_line)s;
    border-bottom: 1px solid %(ui_border)s; }
QDockWidget::close-button, QDockWidget::float-button { border: none; background: transparent; padding: 0px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background: %(ui_hover)s; }
QMainWindow > QTabBar::tab { background: %(ui_dark)s; color: %(ui_text_dim)s; padding: 4px 12px; border: 1px solid %(ui_border)s;
    border-bottom: none; margin-right: 1px; }
QMainWindow > QTabBar::tab:selected { background: %(ui_bg)s; color: %(ui_text)s; border-top: 2px solid %(ui_highlight)s; }
QToolBar::handle { image: none; background: %(ui_line)s; width: 4px; margin: 3px 2px; }
QToolBar { border-bottom: 1px solid %(ui_border)s; }
QTabWidget#shelfTabs QTabBar::tab { padding: 2px 10px; font-size: %(font_small)dpx; }
QToolButton#shelfButton { background: %(ui_shelf)s; border: 1px solid #333; border-radius: 3px; padding: 3px 6px;
    font-weight: 600; color: #e6e6e6; min-height: 26px; }
QToolButton#shelfButton:hover { background: #5d6d7a; }
QToolButton#shelfButton:pressed { background: %(ui_highlight)s; }
QToolButton#autoKeyButton { border: 1px solid #333; border-radius: 2px; padding: 2px 8px; background: #555; }
QToolButton#autoKeyButton:checked { background: %(ui_autokey)s; color: white; }
QLabel#cmdLabel { color: #bbb; font-weight: 600; }
QToolButton#aeSection { background: %(ui_button)s; border: none; border-radius: 0; padding: 3px 4px; font-weight: 600;
    text-align: left; color: #e0e0e0; }
QToolButton#aeSection:checked { background: %(ui_button)s; color: #e0e0e0; }
QToolButton#playButton { padding: 2px 2px; font-size: %(font_big)dpx; }
QTabBar::tab { background: %(ui_dark)s; color: %(ui_text_dim)s; padding: 4px 10px; border: 1px solid %(ui_border)s; border-bottom: none; }
QTabBar::tab:selected { background: %(ui_bg)s; color: %(ui_text)s; }
QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox { background: %(ui_field)s; border: 1px solid %(ui_border)s; padding: 2px 4px;
    selection-background-color: %(ui_highlight)s; border-radius: 1px; }
QAbstractSpinBox#noArrows::up-button, QAbstractSpinBox#noArrows::down-button { width: 0px; border: none; }
QComboBox QAbstractItemView { background: %(ui_dark)s; selection-background-color: %(ui_highlight)s; }
QCheckBox::indicator, QRadioButton::indicator { width: 13px; height: 13px; }
QSlider::groove:horizontal { height: 4px; background: %(ui_field)s; border-radius: 2px; }
QSlider::handle:horizontal { background: #bdbdbd; width: 10px; margin: -5px 0; border-radius: 2px; }
QScrollBar:vertical { background: %(ui_dark)s; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(ui_button)s; min-height: 20px; border-radius: 3px; margin: 2px; }
QScrollBar:horizontal { background: %(ui_dark)s; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: %(ui_button)s; min-width: 20px; border-radius: 3px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QStatusBar { background: %(ui_bg)s; color: %(ui_text_dim)s; border-top: 1px solid %(ui_border)s; }
QToolTip { background: #ffffdc; color: black; border: 1px solid #777; }
QSplitter::handle { background: %(ui_border)s; }
"""


def build_style():
    d = dict(_cur)
    fs = int(option("ui_font_size"))
    d.update(font=fs, font_small=max(8, fs - 1), font_big=fs + 1)
    return sub(_STYLE % d)        # literal Maya greys above follow the palette once it changes


# Hard-coded Maya greys in the panels' own style sheets (view panel bar, graph editor, layer editor...) and the
# palette key that replaces each of them, so those widgets follow the palette too.
_HEX_MAP = {
    "#444444": "ui_bg", "#444": "ui_bg", "#373737": "ui_dark", "#3d3d3d": "ui_header", "#3c3c3c": "ui_header",
    "#3a3a3a": "ui_dark", "#2b2b2b": "ui_field", "#2a2a2a": "ui_border", "#222": "ui_border", "#333": "ui_border",
    "#5285a6": "ui_highlight", "#5d5d5d": "ui_button", "#6a6a6a": "ui_hover", "#777": "ui_hover",
    "#d0d0d0": "ui_text", "#dddddd": "ui_text", "#e0e0e0": "ui_text", "#c8c8c8": "ui_text", "#f0f0f0": "ui_text",
    "#bbbbbb": "ui_text_dim", "#bbb": "ui_text_dim", "#b03030": "ui_autokey",
    "#dcdcdc": "ui_text", "#ddd": "ui_text", "#eee": "ui_text", "#9a9a9a": "ui_text_dim", "#ccc": "ui_text_dim",
    "#888": "ui_text_dim", "#4b4b4b": "ui_button", "#313131": "ui_alt", "#555": "ui_line",
    "#e6e6e6": "ui_text", "#bdbdbd": "ui_text", "#5d6d7a": "ui_hover",
}
_HEX_RE = None


def sub(css):
    """A panel's own Maya-default style sheet with the current palette's colours."""
    global _HEX_RE
    if _HEX_RE is None:
        import re
        keys = sorted(_HEX_MAP, key=len, reverse=True)
        _HEX_RE = re.compile("(" + "|".join(re.escape(k) for k in keys) + r")(?![0-9a-fA-F])", re.I)
    def rep(m):
        k = _HEX_MAP[m.group(1).lower()]
        return m.group(1) if get(k) == DEFAULTS[k] else get(k)     # Maya default palette: untouched
    return _HEX_RE.sub(rep, css)


def restyle_widgets(app=None):
    """Re-colour the widgets that carry their own style sheet (they keep the original in a property)."""
    app = app or QtWidgets.QApplication.instance()
    if app is None:
        return
    for w in app.allWidgets():
        try:
            css = w.styleSheet()
        except RuntimeError:
            continue
        if not css:
            continue
        src = w.property("_themeSrc")
        if src is None or (css != w.property("_themeOut")):
            src = css                       # new or replaced by the widget itself
            w.setProperty("_themeSrc", src)
        out = sub(src)
        if out != css:
            w.setStyleSheet(out)
        w.setProperty("_themeOut", out)


def palette():
    p = QtGui.QPalette()
    p.setColor(QtGui.QPalette.Window, qcolor("ui_bg"))
    p.setColor(QtGui.QPalette.WindowText, qcolor("ui_text"))
    p.setColor(QtGui.QPalette.Base, qcolor("ui_field"))
    p.setColor(QtGui.QPalette.AlternateBase, qcolor("ui_alt"))
    p.setColor(QtGui.QPalette.Text, qcolor("ui_text"))
    p.setColor(QtGui.QPalette.Button, qcolor("ui_button"))
    p.setColor(QtGui.QPalette.ButtonText, qcolor("ui_text"))
    p.setColor(QtGui.QPalette.Highlight, qcolor("ui_highlight"))
    p.setColor(QtGui.QPalette.HighlightedText, qcolor("ui_highlight_text"))
    p.setColor(QtGui.QPalette.PlaceholderText, qcolor("ui_text_dim"))
    for role in (QtGui.QPalette.Text, QtGui.QPalette.ButtonText, QtGui.QPalette.WindowText):
        p.setColor(QtGui.QPalette.Disabled, role, qcolor("ui_text_dim"))
    return p


def apply(app=None):
    """Push the current palette to the running application."""
    app = app or QtWidgets.QApplication.instance()
    if app is not None:
        app.setPalette(palette())
        app.setStyleSheet(STYLE)
        restyle_widgets(app)


# ------------------------------------------------------------------ legacy module attributes
def _update_module():
    g = globals()
    g.update(BG=get("ui_bg"), BG_DARK=get("ui_dark"), FIELD=get("ui_field"), TEXT=get("ui_text"),
             TEXT_DIM=get("ui_text_dim"), SEL=get("ui_highlight"), BUTTON=get("ui_button"), BORDER=get("ui_border"),
             KEYED_ON=rgb("cb_keyed_on"), KEYED=rgb("cb_keyed"), CHANGED=rgb("cb_changed"), LOCKED=rgb("cb_locked"),
             STYLE=build_style())


def _changed(save_now):
    _update_module()
    if save_now:
        save()
        apply()
        notifier.changed.emit()


_update_module()
if os.environ.get("RITMO_DEFAULT_THEME") != "1":     # tests: always Maya's default palette
    try:
        load()
    except Exception:      # a broken settings file never stops the app from starting
        _update_module()
