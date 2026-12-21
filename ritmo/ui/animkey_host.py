"""AnimKey (github.com/gnzlf/animkey) in toolanim: its own bar, a full-width row above the time slider by default. It
can be torn off into its own window (right click > Tear Off, or drag its handle out) and moved to the top;
toolanim remembers where it was left.

AnimKey is the Maya animation toolbar; toolanim runs it on its maya.cmds compatibility layer, loaded from where it
is installed for Maya (Documents/maya/AnimKey), so Maya and toolanim share one install and one set of settings.

Updates come from AnimKey's own GitHub releases through AnimKey's own updater (checksummed downloads, the install
swapped atomically, user data kept): toolanim checks shortly after it starts and from Windows > Check for AnimKey
Updates, asks before installing, then reloads the toolbar in the shelf. The same install updates Maya's copy.
"""
import os
import sys
import threading

from PySide6 import QtCore, QtGui, QtWidgets

WORKSPACE = "AnimKey_Toolbar"
REPO_URL = "https://github.com/gnzlf/animkey"
_SKIP_KEY = "animkey/skipVersion"


class _Bridge(QtCore.QObject):
    found = QtCore.Signal(object, str, bool)      # release (or None), error, manual
    done = QtCore.Signal(object, str)             # install result, error


def _settings():
    return QtCore.QSettings("toolanim", "toolanim")


def installed():
    from .. import mayacompat
    return os.path.isfile(os.path.join(mayacompat.maya_app_dir(), "AnimKey", "__init__.py"))


def installed_version():
    try:
        import AnimKey.version as v
        return str(v.__version__)
    except Exception:
        return None


# ----------------------------------------------------------------------------- the panel
def build_tab(app):
    """AnimKey's area: its toolbar is placed in it when loaded."""
    page = QtWidgets.QWidget()
    page.setObjectName("animkeyPage")
    lay = QtWidgets.QHBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(2)
    host = QtWidgets.QWidget()
    host.setObjectName("animkeyHost")
    hl = QtWidgets.QHBoxLayout(host); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(0)
    lay.addWidget(host, 1)
    msg = QtWidgets.QLabel()
    msg.setObjectName("animkeyMessage")
    hl.addWidget(msg)
    load = QtWidgets.QPushButton("Load AnimKey")
    load.setToolTip("Load the AnimKey toolbar here (from %s)" % _maya_dir())
    load.clicked.connect(lambda: load_into_shelf(app))
    hl.addWidget(load)
    hl.addStretch(1)
    app._animkey_host = host
    app._animkey_msg = msg
    app._animkey_load_btn = load
    if installed():
        msg.setText("AnimKey %s" % (installed_version() or ""))
    else:
        msg.setText("AnimKey is not installed for Maya (%s)." % REPO_URL)
        load.setText("Open AnimKey on GitHub")
        load.clicked.disconnect()
        load.clicked.connect(lambda: __import__("webbrowser").open(REPO_URL + "/releases"))
    from ..mayacompat import ui as mui
    mui.HOSTS[WORKSPACE] = host                   # AnimKey's toolbar control lands here, not as a window row
    return page


def build_dock(app):
    """The AnimKey bar: a toolbar row above the time slider (full width, like Maya's), movable to the top, or torn
    off into its own window (right click > Tear Off, or drag its handle out)."""
    page = build_tab(app)
    tb = QtWidgets.QToolBar("AnimKey", app)
    tb.setObjectName("AnimKey")
    tb.setMovable(True)
    tb.setFloatable(True)
    tb.setAllowedAreas(QtCore.Qt.TopToolBarArea | QtCore.Qt.BottomToolBarArea)
    holder = QtWidgets.QWidget()
    hl = QtWidgets.QHBoxLayout(holder); hl.setContentsMargins(0, 0, 0, 0); hl.setSpacing(0)
    hl.addWidget(page)
    holder.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
    tb.addWidget(holder)
    tb.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
    tb.customContextMenuRequested.connect(lambda pos: _menu(app, tb.mapToGlobal(pos)))
    page.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
    page.customContextMenuRequested.connect(lambda pos: _menu(app, page.mapToGlobal(pos)))
    app._animkey_bar, app._animkey_page, app._animkey_holder = tb, page, holder
    app._animkey_window = None
    place_default(app)
    return tb


