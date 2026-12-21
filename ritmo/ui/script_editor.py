"""Maya's Script Editor: the history (output, results, errors and, with History > Echo All Commands, the command of
every menu item and button used) above Python input tabs, with Maya's menus and keys:

* Python only (MEL tabs are left out: toolanim scripts are Python).
* Ctrl+Enter / keypad Enter runs the selected text, or the whole tab. Results print as `# Result: ... #`.
* History > Echo All Commands: each menu item, status line / panel button and selection writes the line that does
  the same, as Maya writes it when Maya has that command (`cmds.selectType(polymesh=True)`, `cmds.select([...],
  replace=True)`, `cmds.viewFit()`), else as a toolanim command (`ta.run_menu("Edit/Copy Pose")`).
* Select lines (history or input) > right click (or Command menu): Save Script to Shelf, Create Hotkey (a User
  Command under Windows > User Commands, then in the Hotkey Editor like any other), Execute.
* The tabs and their text are kept between sessions; everything printed (scripts, AnimKey...) shows in the history.
"""
import contextlib
import io
import json
import logging
import os
import sys
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

from .extras import user_dir

TABS_FILE = os.path.join(user_dir(), "script_editor_tabs.json")
USER_COMMANDS_FILE = os.path.join(user_dir(), "user_commands.json")
USER_SHELF_FILE = os.path.join(user_dir(), "user_shelf.json")

HISTORY = []                 # (kind, text): out / echo / result / error / warning / input
_LISTENERS = []
ECHO = [False]               # History > Echo All Commands
_MAX = 20000


def log(text, kind="out"):
    text = str(text)
    if not text:
        return
    HISTORY.append((kind, text))
    if len(HISTORY) > _MAX:
        del HISTORY[:len(HISTORY) - _MAX]
    for fn in list(_LISTENERS):
        try:
            fn(kind, text)
        except Exception:
            pass


def echo(cmd):
    """A command line for the history when Echo All Commands is on."""
    if ECHO[0]:
        log(cmd, "echo")


def echo_selection(app, sel):
    """Maya always echoes selections (select -r ...): the same as a toolanim command."""
    if not _LISTENERS and not ECHO[0]:
        return
    try:
        names = ["%s:%s" % (app.scene.rigs[ri].namespace, n) for ri, n in sel]
    except Exception:
        return
    log("cmds.select(%r, replace=True)" % names if names else "cmds.select(clear=True)", "echo")


class _Tee(io.TextIOBase):
    """Everything printed goes on to the terminal and into the history (Maya: the Script Editor shows it)."""

    def __init__(self, orig, kind):
        self.orig, self.kind, self.buf = orig, kind, ""

    def write(self, s):
        try:
            if self.orig is not None:
                self.orig.write(s)
        except Exception:
            pass
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                log(line, self.kind)
        return len(s)

    def flush(self):
        try:
            if self.orig is not None:
                self.orig.flush()
        except Exception:
            pass

    def isatty(self):
        return False


