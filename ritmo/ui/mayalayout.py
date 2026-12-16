"""Maya-like main window layout.

Top: menu bar, Status Line (as Maya's: menu set, file, undo, selection mode and mask, input line, panel
toggles) and the Shelf (tabs of buttons, the Tween slider).
Left: Outliner / pose library / picker... (tabbed docks).  Right: Channel Box over the Layer Editor.
Bottom, full width like Maya: Time Slider (+ current frame + playback controls), Range Slider (animation /
playback ranges, fps, auto key) and the Command Line; the Help Line is the status bar.
Every panel is a dock: drag it by its title to move it, drop it on another panel to make tabs, double-click
the title to float it. The layout is saved on exit; Windows > Reset layout restores Maya's.
"""
from PySide6 import QtCore, QtGui, QtWidgets

LAYOUT_VERSION = 3          # bumped when the default layout changes (saved layouts are reset once)
import os as _os
SETTINGS = ("toolanim", _os.environ.get("RITMO_LAYOUT_PROFILE", "toolanim"))   # tests use their own profile


# ----------------------------------------------------------------------------- range slider
class RangeSlider(QtWidgets.QWidget):
    """Maya's range slider: the playback range as a bar inside the animation range. Drag the bar to slide
    the range, its ends to resize it."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMinimumHeight(22)
        self.setMouseTracking(True)
        self.drag = None

    def _rng(self):
        a0 = self.app.anim_start.value(); a1 = max(self.app.anim_end.value(), a0 + 1)
        return a0, a1

    def _x(self, f):
        a0, a1 = self._rng()
        return 6 + (f - a0) / float(a1 - a0) * (self.width() - 12)

    def _f(self, x):
        a0, a1 = self._rng()
        return a0 + (x - 6) / max(1.0, self.width() - 12.0) * (a1 - a0)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(68, 68, 68))
        s = self.app.scene
        r = QtCore.QRectF(self._x(s.start), 3, max(8.0, self._x(s.end) - self._x(s.start)), self.height() - 6)
        p.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1))
        p.setBrush(QtGui.QColor(160, 160, 160))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QtGui.QColor(25, 25, 25))
        p.drawText(r.adjusted(6, 0, -6, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, str(s.start))
        p.drawText(r.adjusted(6, 0, -6, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, str(s.end))
        p.end()

    def _hit(self, x):
        s = self.app.scene
        x0, x1 = self._x(s.start), self._x(s.end)
        if abs(x - x0) < 7:
            return "start"
        if abs(x - x1) < 7:
            return "end"
        if x0 < x < x1:
            return "move"
        return None

    def mousePressEvent(self, e):
        s = self.app.scene
        self.drag = (self._hit(e.position().x()), e.position().x(), s.start, s.end)

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self.drag is None or self.drag[0] is None:
            h = self._hit(x)
            self.setCursor(QtCore.Qt.SizeHorCursor if h in ("start", "end") else
                           QtCore.Qt.OpenHandCursor if h == "move" else QtCore.Qt.ArrowCursor)
            return
        kind, x0, s0, e0 = self.drag
        df = int(round(self._f(x) - self._f(x0)))
        a = self.app
        if kind == "start":
            a.start_spin.setValue(min(s0 + df, e0 - 1))
        elif kind == "end":
            a.end_spin.setValue(max(e0 + df, s0 + 1))
        else:
            a.start_spin.blockSignals(True)
            a.start_spin.setValue(s0 + df)
            a.start_spin.blockSignals(False)
            a.end_spin.setValue(e0 + df)
        self.update()

    def mouseReleaseEvent(self, e):
        self.drag = None


# ----------------------------------------------------------------------------- helpers
def _icon(app, sp):
    return app.style().standardIcon(sp)


def _tb(app, name, area=QtCore.Qt.TopToolBarArea, movable=True):
    tb = QtWidgets.QToolBar(name, app)
    tb.setObjectName(name)
    tb.setMovable(movable)
    tb.setFloatable(movable)
    tb.setIconSize(QtCore.QSize(18, 18))
    app.addToolBar(area, tb)
    return tb


def _btn(text, tip, fn, w=None, checkable=False):
    b = QtWidgets.QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setCheckable(checkable)
    b.setFocusPolicy(QtCore.Qt.NoFocus)
    if w:
        b.setFixedWidth(w)
    if fn is not None:
        b.clicked.connect(fn)
    return b


# ----------------------------------------------------------------------------- top: status line + shelf
STATUS_QSS = """
QToolButton#statusIcon { border: 1px solid transparent; border-radius: 2px; padding: 1px; background: transparent; }
QToolButton#statusIcon:hover { background: rgba(128, 128, 128, 70); }
QToolButton#statusIcon:checked { background: rgba(90, 90, 90, 150); border: 1px solid rgba(60, 60, 60, 160); }
QToolButton#statusIcon:disabled { background: transparent; }
QToolButton#statusMenu { border: none; padding: 0px; background: transparent; }
QToolButton#statusMenu::menu-indicator { image: none; }
QFrame#statusSep { color: #3a3a3a; }
"""


def _sicon(kind, tip, fn=None, checkable=False):
    from . import statusicons
    b = QtWidgets.QToolButton()
    b.setObjectName("statusIcon")
    b.setIcon(statusicons.icon(kind))
    b.setIconSize(QtCore.QSize(20, 20))
    b.setFixedSize(26, 26)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(QtCore.Qt.NoFocus)
    if fn is not None:
        (b.toggled if checkable else b.clicked).connect(fn)
    return b


def _sep(st):
    """Maya's status line separator: a thin groove you can click to collapse the group (here just the groove)."""
    f = QtWidgets.QFrame(); f.setObjectName("statusSep")
    f.setFrameShape(QtWidgets.QFrame.VLine); f.setFrameShadow(QtWidgets.QFrame.Sunken)
    f.setFixedWidth(8)
    st.addWidget(f)


