"""Windows > Settings/Preferences > Preferences: every setting in one window, by category (Maya's Preferences).
Opened with the gear at the right end of the range slider. Changes apply as they are made."""
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt, DragSpin
from . import prefs, theme

SETTINGS = ("toolanim", "toolanim")


class Preferences(QtWidgets.QDialog):
    _instance = None

    @classmethod
    def show_for(cls, app, page=None):
        d = cls._instance
        if d is None or d.app is not app:
            d = cls._instance = cls(app)
        d.sync()
        if page:
            d.open_page(page)
        d.show(); d.raise_(); d.activateWindow()
        return d

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("Preferences")
        self.setObjectName("preferences")
        self.resize(820, 620)
        self._syncs = []
        self._busy = False
        self.list = QtWidgets.QListWidget()
        self.list.setFixedWidth(170)
        self.stack = QtWidgets.QStackedWidget()
        self.pages = {}
        h = QtWidgets.QHBoxLayout()
        h.addWidget(self.list); h.addWidget(self.stack, 1)
        v = QtWidgets.QVBoxLayout(self)
        v.addLayout(h, 1)
        b = QtWidgets.QHBoxLayout()
        r = QtWidgets.QPushButton("Restore Defaults"); r.setToolTip("Time slider, keys and geometry settings (colors have their own reset)")
        r.clicked.connect(lambda: (prefs.P.reset(), self.sync()))
        c = QtWidgets.QPushButton("Close"); c.clicked.connect(self.close)
        b.addWidget(r); b.addStretch(1); b.addWidget(c)
        v.addLayout(b)
        self.list.currentRowChanged.connect(self.stack.setCurrentIndex)
        for name, fn in (("Interface", self._interface), ("Colors", self._colors), ("Viewport", self._viewport),
                         ("Time Slider", self._time), ("Animation", self._animation), ("Evaluation", self._evaluation),
                         ("File References", self._references), ("Files", self._files), ("Hotkeys", self._hotkeys),
                         ("AnimKey and Updates", self._updates)):
            w = QtWidgets.QWidget()
            f = QtWidgets.QFormLayout(w)
            f.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            f.setContentsMargins(12, 12, 12, 12); f.setSpacing(8)
            page = fn(f)
            self.pages[name] = self.stack.count()
            self.stack.addWidget(page or w)
            self.list.addItem(name)
        prefs.changed.connect(lambda _k: self.sync())
        self.open_page("Time Slider")

    def open_page(self, name):
        self.list.setCurrentRow(self.pages[name])

    def sync(self):
        if self._busy:
            return
        self._busy = True
        try:
            for fn in self._syncs:
                fn()
        finally:
            self._busy = False

    # ---------------------------------------------------------------- widgets
    def _check(self, f, text, get, set_, tip=""):
        c = QtWidgets.QCheckBox(text); c.setToolTip(tip)
        self._syncs.append(lambda: c.setChecked(bool(get())))
        c.toggled.connect(lambda on: None if self._busy else set_(on))
        f.addRow("", c)
        return c

    def _pref(self, f, text, key, tip=""):
        return self._check(f, text, lambda: prefs.get(key), lambda on: prefs.set_(key, bool(on)), tip)

    def _spin(self, f, label, get, set_, lo, hi, suffix="", special=None, slider=False, double=False, tip=""):
        s = DragSpin() if double else DragInt()
        s.setRange(lo, hi); s.setSuffix(suffix); s.setToolTip(tip); s.setMinimumWidth(110)
        if special:
            s.setSpecialValueText(special)
        self._syncs.append(lambda: s.setValue(get()))
        s.valueChanged.connect(lambda v: None if self._busy else set_(v))
        row = QtWidgets.QHBoxLayout(); row.addWidget(s)
        if slider:
            sl = QtWidgets.QSlider(QtCore.Qt.Horizontal); sl.setRange(lo, hi)
            s.valueChanged.connect(sl.setValue); sl.valueChanged.connect(s.setValue)
            row.addWidget(sl, 1)
        else:
            row.addStretch(1)
        f.addRow(label, row)
        return s

    def _combo(self, f, label, items, get, set_, tip=""):
        """items: [(value, text)]"""
        c = QtWidgets.QComboBox(); c.addItems([t for _v, t in items]); c.setToolTip(tip)
        vals = [v for v, _t in items]
        self._syncs.append(lambda: c.setCurrentIndex(vals.index(get()) if get() in vals else 0))
        c.currentIndexChanged.connect(lambda i: None if self._busy else set_(vals[i]))
        f.addRow(label, c)
        return c

    def _button(self, f, label, text, fn):
        b = QtWidgets.QPushButton(text); b.clicked.connect(lambda _=False: fn())
        f.addRow(label, b)
        return b

    def _note(self, f, text):
        n = QtWidgets.QLabel(text); n.setWordWrap(True); n.setEnabled(False)
        f.addRow("", n)

    def _color(self, f, key):
        from .color_settings import _ColorRow
        r = _ColorRow(key, theme.LABELS[key])
        r.edited.connect(lambda k, v: theme.set_color(k, v))
        theme.notifier.changed.connect(r.sync)
        self._syncs.append(r.sync)
        f.addRow(r)

    # ---------------------------------------------------------------- pages
    def _interface(self, f):
        app = self.app
        from . import channelbox_menu as cbm
        self._spin(f, "Font size", lambda: int(theme.option("ui_font_size")), lambda v: theme.set_option("ui_font_size", v), 9, 18, " px")
        self._combo(f, "Menu set", [(t, t) for t in (app.menuset_combo.itemText(i) for i in range(app.menuset_combo.count()))],
                    lambda: app.menuset_combo.currentText(), app.set_menu_set) if hasattr(app, "menuset_combo") else None
        self._combo(f, "Channel Box names", [("nice", "Nice"), ("long", "Long"), ("short", "Short")],
                    lambda: app.channelbox.name_mode, lambda m: cbm.set_names(app.channelbox, m))
        from . import mayalayout
        self._button(f, "Workspace", "Save Current Workspace", lambda: mayalayout.save(app))
        self._button(f, "", "Reset to Maya Classic", lambda: mayalayout.reset(app))

    def _colors(self, _f):
        from .color_settings import ColorSettings
        self.colors = ColorSettings._instance = ColorSettings(self)
        self.colors.setWindowFlags(QtCore.Qt.Widget)
        self.colors.close_btn.hide()
        self._syncs.append(self.colors.sync)
        return self.colors

    def _viewport(self, f):
        app = self.app
        self._check(f, "Use gradient background", lambda: theme.option("vp_use_gradient"), lambda on: theme.set_option("vp_use_gradient", on))
        self._check(f, "Frustum culling", lambda: app.viewport.frustum_culling, app.set_frustum_culling,
                    "Skip what the camera does not see")
        self._pref(f, "Vertical sync (takes effect at the next start)", "viewport/vsync",
                   "On: the viewport waits for the screen's refresh. Off (default, like Maya's viewport): dragging a "
                   "control answers the mouse a frame or two sooner")
        self._spin(f, "X-Ray opacity", lambda: prefs.get("viewport/xrayOpacity"),
                   lambda v: (prefs.set_("viewport/xrayOpacity", int(v)), [x.update() for x in (getattr(app, "all_viewports", None) or [app.viewport])]),
                   5, 95, " %", slider=True, tip="How much of the geometry stays visible with X-Ray on (Display menu)")
        self._note(f, "Depth of field (the panel's button; its arrow picks the focus)")
        self._spin(f, "Blur", lambda: prefs.get("dof/blur"), lambda v: (prefs.set_("dof/blur", v), app.viewport.update()), 10, 400, " %")
        self._check(f, "Exact blur of the Maya camera", lambda: prefs.get("dof/physical"),
                    lambda on: (prefs.set_("dof/physical", on), app.viewport.update()), "Like Arnold renders it, with the camera's real f-stop")
        self._note(f, "Animate on Geometry (Select menu, or the button of the status line)")
        self._check(f, "Animate on Geometry", lambda: app.geo_anim, app.set_geo_anim,
                    "Click and drag the character's skin: toolanim finds the control that moves it")
        self._pref(f, "Hide the controls meanwhile", "geo/hideControls")
        self._pref(f, "Highlight the part under the mouse", "geo/highlight")

    def _time(self, f):
        app, s = self.app, lambda: self.app.scene
        row = QtWidgets.QHBoxLayout()
        for w in ("start_spin", "end_spin"):
            x = DragInt(); x.setRange(-100000, 100000); x.setMinimumWidth(80)
            self._syncs.append(lambda x=x, w=w: x.setValue(getattr(app, w).value()))
            x.valueChanged.connect(lambda v, w=w: None if self._busy else getattr(app, w).setValue(v))
            row.addWidget(x)
        row.addStretch(1)
        f.addRow("Playback start / end", row)
        self._spin(f, "Frames per second", lambda: s().fps, app.fps_spin.setValue, 1, 240, " fps", double=True)
        self._spin(f, "Height", lambda: prefs.get("time/height"), lambda v: prefs.set_("time/height", v), 30, 140, " px", slider=True)
        self._pref(f, "Show keys", "time/keyTicks")
        self._spin(f, "Key width", lambda: prefs.get("time/keyWidth"), lambda v: prefs.set_("time/keyWidth", v), 0, 30, " px",
                   special="Whole frame", slider=True, tip="Thickness of the key marks (0: they fill their frame)")
        self._pref(f, "Frame numbers over the keys", "time/numbersOnTop")
        self._pref(f, "Snap to whole frames", "time/snap",
                   "Off: scrubbing and moving keys go through sub-frames. Holding Ctrl while dragging does the opposite")
        for k in ("tl_key", "tl_key_green", "tl_key_yellow", "tl_key_cur"):
            self._color(f, k)

    def _animation(self, f):
        app = self.app
        self._check(f, "Auto key", lambda: app.autokey, app.autokey_act.setChecked)
        self._check(f, "Stepped preview (blocking)", lambda: app.stepped_act.isChecked(), app.stepped_act.setChecked)

    def _evaluation(self, f):
        app = self.app
        self._combo(f, "Evaluation mode", [("parallel", "Parallel"), ("dg", "DG")], lambda: app.scene.eval_mode,
                    lambda m: app.set_evaluation(mode=m),
                    "Parallel: characters in parallel threads, only what changed. DG: one after the other, every node")
        self._check(f, "Cached playback", lambda: app.scene.cached_playback, lambda on: app.set_evaluation(cached=on),
                    "Frames are evaluated in the background and played from memory")

    def _references(self, f):
        from . import channelbox_menu as cbm
        self._note(f, "Maya's File References preferences (only here, as in Maya: off by default)")
        self._check(f, "Allow edits on referenced animation curves", cbm.allow_ref_curve_edits,
                    cbm.set_allow_ref_curve_edits,
                    "Animation curves that live inside a referenced file (a rig's driven keys...). The controls' "
                    "animation belongs to the scene, as in a Maya shot, and is always editable")
        self._check(f, "Allow locking and unlocking edits on referenced attributes", cbm.allow_ref_lock_edits,
                    lambda on: self.app.ref_lock_action.setChecked(on),
                    "Off: attributes locked in a referenced rig stay locked (Channel Box > Unlock Selected refuses)")
        self._button(f, "", "Reference Editor…", lambda: (self.app.toggle_dock("Reference Editor", True), self.app.ref_editor.rebuild()))

    def _files(self, f):
        self._spin(f, "Autosave every", lambda: prefs.get("files/autosave"), lambda v: prefs.set_("files/autosave", v), 0, 60,
                   " min", special="Off")

    def _hotkeys(self, f):
        from . import extras
        self._button(f, "Shortcuts", "Hotkey Editor…", lambda: extras.ShortcutsManager(self.app).exec())

    def _updates(self, f):
        from . import animkey_host
        app = self.app
        self._button(f, "AnimKey", "Open AnimKey", app.show_animkey)
        self._button(f, "", "Check for AnimKey Updates…", lambda: animkey_host.check_async(app, manual=True))
        self._button(f, "toolanim", "Check for Updates…", lambda: app.check_updates(manual=True))