class _LogHandler(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.WARNING:
            log("# %s: %s #" % ("Error" if record.levelno >= logging.ERROR else "Warning", record.getMessage()),
                "error" if record.levelno >= logging.ERROR else "warning")


# ----------------------------------------------------------------------------- install (at startup)
def install(app):
    """History from the start (prints, warnings), echo hooks on the menus and buttons, user commands / shelf."""
    if getattr(app, "_script_editor_installed", False):
        return
    app._script_editor_installed = True
    ECHO[0] = QtCore.QSettings("toolanim", "toolanim").value("scriptEditor/echoAll", False) in (True, "true", 1, "1")
    if not isinstance(sys.stdout, _Tee):
        sys.stdout = _Tee(sys.stdout, "out")
    if not isinstance(sys.stderr, _Tee):
        sys.stderr = _Tee(sys.stderr, "error")
    logging.getLogger().addHandler(_LogHandler())
    _hook_menus(app)
    app._echo_filter = _ButtonEcho(app)
    QtWidgets.QApplication.instance().installEventFilter(app._echo_filter)
    load_user_shelf(app)


def menu_path(app, action):
    from .extras import all_actions
    for m, a in all_actions(app):
        if a is action:
            return "%s/%s" % (m, a.text())
    return None


# menu items with a Maya command that does the same: the echo writes Maya's (works in Maya and here); the
# others write ta.run_menu("Menu/Item")
MAYA_MENU_COMMANDS = {"Display/Frame Selection": "cmds.viewFit()", "Display/Frame All": "cmds.viewFit(all=True)",
                      "Edit/Undo": "cmds.undo()", "Edit/Redo": "cmds.redo()"}


def _hook_menus(app):
    from .extras import all_actions
    for m, a in all_actions(app):
        if a.property("echoHooked"):
            continue
        a.setProperty("echoHooked", True)
        path = "%s/%s" % (m, a.text())
        if path.startswith("User Commands/"):
            continue
        cmd = MAYA_MENU_COMMANDS.get(path) or "ta.run_menu(%r)" % path
        a.triggered.connect(lambda *_x, c=cmd: echo(c))


class _ButtonEcho(QtCore.QObject):
    """Echo All Commands for buttons: a button that says what it does (property "echo", a function of its new
    state) writes that; any other writes ta.press_button("<its tooltip>")."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app

    def eventFilter(self, obj, e):
        if e.type() != QtCore.QEvent.MouseButtonRelease or not ECHO[0]:
            return False
        if not isinstance(obj, QtWidgets.QAbstractButton) or not obj.isEnabled():
            return False
        if e.button() != QtCore.Qt.LeftButton or not obj.rect().contains(e.position().toPoint()):
            return False
        w = obj.window()
        if isinstance(w, ScriptEditor) or w is not self.app and w.parentWidget() is not self.app:
            return False
        if obj.property("echoSkip"):
            return False
        if isinstance(obj, QtWidgets.QToolButton) and obj.defaultAction() is not None \
                and menu_path(self.app, obj.defaultAction()):
            return False                         # its menu action echoes
        fn = getattr(obj, "_echo", None)
        if fn is not None:
            new = (not obj.isChecked()) if obj.isCheckable() else True
            try:
                cmd = fn(new)
            except Exception:
                cmd = None
            if cmd:
                echo(cmd)
            return False
        label = (obj.toolTip() or obj.text() or obj.objectName()).strip()
        if label:
            echo("ta.press_button(%r)" % label)
        return False


def find_button(app, label):
    """A button of the toolanim windows by its tooltip, text or object name."""
    wins = [app] + [w for w in QtWidgets.QApplication.topLevelWidgets() if w.parentWidget() is app]
    for exact in (True, False):
        for win in wins:
            for b in win.findChildren(QtWidgets.QAbstractButton):
                for t in (b.toolTip(), b.text(), b.objectName()):
                    t = (t or "").strip()
                    if t and (t == label if exact else t.lower().startswith(label.lower())):
                        return b
    return None


# ----------------------------------------------------------------------------- user commands and shelf
def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def user_commands():
    return _load(USER_COMMANDS_FILE, {})


def build_user_commands_menu(app, menu):
    """Windows > User Commands: one menu item per command made from the Script Editor (Hotkey Editor lists them)."""
    app._user_cmd_menu = menu
    menu.clear()
    cmds = user_commands()
    for name, code in sorted(cmds.items()):
        a = QtGui.QAction(name, app)
        a.setShortcutContext(QtCore.Qt.ApplicationShortcut)
        a.triggered.connect(lambda *_x, c=code, n=name: run_code(app, c, "<user command %s>" % n))
        menu.addAction(a)
    if not cmds:
        e = menu.addAction("(none: Script Editor > Command > Create Hotkey)")
        e.setEnabled(False)


def add_user_command(app, name, code, shortcut=None):
    cmds = user_commands()
    cmds[name] = code
    _save(USER_COMMANDS_FILE, cmds)
    menu = getattr(app, "_user_cmd_menu", None)
    if menu is not None:
        build_user_commands_menu(app, menu)
        from . import extras
        extras.apply_saved_shortcuts(app)
    act = next((a for a in (menu.actions() if menu is not None else []) if a.text() == name), None)
    if act is not None and shortcut is not None:
        from . import extras
        seq = QtGui.QKeySequence(shortcut)
        for _m, x in extras.all_actions(app):
            if x is not act and not seq.isEmpty() and x.shortcut() == seq:
                x.setShortcut(QtGui.QKeySequence())
        act.setShortcut(seq)
        mgr = extras.ShortcutsManager(app)
        mgr.save()
        mgr.deleteLater()
    return act


def load_user_shelf(app):
    from .mayalayout import add_shelf_button
    for b in _load(USER_SHELF_FILE, []):
        try:
            add_shelf_button(app, b.get("shelf", "Custom"), b["label"], _runner(app, b["code"], b["label"]),
                             b.get("tooltip") or b["code"])
        except Exception:
            traceback.print_exc()


def add_to_shelf(app, label, code, shelf="Custom"):
    from .mayalayout import add_shelf_button
    data = _load(USER_SHELF_FILE, [])
    data.append({"shelf": shelf, "label": label, "code": code})
    _save(USER_SHELF_FILE, data)
    add_shelf_button(app, shelf, label, _runner(app, code, label), code)


def _runner(app, code, label):
    return lambda: run_code(app, code, "<shelf %s>" % label)


# ----------------------------------------------------------------------------- running code
def _namespace(app):
    ns = getattr(app, "_script_ns", None)
    if ns is None:
        import numpy as np
        from ..core import tools
        from .. import api as _api
        ns = app._script_ns = {"app": app, "tools": tools, "np": np, "ta": _api, "toolanim": _api,
                               "__name__": "__main__"}
    ns["scene"] = app.scene
    if "cmds" not in ns:
        try:
            from .. import mayacompat
            mayacompat.install(app)
            import maya.cmds
            ns["cmds"] = maya.cmds              # the echoed Maya commands run as they are
        except Exception:
            pass
    return ns


def run_code(app, code, label="<script>", language="python", echo_input=False):
    """Run Python (or MEL through maya.mel) as the Script Editor does; output, result and errors go to the history.
    Returns True when it ran without an error."""
    from .. import api as _api
    sys.modules.setdefault("toolanim", _api)
    try:
        from .. import mayacompat
        mayacompat.install(app)              # import maya.cmds works in scripts, as in Maya
    except Exception:
        pass
    if echo_input:
        log(code.rstrip(), "input")
    ok = True
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            if language == "mel":
                import maya.mel as mel
                res = mel.eval(code)
            else:
                ns = _namespace(app)
                try:
                    c = compile(code, label, "eval")
                except SyntaxError:
                    c = None
                if c is not None:
                    res = eval(c, ns)
                else:
                    exec(compile(code, label, "exec"), ns)
                    res = None
    except Exception as e:
        ok = False
        res = None
        out = buf.getvalue().rstrip()
        if out:
            log(out, "out")
        tb = traceback.format_exc() if ShowStack[0] else ""
        if tb:
            log(tb.rstrip(), "error")
        log("# Error: %s: %s #" % (type(e).__name__, e), "error")
        buf = None
    if buf is not None:
        out = buf.getvalue().rstrip()
        if out:
            log(out, "out")
        if res is not None:
            log("# Result: %s #" % (res,), "result")
    try:
        app.scene.invalidate()
        app.refresh_panels()
    except Exception:
        pass
    return ok


ShowStack = [True]


# ----------------------------------------------------------------------------- the window
COLORS = {"out": "#d8d8d8", "echo": "#8fd18f", "result": "#9ecbff", "error": "#ff7a7a", "warning": "#f0c060",
          "input": "#c8c8c8"}


class _Input(QtWidgets.QPlainTextEdit):
    """An input tab: Ctrl+Enter / keypad Enter runs (the selection, else everything), Tab indents."""

    def __init__(self, editor, language):
        super().__init__()
        self.editor, self.language = editor, language
        self.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda p: editor._text_menu(self, self.mapToGlobal(p)))

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_Enter or (e.key() == QtCore.Qt.Key_Return and e.modifiers() & QtCore.Qt.ControlModifier):
            self.editor.execute()
            return
        if e.key() == QtCore.Qt.Key_Tab and not e.modifiers():
            self.insertPlainText("    ")
            return
        super().keyPressEvent(e)


class ScriptEditor(QtWidgets.QMainWindow):
    def __init__(self, app):
        super().__init__(app, QtCore.Qt.Window)
        self.app = app
        self.setObjectName("ScriptEditor")
        self.setWindowTitle("Script Editor")
        self.resize(900, 640)
        sp = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.history = QtWidgets.QPlainTextEdit(); self.history.setReadOnly(True)
        self.history.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.history.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.history.customContextMenuRequested.connect(lambda p: self._text_menu(self.history, self.history.mapToGlobal(p)))
        self.history.setMaximumBlockCount(_MAX)
        self.tabs = QtWidgets.QTabWidget(); self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.tabBar().tabBarDoubleClicked.connect(self._rename_tab)
        sp.addWidget(self.history); sp.addWidget(self.tabs)
        sp.setSizes([360, 260])
        self.setCentralWidget(sp)
        self._build_menus()
        self._build_toolbar()
        self._load_tabs()
        for kind, text in HISTORY:
            self._append(kind, text)
        _LISTENERS.append(self._on_log)

    # ---- menus (Maya's)
    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        f.addAction("Load Script…", self.load_script)
        f.addAction("Source Script…", self.source_script)
        f.addAction("Save Script…", self.save_script, QtGui.QKeySequence("Ctrl+S"))
        e = mb.addMenu("&Edit")
        e.addAction("Clear History", self.history.clear)
        e.addAction("Clear Input", lambda: self.current().clear())
        e.addAction("Clear All", lambda: (self.history.clear(), self.current().clear()))
        h = mb.addMenu("&History")
        self.echo_act = h.addAction("Echo All Commands")
        self.echo_act.setCheckable(True); self.echo_act.setChecked(ECHO[0])
        self.echo_act.toggled.connect(self.set_echo)
        self.stack_act = h.addAction("Show Stack Trace")
        self.stack_act.setCheckable(True); self.stack_act.setChecked(ShowStack[0])
        self.stack_act.toggled.connect(lambda on: ShowStack.__setitem__(0, bool(on)))
        c = mb.addMenu("&Command")
        c.addAction("New Tab", lambda: self.new_tab("python"))
        c.addAction("Rename Tab…", lambda: self._rename_tab(self.tabs.currentIndex()))
        c.addSeparator()
        c.addAction("Execute", self.execute, QtGui.QKeySequence("Ctrl+Return"))
        c.addAction("Execute All", self.execute_all)
        c.addSeparator()
        c.addAction("Save Script to Shelf…", lambda: self.save_to_shelf(self._selected_code()))
        c.addAction("Create Hotkey (User Command)…", lambda: self.create_hotkey(self._selected_code()))
        hm = mb.addMenu("&Help")
        hm.addAction("toolanim Commands (ta.help())", lambda: run_code(self.app, "ta.help()", echo_input=True))

    def _build_toolbar(self):
        tb = self.addToolBar("Script Editor")
        tb.setObjectName("scriptEditorTools")
        st = self.style()
        for icon, tip, fn in ((QtWidgets.QStyle.SP_DialogOpenButton, "Load Script", self.load_script),
                              (QtWidgets.QStyle.SP_DialogSaveButton, "Save Script", self.save_script),
                              (QtWidgets.QStyle.SP_BrowserReload, "Source Script", self.source_script),
                              (QtWidgets.QStyle.SP_DialogResetButton, "Clear History", self.history.clear),
                              (QtWidgets.QStyle.SP_LineEditClearButton, "Clear Input", lambda: self.current().clear())):
            a = tb.addAction(st.standardIcon(icon), tip, fn)
        tb.addSeparator()
        echo_b = QtWidgets.QToolButton(); echo_b.setDefaultAction(self.echo_act); echo_b.setText("Echo All Commands")
        echo_b.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        tb.addWidget(echo_b)
        tb.addSeparator()
        tb.addAction(st.standardIcon(QtWidgets.QStyle.SP_MediaSkipForward), "Execute All", self.execute_all)
        tb.addAction(st.standardIcon(QtWidgets.QStyle.SP_MediaPlay), "Execute (selection, Ctrl+Enter)", self.execute)
        tb.addSeparator()
        tb.addAction("To Shelf", lambda: self.save_to_shelf(self._selected_code()))
        tb.addAction("Create Hotkey", lambda: self.create_hotkey(self._selected_code()))

    # ---- history
    def _append(self, kind, text):
        cur = self.history.textCursor()
        cur.movePosition(QtGui.QTextCursor.End)
        fmt = QtGui.QTextCharFormat()
        fmt.setForeground(QtGui.QColor(COLORS.get(kind, "#d8d8d8")))
        if self.history.document().characterCount() > 1:
            cur.insertText("\n", fmt)
        cur.insertText(text, fmt)
        self.history.setTextCursor(cur)
        self.history.ensureCursorVisible()

    def _on_log(self, kind, text):
        self._append(kind, text)

    def set_echo(self, on):
        ECHO[0] = bool(on)
        QtCore.QSettings("toolanim", "toolanim").setValue("scriptEditor/echoAll", bool(on))
        if self.echo_act.isChecked() != bool(on):
            self.echo_act.setChecked(bool(on))

    # ---- tabs
    def current(self):
        w = self.tabs.currentWidget()
        return w if w is not None else self.new_tab("python")

    def new_tab(self, language="python", name=None, text=""):
        w = _Input(self, language)
        w.setPlainText(text)
        w.textChanged.connect(self._save_tabs_later)
        i = self.tabs.addTab(w, name or ("MEL" if language == "mel" else "Python"))
        self.tabs.setCurrentIndex(i)
        return w

    def _close_tab(self, i):
        if self.tabs.count() > 1:
            self.tabs.removeTab(i)
            self._save_tabs()

    def _rename_tab(self, i):
        if i < 0:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename Tab", "Name:", text=self.tabs.tabText(i))
        if ok and name:
            self.tabs.setTabText(i, name)
            self._save_tabs()

    def _load_tabs(self):
        data = _load(TABS_FILE, None)
        tabs = [t for t in (data or {}).get("tabs", []) if t.get("language", "python") == "python"]
        if not tabs:
            self.new_tab("python")
            return
        for t in tabs:
            self.new_tab("python", t.get("name"), t.get("text", ""))
        self.tabs.setCurrentIndex(min(int(data.get("current", 0)), self.tabs.count() - 1))

    def _save_tabs_later(self):
        if not hasattr(self, "_tab_timer"):
            self._tab_timer = QtCore.QTimer(self); self._tab_timer.setSingleShot(True)
            self._tab_timer.timeout.connect(self._save_tabs)
        self._tab_timer.start(800)

    def _save_tabs(self):
        tabs = [{"name": self.tabs.tabText(i), "language": self.tabs.widget(i).language,
                 "text": self.tabs.widget(i).toPlainText()} for i in range(self.tabs.count())]
        try:
            _save(TABS_FILE, {"tabs": tabs, "current": self.tabs.currentIndex()})
        except OSError:
            pass

    # ---- run
    def execute(self):
        """Ctrl+Enter: the selected text, else the whole tab."""
        w = self.current()
        code = w.textCursor().selectedText().replace(" ", "\n") or w.toPlainText()
        if code.strip():
            run_code(self.app, code, "<%s>" % self.tabs.tabText(self.tabs.currentIndex()), w.language, echo_input=True)
        self._save_tabs()

    def execute_all(self):
        w = self.current()
        if w.toPlainText().strip():
            run_code(self.app, w.toPlainText(), "<%s>" % self.tabs.tabText(self.tabs.currentIndex()), w.language,
                     echo_input=True)
        self._save_tabs()

    # ---- files
    def load_script(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Script", "", "Python (*.py);;All (*)")
        if p:
            with open(p, encoding="utf-8") as f:
                self.new_tab("python", os.path.basename(p), f.read())

    def source_script(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Source Script", "", "Python (*.py);;All (*)")
        if p:
            with open(p, encoding="utf-8") as f:
                run_code(self.app, f.read(), p)

    def save_script(self):
        w = self.current()
        ext = "py"
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Script", self.tabs.tabText(self.tabs.currentIndex()) + "." + ext,
                                                     "Scripts (*.%s)" % ext)
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(w.toPlainText())

    # ---- selection to shelf / hotkey
    def _selected_code(self, widget=None):
        for w in ([widget] if widget is not None else [self.history, self.current()]):
            t = w.textCursor().selectedText().replace(" ", "\n").strip()
            if t:
                return t
        return self.current().toPlainText().strip()

    def _text_menu(self, widget, gpos):
        m = QtWidgets.QMenu(self)
        code = self._selected_code(widget)
        m.addAction("Copy", widget.copy)
        if widget is not self.history:
            m.addAction("Cut", widget.cut); m.addAction("Paste", widget.paste)
        m.addSeparator()
        a = m.addAction("Execute", lambda: run_code(self.app, code, echo_input=True)); a.setEnabled(bool(code))
        a = m.addAction("Save Script to Shelf…", lambda: self.save_to_shelf(code)); a.setEnabled(bool(code))
        a = m.addAction("Create Hotkey (User Command)…", lambda: self.create_hotkey(code)); a.setEnabled(bool(code))
        m.exec(gpos)

    def save_to_shelf(self, code):
        if not code:
            return
        label, ok = QtWidgets.QInputDialog.getText(self, "Save Script to Shelf", "Button label:",
                                                   text=_short_name(code))
        if ok and label:
            add_to_shelf(self.app, label, code)
            log("# Shelf button %r added to the Custom shelf #" % label, "result")

    def create_hotkey(self, code):
        """A User Command (Windows > User Commands) running `code`, with a key now or later in the Hotkey Editor."""
        if not code:
            return
        dlg = QtWidgets.QDialog(self); dlg.setWindowTitle("Create Hotkey")
        f = QtWidgets.QFormLayout(dlg)
        name = QtWidgets.QLineEdit(_short_name(code)); f.addRow("Name", name)
        key = QtWidgets.QKeySequenceEdit(); f.addRow("Hotkey", key)
        prev = QtWidgets.QPlainTextEdit(code); prev.setReadOnly(True); prev.setMaximumHeight(90); f.addRow("Command", prev)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); f.addRow(bb)
        if dlg.exec() != QtWidgets.QDialog.Accepted or not name.text().strip():
            return
        seq = key.keySequence()
        from .extras import all_actions
        clash = [x.text() for _m, x in all_actions(self.app) if not seq.isEmpty() and x.shortcut() == seq
                 and x.text() != name.text().strip()]
        if clash and QtWidgets.QMessageBox.question(self, "Hotkey in use", "%s is used by: %s\nReplace?" % (
                seq.toString(), ", ".join(clash))) != QtWidgets.QMessageBox.Yes:
            seq = QtGui.QKeySequence()
        add_user_command(self.app, name.text().strip(), code, seq.toString() if not seq.isEmpty() else None)
        log("# User command %r%s (Windows > User Commands, Hotkey Editor) #" % (
            name.text().strip(), (" on " + seq.toString()) if not seq.isEmpty() else ""), "result")

    def closeEvent(self, e):
        self._save_tabs()
        super().closeEvent(e)


def _short_name(code):
    line = code.strip().splitlines()[0] if code.strip() else "command"
    for pre in ("ta.", "cmds."):
        if line.startswith(pre):
            line = line[len(pre):]
    return line[:40]


def open_editor(app):
    ed = getattr(app, "script_editor", None)
    if ed is None:
        ed = app.script_editor = ScriptEditor(app)
    ed.show(); ed.raise_(); ed.activateWindow()
    return ed
