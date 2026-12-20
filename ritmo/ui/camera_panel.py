"""Maya's camera Attribute Editor: every attribute of the camera shape (Arnold's included), in the same sections.

Cameras made here are nodes of the scene: their attributes take keys (right click > Set Key) and the colours of the
fields are the Channel Box's. For the perspective view and the cameras read from a file the values are edits on top of
what the file has (yellow); they are saved with the scene and go back to Maya. Reset removes them."""
import math

from PySide6 import QtCore, QtGui, QtWidgets

from ..core import cameramodel as cm
from .attr_editor import Section, _paint_swatch, _swatch
from .dragfield import DragInt, DragSpin, dragging

PAIRS = {"cameraAperture": ("Camera Aperture (inch)", ["horizontalFilmAperture", "verticalFilmAperture"]),
         "filmOffset": ("Film Offset", ["horizontalFilmOffset", "verticalFilmOffset"]),
         "shake": ("Shake", ["horizontalShake", "verticalShake"]),
         "filmTranslate": ("Film Translate", ["filmTranslateH", "filmTranslateV"]),
         "filmRollPivot": ("Film Roll Pivot", ["horizontalRollPivot", "verticalRollPivot"]),
         "pan": ("Pan", ["horizontalPan", "verticalPan"]),
         "tumblePivot": ("Tumble Pivot", ["tumblePivotX", "tumblePivotY", "tumblePivotZ"]),
         "aiUvRemap": ("UV Remap", ["aiUvRemapR", "aiUvRemapG", "aiUvRemapB"]),
         "aiLensTiltAngle": ("Lens Tilt Angle", ["aiLensTiltAngleX", "aiLensTiltAngleY"]),
         "aiLensShift": ("Lens Shift", ["aiLensShiftX", "aiLensShiftY"]),
         "aiRayOrigin": ("Ray Origin", ["aiRayOriginX", "aiRayOriginY", "aiRayOriginZ"]),
         "aiRayDirection": ("Ray Direction", ["aiRayDirectionX", "aiRayDirectionY", "aiRayDirectionZ"])}
COLORS = {"backgroundColor": "Background Color", "displayGateMaskColor": "Gate Mask Color"}
# Maya's sections and order (AEcameraTemplateCommon.mel)
GROUPS = [
    ("Camera Attributes", 1, ["*controls", "*fov", "focalLength", "cameraScale", "bestFitClippingPlanes", "nearClipPlane",
                              "farClipPlane"]),
    ("Frustum Display Controls", 0, ["displayCameraNearClip", "displayCameraFarClip", "displayCameraFrustum"]),
    ("Film Back", 1, ["cameraAperture", "*aspect", "lensSqueezeRatio", "filmFit", "filmFitOffset", "filmOffset",
                      "shakeEnabled", "shake", "shakeOverscanEnabled", "shakeOverscan", "preScale", "filmTranslate",
                      "filmRollPivot", "filmRollValue", "filmRollOrder", "postScale"]),
    ("Depth of Field", 1, ["depthOfField", "focusDistance", "fStop", "focusRegionScale"]),
    ("Output Settings", 0, ["renderable", "image", "mask", "depth", "depthType", "transparencyBasedDepth", "threshold"]),
    ("Environment", 0, ["backgroundColor"]),
    ("Special Effects", 0, ["shutterAngle", "motionBlurOverride"]),
    ("Display Options", 0, ["displayFilmGate", "displayResolution", "displayGateMask", "displayGateMaskOpacity",
                            "displayGateMaskColor", "displayFieldChart", "displaySafeAction", "displaySafeTitle",
                            "displayFilmPivot", "displayFilmOrigin", "overscan", "locatorScale"]),
    ("2D Pan/Zoom", 0, ["panZoomEnabled", "pan", "zoom", "renderPanZoom"]),
    ("Movement Options", 0, ["journalCommand", "centerOfInterest", "tumblePivot", "usePivotAsLocalSpace", "autoSetPivot",
                             "homeCommand"]),
    ("Orthographic Views", 0, ["orthographic", "orthographicWidth"]),
    ("Arnold", 0, ["aiTranslator", "aiExposure", "aiEnableDOF", "aiFocusDistance", "aiApertureSize", "aiApertureBlades",
                   "aiApertureBladeCurvature", "aiApertureRotation", "aiApertureAspectRatio", "aiUvRemap",
                   "aiRadialDistortion", "aiRadialDistortionType", "aiLensTiltAngle", "aiLensShift", "aiUseGlobalShutter",
                   "aiShutterStart", "aiShutterEnd", "aiShutterType", "aiRollingShutter", "aiRollingShutterDuration",
                   "aiUserOptions"]),
]
FIRST = {"bestFitClippingPlanes": "Auto Render Clip Plane", "depthType": "Depth Type",
         "filmFit": "Fit Resolution Gate", "journalCommand": "Undoable Movements", "renderPanZoom": "Render Pan/Zoom",
         "panZoomEnabled": "Enable 2D Pan/Zoom"}
