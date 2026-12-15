"""maya.OpenMayaUI (MQtUtil) and maya.api.OpenMayaUI."""
import types

from .openmaya import _stub_module


def _ptr(w):
    if w is None:
        return None
    import shiboken6
    return int(shiboken6.getCppPointer(w)[0])


class MQtUtil:
    @staticmethod
    def mainWindow():
        from .ui import main_window
        return _ptr(main_window())

    @staticmethod
    def findControl(name, *a):
        from . import ui
        w = ui.widget(name)
        if w is None:
            w = _named(name)
        return _ptr(w)

    findLayout = findControl
    findMenuItem = findControl
    findWindow = findControl

    @staticmethod
    def fullName(ptr):
        import shiboken6
        from PySide6 import QtCore
        o = shiboken6.wrapInstance(int(ptr), QtCore.QObject)
        return o.objectName()

    @staticmethod
    def getCurrentParent():
        return None

    @staticmethod
    def dpiScale(v):
        return v

    @staticmethod
    def addWidgetToMayaLayout(*a):
        return None


def _named(name):
    """Maya UI names that toolanim panels play: the time slider, the channel box, the graph editor."""
    from . import app
    a = app()
    if a is None:
        return None
    m = {"timeControl1": getattr(a, "timeline", None), "mainChannelBox": getattr(a, "channelbox", None),
         "MayaWindow": a, "graphEditor1": getattr(a, "graph", None),
         "graphEditor1GraphEd": getattr(getattr(a, "graph", None), "canvas", None),
         "modelPanel4": getattr(a, "viewport", None)}
    return m.get(str(name).split("|")[-1])


class M3dView:
    @staticmethod
    def active3dView():
        return M3dView()

    def refresh(self, *a, **k):
        from . import cmds
        cmds.refresh()

    def widget(self):
        from . import app
        return _ptr(getattr(app(), "viewport", None))

    def portWidth(self):
        from . import app
        return getattr(app(), "viewport").width()

    def portHeight(self):
        from . import app
        return getattr(app(), "viewport").height()


v1 = _stub_module("maya.OpenMayaUI", {"MQtUtil": MQtUtil, "M3dView": M3dView})
v2 = _stub_module("maya.api.OpenMayaUI", {"MQtUtil": MQtUtil, "M3dView": M3dView})