def select_by_name(app, text):
    """Maya input line "Select by name": wildcards (* ?) on control names, with or without the rig namespace."""
    import fnmatch
    pats = [t for t in text.replace(",", " ").split() if t]
    if not pats:
        return []
    hits = []
    for ri, n in getattr(app.viewport, "pick_targets", []):      # every selectable control of the scene
        name = getattr(n, "name", n)
        short = name.split("|")[-1]
        full = "%s:%s" % (app.scene.rigs[ri].namespace, short)
        if any(fnmatch.fnmatchcase(short, pt) or fnmatch.fnmatchcase(full, pt) for pt in pats):
            hits.append((ri, name))
    app.set_selection(hits)
    app.status.showMessage("Select by name: %d selected" % len(hits), 3000)
    return hits


def build_top(app):
    """Maya's Status Line, in Maya's order: menu set | new open save | undo redo | selection mode (hierarchy,
    object, component) | selection mask (menu + object types) | ... | input line (select by name) | Attribute
    Editor, Tool Settings, Channel Box toggles."""
    st = _tb(app, "Status Line")
    st.setStyleSheet(STATUS_QSS)
    st.setIconSize(QtCore.QSize(20, 20))
    menuset = QtWidgets.QComboBox()
    menuset.addItems(["Modeling", "Rigging", "Animation", "FX"])
    menuset.setCurrentText("Animation")
    menuset.setToolTip("Menu set (Maya): the menus after Windows. F2 Modeling, F3 Rigging, F4 Animation, F5 FX")
    menuset.setFixedWidth(110)
    menuset.currentTextChanged.connect(lambda t: app.set_menu_set(t))
    app.menuset_combo = menuset
    st.addWidget(menuset)
    _sep(st)
    for kind, tip, fn in (("new", "Create a new scene", getattr(app, "new_scene", None)),
                          ("open", "Open a scene (Ctrl+O)", app.open_scene),
                          ("save", "Save the current scene (Ctrl+S)", app.save_scene)):
        if fn is not None:
            st.addWidget(_sicon(kind, tip, lambda _=False, f=fn: f()))
    _sep(st)
    st.addWidget(_sicon("undo", "Undo (Z / Ctrl+Z)", lambda _=False: app.undo()))
    st.addWidget(_sicon("redo", "Redo (Shift+Z / Ctrl+Y)", lambda _=False: app.redo()))
    _sep(st)
    # selection mode: hierarchy / object / component (Maya F8 toggles object / component)
    app.selmode_buttons = {}
    grp = QtWidgets.QButtonGroup(st); grp.setExclusive(True)
    for key, tip in (("hierarchy", "Select by hierarchy and combinations (not used in toolanim: controls are picked)"),
                     ("object", "Select by object type (F8)"),
                     ("component", "Select by component type: vertices of the selected polygon model (F9)")):
        b = _sicon(key, tip, checkable=True)
        grp.addButton(b)
        b.setChecked(key == "object")
        b.setEnabled(key != "hierarchy")
        app.selmode_buttons[key] = b
        st.addWidget(b)
    app.selmode_buttons["object"].toggled.connect(lambda on: on and app.model_mode != "object" and app.set_model_mode("object"))
    app.selmode_buttons["component"].toggled.connect(lambda on: on and app.model_mode == "object" and app.set_model_mode("vertex"))
    _sep(st)
    # selection mask: the menu (all on / off, set dressing) and one button per object type, as in Maya
    app.mask_buttons = {}
    mb = QtWidgets.QToolButton(); mb.setObjectName("statusMenu")
    from . import statusicons
    mb.setIcon(statusicons.icon("mask_menu")); mb.setIconSize(QtCore.QSize(14, 20)); mb.setFixedSize(16, 26)
    mb.setToolTip("Set the object selection mask")
    mb.setPopupMode(QtWidgets.QToolButton.InstantPopup)
    mmenu = QtWidgets.QMenu(mb)
    mmenu.addAction("All objects on", lambda: app.set_select_mask(True, True, True, True))
    mmenu.addAction("All objects off", lambda: app.set_select_mask(False, False, False, False))
    mmenu.addSeparator()
    sets_act = mmenu.addAction("Set dressing (sets and props)")
    sets_act.setCheckable(True)
    sets_act.setChecked(bool(app.viewport.sel_mask["sets"]))
    sets_act.toggled.connect(lambda on: app.viewport.set_select_mask("sets", on))
    app.mask_buttons["sets"] = sets_act
    mb.setMenu(mmenu)
    st.addWidget(mb)
    for kind, key, tip in (("handles", None, "Select handle objects (none in toolanim scenes)"),
                           ("joints", "joints", "Select joint objects (joint controls, when joints are shown)"),
                           ("curves", "curves", "Select curve objects: the rig controls"),
                           ("surfaces", "geometry", "Select surface objects: clicking a mesh selects the mesh"),
                           ("deformations", None, "Select deformation objects (none in toolanim scenes)"),
                           ("dynamics", None, "Select dynamic objects (none in toolanim scenes)"),
                           ("rendering", None, "Select rendering objects (none in toolanim scenes)"),
                           ("misc", None, "Select miscellaneous objects (none in toolanim scenes)")):
        b = _sicon(kind, tip, checkable=True)
        if key is None:
            b.setEnabled(False)
        else:
            b.setChecked(bool(app.viewport.sel_mask[key]))
            b.toggled.connect(lambda on, k=key: app.viewport.set_select_mask(k, on))
            app.mask_buttons[key] = b
        st.addWidget(b)
    _sep(st)
    spacer = QtWidgets.QWidget(); spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
    st.addWidget(spacer)
    # input line: select by name
    mode = QtWidgets.QComboBox(); mode.addItems(["Select by name"]); mode.setMinimumWidth(132)
    mode.setToolTip("Input line mode")
    st.addWidget(mode)
    app.input_line = QtWidgets.QLineEdit(); app.input_line.setFixedWidth(170)
    app.input_line.setPlaceholderText("*_ctrl  rig:Head*")
    app.input_line.setToolTip("Select by name: controls matching the name (wildcards * ?), with or without the rig namespace")
    app.input_line.returnPressed.connect(lambda: select_by_name(app, app.input_line.text()))
    st.addWidget(app.input_line)
    _sep(st)

    def tool_settings():
        # Maya: Tool Settings shows the current tool's options (or says it has none)
        ts = getattr(app, "tool_settings", None)
        d = docks(app).get("Tool Settings")
        if ts is None or d is None:
            return
        if d.isVisible():
            d.hide()
            return
        ts.for_tool(app.viewport.tool)
        d.show(); d.raise_()
    st.addWidget(_sicon("outliner", "Show / hide the Outliner", lambda _=False: app.toggle_dock("Outliner")))
    st.addWidget(_sicon("attr_editor", "Show / hide the Attribute Editor", lambda _=False: app.toggle_dock("Attribute Editor")))
    st.addWidget(_sicon("tool_settings", "Show / hide the Tool Settings", lambda _=False: tool_settings()))
    st.addWidget(_sicon("channel_box", "Show / hide the Channel Box / Layer Editor", lambda _=False: app.toggle_dock("Channel Box")))

    app.addToolBarBreak(QtCore.Qt.TopToolBarArea)
    sh = _tb(app, "Shelf")
    tabs = QtWidgets.QTabWidget()
    app._shelf_tabs = tabs
    tabs.setObjectName("shelfTabs")
    tabs.setDocumentMode(True)
    tabs.setFixedHeight(58)

    def shelf(name, items):
        w = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(w)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        for text, tip, fn in items:
            if isinstance(text, QtWidgets.QWidget):
                lay.addWidget(text)
                continue
            if text == "|":
                f = QtWidgets.QFrame(); f.setFrameShape(QtWidgets.QFrame.VLine); lay.addWidget(f)
                continue
            b = _btn(text, tip, fn)
            b.setObjectName("shelfButton")
            b.setMinimumWidth(40)
            lay.addWidget(b)
        lay.addStretch(1)
        tabs.addTab(w, name)

    def dock_toggle(title):
        return lambda: app.toggle_dock(title)

    # Tween slider (was on the status line; Maya keeps the status line for scene / selection tools)
    tw = QtWidgets.QWidget(); twl = QtWidgets.QHBoxLayout(tw); twl.setContentsMargins(0, 0, 0, 0); twl.setSpacing(2)
    twl.addWidget(QtWidgets.QLabel("Tween"))
    app.tween = QtWidgets.QSlider(QtCore.Qt.Horizontal)
    app.tween.setRange(-25, 125); app.tween.setValue(50); app.tween.setFixedWidth(140)
    app.tween.setToolTip("Breakdown between previous and next key for selected controls")
    app.tween.sliderPressed.connect(app.scene.checkpoint)
    app.tween.sliderMoved.connect(app._tween)
    twl.addWidget(app.tween)
    for v in (0, 25, 50, 75, 100):
        twl.addWidget(_btn("%d" % v, "Tween %d%%" % v, lambda _=None, x=v: (app.scene.checkpoint(), app._tween(x)), 30))
    app.ghost_act = app.vpanel.acts["ghosts"]
    shelf("Animation", [
        (tw, "", None),
        ("Key", "Set key on the selected controls (S)", lambda: app.key_selected()),
        ("Key T", "Key translate (Shift+W)", lambda: app.key_selected("t")),
        ("Key R", "Key rotate (Shift+E)", lambda: app.key_selected("r")),
        ("Key S", "Key scale (Shift+R)", lambda: app.key_selected("s")),
        ("Del key", "Delete keys at the current frame (Alt+Shift+S)", app.delete_key_selected),
        ("|", "", None),
        ("BD", "Breakdown 50% between neighbour keys", lambda: (app.scene.checkpoint(), app._tween(50))),
        ("Mirror", "Mirror selection to the other side (Ctrl+M)", lambda: app.mirror_selected("mirror")),
        ("Flip", "Flip pose (Ctrl+Shift+M)", lambda: app.mirror_selected("flip")),
        ("Euler", "Euler filter on the selected controls", app.euler_filter_selected),
        ("Space", "Space switch keeping the world position (Ctrl+Shift+W)", app.space_switch_dialog),
        ("|", "", None),
        ("Graph", "Graph Editor", dock_toggle("Graph Editor")),
        ("Ghost", "Ghosts on / off (G)", lambda: app.ghost_act.toggle()),
        ("Blast", "Playblast (Ctrl+Shift+B)", app.playblast_dialog),
    ])
    shelf("toolanim", [
        ("Poses", "Pose library", dock_toggle("Pose Library")),
        ("Picker", "Picker", dock_toggle("Picker")),
        ("Sets", "Selection sets", dock_toggle("Selection Sets")),
        ("Sculpt", "Sculpt layer (tool + panel)", lambda: (app.set_tool("sculpt"), app.toggle_dock("Sculpt", True))),
        ("Dyn", "Dynamics layer", dock_toggle("Dynamics")),
        ("Layers", "Animation layers", dock_toggle("Layers")),
        ("|", "", None),
        ("Maya", "Open a Maya scene (.ma / .mb)", app.import_maya_shot),
        ("Export", "Export the animation back to Maya (Ctrl+E)", app.export_anim),
        ("Script", "Python script editor (Ctrl+Shift+P)", app.open_console),
    ])
    sh.addWidget(tabs)