LABEL = {"displayCameraNearClip": "Display Near Clip", "displayCameraFarClip": "Display Far Clip",
         "displayCameraFrustum": "Display Frustum", "nearClipPlane": "Near Clip Plane", "shutterAngle": "Shutter Angle"}
STEPS = {"focalLength": 0.5, "fStop": 0.1, "zoom": 0.05, "overscan": 0.05, "focusDistance": 1.0, "farClipPlane": 100.0}


def _all_groups():
    seen = set()
    for _t, _o, attrs in GROUPS:
        for a in attrs:
            seen.update(PAIRS[a][1] if a in PAIRS else [a + x for x in "RGB"] if a in COLORS else [a])
    rest = [a for a in cm.CATALOG if a not in seen]
    return GROUPS + [("Arnold: other translators", 0, [a for a in rest if a.startswith("ai")]),
                     ("Extra Attributes", 0, [a for a in rest if not a.startswith("ai")])]


class CameraPanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("camera:"))
        self.name = QtWidgets.QLineEdit(); self.name.setReadOnly(True)
        self.name.editingFinished.connect(self._rename)
        top.addWidget(self.name, 1)
        self.look_b = QtWidgets.QPushButton("Look Through"); self.look_b.clicked.connect(self._look)
        top.addWidget(self.look_b)
        self.edit_b = QtWidgets.QPushButton("Make Editable")
        self.edit_b.setToolTip("An editable copy of this camera, with its motion as keys")
        self.edit_b.clicked.connect(self._editable); top.addWidget(self.edit_b)
        self.reset_b = QtWidgets.QPushButton("Reset")
        self.reset_b.clicked.connect(self.reset); top.addWidget(self.reset_b)
        lay.addLayout(top)
        self.scroll = QtWidgets.QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        self.fields = {}
        self._updating = False
        self._cam_id = None
        self.rebuild()

    # ------------------------------------------------------------------ which camera
    def cam(self):
        """The camera selected, or the one the Attribute Editor shows (picked in the Outliner), else the one the
        viewport looks through."""
        s = self.app.scene
        inst = s.cam_rig()
        if inst is not None and getattr(self.app, "_ae_camera", None) is None and getattr(self.app, "selection", None):
            ri, n = self.app.selection[-1]
            if ri < len(s.rigs) and s.rigs[ri] is inst:
                nm = next((c["name"] for c in s.cams if n == c["name"] or n in (c["name"] + x for x in ("_group", "_aim", "_up"))), None)
                if nm:
                    return self.app._scene_camera(s.camera_names().index(nm))
        i = getattr(self.app, "_ae_camera", None)
        if i is not None and 0 <= i < len(s.cameras):
            sc = self.app.viewport.scene_cam
            if sc is not None and sc.name == s.cameras[i]["name"]:
                return self.app.viewport.cam
            c = self.app._scene_camera(i)
            if c is not None:
                return c
        if i == -1 and self.app.viewport.scene_cam is not None:
            return self.app.viewport.persp
        return self.app.viewport.cam

    def _index(self, cam):
        names = self.app.scene.camera_names()
        return names.index(cam.name) if cam.name in names else -1

    def _look(self):
        self.app.look_through(self._index(self.cam()))

    def _editable(self):
        self.app.editable_camera(self._index(self.cam()))

    def _rename(self):
        c = self.cam()
        if self._updating or not getattr(c, "native", False) or self.name.text() == c.name:
            return
        self.app.rename_camera(c.name, self.name.text())

    # ------------------------------------------------------------------ fields
    def _field(self, a):
        e = cm.CATALOG[a]
        t = e["type"]
        if t == "enum":
            f = QtWidgets.QComboBox(); f.addItems(e["enum"])
            f.currentIndexChanged.connect(lambda i, at=a: self._set(at, i))
        elif t == "bool":
            f = QtWidgets.QCheckBox()
            f.toggled.connect(lambda v, at=a: self._set(at, 1 if v else 0))
        elif t == "string":
            if e.get("choices"):
                f = QtWidgets.QComboBox(); f.addItems(e["choices"])
                f.currentTextChanged.connect(lambda v, at=a: self._set(at, v))
            else:
                f = QtWidgets.QLineEdit()
                f.editingFinished.connect(lambda at=a, w=f: self._set(at, w.text()) if w.isModified() else None)
        else:
            f = DragSpin(); f.setObjectName("noArrows"); f.setDecimals(0 if t == "int" else 4)
            f.setRange(max(-1e31, e.get("min", -1e31)), min(1e31, e.get("max", 1e31)))
            f.setSingleStep(STEPS.get(a, 1.0 if t == "int" else 0.01 if e.get("max", 2) <= 1 else 0.1))
            f.setKeyboardTracking(False)
            f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed); f.setMinimumWidth(44)
            f.valueChanged.connect(lambda v, at=a: self._set(at, float(v)))
            f.dragFinished.connect(self._drag_done)
            f.setToolTip("%s\nMiddle drag changes it (Shift: slowly, Ctrl: fast). Right click: keys" % a)
            f.lineEdit().setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            f.lineEdit().customContextMenuRequested.connect(lambda pos, at=a, w=f.lineEdit(): self._menu(at, w, pos))
        if t != "string" and not isinstance(f, DragSpin):
            f.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            f.customContextMenuRequested.connect(lambda pos, at=a, w=f: self._menu(at, w, pos))
            f.setToolTip(a)
        self.fields[a] = f
        return f

    def rebuild(self):
        self._updating = True
        self.fields = {}
        self.swatches = {}
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(1)
        for title, opened, attrs in _all_groups():
            if not attrs:
                continue
            sec = Section(title, expanded=bool(opened))
            for a in attrs:
                if a == "*controls":
                    self.controls = QtWidgets.QComboBox()
                    self.controls.addItems(["Camera", "Camera and Aim", "Camera, Aim and Up"])
                    self.controls.currentIndexChanged.connect(self._set_type)
                    sec.add("Controls", self.controls)
                elif a == "*fov":
                    f = self.fov = DragSpin(); f.setObjectName("noArrows"); f.setDecimals(2); f.setRange(0.01, 179.0)
                    f.setKeyboardTracking(False); f.dragFinished.connect(self._drag_done)
                    f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
                    f.valueChanged.connect(self._set_fov)
                    sec.add("Angle of View", f)
                elif a == "*aspect":
                    f = self.aspect = DragSpin(); f.setObjectName("noArrows"); f.setDecimals(3); f.setRange(0.01, 20.0)
                    f.setKeyboardTracking(False); f.dragFinished.connect(self._drag_done)
                    f.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
                    f.valueChanged.connect(self._set_aspect)
                    sec.add("Film Aspect Ratio", f)
                elif a in COLORS:
                    b = _swatch([0, 0, 0])
                    b.clicked.connect(lambda _=False, at=a: self._pick(at))
                    self.swatches[a] = b
                    sec.add(COLORS[a], b)
                elif a in PAIRS:
                    row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row)
                    h.setContentsMargins(0, 0, 0, 0); h.setSpacing(3)
                    for x in PAIRS[a][1]:
                        h.addWidget(self._field(x))
                    sec.add(PAIRS[a][0], row)
                else:
                    sec.add(FIRST.get(a) or LABEL.get(a) or cm.CATALOG[a]["nice"].replace("Ai ", "", 1), self._field(a))
            sec.head.toggled.connect(lambda on: self.refresh() if on else None)
            lay.addWidget(sec)
        # what this panel shows over any camera, and the render resolution
        sec = Section("Viewport (this panel)", expanded=False)
        vp = self.app.viewport
        for attr, label in (("show_film_gate", "Film Gate"), ("show_res_gate", "Resolution Gate"),
                            ("gate_mask", "Gate Mask"), ("show_dof", "Depth of field in the viewport")):
            c = QtWidgets.QCheckBox(); c.setChecked(bool(getattr(vp, attr)))
            c.toggled.connect(lambda v, at=attr: (vp.set_camera_display(at, v), self.app.vpanel.sync()))
            self.fields["_" + attr] = c
            sec.add(label, c)
        op = DragSpin(); op.setObjectName("noArrows"); op.setRange(0, 1); op.setSingleStep(0.05)
        op.setValue(vp.gate_mask_opacity)
        op.valueChanged.connect(lambda v: (setattr(vp, "gate_mask_opacity", float(v)), vp.update()))
        sec.add("Gate Mask Opacity", op)
        sw = _swatch(vp.gate_mask_color)
        sw.clicked.connect(lambda _=False, b=sw: self._mask_color(b))
        sec.add("Gate Mask Color", sw)
        row = QtWidgets.QWidget(); h = QtWidgets.QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
        r = getattr(self.app.scene, "render_resolution", None) or [1920, 1080, 16 / 9.0, 1.0]
        self.res_w = DragInt(); self.res_w.setRange(16, 16384); self.res_w.setValue(int(r[0]))
        self.res_h = DragInt(); self.res_h.setRange(16, 16384); self.res_h.setValue(int(r[1]))
        for b in (self.res_w, self.res_h):
            b.setObjectName("noArrows"); b.setKeyboardTracking(False); b.valueChanged.connect(self._res)
            h.addWidget(b)
        sec.add("Resolution (render)", row)
        lay.addWidget(sec)
        lab = QtWidgets.QLabel("Middle drag over a number changes it: Shift slowly, Ctrl fast. 2D Pan/Zoom: hold \\ and "
                               "drag with the middle button to pan, the left or right button to zoom.")
        lab.setWordWrap(True); lab.setStyleSheet("color: #9a9a9a; padding: 6px;")
        lay.addWidget(lab)
        lay.addStretch(1)
        self.scroll.setWidget(w)
        self._updating = False
        self.refresh()

    # ------------------------------------------------------------------ values
    def refresh(self):
        if not self.isVisible() and self._cam_id is not None:
            return
        cam = self.cam()
        native = bool(getattr(cam, "native", False))
        self._cam_id = id(cam)
        s = self.app.scene
        p = cam.params()
        ov = {} if native else cam.overrides()
        self._updating = True
        if not self.name.hasFocus():
            self.name.setText(cam.name)
        self.name.setReadOnly(not native)
        self.edit_b.setVisible(not native and self._index(cam) >= 0)
        self.reset_b.setToolTip("Every attribute back to Maya's default" if native else
                                "Back to the camera of the file (removes the edits)")
        self.controls.setEnabled(native)
        self.controls.setCurrentIndex(["camera", "aim", "up"].index((s.cam(cam.name) or {}).get("type", "camera")) if native else 0)
        if not (dragging() and self.fov.hasFocus()):
            self.fov.setValue(math.degrees(2 * math.atan(p["horizontalFilmAperture"] * cm.INCH / 2 * p["cameraScale"]
                                                         / max(p["focalLength"], 1e-6))))
        self.aspect.setValue(p["horizontalFilmAperture"] / max(p["verticalFilmAperture"], 1e-9))
        for a, b in self.swatches.items():
            _paint_swatch(b, [p[a + x] for x in "RGB"])
        ri, inst = (cam._rig() if native else (None, None))
        from .theme import CHANGED, KEYED, KEYED_ON
        for a, f in self.fields.items():
            if a.startswith("_"):
                f.blockSignals(True); f.setChecked(bool(getattr(self.app.viewport, a[1:]))); f.blockSignals(False)
                continue
            if not f.isVisible() and self.isVisible():
                continue                                          # folded section: filled in when it is opened
            v = p[a]
            f.blockSignals(True)
            if isinstance(f, QtWidgets.QComboBox):
                f.setCurrentIndex(f.findText(str(v)) if a in cm.STRINGS else int(v))
            elif isinstance(f, QtWidgets.QCheckBox):
                f.setChecked(bool(v))
            elif isinstance(f, QtWidgets.QLineEdit):
                if not f.hasFocus():
                    f.setText(str(v))
            elif abs(f.value() - float(v)) > 5e-5:
                f.setValue(float(v))
            css = "color: #f0d050;" if a in ov else ""
            if native and a not in cm.STRINGS:
                cid = "%s.%s" % (cam.name, a)
                c = inst.curves.get(cid)
                col = CHANGED if (ri, cid) in s.pending else None if not (c and c.keys) else \
                    KEYED_ON if c.key_at(s.frame) else KEYED
                css = "" if col is None else "background: rgb(%d,%d,%d); color: #141414;" % col
            if f.styleSheet() != css:
                f.setStyleSheet(css)
            f.blockSignals(False)
        self._updating = False

    def _changed(self):
        """After an edit; while a number is being dragged only the viewport and the Channel Box follow."""
        if getattr(self.cam(), "native", False):
            self.app.pose_changed(not dragging())
        self.app.viewport.update()
        if not dragging():
            self.app.vpanel.sync()
        self.refresh()

    def _drag_done(self):
        self._changed()

    def _set(self, attr, v):
        if self._updating:
            return
        self.app.scene.checkpoint()
        self.cam().overrides()[attr] = v
        self._changed()

    def _set_fov(self, deg):
        if self._updating:
            return
        p = self.cam().params()
        self._set("focalLength", p["horizontalFilmAperture"] * cm.INCH / 2 * p["cameraScale"] / math.tan(math.radians(deg) / 2))

    def _set_aspect(self, v):
        if not self._updating:
            self._set("horizontalFilmAperture", self.cam().params()["verticalFilmAperture"] * v)

    def _set_type(self, i):
        c = self.cam()
        if self._updating or not getattr(c, "native", False):
            return
        self.app.scene.set_camera_type(c.name, ("camera", "aim", "up")[i])
        self.app._after_cameras(c.name)

    def _pick(self, a):
        p = self.cam().params()
        q = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*[max(0.0, min(1.0, float(p[a + x]))) for x in "RGB"]),
                                            self, COLORS[a])
        if q.isValid():
            self.app.scene.checkpoint()
            ov = self.cam().overrides()
            for x, v in zip("RGB", (q.redF(), q.greenF(), q.blueF())):
                ov[a + x] = float(v)
            self._changed()

    def _menu(self, a, w, pos):
        """Maya: right click on an attribute."""
        cam = self.cam()
        m = QtWidgets.QMenu(self)
        s = self.app.scene
        if getattr(cam, "native", False):
            ri, inst = cam._rig()
            cid = "%s.%s" % (cam.name, a)
            c = inst.curves.get(cid)

            def do(fn):
                s.checkpoint(); fn(); self.app.pose_changed(True); self.refresh()
            m.addAction("Set Key", lambda: do(lambda: s.set_key(ri, [cid])))
            d = m.addAction("Delete Key", lambda: do(lambda: s.delete_keys(ri, [cid])))
            d.setEnabled(bool(c and c.key_at(s.frame)))

            def brk():
                v = s.current_value(ri, cid)
                inst.curves.pop(cid, None); s.pending.pop((ri, cid), None)
                inst.static[cid] = v
                s.invalidate()
            b = m.addAction("Break Connections (remove its animation)", lambda: do(brk))
            b.setEnabled(bool(c and c.keys))
            m.addSeparator()
        m.addAction("Default Value" if getattr(cam, "native", False) else "Remove This Edit",
                    lambda: (s.checkpoint(), self.cam().overrides().pop(a, None), self._changed()))
        m.exec(w.mapToGlobal(pos))

    def reset(self):
        self.app.scene.checkpoint()
        self.cam().overrides().clear()
        self._changed()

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