_PLACED_KEY = "animkey/placed"
_PLACED = "aboveTimeSlider"


def _bring_back(app):
    """The AnimKey page back in its bar (from the torn-off window)."""
    win = getattr(app, "_animkey_window", None)
    page, holder = app._animkey_page, app._animkey_holder
    if page.parentWidget() is not holder:
        holder.layout().addWidget(page)
        page.show()
    if win is not None:
        win._closing = True
        win.close()
        app._animkey_window = None


def _put(app, area, new_row=True):
    tb = app._animkey_bar
    _bring_back(app)
    app.removeToolBar(tb)
    if new_row:
        app.addToolBarBreak(area)
    app.addToolBar(area, tb)
    tb.show()
    _fit(app)


def place_default(app):
    """AnimKey's default place: its own row right above the time slider (Qt stacks a later bottom row on top)."""
    if getattr(app, "_animkey_bar", None) is not None:
        _put(app, QtCore.Qt.BottomToolBarArea)


def migrate_layout(app):
    """Layouts saved before AnimKey sat above the time slider: move it there once (the user can move it after)."""
    st = QtCore.QSettings("toolanim", "toolanim")
    if st.value(_PLACED_KEY) != _PLACED:
        place_default(app)
        st.setValue(_PLACED_KEY, _PLACED)


def is_torn_off(app):
    w = getattr(app, "_animkey_window", None)
    return w is not None and w.isVisible()


def _menu(app, gpos):
    m = QtWidgets.QMenu(app)
    if is_torn_off(app):
        m.addAction("Dock Above Time Slider", lambda: place_default(app))
    else:
        m.addAction("Tear Off", lambda: tear_off(app))
        m.addAction("Dock Above Time Slider", lambda: place_default(app))
    m.addAction("Dock Top", lambda: dock_back(app, QtCore.Qt.TopToolBarArea))
    m.exec(gpos)


class _TornWindow(QtWidgets.QWidget):
    """AnimKey in its own window; closing it puts AnimKey back in its bar."""

    def __init__(self, app):
        super().__init__(app, QtCore.Qt.Tool)
        self.app, self._closing = app, False
        self.setWindowTitle("AnimKey")
        lay = QtWidgets.QHBoxLayout(self); lay.setContentsMargins(2, 2, 2, 2)
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: _menu(app, self.mapToGlobal(pos)))

    def closeEvent(self, e):
        if not self._closing:
            self._closing = True
            QtCore.QTimer.singleShot(0, lambda: place_default(self.app))
        super().closeEvent(e)


def tear_off(app):
    """Maya's Tear Off: AnimKey in its own window, near the mouse."""
    tb = getattr(app, "_animkey_bar", None)
    if tb is None:
        return
    if is_torn_off(app):
        app._animkey_window.raise_()
        return
    win = app._animkey_window = _TornWindow(app)
    page = app._animkey_page
    win.layout().addWidget(page)
    page.show()
    tb.hide()
    hint = page.sizeHint()
    win.resize(max(hint.width(), 600), max(hint.height(), 40) + 6)
    p = QtGui.QCursor.pos()
    win.move(p.x() - 40, p.y() + 10)
    win.show(); win.raise_()


def dock_back(app, area=None):
    if getattr(app, "_animkey_bar", None) is None:
        return
    if area is None or area == QtCore.Qt.BottomToolBarArea:
        return place_default(app)
    _put(app, area)


def _fit(app, h=None):
    page = getattr(app, "_animkey_page", None)
    if page is None:
        return
    from ..mayacompat import ui as mui
    v = mui.widget(WORKSPACE)
    if h is None:
        h = (v.height() or v.sizeHint().height()) if v is not None else 30
    page.setMinimumHeight(int(h))


