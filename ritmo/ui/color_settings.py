"""Maya's Color Settings window (Windows > Settings/Preferences > Color Settings).

Tabs Interface / 3D Views / Animation with a row per colour: name, swatch (click: colour chooser), a
brightness slider like Maya's, and a reset arrow. A preset menu at the top (Maya Default, Maya Dark, Maya Light,
Maya Classic, High Contrast), Import / Export of the palette as JSON. Every change is live and saved.
"""
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt
from . import theme


class _Swatch(QtWidgets.QToolButton):
    def __init__(self):
        super().__init__()
        self.setFixedSize(56, 18)
        self.setFocusPolicy(QtCore.Qt.NoFocus)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self._c = QtGui.QColor()

    def set_color(self, c):
        self._c = QtGui.QColor(c)
        self.setToolTip(self._c.name())
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.fillRect(r, self._c)
        p.setPen(QtGui.QColor(20, 20, 20))
        p.drawRect(r)
        p.end()


class _ColorRow(QtWidgets.QWidget):
    edited = QtCore.Signal(str, str)          # key, #rrggbb

    def __init__(self, key, label):
        super().__init__()
        self.key = key
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 4, 1)
        lay.setSpacing(6)
        self.label = QtWidgets.QLabel(label)
        self.label.setMinimumWidth(190)
        self.label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.swatch = _Swatch()
        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)   # Maya: the slider is the colour's value
        self.slider.setRange(0, 255)
        self.slider.setMinimumWidth(120)
        self.hex = QtWidgets.QLineEdit()
        self.hex.setFixedWidth(70)
        self.hex.setValidator(QtGui.QRegularExpressionValidator(QtCore.QRegularExpression("#?[0-9a-fA-F]{6}")))
        self.reset = QtWidgets.QToolButton()
        self.reset.setText("\u21ba")
        self.reset.setToolTip("Reset to the preset's colour")
        for w in (self.label, self.swatch, self.slider, self.hex, self.reset):
            lay.addWidget(w)
        self.swatch.clicked.connect(self._pick)
        self.slider.valueChanged.connect(self._slide)
        self.hex.editingFinished.connect(self._typed)
        self.reset.clicked.connect(lambda: theme.reset_color(self.key))
        self.sync()

    def sync(self):
        c = theme.qcolor(self.key)
        self.swatch.set_color(c)
        self.slider.blockSignals(True)
        self.slider.setValue(c.value())
        self.slider.blockSignals(False)
        if not self.hex.hasFocus():
            self.hex.setText(c.name())
        modified = c.name() != theme._preset_colors(theme.preset_name()).get(self.key, theme.DEFAULTS[self.key])
        f = self.label.font(); f.setItalic(modified); self.label.setFont(f)

    def _emit(self, c):
        self.swatch.set_color(c)
        self.hex.setText(c.name())
        self.edited.emit(self.key, c.name())

    def _pick(self):
        old = theme.qcolor(self.key)
        dlg = QtWidgets.QColorDialog(old, self)
        dlg.setWindowTitle(self.label.text())
        dlg.currentColorChanged.connect(lambda c: self._emit(c))          # live, like Maya
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            self._emit(old)

    def _slide(self, v):
        c = theme.qcolor(self.key)
        h, s, _v, a = c.getHsv()
        self._emit(QtGui.QColor.fromHsv(max(h, 0), s, v, a))

    def _typed(self):
        t = self.hex.text().strip()
        if not t.startswith("#"):
            t = "#" + t
        c = QtGui.QColor(t)
        if c.isValid() and c.name() != theme.get(self.key):
            self._emit(c)


