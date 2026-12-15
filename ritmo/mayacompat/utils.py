"""maya.utils"""
import logging


def executeDeferred(fn, *args, **kw):
    from PySide6 import QtCore
    from .ui import _safe, _run
    if callable(fn):
        QtCore.QTimer.singleShot(0, lambda: _safe(fn, *args, **kw) if not kw else _safe(lambda: fn(*args, **kw)))
    elif fn:
        QtCore.QTimer.singleShot(0, lambda: _safe(_run, fn))


def executeInMainThreadWithResult(fn, *args, **kw):
    return fn(*args, **kw) if callable(fn) else None


def processIdleEvents():
    from PySide6 import QtWidgets
    QtWidgets.QApplication.processEvents()


class MayaGuiLogHandler(logging.Handler):
    def emit(self, record):
        print(self.format(record))