def _maya_dir():
    from .. import mayacompat
    return mayacompat.maya_app_dir()


def load_into_shelf(app, quiet=False):
    """Show AnimKey's toolbar in its panel (Windows > AnimKey also lands here)."""
    from .. import mayacompat
    host = getattr(app, "_animkey_host", None)
    mayacompat.install(app)
    if not installed():
        if not quiet:
            QtWidgets.QMessageBox.information(
                app, "AnimKey", "AnimKey is not installed for Maya.\n\nInstall it in Maya (%s): toolanim loads it "
                "from %s." % (REPO_URL, mayacompat.maya_app_dir()))
        return False
    try:
        import AnimKey
        AnimKey.show()
        _hotkey_priority(app)
    except Exception as e:
        import traceback
        traceback.print_exc()
        app.status.showMessage("AnimKey: %s" % e, 8000)
        return False
    if host is not None:
        for w in (getattr(app, "_animkey_msg", None), getattr(app, "_animkey_load_btn", None)):
            if w is not None:
                w.hide()
        _fit(app)
        if is_torn_off(app):
            app._animkey_window.raise_()
        elif getattr(app, "_animkey_bar", None) is not None:
            app._animkey_bar.show()
    return True


class _HotkeyPriority(QtCore.QObject):
    """AnimKey's hotkeys win over toolanim's, as they win over Maya's. AnimKey listens on the main window for key
    presses that nothing used; in toolanim a QAction shortcut takes the key before (Qt: ShortcutOverride) and the
    viewport uses many keys itself. So the keys AnimKey has a hotkey for are claimed here first and handed to its
    filter. Text fields keep their keys."""

    TEXT = (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit, QtWidgets.QAbstractSpinBox)

    def __init__(self, app):
        super().__init__(app)
        self.app = app

    def _animkey(self, e):
        hk = sys.modules.get("AnimKey.mods.hotkeysMod")
        f = getattr(hk, "_event_filter", None) if hk is not None else None
        if f is None or not getattr(f, "enabled", True) or not getattr(f, "shortcuts", None):
            return None
        fw = QtWidgets.QApplication.focusWidget()
        if fw is not None and (isinstance(fw, self.TEXT) or fw.window() is not self.app and
                               not isinstance(fw.window(), QtWidgets.QDockWidget) and fw.window().isModal()):
            return None
        try:
            key = f._key_event_to_string(e)
        except Exception:
            return None
        return f if key and key in f.shortcuts else None

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QtCore.QEvent.ShortcutOverride:
            if not e.isAutoRepeat() and self._animkey(e) is not None:
                e.accept()                       # the key goes on as a key press: no toolanim shortcut fires
                return True
            return False
        if t == QtCore.QEvent.KeyPress and isinstance(obj, QtGui.QWindow):
            f = self._animkey(e)
            if f is not None:
                if e.isAutoRepeat():
                    return True
                return bool(f.eventFilter(self.app, e))
        return False


def _hotkey_priority(app):
    if getattr(app, "_animkey_keys", None) is None:
        app._animkey_keys = _HotkeyPriority(app)
        QtWidgets.QApplication.instance().installEventFilter(app._animkey_keys)


def reload_toolbar(app):
    """After an update: the new AnimKey code, in the same place."""
    import importlib
    try:
        from AnimKey.mods import uiMod
        uiMod.cleanup_animkey_runtime(full=True)
    except Exception:
        pass
    try:
        import maya.cmds as cmds
        if cmds.workspaceControl(WORKSPACE, query=True, exists=True):
            cmds.deleteUI(WORKSPACE, control=True)
    except Exception:
        pass
    importlib.invalidate_caches()
    for name in list(sys.modules):
        if name == "AnimKey" or name.startswith("AnimKey."):
            sys.modules.pop(name, None)
    return load_into_shelf(app)


# ----------------------------------------------------------------------------- updates (GitHub releases)
def _allowed_parents():
    d = _maya_dir()
    return (d, os.path.join(d, "scripts"))


