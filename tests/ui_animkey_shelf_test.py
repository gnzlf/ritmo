"""python tests/ui_animkey_shelf_test.py : AnimKey in its own panel (a dock that tears off and docks anywhere; the
shelf has no toolanim / AnimKey tabs) and its update from GitHub releases. The update is simulated (no download, the installed AnimKey is not touched).
Skipped when AnimKey is not installed for Maya."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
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
    from ritmo.ui import animkey_host as ak
    from ritmo.mayacompat import ui as mui
    tabs = w._shelf_tabs
    names = [tabs.tabText(i) for i in range(tabs.count())]
    check("shelf: no toolanim / AnimKey / Animation tab", not {"toolanim", "AnimKey", "Animation"} & set(names), str(names))
    check("an empty shelf is hidden", tabs.count() > 0 or not w._shelf_bar.isVisible())
    check("no Tween slider on the shelf", not hasattr(w, "tween"))
    d = w._animkey_dock
    check("AnimKey has its own dock, docked at the top", isinstance(d, QtWidgets.QDockWidget)
          and w.dockWidgetArea(d) == QtCore.Qt.TopDockWidgetArea and not d.isFloating())
    if not ak.installed():
        print("AnimKey not installed for Maya: the rest is skipped")
        return
    check("AnimKey loads in its panel", ak.load_into_shelf(w, quiet=True))
    v = mui.widget(ak.WORKSPACE)
    check("its toolbar sits in the AnimKey panel", v is not None and w._animkey_host.isAncestorOf(v) and d.isAncestorOf(v))
    check("not a separate toolbar row", all(t.windowTitle() != "AnimKey" for t in w.findChildren(QtWidgets.QToolBar)))
    w.show_animkey()
    check("Windows > AnimKey keeps one toolbar", len(w._animkey_host.findChildren(QtWidgets.QWidget, ak.WORKSPACE)) == 1)
    ak.tear_off(w); app.processEvents()
    check("Tear Off: AnimKey in its own window", d.isFloating() and d.isVisible() and d.isAncestorOf(v))
    ak.dock_back(w, QtCore.Qt.LeftDockWidgetArea); app.processEvents()
    check("docks on another side", not d.isFloating() and w.dockWidgetArea(d) == QtCore.Qt.LeftDockWidgetArea)
    ak.dock_back(w); app.processEvents()
    check("and back at the top", w.dockWidgetArea(d) == QtCore.Qt.TopDockWidgetArea and d.isAncestorOf(v))

    # update from GitHub, simulated: a newer release is found, installed, the toolbar reloads in the shelf
    from AnimKey.core import updater
    cur = ak.installed_version()
    parts = [int(x) for x in cur.split(".")]
    newer = "%d.%d.%d" % (parts[0], parts[1], parts[2] + 1)
    rel = updater.ReleaseInfo(version=newer, tag_name="v" + newer, name=newer, published_at="", notes="test",
                              html_url="", download_url="https://example.invalid/a.zip", digest="x" * 64)
    calls = {}
    orig = (updater.fetch_releases, updater.install_release, QtWidgets.QMessageBox.exec)
    updater.fetch_releases = lambda **kw: [rel]

    def fake_install(r, **kw):
        calls["install"] = (r.version, kw.get("install_root"), kw.get("allowed_parents"))
        return updater.InstallResult(version=r.version, warnings=[])
    updater.install_release = fake_install

    def answer(box):
        calls["asked"] = box.text()
        box._clicked = next(b for b in box.buttons() if b.text() == "Install")
        return 0
    QtWidgets.QMessageBox.exec = answer
    QtWidgets.QMessageBox.clickedButton = lambda box: getattr(box, "_clicked", None)
    try:
        ak.check_async(w, manual=False)
        t = QtCore.QElapsedTimer(); t.start()
        while "install" not in calls and t.elapsed() < 10000:
            app.processEvents(); QtCore.QThread.msleep(20)
        t.restart()
        while t.elapsed() < 3000 and QtWidgets.QApplication.overrideCursor() is not None:
            app.processEvents(); QtCore.QThread.msleep(20)
        app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete); app.processEvents()
    finally:
        updater.fetch_releases, updater.install_release, QtWidgets.QMessageBox.exec = orig
        del QtWidgets.QMessageBox.clickedButton
    check("a newer GitHub release is offered", newer in calls.get("asked", ""), calls.get("asked", "")[:60])
    inst = calls.get("install")
    check("installed into Maya's AnimKey folder", inst is not None and inst[0] == newer and
          os.path.basename(inst[1]).lower() == "animkey", str(inst))
    v2 = mui.widget(ak.WORKSPACE)
    check("the toolbar reloads in its panel after the update", v2 is not None and w._animkey_host.isAncestorOf(v2) and
          len(w._animkey_host.findChildren(QtWidgets.QWidget, ak.WORKSPACE)) == 1)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