class ColorSettings(QtWidgets.QDialog):
    """Non-modal: the scene keeps working while colours change."""
    _instance = None

    @classmethod
    def show_for(cls, parent):
        if cls._instance is None:
            cls._instance = cls(parent)
        cls._instance.show(); cls._instance.raise_(); cls._instance.activateWindow()
        return cls._instance

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Color Settings")
        self.setObjectName("colorSettings")
        self.resize(560, 620)
        self._pending = {}
        self._timer = QtCore.QTimer(self, singleShot=True, interval=120)   # slider drags: one restyle per pause
        self._timer.timeout.connect(self._commit)
        outer = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Preset:"))
        self.preset = QtWidgets.QComboBox()
        self.preset.addItems(list(theme.PRESETS))
        self.preset.setToolTip("Load a whole palette (your changes to the current one are replaced)")
        self.preset.activated.connect(lambda i: theme.apply_preset(self.preset.itemText(i)))
        top.addWidget(self.preset, 1)
        outer.addLayout(top)

        self.tabs = QtWidgets.QTabWidget()
        self.rows = []
        for group, items in theme.GROUPS:
            page = QtWidgets.QWidget()
            v = QtWidgets.QVBoxLayout(page)
            v.setContentsMargins(4, 6, 4, 6)
            v.setSpacing(2)
            if group == "Interface":
                v.addLayout(self._font_row())
            if group == "3D Views":
                self.gradient = QtWidgets.QCheckBox("Use gradient background")
                self.gradient.toggled.connect(lambda on: theme.set_option("vp_use_gradient", on))
                v.addWidget(self.gradient)
            for key, label, _d in items:
                r = _ColorRow(key, label)
                r.edited.connect(self._queue)
                self.rows.append(r)
                v.addWidget(r)
            v.addStretch(1)
            sc = QtWidgets.QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QtWidgets.QFrame.NoFrame)
            sc.setWidget(page)
            self.tabs.addTab(sc, group)
        outer.addWidget(self.tabs, 1)

        bot = QtWidgets.QHBoxLayout()
        for text, fn in (("Import…", self._import), ("Export…", self._export), ("Reset to Preset", self._reset_all)):
            b = QtWidgets.QPushButton(text); b.clicked.connect(fn); bot.addWidget(b)
        bot.addStretch(1)
        close = self.close_btn = QtWidgets.QPushButton("Close"); close.clicked.connect(self.close); bot.addWidget(close)
        outer.addLayout(bot)

        theme.notifier.changed.connect(self.sync)
        self.sync()

    def _font_row(self):
        h = QtWidgets.QHBoxLayout()
        lab = QtWidgets.QLabel("Interface font size")
        lab.setMinimumWidth(190); lab.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.font_size = DragInt()
        self.font_size.setRange(9, 18)
        self.font_size.setSuffix(" px")
        self.font_size.valueChanged.connect(lambda v: theme.set_option("ui_font_size", v))
        h.addWidget(lab); h.addWidget(self.font_size); h.addStretch(1)
        return h

    # ---------------------------------------------------------------- changes
    def _queue(self, key, value):
        self._pending[key] = value
        self._timer.start()

    def _commit(self):
        p, self._pending = self._pending, {}
        if not p:
            return
        items = list(p.items())
        for k, v in items[:-1]:
            theme.set_color(k, v, save=False)
        theme.set_color(*items[-1])          # the last one saves, restyles and notifies

    def sync(self):
        name = theme.preset_name()
        self.preset.blockSignals(True)
        if self.preset.findText("Custom") < 0 and name == "Custom":
            self.preset.addItem("Custom")
        self.preset.setCurrentText(name)
        self.preset.blockSignals(False)
        self.gradient.blockSignals(True); self.gradient.setChecked(bool(theme.option("vp_use_gradient")))
        self.gradient.blockSignals(False)
        self.font_size.blockSignals(True); self.font_size.setValue(int(theme.option("ui_font_size")))
        self.font_size.blockSignals(False)
        for r in self.rows:
            r.sync()

    def _reset_all(self):
        name = theme.preset_name()
        theme.apply_preset(name if name in theme.PRESETS else "Maya Default")

    def _export(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Colors", "toolanim_colors.json", "JSON (*.json)")
        if path:
            theme.export_file(path)

    def _import(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import Colors", "", "JSON (*.json)")
        if path:
            try:
                theme.import_file(path)
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Import Colors", "Could not read %s:\n%s" % (path, e))