def add_shelf_button(app, shelf, label, code, tooltip=""):
    """A user button on a shelf tab (scripting API: ta.add_shelf_button). code: Python text or a function."""
    tabs = app._shelf_tabs
    idx = next((i for i in range(tabs.count()) if tabs.tabText(i) == shelf), -1)
    if idx < 0:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(w); lay.setContentsMargins(2, 2, 2, 2); lay.setSpacing(2)
        lay.addStretch(1)
        idx = tabs.addTab(w, shelf)
    lay = tabs.widget(idx).layout()

    def run():
        if callable(code):
            code()
            return
        from .extras import ScriptConsole
        con = getattr(app, "_cmd_console", None)
        if con is None:
            con = app._cmd_console = ScriptConsole(app)
        con.execute(code, "<shelf %s>" % label)
    b = _btn(label, tooltip or (code if isinstance(code, str) else label), run)
    b.setObjectName("shelfButton"); b.setMinimumWidth(40)
    b.setStyleSheet(b.styleSheet())
    lay.insertWidget(lay.count() - 1, b)
    return b


# ----------------------------------------------------------------------------- bottom: time, range, command
def _time_slider(app):
    s = app.scene
    # Time Slider: full width under every panel, like Maya
    ts = _tb(app, "Time Slider", QtCore.Qt.BottomToolBarArea, movable=False)
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    lay.setContentsMargins(2, 0, 2, 0)
    lay.setSpacing(2)
    lay.addWidget(app.timeline, 1)
    app.cur_spin = QtWidgets.QDoubleSpinBox()
    app.cur_spin.setDecimals(0); app.cur_spin.setRange(-100000, 100000); app.cur_spin.setMinimumWidth(64); app.cur_spin.setObjectName("noArrows"); app.cur_spin.setAlignment(QtCore.Qt.AlignCenter)
    app.cur_spin.setToolTip("Current time")
    app.cur_spin.setValue(s.frame)
    app.cur_spin.editingFinished.connect(lambda: app.goto(int(app.cur_spin.value())))
    lay.addWidget(app.cur_spin)
    for txt, fn, tip in (("⏮", lambda: app.goto(app.scene.start), "Go to start of playback range (Alt+Shift+V)"),
                         ("◀|", lambda: app.step(-1), "Step back one frame (Alt+,)"),
                         ("◀◆", lambda: app.step_key(-1), "Step back one key (,)"),
                         ("▶", app.toggle_play, "Play forwards (Alt+V / Space)"),
                         ("◆▶", lambda: app.step_key(1), "Step forward one key (.)"),
                         ("|▶", lambda: app.step(1), "Step forward one frame (Alt+.)"),
                         ("⏭", lambda: app.goto(app.scene.end), "Go to end of playback range")):
        b = _btn(txt, tip, fn, 40)
        b.setObjectName("playButton")
        lay.addWidget(b)
    w.setMinimumHeight(48)
    ts.addWidget(w)



