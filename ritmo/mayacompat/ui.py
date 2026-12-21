"""Maya UI elements that scripts create by name: workspaceControl / window are real Qt widgets in toolanim,
OpenMayaUI.MQtUtil finds them, and scriptJob events are toolanim signals."""
from . import app as _app, note_unsupported

_UI = {}            # name -> (type, widget)
_JOBS = {}          # event -> [job]


def _flag(kw, *names, default=None):
    for n in names:
        if n in kw:
            return kw[n]
    return default


def _has(kw, *names):
    return any(n in kw and kw[n] not in (False, None) for n in names)


def registry():
    return {k: v for k, v in _UI.items() if _alive(v[1])}


def _alive(w):
    try:
        import shiboken6
        return w is not None and shiboken6.isValid(w)
    except Exception:
        return w is not None


def widget(name):
    v = _UI.get(str(name).split("|")[-1])
    if v and _alive(v[1]):
        return v[1]
    return None


def type_of(name):
    v = _UI.get(str(name).split("|")[-1])
    return v[0] if v and _alive(v[1]) else None


def main_window():
    from PySide6 import QtWidgets
    a = _app()
    if a is not None:
        return a
    for w in QtWidgets.QApplication.topLevelWidgets():
        if isinstance(w, QtWidgets.QMainWindow):
            return w
    return None


def _run(cmd):
    if cmd is None:
        return
    if callable(cmd):
        return cmd()
    from . import mel
    s = str(cmd).strip()
    if s.startswith("python(") and s.endswith(")"):
        import ast
        exec(ast.literal_eval(s[len("python("):-1]), {"__name__": "__main__"})
    else:
        try:
            exec(s, {"__name__": "__main__"})
        except SyntaxError:
            mel.eval(s)


AREAS = {"top": "TopDockWidgetArea", "bottom": "BottomDockWidgetArea", "left": "LeftDockWidgetArea",
         "right": "RightDockWidgetArea"}


