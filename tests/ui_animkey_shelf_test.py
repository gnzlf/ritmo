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
    tb = w._animkey_bar
    app.processEvents()
    ts = next(t for t in w.findChildren(QtWidgets.QToolBar) if t.objectName() == "Time Slider")

    def above_slider():
        app.processEvents()
        y = tb.mapTo(w, QtCore.QPoint(0, 0)).y()
        return w.toolBarArea(tb) == QtCore.Qt.BottomToolBarArea and tb.isVisible() \
            and y + tb.height() <= ts.mapTo(w, QtCore.QPoint(0, 0)).y() + 1 and tb.width() >= w.width() - 20
    check("AnimKey bar: full width, right above the time slider", above_slider(),
          "%s %s" % (tb.geometry().getRect(), ts.geometry().getRect()))
    if not ak.installed():
        print("AnimKey not installed for Maya: the rest is skipped")
        return
    check("AnimKey loads in its bar", ak.load_into_shelf(w, quiet=True))
    v = mui.widget(ak.WORKSPACE)
    check("its toolbar sits in the AnimKey bar", v is not None and w._animkey_host.isAncestorOf(v) and tb.isAncestorOf(v))
    w.show_animkey()
    check("Windows > AnimKey keeps one toolbar", len(w._animkey_host.findChildren(QtWidgets.QWidget, ak.WORKSPACE)) == 1)
    ak.tear_off(w); app.processEvents()
    win = w._animkey_window
    check("Tear Off: AnimKey in its own window", ak.is_torn_off(w) and win.isAncestorOf(v) and not tb.isVisible())
    ak.dock_back(w, QtCore.Qt.TopToolBarArea); app.processEvents()
    check("docks at the top", not ak.is_torn_off(w) and w.toolBarArea(tb) == QtCore.Qt.TopToolBarArea and tb.isAncestorOf(v))
    ak.tear_off(w); app.processEvents()
    w._animkey_window.close(); app.processEvents(); app.processEvents()
    check("closing its window puts it back above the time slider", above_slider() and tb.isAncestorOf(v))
    check("a bar, not a tall panel", tb.height() <= v.height() + 20, "%d / %d" % (tb.height(), v.height()))

    # AnimKey's hotkeys win over toolanim's shortcuts (as over Maya's); other keys stay toolanim's
    from PySide6 import QtGui as _G, QtTest
    hk = sys.modules.get("AnimKey.mods.hotkeysMod")
    f = getattr(hk, "_event_filter", None)
    if f is not None and f.shortcuts:
        tool = {k.toString().upper(): a for a in w.findChildren(_G.QAction) for k in a.shortcuts()}
        key = next((k for k in f.shortcuts if k in tool), None) or next(iter(f.shortcuts))
        fired, orig = [], hk.execute_action
        hk.execute_action = lambda a: fired.append(a)
        tools = []
        if key in tool:
            tool[key].triggered.connect(lambda *_: tools.append(key))
        w.activateWindow(); w.viewport.setFocus(); app.processEvents()
        kc = _G.QKeySequence(key)[0]
        QtTest.QTest.keyClick(w.viewport, kc.key(), kc.keyboardModifiers()); app.processEvents()
        check("an AnimKey hotkey runs AnimKey, not toolanim (%s)" % key, fired == [f.shortcuts[key]] and not tools,
              "%s %s" % (fired, tools))
        w.set_tool("move"); app.processEvents()
        QtTest.QTest.keyClick(w.viewport, QtCore.Qt.Key_E); app.processEvents()
        check("other keys stay toolanim's (E: rotate tool)", w.viewport.tool == "rotate" and len(fired) == 1, w.viewport.tool)
        hk.execute_action = orig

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