def _range_slider(app):
    s = app.scene
    rs = _tb(app, "Range Slider", QtCore.Qt.BottomToolBarArea, movable=False)
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    lay.setContentsMargins(2, 0, 2, 0)
    lay.setSpacing(3)

    def spin(v, tip):
        b = QtWidgets.QSpinBox(); b.setRange(-100000, 100000); b.setValue(v); b.setMinimumWidth(64); b.setToolTip(tip); b.setObjectName("noArrows")
        b.setAlignment(QtCore.Qt.AlignCenter)
        return b
    app.anim_start = spin(s.start, "Animation start")
    app.start_spin = spin(s.start, "Playback start")
    app.end_spin = spin(s.end, "Playback end")
    app.anim_end = spin(s.end, "Animation end")
    app.range_slider = RangeSlider(app)
    for b in (app.anim_start, app.start_spin):
        lay.addWidget(b)
    lay.addWidget(app.range_slider, 1)
    for b in (app.end_spin, app.anim_end):
        lay.addWidget(b)
    app.fps_spin = QtWidgets.QDoubleSpinBox(); app.fps_spin.setRange(1, 240); app.fps_spin.setValue(s.fps)
    app.fps_spin.setSuffix(" fps"); app.fps_spin.setFixedWidth(84)
    app.fps_spin.valueChanged.connect(lambda v: setattr(app.scene, "fps", v))
    lay.addWidget(app.fps_spin)
    app.eval_combo = QtWidgets.QComboBox(); app.eval_combo.addItems(["Parallel", "DG"])
    app.eval_combo.setToolTip("Evaluation mode (Maya): Parallel = characters in parallel threads + incremental "
                              "evaluation; DG = one after the other, every node every time")
    app.eval_combo.currentIndexChanged.connect(lambda i: app.set_evaluation(mode="parallel" if i == 0 else "dg"))
    lay.addWidget(app.eval_combo)
    app.cache_btn = QtWidgets.QToolButton(); app.cache_btn.setText("Cache"); app.cache_btn.setCheckable(True)
    app.cache_btn.setToolTip("Cached Playback (Maya): frames are evaluated in the background and played from memory")
    app.cache_btn.toggled.connect(lambda on: app.set_evaluation(cached=on))
    lay.addWidget(app.cache_btn)
    app.autokey_act = QtGui.QAction("Auto key", app, checkable=True, checked=True)
    app.autokey_act.setToolTip("Auto key (Maya: the key button at the right of the range slider)")
    app.autokey_act.toggled.connect(lambda v: setattr(app, "autokey", v))
    ak = QtWidgets.QToolButton(); ak.setDefaultAction(app.autokey_act); ak.setObjectName("autoKeyButton")
    ak.setFocusPolicy(QtCore.Qt.NoFocus)
    lay.addWidget(ak)

    def ranges_changed():
        # the animation range always contains the playback range (Maya)
        if app.anim_start.value() > app.start_spin.value():
            app.anim_start.setValue(app.start_spin.value())
        if app.anim_end.value() < app.end_spin.value():
            app.anim_end.setValue(app.end_spin.value())
        app.range_slider.update()
    app.start_spin.valueChanged.connect(app._range_changed)
    app.end_spin.valueChanged.connect(app._range_changed)
    for b in (app.start_spin, app.end_spin, app.anim_start, app.anim_end):
        b.valueChanged.connect(lambda _v: ranges_changed())
    rs.addWidget(w)