def workspace_control(name, **kw):
    from PySide6 import QtCore, QtWidgets
    w = widget(name)
    dock = None
    if w is not None and isinstance(w.parent(), (QtWidgets.QDockWidget, QtWidgets.QToolBar)):
        dock = w.parent()
    if _has(kw, "query", "q"):
        if _has(kw, "exists", "ex"):
            return w is not None
        if w is None:
            raise RuntimeError("workspaceControl: no %s" % name)
        if _has(kw, "visible", "vis"):
            return bool((dock or w).isVisible())
        if _has(kw, "floating", "fl"):
            return bool(isinstance(dock, QtWidgets.QDockWidget) and dock.isFloating())
        if _has(kw, "collapse", "clp"):
            return False
        if _has(kw, "label", "l"):
            return dock.windowTitle() if dock else ""
        if _has(kw, "widthProperty", "wp", "heightProperty", "hp"):
            return "free"
        if _has(kw, "width", "w", "initialWidth", "iw"):
            return w.width()
        if _has(kw, "height", "h", "initialHeight", "ih"):
            return w.height()
        return None
    if _has(kw, "edit", "e"):
        if w is None:
            raise RuntimeError("workspaceControl: no %s" % name)
        target = dock or w
        if "visible" in kw or "vis" in kw:
            target.setVisible(bool(_flag(kw, "visible", "vis")))
        if _has(kw, "restore", "rs"):
            target.show(); target.raise_()
        if _has(kw, "close", "cl"):
            target.close()
        if "label" in kw or "l" in kw:
            if dock is not None:
                dock.setWindowTitle(str(_flag(kw, "label", "l")))
        if "floating" in kw and isinstance(dock, QtWidgets.QDockWidget):
            dock.setFloating(bool(kw["floating"]))
        for f in ("initialHeight", "ih", "height", "h"):
            if f in kw:
                w.setFixedHeight(int(kw[f])) if _flag(kw, "heightProperty", "hp") == "fixed" else w.resize(w.width(), int(kw[f]))
        return name
    # create
    mw = main_window()
    d2m = _flag(kw, "dockToMainWindow", "dtm")
    if (isinstance(d2m, (list, tuple)) and d2m and str(d2m[0]) in ("top", "bottom")
            and _flag(kw, "heightProperty", "hp") == "fixed" and mw is not None and hasattr(mw, "addToolBar")):
        return _toolbar_control(mw, name, str(d2m[0]), kw)
    dock = QtWidgets.QDockWidget(str(_flag(kw, "label", "l", default=name)), mw)
    dock.setObjectName(name + "_dock")
    content = QtWidgets.QWidget()
    content.setObjectName(name)
    dock.setWidget(content)
    _UI[name] = ("workspaceControl", content)
    h = _flag(kw, "initialHeight", "ih")
    if h and _flag(kw, "heightProperty", "hp") == "fixed":
        content.setFixedHeight(int(h))
    mw_ = _flag(kw, "minimumWidth", "mw")
    if isinstance(mw_, (int, float)) and not isinstance(mw_, bool):
        content.setMinimumWidth(int(mw_))
    area = "bottom"
    d2m = _flag(kw, "dockToMainWindow", "dtm")
    if isinstance(d2m, (list, tuple)) and d2m:
        area = str(d2m[0])
    close_cmd = _flag(kw, "closeCommand", "cc")
    ui_script = _flag(kw, "uiScript", "ui")
    if mw is not None and hasattr(mw, "addDockWidget"):
        if _flag(kw, "floating", "fl"):
            mw.addDockWidget(QtCore.Qt.BottomDockWidgetArea, dock); dock.setFloating(True)
        else:
            mw.addDockWidget(getattr(QtCore.Qt, AREAS.get(area, "BottomDockWidgetArea")), dock)
    if close_cmd:
        dock.visibilityChanged.connect(lambda vis: (not vis) and not dock.isVisible() and _safe(_run, close_cmd))
    dock.show()
    if ui_script:
        _safe(_run, ui_script)
    return name


HOSTS = {}         # control name -> widget it is placed in (toolanim: AnimKey's toolbar sits in a shelf tab)


def _hosted_control(host, name, kw):
    from PySide6 import QtWidgets
    content = QtWidgets.QWidget()
    content.setObjectName(name)
    content.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
    h = _flag(kw, "initialHeight", "ih")
    if h:
        content.setFixedHeight(int(h))
    lay = host.layout()
    for i in reversed(range(lay.count())):          # the control takes the whole row
        if lay.itemAt(i).spacerItem() is not None:
            lay.takeAt(i)
    lay.insertWidget(0, content, 1)
    _UI[name] = ("workspaceControl", content)
    content.show()
    ui_script = _flag(kw, "uiScript", "ui")
    if ui_script:
        _safe(_run, ui_script)
    return name


