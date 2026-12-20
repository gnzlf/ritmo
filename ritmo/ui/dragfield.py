"""Number fields with Maya's virtual slider: middle-drag left / right over the field changes the value, slowly with
Shift and fast with Ctrl. The whole drag is one undo step."""
import math

from PySide6 import QtCore, QtWidgets

from ..core.scene import Scene


def drag_step(value, decimals=3):
    """Change per pixel: follows the size of the number, so 0.5, 35 and 10000 are all comfortable to drag."""
    a = abs(float(value))
    return 0.01 if a < 10.0 else 10.0 ** (math.floor(math.log10(a)) - 2)


def speed(mods):
    return 0.1 if mods & QtCore.Qt.ShiftModifier else 10.0 if mods & QtCore.Qt.ControlModifier else 1.0


def begin():
    Scene._drag_undo = "armed"


def end():
    Scene._drag_undo = None


def dragging():
    return Scene._drag_undo is not None


class _Drag(QtCore.QObject):
    """Event filter on the line edit of a spin box."""

    def __init__(self, box):
        super().__init__(box)
        self.box = box
        self.x = None
        le = box.lineEdit()
        le.installEventFilter(self)
        box.installEventFilter(self)

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.MiddleButton:
            b = self.box
            if b.isReadOnly() or not b.isEnabled():
                return False
            b.interpretText()
            self.x = e.globalPosition().x()
            self.v = float(b.value())
            self.step = drag_step(self.v) if isinstance(b, QtWidgets.QDoubleSpinBox) else max(0.1, abs(self.v) * 0.005)
            b.lineEdit().setCursor(QtCore.Qt.SizeHorCursor)
            begin()
            return True
        if self.x is None:
            return False
        if t == QtCore.QEvent.MouseMove:
            x = e.globalPosition().x()
            b = self.box
            self.v += (x - self.x) * self.step * speed(e.modifiers())      # from pixel to pixel: the speed can change
            self.x = x
            self.v = max(float(b.minimum()), min(float(b.maximum()), self.v))
            b.setValue(self.v if isinstance(b, QtWidgets.QDoubleSpinBox) else int(round(self.v)))
            return True
        if t == QtCore.QEvent.MouseButtonRelease and e.button() == QtCore.Qt.MiddleButton \
                or t in (QtCore.QEvent.Hide, QtCore.QEvent.WindowDeactivate) and obj is self.box:
            self.x = None
            self.box.lineEdit().setCursor(QtCore.Qt.IBeamCursor)
            end()
            self.box.dragFinished.emit()
            return t == QtCore.QEvent.MouseButtonRelease
        return t == QtCore.QEvent.Wheel                  # the wheel turns by accident while its button is held


class DragSpin(QtWidgets.QDoubleSpinBox):
    dragFinished = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mmb = _Drag(self)


class DragInt(QtWidgets.QSpinBox):
    dragFinished = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mmb = _Drag(self)
