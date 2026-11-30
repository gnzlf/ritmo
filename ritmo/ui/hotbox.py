"""Maya space bar: a quick tap maximizes / restores the pane under the mouse (from a single pane it opens the
four views); holding it shows the hotbox, every menu of the menu bar around the cursor."""
import time

from PySide6 import QtCore, QtGui, QtWidgets

TAP_S = 0.22                     # Maya: a press shorter than this is a tap


class Hotbox(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__(app, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint | QtCore.Qt.WindowStaysOnTopHint)
        self.app = app
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
        self.buttons = []

    def build(self):
        for b in self.buttons:
            b.deleteLater()
        self.buttons = []
        menus = [a for a in self.app.menuBar().actions() if a.menu() is not None and a.isVisible()]
        n = len(menus)
        cols = min(6, max(1, (n + 1) // 2))
        bw, bh, gap = 112, 26, 6
        for i, a in enumerate(menus):
            b = QtWidgets.QPushButton(a.text().replace("&", ""), self)
            b.setStyleSheet("QPushButton { background: #4b4b4b; color: #eee; border: 1px solid #222; border-radius: 3px; }"
                            "QPushButton:hover { background: #5285a6; }")
            b.setFixedSize(bw, bh)
            r, c = divmod(i, cols)
            b.move(c * (bw + gap), r * (bh + gap) + (14 if r else 0))
            b.clicked.connect(lambda _=False, m=a.menu(), bb=b: m.popup(bb.mapToGlobal(QtCore.QPoint(0, bh))))
            b.show()
            self.buttons.append(b)
        rows = (n + cols - 1) // cols
        self.resize(cols * (bw + gap), rows * (bh + gap) + 14)

    def show_at(self, gpos):
        self.build()
        self.move(gpos - QtCore.QPoint(self.width() // 2, self.height() // 2))
        self.show()
        self.raise_()


class SpaceBar(QtCore.QObject):
    """Application event filter for the space bar (text fields keep their spaces)."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.t0 = None
        self.hotbox = Hotbox(app)
        self.timer = QtCore.QTimer(self); self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._hold)
        QtWidgets.QApplication.instance().installEventFilter(self)

    def _typing(self):
        w = QtWidgets.QApplication.focusWidget()
        return isinstance(w, (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit,
                              QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox)) and \
            (not isinstance(w, QtWidgets.QComboBox) or w.isEditable())

    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease) and e.key() == QtCore.Qt.Key_Space \
                and not e.modifiers() and not self._typing() and QtWidgets.QApplication.activeWindow() in (self.app, self.hotbox, None):
            if e.isAutoRepeat():
                return True
            if t == QtCore.QEvent.KeyPress:
                self.t0 = time.perf_counter()
                self.timer.start(int(TAP_S * 1000))
                return True
            self.timer.stop()
            if self.hotbox.isVisible():
                QtCore.QTimer.singleShot(0, self.hotbox.hide)
            elif self.t0 is not None and time.perf_counter() - self.t0 < TAP_S + 0.15:
                self.tap()
            self.t0 = None
            return True
        if t == QtCore.QEvent.ShortcutOverride and getattr(e, "key", lambda: None)() == QtCore.Qt.Key_Space \
                and not e.modifiers() and not self._typing():
            e.accept()
            return True
        return False

    def _hold(self):
        if self.t0 is not None:
            self.hotbox.show_at(QtGui.QCursor.pos())

    def tap(self):
        """Maximize / restore the pane under the mouse (Maya)."""
        host = getattr(self.app, "panes", None)
        if host is None:
            return
        w = QtWidgets.QApplication.widgetAt(QtGui.QCursor.pos())
        slot = None
        while w is not None:
            s = getattr(w, "slot", None)
            if s is not None and w in host.panels.values():
                slot = s
                break
            w = w.parentWidget()
        if slot is not None:
            host.set_active(slot)
        host.toggle_maximize()