def _toolbar_control(mw, name, area, kw):
    """A fixed-height control docked to the top / bottom of Maya's main window spans the whole window there
    (AnimKey's toolbar sits right above the time slider): here it is a full-width toolbar row, or the widget
    toolanim keeps for it (HOSTS)."""
    from PySide6 import QtCore, QtWidgets
    host = HOSTS.get(name)
    if host is not None and _alive(host):
        return _hosted_control(host, name, kw)
    tb = QtWidgets.QToolBar(str(_flag(kw, "label", "l", default=name)), mw)
    tb.setObjectName(name + "_toolbar")
    tb.setMovable(False); tb.setFloatable(False)
    tb.setContentsMargins(0, 0, 0, 0)
    tb.setStyleSheet("QToolBar { padding: 0px; spacing: 0px; border: none; }")
    content = QtWidgets.QWidget()
    content.setObjectName(name)
    content.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
    h = _flag(kw, "initialHeight", "ih")
    if h:
        content.setFixedHeight(int(h))
    tb.addWidget(content)
    _UI[name] = ("workspaceControl", content)
    if area == "bottom":
        before = next((t for t in mw.findChildren(QtWidgets.QToolBar)
                       if t.windowTitle() == "Time Slider" and mw.toolBarArea(t) == QtCore.Qt.BottomToolBarArea), None)
        if before is not None:
            mw.insertToolBar(before, tb)
            mw.insertToolBarBreak(before)
        else:
            mw.addToolBarBreak(QtCore.Qt.BottomToolBarArea)
            mw.addToolBar(QtCore.Qt.BottomToolBarArea, tb)
    else:
        mw.addToolBarBreak(QtCore.Qt.TopToolBarArea)
        mw.addToolBar(QtCore.Qt.TopToolBarArea, tb)
    tb.show()
    ui_script = _flag(kw, "uiScript", "ui")
    if ui_script:
        _safe(_run, ui_script)
    return name


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        import traceback
        traceback.print_exc()
        print("toolanim Maya compat: %s" % e)


def window(*args, **kw):
    from PySide6 import QtCore, QtWidgets
    name = args[0] if args else "window%d" % (len(_UI) + 1)
    w = widget(name)
    if _has(kw, "query", "q"):
        if _has(kw, "exists", "ex"):
            return w is not None
        if _has(kw, "visible", "vis"):
            return bool(w and w.window().isVisible())
        return None
    if _has(kw, "exists", "ex"):
        return w is not None
    if _has(kw, "edit", "e"):
        if w is not None and ("title" in kw or "t" in kw):
            w.window().setWindowTitle(str(_flag(kw, "title", "t")))
        return name
    dlg = QtWidgets.QWidget(main_window(), QtCore.Qt.Window)
    dlg.setObjectName(name)
    dlg.setWindowTitle(str(_flag(kw, "title", "t", default=name)))
    wh = _flag(kw, "widthHeight", "wh")
    if wh:
        dlg.resize(int(wh[0]), int(wh[1]))
    _UI[name] = ("window", dlg)
    return name


def show_window(name=None):
    w = widget(name) if name else None
    if w is not None:
        w.window().show(); w.window().raise_()


def delete_ui(name):
    v = _UI.pop(str(name).split("|")[-1], None)
    if v is None or not _alive(v[1]):
        return
    w = v[1]
    from PySide6 import QtGui, QtWidgets
    if isinstance(w, QtWidgets.QMenu):
        a = w.menuAction()
        for par in list(a.associatedObjects()) if hasattr(a, "associatedObjects") else []:
            try:
                par.removeAction(a)
            except Exception:
                pass
        w.deleteLater()
        return
    if isinstance(w, QtGui.QAction):
        for par in list(w.associatedObjects()) if hasattr(w, "associatedObjects") else []:
            try:
                par.removeAction(w)
            except Exception:
                pass
        w.deleteLater()
        return
    p = w.parent()
    if isinstance(p, QtWidgets.QToolBar):
        a = main_window()
        if a is not None:
            a.removeToolBarBreak(p) if hasattr(a, "removeToolBarBreak") else None
            a.removeToolBar(p)
        p.deleteLater()
    elif isinstance(p, QtWidgets.QDockWidget):
        a = main_window()
        if a is not None and hasattr(a, "removeDockWidget"):
            a.removeDockWidget(p)
        p.deleteLater()
    else:
        w.deleteLater()


def register(name, w, kind="control"):
    _UI[name] = (kind, w)


# ---------------------------------------------------------------------- events (scriptJob, MMessage)
EVENTS = {"SelectionChanged", "timeChanged", "playbackRangeChanged", "Undo", "Redo", "SceneOpened",
          "NewSceneOpened", "PostSceneRead", "idle", "ToolChanged", "graphEditorChanged", "deleteAll",
          "SceneSaved", "playingBack", "playingBackAuto", "quitApplication", "ChannelBoxLabelSelected",
          "animLayerRebuild", "animLayerRefresh", "DagObjectCreated", "modelEditorChanged",
          "timeUnitChanged", "BeforeOpen", "BeforeNew", "BeforeSave", "animCurveEdited", "attributeChanged", "nodeRemoved", "linearUnitChanged", "angularUnitChanged", "workspaceChanged"}