def check_async(app, manual=False):
    """Look for a newer AnimKey release on GitHub (background thread); app.animkey_update_found answers."""
    if not installed():
        if manual:
            QtWidgets.QMessageBox.information(app, "AnimKey updates", "AnimKey is not installed for Maya (%s)." % REPO_URL)
        return
    br = getattr(app, "_animkey_bridge", None)
    if br is None:
        br = app._animkey_bridge = _Bridge()
        br.found.connect(lambda rel, err, man: _found(app, rel, err, man))
        br.done.connect(lambda res, err: _installed(app, res, err))
    if manual:
        app.status.showMessage("Checking AnimKey updates (%s)…" % REPO_URL, 3000)

    def run():
        try:
            from .. import mayacompat
            mayacompat.install(app)
            from AnimKey.core import updater
            rels = [r for r in updater.fetch_releases(timeout=20) if r.installable]
            cur = installed_version() or "0.0.0"
            newer = [r for r in rels if updater.compare_versions(r.version, cur) > 0]
            br.found.emit(newer[0] if newer else None, "", manual)
        except Exception as e:
            br.found.emit(None, str(e), manual)
    threading.Thread(target=run, daemon=True).start()


def _found(app, rel, err, manual):
    cur = installed_version() or "?"
    if rel is None:
        if manual:
            QtWidgets.QMessageBox.information(
                app, "AnimKey updates",
                ("Could not check for AnimKey updates:\n%s" % err) if err else "AnimKey %s is up to date." % cur)
        return
    if not manual and str(_settings().value(_SKIP_KEY, "") or "") == rel.version:
        return
    box = QtWidgets.QMessageBox(app)
    box.setWindowTitle("AnimKey update")
    box.setText("AnimKey %s is available on GitHub (you have %s).\n\nInstall it now? The same AnimKey is used by "
                "Maya: its copy is updated too. Your AnimKey settings are kept." % (rel.version, cur))
    notes = (getattr(rel, "notes", "") or getattr(rel, "body", "") or "")
    if notes:
        box.setDetailedText(str(notes)[:4000])
    yes = box.addButton("Install", QtWidgets.QMessageBox.AcceptRole)
    box.addButton("Later", QtWidgets.QMessageBox.RejectRole)
    skip = box.addButton("Skip this version", QtWidgets.QMessageBox.DestructiveRole)
    box.exec()
    if box.clickedButton() is skip:
        _settings().setValue(_SKIP_KEY, rel.version)
        return
    if box.clickedButton() is not yes:
        return
    install(app, rel)


def install(app, rel):
    from AnimKey.core import updater
    allowed = _allowed_parents()
    try:
        root = updater.resolve_install_root(allowed)
    except Exception as e:
        QtWidgets.QMessageBox.warning(app, "AnimKey update", str(e))
        return
    app.status.showMessage("Installing AnimKey %s…" % rel.version, 0)
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    br = app._animkey_bridge
    plugin = os.path.join(_maya_dir(), "plug-ins", "AnimKey_plugin.py")

    def run():
        try:
            res = updater.install_release(rel, install_root=root, allowed_parents=allowed, plugin_destination=plugin)
            br.done.emit(res, "")
        except Exception as e:
            br.done.emit(None, str(e))
    threading.Thread(target=run, daemon=True).start()


def _installed(app, res, err):
    QtWidgets.QApplication.restoreOverrideCursor()
    if err:
        app.status.showMessage("AnimKey update failed", 6000)
        QtWidgets.QMessageBox.warning(app, "AnimKey update", "The update could not be installed:\n%s" % err)
        return
    ok = reload_toolbar(app)
    warn = "\n".join(getattr(res, "warnings", None) or [])
    app.status.showMessage("AnimKey %s installed%s" % (getattr(res, "version", ""), "" if ok else " (reload failed)"), 8000)
    if warn:
        QtWidgets.QMessageBox.information(app, "AnimKey update", warn)
