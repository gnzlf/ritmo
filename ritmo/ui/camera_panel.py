"""Camera Attributes (Maya's camera Attribute Editor): every optical / display attribute of the camera the
viewport looks through. Edits override the animated values from Maya and are saved with the scene; Reset
goes back to what Maya exported."""
from PySide6 import QtCore, QtGui, QtWidgets

from ..core import cameramodel as cm
from .attr_editor import Section, _swatch, _paint_swatch

GROUPS = [
    ("Camera Attributes", ["focalLength", "cameraScale", "nearClipPlane", "farClipPlane"]),
    ("Film Back", ["horizontalFilmAperture", "verticalFilmAperture", "filmFit", "horizontalFilmOffset",
                   "verticalFilmOffset", "overscan", "lensSqueezeRatio"]),
    ("2D Pan/Zoom", ["panZoomEnabled", "horizontalPan", "verticalPan", "zoom"]),
    ("Depth of Field", ["depthOfField", "focusDistance", "fStop", "focusRegionScale"]),
]
BOOLS = {"panZoomEnabled", "depthOfField"}
RANGES = {"focalLength": (2.5, 3500, 0.5), "fStop": (0.5, 64, 0.1), "zoom": (0.01, 100, 0.05), "overscan": (0.5, 5, 0.05),
          "focusDistance": (0.01, 1e6, 1.0), "focusRegionScale": (0.01, 100, 0.1), "nearClipPlane": (1e-4, 1e6, 0.1),
          "farClipPlane": (0.1, 1e8, 100), "lensSqueezeRatio": (0.1, 4, 0.05), "cameraScale": (0.01, 100, 0.05)}


class CameraPanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("camera:"))
        self.name = QtWidgets.QLineEdit(); self.name.setReadOnly(True)
        top.addWidget(self.name, 1)
        b = QtWidgets.QPushButton("Reset"); b.setToolTip("Back to the camera exported from Maya (removes the edits)")
        b.clicked.connect(self.reset); top.addWidget(b)
        lay.addLayout(top)
        self.scroll = QtWidgets.QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        self.fields = {}
        self._updating = False
        self._cam_id = None
        self.rebuild()

    def cam(self):
        return self.app.viewport.cam

    def rebuild(self):
        self._updating = True
        self.fields = {}
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(1)
        for title, attrs in GROUPS:
            sec = Section(title)
            for a in attrs:
                if a == "filmFit":
                    f = QtWidgets.QComboBox(); f.addItems(cm.FIT_NAMES)
                    f.currentIndexChanged.connect(lambda i, at=a: self._set(at, i))
                elif a in BOOLS:
                    f = QtWidgets.QCheckBox()
                    f.toggled.connect(lambda v, at=a: self._set(at, 1 if v else 0))
                else:
                    f = QtWidgets.QDoubleSpinBox(); f.setObjectName("noArrows"); f.setDecimals(4)
                    lo, hi, st = RANGES.get(a, (-1e6, 1e6, 0.01))
                    f.setRange(lo, hi); f.setSingleStep(st); f.setKeyboardTracking(False)
                    f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed); f.setMinimumWidth(60)
                    f.valueChanged.connect(lambda v, at=a: self._set(at, float(v)))
                self.fields[a] = f
                sec.add(cm.NICE.get(a, a), f)
            lay.addWidget(sec)
        # display: Maya panel / camera display options + the render resolution
        sec = Section("Display Options")
        vp = self.app.viewport
        for attr, label in (("show_film_gate", "Display Film Gate"), ("show_res_gate", "Display Resolution"),
                            ("gate_mask", "Display Gate Mask"), ("show_dof", "Depth of field in the viewport")):
            c = QtWidgets.QCheckBox(); c.setChecked(bool(getattr(vp, attr)))
            c.toggled.connect(lambda v, at=attr: (vp.set_camera_display(at, v), self.app.vpanel.sync()))
            self.fields["_" + attr] = c
            sec.add(label, c)
        op = QtWidgets.QDoubleSpinBox(); op.setObjectName("noArrows"); op.setRange(0, 1); op.setSingleStep(0.05)
        op.setValue(vp.gate_mask_opacity)
        op.valueChanged.connect(lambda v: (setattr(vp, "gate_mask_opacity", float(v)), vp.update()))
        sec.add("Gate Mask Opacity", op)
        sw = _swatch(vp.gate_mask_color)
        sw.clicked.connect(lambda _=False, b=sw: self._mask_color(b))
        sec.add("Gate Mask Color", sw)
        row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
        r = getattr(self.app.scene, "render_resolution", None) or [1920, 1080, 16 / 9.0, 1.0]
        self.res_w = QtWidgets.QSpinBox(); self.res_w.setRange(16, 16384); self.res_w.setValue(int(r[0]))
        self.res_h = QtWidgets.QSpinBox(); self.res_h.setRange(16, 16384); self.res_h.setValue(int(r[1]))
        for b in (self.res_w, self.res_h):
            b.setObjectName("noArrows"); b.setKeyboardTracking(False); b.valueChanged.connect(self._res)
            h.addWidget(b)
        sec.add("Resolution (render)", row)
        lay.addWidget(sec)
        lab = QtWidgets.QLabel("2D Pan/Zoom: hold \\ and drag with the middle button to pan, the left or right button to zoom "
                               "(mouse wheel zooms too). Edited values are drawn in yellow.")
        lab.setWordWrap(True); lab.setStyleSheet("color: #9a9a9a; padding: 6px;")
        lay.addWidget(lab)
        lay.addStretch(1)
        self.scroll.setWidget(w)
        self._updating = False
        self.refresh()

    def refresh(self):
        if not self.isVisible() and self._cam_id is not None:
            return
        cam = self.cam()
        self._cam_id = id(cam)
        self.name.setText(cam.name)
        p = cam.params()
        ov = cam.overrides()
        self._updating = True
        for a, f in self.fields.items():
            if a.startswith("_"):
                f.blockSignals(True); f.setChecked(bool(getattr(self.app.viewport, a[1:]))); f.blockSignals(False)
                continue
            f.blockSignals(True)
            if isinstance(f, QtWidgets.QComboBox):
                f.setCurrentIndex(int(p[a]))
            elif isinstance(f, QtWidgets.QCheckBox):
                f.setChecked(bool(p[a]))
            else:
                f.setValue(float(p[a]))
            f.setStyleSheet("color: #f0d050;" if a in ov else "")
            f.blockSignals(False)
        self._updating = False

    def _set(self, attr, v):
        if self._updating:
            return
        self.cam().overrides()[attr] = v
        self.app.viewport.update()
        self.app.vpanel.sync()
        self.refresh()

    def reset(self):
        self.cam().overrides().clear()
        self.app.viewport.update()
        self.app.vpanel.sync()
        self.refresh()

    def _res(self, _v=None):
        w, h = self.res_w.value(), self.res_h.value()
        self.app.scene.render_resolution = [w, h, w / float(h), 1.0]
        self.app.viewport.update()

    def _mask_color(self, b):
        vp = self.app.viewport
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*vp.gate_mask_color), self, "Gate mask colour")
        if q.isValid():
            vp.gate_mask_color = (q.redF(), q.greenF(), q.blueF())
            _paint_swatch(b, vp.gate_mask_color)
            vp.update()