class _Job:
    __slots__ = ("event", "fn", "once", "alive")

    def __init__(self, event, fn, once):
        self.event, self.fn, self.once, self.alive = event, fn, once, True


def add_job(event, fn, run_once=False):
    if event not in EVENTS:
        note_unsupported("event " + str(event))
    j = _Job(event, fn, run_once)
    _JOBS.setdefault(event, []).append(j)
    if event == "idle":
        _arm_idle()
    return j


def kill_job(j):
    if j is None:
        return
    j.alive = False
    lst = _JOBS.get(j.event, [])
    if j in lst:
        lst.remove(j)


_FIRING = set()


def fire(event, *args):
    jobs = [j for j in _JOBS.get(event, []) if j.alive]
    if not jobs or event in _FIRING:
        return
    _FIRING.add(event)
    try:
        for j in jobs:
            if j.once:
                kill_job(j)
            _safe(_call, j.fn, args)
    finally:
        _FIRING.discard(event)


def _call(fn, args):
    if callable(fn):
        try:
            return fn(*args)
        except TypeError:
            if args:
                return fn()
            raise
    return _run(fn)


_IDLE = [None]


def _arm_idle():
    from PySide6 import QtCore
    if _IDLE[0] is None:
        t = QtCore.QTimer(); t.setInterval(200)
        t.timeout.connect(lambda: fire("idle"))
        _IDLE[0] = t
    _IDLE[0].start()


# ---------------------------------------------------------------------- menus (cmds.menu / menuItem)
_MENU_PARENT = [None]


def menu(*args, **kw):
    from PySide6 import QtWidgets
    name = args[0] if args else None
    w = widget(name) if name else None
    if _has(kw, "query", "q"):
        if _has(kw, "exists", "ex"):
            return w is not None
        if _has(kw, "itemArray", "ia"):
            return [a.objectName() for a in w.actions()] if w is not None else []
        if _has(kw, "label", "l"):
            return w.title() if w is not None else ""
        return None
    if _has(kw, "exists", "ex"):
        return w is not None
    if _has(kw, "edit", "e"):
        if w is not None:
            if "label" in kw or "l" in kw:
                w.setTitle(str(_flag(kw, "label", "l")))
            if _has(kw, "deleteAllItems", "dai"):
                w.clear()
        return name
    mw = main_window()
    label = str(_flag(kw, "label", "l", default=name or "Menu"))
    parent = _flag(kw, "parent", "p")
    pw = widget(parent) if parent else None
    if isinstance(pw, QtWidgets.QMenu):
        m = pw.addMenu(label)
    elif mw is not None and hasattr(mw, "menuBar"):
        m = mw.menuBar().addMenu(label)
    else:
        m = QtWidgets.QMenu(label)
    if _has(kw, "tearOff", "to"):
        m.setTearOffEnabled(True)
    name = name or "menu%d" % (len(_UI) + 1)
    m.setObjectName(name)
    _UI[name] = ("menu", m)
    _MENU_PARENT[0] = name
    pc = _flag(kw, "postMenuCommand", "pmc")
    if pc:
        m.aboutToShow.connect(lambda: _safe(_call, pc, ()))
    return name


