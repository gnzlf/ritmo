"""AnimKey (github.com/gnzlf/animkey) in toolanim: its own panel, docked under the shelf by default. Like a Maya
workspaceControl it can be torn off into a floating window (right click > Tear Off, or drag its grip) and docked on
any side of the window; toolanim remembers where it was left.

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
    """The AnimKey panel: a dock under the shelf that tears off into its own window and docks on any side."""
    page = build_tab(app)
    d = QtWidgets.QDockWidget("AnimKey", app)
    d.setObjectName("AnimKey")
    d.setWidget(page)
    d.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable |
                  QtWidgets.QDockWidget.DockWidgetClosable | QtWidgets.QDockWidget.DockWidgetVerticalTitleBar)
    d.setAllowedAreas(QtCore.Qt.AllDockWidgetAreas)
    app.addDockWidget(QtCore.Qt.TopDockWidgetArea, d)
    d.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
    d.customContextMenuRequested.connect(lambda pos: _dock_menu(app, d, d.mapToGlobal(pos)))
    d.topLevelChanged.connect(lambda floating: _fit(app))
    app._animkey_dock = d
    return d


def _dock_menu(app, d, gpos):
    m = QtWidgets.QMenu(d)
    if d.isFloating():
        m.addAction("Dock", lambda: dock_back(app))
    else:
        m.addAction("Tear Off", lambda: tear_off(app))
    for name, area in (("Dock Top", QtCore.Qt.TopDockWidgetArea), ("Dock Bottom", QtCore.Qt.BottomDockWidgetArea),
                       ("Dock Left", QtCore.Qt.LeftDockWidgetArea), ("Dock Right", QtCore.Qt.RightDockWidgetArea)):
        m.addAction(name, lambda a=area: dock_back(app, a))
    m.addSeparator()
    m.addAction("Close", d.close)
    m.exec(gpos)


def tear_off(app):
    """Maya's Tear Off: AnimKey in its own window, near the mouse."""
    d = getattr(app, "_animkey_dock", None)
    if d is None:
        return
    d.show()
    d.setFloating(True)
    hint = d.widget().sizeHint()
    d.resize(max(hint.width(), 600), max(hint.height(), 40) + 8)
    p = QtGui.QCursor.pos()
    d.move(p.x() - 40, p.y() + 10)
    d.raise_()


def dock_back(app, area=QtCore.Qt.TopDockWidgetArea):
    d = getattr(app, "_animkey_dock", None)
    if d is None:
        return
    d.setFloating(False)
    app.addDockWidget(area, d)
    d.show()
    _fit(app)


def _fit(app, h=None):
    d = getattr(app, "_animkey_dock", None)
    if d is None:
        return
    from ..mayacompat import ui as mui
    v = mui.widget(WORKSPACE)
    if h is None:
        h = (v.height() or v.sizeHint().height()) if v is not None else 30
    if not d.isFloating() and app.dockWidgetArea(d) in (QtCore.Qt.TopDockWidgetArea, QtCore.Qt.BottomDockWidgetArea):
        d.widget().setMinimumHeight(int(h))
    else:
        d.widget().setMinimumHeight(0)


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
        d = getattr(app, "_animkey_dock", None)
        if d is not None:
            d.show()
            d.raise_()
    return True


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