def _command_line(app):
    cl = _tb(app, "Command Line", QtCore.Qt.BottomToolBarArea, movable=False)
    w = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(w)
    lay.setContentsMargins(2, 0, 2, 0)
    lab = QtWidgets.QLabel(" Python ")
    lab.setObjectName("cmdLabel")
    lay.addWidget(lab)
    app.cmd_line = QtWidgets.QLineEdit()
    app.cmd_line.setPlaceholderText("python command (app, scene, tools, np) — Enter runs it")
    app.cmd_result = QtWidgets.QLineEdit(); app.cmd_result.setReadOnly(True)
    lay.addWidget(app.cmd_line, 3)
    lay.addWidget(app.cmd_result, 2)

    def run_cmd():
        code = app.cmd_line.text().strip()
        if not code:
            return
        from .extras import ScriptConsole
        con = getattr(app, "_cmd_console", None)
        if con is None:
            con = app._cmd_console = ScriptConsole(app)
        con.out.clear()
        con.execute(code, "<command line>")
        app.cmd_result.setText(con.out.toPlainText().strip().splitlines()[-1] if con.out.toPlainText().strip() else "")
    app.cmd_line.returnPressed.connect(run_cmd)
    cl.addWidget(w)



def build_bottom(app):
    """Maya order, top to bottom: time slider, range slider, command line (Qt stacks later rows on top)."""
    _command_line(app)
    app.addToolBarBreak(QtCore.Qt.BottomToolBarArea)
    _range_slider(app)
    app.addToolBarBreak(QtCore.Qt.BottomToolBarArea)
    _time_slider(app)