def menu_item(*args, **kw):
    from PySide6 import QtGui, QtWidgets
    name = args[0] if args else None
    w = widget(name) if name else None
    if _has(kw, "query", "q"):
        if _has(kw, "exists", "ex"):
            return w is not None
        if _has(kw, "checkBox", "cb"):
            return bool(w.isChecked()) if w is not None else False
        if _has(kw, "label", "l"):
            return w.text() if w is not None else ""
        return None
    if _has(kw, "edit", "e"):
        if w is not None:
            if "checkBox" in kw or "cb" in kw:
                w.setChecked(bool(_flag(kw, "checkBox", "cb")))
            if "label" in kw or "l" in kw:
                w.setText(str(_flag(kw, "label", "l")))
            if "enable" in kw or "en" in kw:
                w.setEnabled(bool(_flag(kw, "enable", "en")))
        return name
    parent = _flag(kw, "parent", "p") or _MENU_PARENT[0]
    m = widget(parent)
    if not isinstance(m, QtWidgets.QMenu):
        note_unsupported("menuItem without a menu")
        return None
    name = name or "menuItem%d" % (len(_UI) + 1)
    if _has(kw, "divider", "d"):
        a = m.addSeparator()
    elif _has(kw, "subMenu", "sm"):
        sub = m.addMenu(str(_flag(kw, "label", "l", default=name)))
        sub.setObjectName(name)
        _UI[name] = ("menu", sub)
        _MENU_PARENT[0] = name
        return name
    else:
        a = m.addAction(str(_flag(kw, "label", "l", default=name)))
        if "checkBox" in kw or "cb" in kw:
            a.setCheckable(True); a.setChecked(bool(_flag(kw, "checkBox", "cb")))
        cmd = _flag(kw, "command", "c")
        if cmd:
            a.triggered.connect(lambda checked=False: _safe(_call, cmd, (checked,) if a.isCheckable() else ()))
        ann = _flag(kw, "annotation", "ann")
        if ann:
            a.setToolTip(str(ann)); a.setStatusTip(str(ann))
        if "enable" in kw or "en" in kw:
            a.setEnabled(bool(_flag(kw, "enable", "en")))
    a.setObjectName(name)
    _UI[name] = ("menuItem", a)
    return name


def popup_menu(*args, **kw):
    """popupMenu [-parent control] [-button 1/2/3]: a context menu on a control; menuItem calls fill it."""
    from PySide6 import QtCore, QtWidgets
    name = args[0] if args else None
    if _has(kw, "exists", "ex"):
        return widget(name) is not None if name else False
    if _has(kw, "query", "q") or _has(kw, "edit", "e"):
        m = widget(name) if name else None
        if m is not None and _has(kw, "deleteAllItems", "dai"):
            m.clear()
        return name
    parent = _flag(kw, "parent", "p")
    if parent:
        pw = widget(str(parent).split("|")[-1])
    else:
        from . import uilayout as L
        pw = widget(L._STACK[-1]) if L._STACK else None
    name = name or "popupMenu%d" % (len(_UI) + 1)
    m = QtWidgets.QMenu(pw)
    m.setObjectName(name)
    _UI[name] = ("menu", m)
    _MENU_PARENT[0] = name
    btn = int(_flag(kw, "button", "b", default=3) or 3)
    pc = _flag(kw, "postMenuCommand", "pmc")
    if pc:
        m.aboutToShow.connect(lambda: _safe(_call, pc, (m, pw)))
    if pw is not None:
        if btn == 3:
            pw.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            pw.customContextMenuRequested.connect(lambda pos: m.exec(pw.mapToGlobal(pos)))
        else:
            want = QtCore.Qt.LeftButton if btn == 1 else QtCore.Qt.MiddleButton

            class _Click(QtCore.QObject):
                def eventFilter(self, obj, e):
                    if e.type() == QtCore.QEvent.MouseButtonPress and e.button() == want:
                        m.exec(e.globalPosition().toPoint())
                        return True
                    return False
            pw._popup_filter = _Click(pw)
            pw.installEventFilter(pw._popup_filter)
    return name


def set_parent_menu(name):
    if name in ("..", None):
        _MENU_PARENT[0] = None
    else:
        _MENU_PARENT[0] = name