# ----------------------------------------------------------------------------- docks
def dock_setup(app):
    app.setDockOptions(QtWidgets.QMainWindow.AnimatedDocks | QtWidgets.QMainWindow.AllowNestedDocks |
                       QtWidgets.QMainWindow.AllowTabbedDocks | QtWidgets.QMainWindow.GroupedDragging)
    app.setTabPosition(QtCore.Qt.AllDockWidgetAreas, QtWidgets.QTabWidget.North)
    # left / right docks run the full height down to the time slider (Maya)
    app.setCorner(QtCore.Qt.BottomLeftCorner, QtCore.Qt.LeftDockWidgetArea)
    app.setCorner(QtCore.Qt.BottomRightCorner, QtCore.Qt.RightDockWidgetArea)
    for d in app.findChildren(QtWidgets.QDockWidget):
        d.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable |
                      QtWidgets.QDockWidget.DockWidgetClosable)
        d.setAllowedAreas(QtCore.Qt.AllDockWidgetAreas)


def docks(app):
    return {d.objectName(): d for d in app.findChildren(QtWidgets.QDockWidget)}


def windows_menu(app, menu):
    """Windows > UI Elements (Maya: the bars and the side panels) and Windows > Workspaces (layout)."""
    bars = getattr(app, "ui_elements_menu", None) or menu.addMenu("UI Elements")
    for tb in app.findChildren(QtWidgets.QToolBar):
        if tb.objectName() in ("Status Line", "Shelf", "Time Slider", "Range Slider", "Command Line"):
            bars.addAction(tb.toggleViewAction())
    bars.addSeparator()
    ds = docks(app)
    for name in ("Channel Box", "Attribute Editor", "Tool Settings", "Outliner", "Anim Layers", "Display Layers"):
        if name in ds:
            bars.addAction(ds[name].toggleViewAction())
    ws = getattr(app, "workspaces_menu", None) or menu.addMenu("Workspaces")
    a = ws.addAction("Maya Classic (reset to the default layout)")
    a.triggered.connect(lambda: reset(app))
    a = ws.addAction("Save Current Workspace")
    a.triggered.connect(lambda: save(app))
    ws.addSeparator()
    sub = ws.addMenu("All Panels")
    for name, d in sorted(ds.items()):
        sub.addAction(d.toggleViewAction())


def save(app):
    st = QtCore.QSettings(*SETTINGS)
    st.setValue("layout/version", LAYOUT_VERSION)
    st.setValue("layout/state", app.saveState(LAYOUT_VERSION))
    st.setValue("layout/geometry", app.saveGeometry())


def restore(app):
    app._default_layout = (app.saveState(LAYOUT_VERSION), app.saveGeometry())
    if QtCore.QCoreApplication.instance() is None or app.property("noRestore"):
        return
    import os
    if os.environ.get("RITMO_DEFAULT_LAYOUT") == "1":
        return
    st = QtCore.QSettings(*SETTINGS)
    try:
        if int(st.value("layout/version", 0) or 0) != LAYOUT_VERSION:
            return
    except (TypeError, ValueError):
        return
    g = st.value("layout/geometry")
    s = st.value("layout/state")
    if g is not None:
        app.restoreGeometry(g)
    if s is not None:
        app.restoreState(s, LAYOUT_VERSION)


def reset(app):
    state, _geo = app._default_layout
    app.restoreState(state, LAYOUT_VERSION)
    for d in docks(app).values():
        if d.isFloating():
            d.setFloating(False)
    save(app)
