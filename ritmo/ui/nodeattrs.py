"""The attributes of any Maya / Arnold shading node, as Maya's Attribute Editor lays them out: every attribute has its
field and a map button (what is connected to it, or Create Render Node). Used by the Hypershade and the Attribute Editor."""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragSpin
from ..core import materials as mt
from ..core import shadenet as sn

IMAGES = "Images (*.png *.jpg *.jpeg *.tif *.tiff *.tga *.exr *.hdr *.tx *.psd);;All (*)"
FILE_ATTRS = {"fileTextureName", "filename", "lutFilename", "osoFile"}
# rarely touched attributes every material / texture has: in a folded section
EXTRA = {"hardwareColor", "hardwareShader", "matteOpacityMode", "matteOpacity", "refractionLimit", "refractiveIndex", "refractions",
         "hideSource", "surfaceThickness", "shadowAttenuation", "lightAbsorbance", "chromaticAberration", "materialAlphaGain",
         "reflectionLimit", "uvFilterSize", "aiEnableMatte", "aiMatteColor", "aiMatteColorA", "colorProfile", "workingSpace",
         "colorManagementConfigFileEnabled", "colorManagementConfigFilePath", "colorManagementEnabled", "ignoreColorSpaceFileRules",
         "useHardwareTextureCycling", "startCycleExtension", "endCycleExtension", "byCycleIncrement", "useCache", "useMaximumRes",
         "uvTileProxyQuality", "preFilter", "preFilterRadius", "explicitUvTiles", "baseExplicitUvTilePosition", "fileTextureNamePattern",
         "enable1", "aiCurveImplicitUvs", "aovPrefix", "shadowColor", "dielectricPriority", "normalCameraUsedAsBump"}
COMMON = ["color", "transparency", "ambientColor", "incandescence", "normalCamera", "diffuse", "translucence", "translucenceDepth",
          "translucenceFocus"]
SPEC = ["eccentricity", "specularRollOff", "cosinePower", "roughness", "highlightSize", "whiteness", "spreadX", "spreadY", "fresnelRefractiveIndex",
        "angle", "specularColor", "reflectivity", "reflectedColor", "anisotropicReflectivity"]
BALANCE = ["exposure", "defaultColor", "colorGain", "colorOffset", "alphaGain", "alphaOffset", "alphaIsLuminance"]
EFFECTS = ["filter", "filterOffset", "invert", "colorRemap"]
PREFIX = [("base", "Base"), ("diffuse", "Base"), ("metalness", "Base"), ("specular", "Specular"), ("transmi", "Transmission"),
          ("subsurface", "Subsurface"), ("coat", "Coat"), ("sheen", "Sheen"), ("emission", "Emission"), ("thinFilm", "Thin Film"),
          ("thinWalled", "Geometry"), ("opacity", "Geometry"), ("normalCamera", "Geometry"), ("tangent", "Geometry")]
NICE = {"normalCamera": "Bump Mapping", "fileTextureName": "Image Name", "filename": "Image Name", "specularIOR": "IOR", "uvCoord": "UV Coord",
        "Kd": "Weight", "KdColor": "Color", "repeatUV": "Repeat UV", "rotateUV": "Rotate UV", "noiseUV": "Noise UV", "wrapU": "Wrap U", "wrapV": "Wrap V"}


def nice(a):
    return NICE.get(a) or mt.nice(a.rpartition("_")[2] if "_" in a else a)


def sections(typ):
    """[(title, [plug names], open)] of a node type."""
    t = sn.ntype(typ)
    ins = [k for k, a in t.attrs.items() if "i" in a.io and not a.parent and a.kind not in ("message", "other", "matrix")]
    out, used = [], set()

    def add(title, names, opened=True):
        names = [n for n in names if n in ins and n not in used]
        used.update(names)
        if names:
            out.append((title, names, opened))
    extra = [n for n in ins if n in EXTRA or n.startswith(("vr", "ptex", "hdr", "aiUse", "aiFilter", "aiMip", "aiAuto"))]
    used.update(extra)
    if typ in ("lambert", "blinn", "phong", "phongE", "anisotropic"):
        add("Common Material Attributes", COMMON)
        add("Specular Shading", SPEC)
        add("Special Effects", ["glowIntensity", "specularGlow"], False)
    elif typ in ("standardSurface", "aiStandardSurface"):
        groups = {}
        for n in ins:
            g = next((g for p, g in PREFIX if n.startswith(p)), "Advanced")
            groups.setdefault(g, []).append(n)
        for g in ("Base", "Specular", "Transmission", "Subsurface", "Coat", "Sheen", "Emission", "Thin Film", "Geometry", "Advanced"):
            add(g, groups.get(g, []), g in ("Base", "Specular", "Geometry"))
    elif "colorGain" in t.attrs:
        tail = set(BALANCE + EFFECTS + ["uvCoord"])
        first = ["fileTextureName", "colorSpace", "uvTilingMode", "filterType"]
        add("File Attributes" if typ == "file" else "%s Attributes" % mt.nice(typ), first + [n for n in ins if n not in tail])
        add("Color Balance", BALANCE, typ == "file")
        add("Effects", EFFECTS, False)
        add("UV Coordinates", ["uvCoord"], False)
    else:
        add("%s Attributes" % mt.nice(typ), ins)
    add("Extra Attributes", ins, False)
    used.difference_update(extra)
    add("Extra Attributes", extra, False)
    return out


class ColorButton(QtWidgets.QPushButton):
    changed = QtCore.Signal(list)

    def __init__(self, rgb):
        super().__init__()
        self.setFixedSize(64, 20)
        self.set(rgb)
        self.clicked.connect(self._pick)

    def set(self, rgb):
        self.rgb = [float(x) for x in list(rgb)[:3]]
        c = QtGui.QColor.fromRgbF(*[min(1.0, max(0.0, x)) for x in self.rgb])
        self.setStyleSheet("background: %s; border: 1px solid #222;" % c.name())

    def _pick(self):
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor.fromRgbF(*[min(1.0, max(0.0, x)) for x in self.rgb]), self, "Color")
        if c.isValid():
            self.set([c.redF(), c.greenF(), c.blueF()])
            self.changed.emit(self.rgb)


class _Spin(DragSpin):
    """The wheel scrolls the panel unless the field is being edited."""

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class _Combo(QtWidgets.QComboBox):
    def wheelEvent(self, e):
        e.ignore()


class NodeAttrs(QtWidgets.QWidget):
    """edited(name): a value or a connection changed. picked(name): the user wants to see a connected node."""
    edited = QtCore.Signal(str)
    picked = QtCore.Signal(str)

    def __init__(self, app, name, md=None, title=False):
        super().__init__()
        self.app, self.md, self.name, self.title = app, md or {}, name, title
        self.open = {}
        self.lay = QtWidgets.QVBoxLayout(self)
        self.lay.setContentsMargins(*((4, 4, 4, 4) if title else (0, 0, 0, 0)))
        self.lay.setSpacing(1)
        self.body = None
        self.rebuild()

    # ------------------------------------------------------------------ model
    @property
    def scene(self):
        return self.app.scene

    def known(self):
        return sn.exists(self.scene, self.name)

    def typ(self):
        if self.known():
            return sn.node_type(self.scene, self.name)
        return "aiStandardSurface" if self.md.get("pbr") else "lambert"

    def value(self, plug):
        if self.known():
            return sn.value(self.scene, self.name, plug)
        if plug in ("color", "baseColor"):               # a shader whose network was not read: what Maya showed
            return list(self.md.get("color") or [0.7] * 3)[:3]
        a = sn.attr(self.typ(), plug)[0]
        return a.default if a is not None else None

    def _ready(self):
        """Before the first change: an undo step, and a shot shader becomes editable."""
        self.scene.checkpoint()
        if not self.known():
            m = mt.adopt(self.scene, dict(self.md, name=self.name))
            sn.upgrade(self.scene, m)

    def _set(self, name, plug, v):
        if self.known() and self.value(plug) == v:
            return
        self._ready()
        sn.set_value(self.scene, name, plug, v)
        self._done(False)

    def _done(self, rebuild=True):
        self.app.viewport.update()
        if rebuild:
            QtCore.QTimer.singleShot(0, self.rebuild)
        self.edited.emit(self.name)
        hs = getattr(self.app, "_hypershade", None)
        if hs is not None and hs.isVisible() and not hs.isAncestorOf(self):
            hs.node_changed(self.name)

    # ------------------------------------------------------------------ widgets
    def rebuild(self):
        from .attr_editor import Section
        if self.body is not None:
            self.lay.removeWidget(self.body)
            self.body.deleteLater()
        self.body = QtWidgets.QWidget(self)
        lay = QtWidgets.QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        typ = self.typ()
        shot = self.name in sn.base(self.scene) or not self.known()
        head = QtWidgets.QLabel("%s<span style='color:#999'>%s%s</span>" % (
            "<b>%s</b> &nbsp; " % self.name if self.title else "", typ, " · from the shot" if shot else ""))
        head.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        head.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)      # long names do not widen the panel
        lay.addWidget(head)
        t = sn.ntype(typ)
        if t is None:
            lay.addWidget(QtWidgets.QLabel("A node of another plug-in: it goes back to Maya as it was."))
            lay.addStretch(1)
            self.lay.addWidget(self.body)
            return
        self._ins = sn.inputs(self.scene, self.name) if self.known() else {}
        for title, plugs, opened in sections(typ):
            opened = self.open.get(title, opened or any(p.startswith(tuple(plugs)) for p in self._ins) and title != "Extra Attributes")
            sec = Section(title, expanded=opened)

            def fill(on=True, sec=sec, plugs=plugs, title=title):
                self.open[title] = on
                if on and not sec.row:
                    for p in plugs:
                        self._row(sec, t.attrs[p], p)
            sec.head.toggled.connect(fill)
            if opened:
                fill()
            lay.addWidget(sec)
        lay.addStretch(1)
        self.lay.addWidget(self.body)

    def _row(self, sec, a, plug):
        if a.multi or a.kind == "compound":
            self._array(sec, a, plug)
            return
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(3)
        src = self._source(a, plug)
        if src:
            b = QtWidgets.QPushButton(src)
            b.setObjectName("aeConnected")
            b.setStyleSheet("background:#5d6b3d; color:#eee; text-align:left; padding:1px 5px;")
            b.setToolTip("Connected to %s: click to see that node" % src)
            b.clicked.connect(lambda *_, s=src: self.picked.emit(s.split(".")[0]))
            b.setMinimumWidth(40)
            b.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            h.addWidget(b, 1)
        else:
            h.addWidget(self._editor(a, plug), 1)
        if a.kind in ("color", "float", "float3", "float2"):
            m = QtWidgets.QToolButton()
            m.setText("▣" if src else "▦")
            m.setAutoRaise(True)
            m.setFixedWidth(20)
            m.setToolTip("Map: connect a texture or utility to %s" % nice(a.name))
            m.clicked.connect(lambda *_, b=m: self._map_menu(a, plug, bool(src)).exec(b.mapToGlobal(QtCore.QPoint(0, b.height()))))
            h.addWidget(m)
        w.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        w.customContextMenuRequested.connect(lambda pos: self._map_menu(a, plug, bool(src)).exec(w.mapToGlobal(pos)))
        w.setToolTip("%s.%s" % (self.name, plug))
        sec.add(nice(a.name), w)

    def _source(self, a, plug):
        s = self._ins.get(plug)
        if s is None and a.children:
            head = plug.rpartition(".")[0]
            for c in a.children:
                s = self._ins.get((head + "." if head else "") + c)
                if s:
                    return s
        return s

    def _editor(self, a, plug):
        v, k = self.value(plug), a.kind
        if k == "color":
            b = ColorButton(v or [0, 0, 0])
            b.changed.connect(lambda rgb: self._set(self.name, plug, [round(float(x), 6) for x in rgb]))
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            s = QtWidgets.QSlider(QtCore.Qt.Horizontal)          # Maya: the slider is the colour's value
            s.setRange(0, 1000)
            s.setValue(int(max(0.0, min(1.0, max(b.rgb))) * 1000))

            def slide():
                mx = max(b.rgb)
                x = s.value() / 1000.0
                b.set([c * x / mx for c in b.rgb] if mx > 1e-6 else [x] * 3)
                self._set(self.name, plug, [round(c, 6) for c in b.rgb])
            s.sliderReleased.connect(slide)
            h.addWidget(b)
            h.addWidget(s, 1)
            return w
        if k in ("float3", "float2"):
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(2)
            sp = []
            for x in list(v or [0.0] * sn.VEC[k])[:sn.VEC[k]]:
                f = self._spin(float(x), None, 3)
                f.valueChanged.connect(lambda *_: self._set(self.name, plug, [y.value() for y in sp]))
                sp.append(f)
                h.addWidget(f, 1)
            return w
        if k == "bool":
            c = QtWidgets.QCheckBox()
            c.setChecked(bool(v))
            c.toggled.connect(lambda on: self._set(self.name, plug, int(on)))
            return c
        if k == "enum" and a.enum:
            c = _Combo()
            for lab, val in a.enum:
                c.addItem(lab, val)
            i = c.findData(int(v or 0))
            c.setCurrentIndex(max(0, i))
            c.currentIndexChanged.connect(lambda i: self._set(self.name, plug, c.itemData(i)))
            return c
        if k == "string":
            return self._string(a, plug, v)
        f = self._spin(float(v or 0.0), a.range, 0 if k in ("int", "enum") else 3)
        f.valueChanged.connect(lambda x: self._set(self.name, plug, int(x) if k in ("int", "enum") else round(float(x), 6)))
        lo, hi = (a.range[2], a.range[3]) if a.range and None not in a.range[2:] else (a.range[0], a.range[1]) if a.range else (None, None)
        if k != "float" or lo is None or hi is None or hi <= lo or hi - lo > 1e4:
            return f
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        f.setFixedWidth(66)
        s = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        s.setRange(0, 1000)
        s.setValue(int((float(v or 0.0) - lo) / (hi - lo) * 1000))
        s.sliderMoved.connect(lambda x: (f.blockSignals(True), f.setValue(lo + (hi - lo) * x / 1000.0), f.blockSignals(False)))
        f.valueChanged.connect(lambda x: s.setValue(int((x - lo) / (hi - lo) * 1000)))
        s.sliderReleased.connect(lambda: self._set(self.name, plug, round(lo + (hi - lo) * s.value() / 1000.0, 4)))
        h.addWidget(f)
        h.addWidget(s, 1)
        return w

    def _spin(self, v, rng, dec):
        f = _Spin()
        f.setDecimals(dec)
        f.setSingleStep(0.05 if dec else 1)
        lo, hi = (rng[0], rng[1]) if rng else (None, None)
        f.setRange(-1e7 if lo is None else lo, 1e7 if hi is None else hi)
        f.setValue(v)
        f.setKeyboardTracking(False)
        f.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        f.setMinimumWidth(40)
        return f

    def _string(self, a, plug, v):
        e = QtWidgets.QLineEdit(v or "")
        e.editingFinished.connect(lambda: e.text().strip() != (self.value(plug) or "") and self._path(plug, e.text().strip()))
        if a.name not in FILE_ATTRS:
            return e
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        e.setPlaceholderText("image file")
        b = QtWidgets.QToolButton()
        b.setText("…")

        def browse():
            p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Texture", os.path.dirname(e.text()) if e.text() else "", IMAGES)
            if p:
                e.setText(p)
                self._path(plug, p)
        b.clicked.connect(browse)
        h.addWidget(e, 1)
        h.addWidget(b)
        return w

    def _path(self, plug, p):
        if plug not in FILE_ATTRS:
            return self._set(self.name, plug, p)
        from .textures import udim_pattern
        q = udim_pattern(p)                              # tex.1001.png with more tiles: UV Tiling Mode UDIM
        self._ready()
        if self.typ() == "file":
            sn.set_value(self.scene, self.name, "uvTilingMode", 3 if "<UDIM>" in q else 0)
            sn.set_value(self.scene, self.name, plug, q)
            if self.name in sn.base(self.scene) and "fileTextureNamePattern" in sn.values(self.scene, self.name):
                sn.set_value(self.scene, self.name, "fileTextureNamePattern", "")
        else:
            sn.set_value(self.scene, self.name, plug, q.replace("<UDIM>", "<udim>"))
        self._done(True)

    # ------------------------------------------------------------------ arrays: ramps, layers
    def _array(self, sec, a, plug):
        kids = sn.ntype(self.typ()).kids.get(a.name, []) if a.kind == "compound" else []
        ids = sn.elements(self.scene, self.name, plug) if self.known() else []
        if not a.multi:
            for c in kids:
                self._row(sec, c, c.name)
            return
        lab = QtWidgets.QLabel("<b>%s</b>" % nice(a.name))
        add = QtWidgets.QToolButton()
        add.setText("+ Add")
        add.clicked.connect(lambda: self._add_element(a, plug, kids, ids))
        sec.add("", lab)
        for i in ids[:40]:
            e = "%s[%d]" % (plug, i)
            if kids:
                sec.add("%d" % i, self._remove_button(e))
                for c in kids:
                    self._row(sec, c, "%s.%s" % (e, c.name))
            else:
                self._row(sec, a._replace(multi=False, name="%s[%d]" % (a.name, i)), e)
        sec.add("", add)

    def _remove_button(self, elem):
        b = QtWidgets.QToolButton()
        b.setText("Remove")
        shot = any(k.startswith(elem) for k in list((sn.base(self.scene).get(self.name) or {}).get("attrs") or {}))
        b.setEnabled(not shot)
        b.setToolTip("Entries that came from Maya stay: change their values" if shot else "Remove this entry")
        b.clicked.connect(lambda: self._remove_element(elem))
        return b

    def _add_element(self, a, plug, kids, ids):
        self._ready()
        i = (max(ids) + 1) if ids else 0
        if kids:
            for c in kids:
                if c.kind in sn.NUM or c.kind in sn.VEC:
                    v = c.default if c.default is not None else 0.0
                    if c.name.lower().endswith("position"):
                        v = 1.0 if ids else 0.0
                    if c.name.endswith("_Interp"):
                        v = 1
                    sn.set_value(self.scene, self.name, "%s[%d].%s" % (plug, i, c.name), v)
        else:
            sn.set_value(self.scene, self.name, "%s[%d]" % (plug, i), a.default if a.default is not None else 0.0)
        self._done()

    def _remove_element(self, elem):
        self._ready()
        for p in [p for p in sn.inputs(self.scene, self.name) if p.startswith(elem)]:
            sn.disconnect(self.scene, self.name, p)
        e = sn.edit(self.scene, self.name)
        for p in [p for p in e["attrs"] if p.startswith(elem)]:
            e["attrs"].pop(p)
        sn.bump(self.scene)
        self._done()

    # ------------------------------------------------------------------ connections
    def _map_menu(self, a, plug, linked):
        m = QtWidgets.QMenu(self)
        if linked:
            m.addAction("Break Connection", lambda: self.break_connection(a, plug))
            m.addSeparator()
        if a.kind in ("color", "float", "float3", "float2"):
            m.addAction("File Texture…", lambda: self.connect_file(a, plug))
            m.addAction("Create Render Node…", lambda: self.create_render_node(a, plug))
            same = [n for n in sn.names(self.scene) if n != self.name and sn.node_type(self.scene, n) != "shadingEngine"]
            sub = m.addMenu("Connect Existing")
            flt = sorted((n for n in same if not sn.is_material(sn.node_type(self.scene, n))
                          and sn.main_out(sn.node_type(self.scene, n))), key=str.lower)
            for n in flt[:60]:
                sub.addAction(n, lambda n=n: self.connect_node(n, plug))
            sub.setEnabled(bool(flt))
        m.addSeparator()
        m.addAction("Reset to Default", lambda: self._reset(a, plug))
        return m

    def _reset(self, a, plug):
        if a.default is not None:
            self._set(self.name, plug, a.default)
            self._done()

    def break_connection(self, a, plug):
        self._ready()
        head = plug.rpartition(".")[0]
        for p in [plug] + [(head + "." if head else "") + c for c in (a.children or ())]:
            sn.disconnect(self.scene, self.name, p)
        self._done()

    def connect_node(self, n, plug):
        self._ready()
        if not sn.connect(self.scene, n, sn.main_out(sn.node_type(self.scene, n)), self.name, plug):
            self.app.status.showMessage("%s cannot be connected to %s.%s" % (n, self.name, plug), 4000)
        self._done()

    def connect_new(self, typ, plug, path=None):
        """Create a node of that type and connect it (normal maps and heights go through a bump2d, as Maya does)."""
        self._ready()
        s = self.scene
        n = sn.create(s, typ)
        if path:
            from .textures import udim_pattern
            q = udim_pattern(path)
            sn.set_value(s, n, "filename" if typ == "aiImage" else "fileTextureName", q)
            if typ == "file" and "<UDIM>" in q:
                sn.set_value(s, n, "uvTilingMode", 3)
        src, dst = n, plug
        if plug == "normalCamera" and "outNormal" not in sn.ntype(typ).attrs and not typ.startswith("aiNormal") and typ != "aiBump2d":
            b = sn.create(s, "bump2d")
            sn.connect(s, n, sn.main_out(typ), b, "bumpValue")
            if path and "norm" in os.path.basename(path).lower():
                sn.set_value(s, b, "bumpInterp", 1)
                if typ == "file":
                    sn.set_value(s, n, "colorSpace", "Raw")
            src = b
        sn.connect(s, src, sn.main_out(sn.node_type(s, src)), self.name, dst)
        self._done()
        return n

    def connect_file(self, a, plug):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Texture", "", IMAGES)
        if p:
            self.connect_new("file", plug, p)

    def create_render_node(self, a, plug):
        d = CreateNodeDialog(self, "Create Render Node")
        if d.exec() and d.typ:
            self.connect_new(d.typ, plug)


# ------------------------------------------------------------------------------------------ the Create list
class CreateTree(QtWidgets.QWidget):
    """Every Maya and Arnold node by category, with a search field (Maya: the Create panel of the Hypershade)."""
    chosen = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Create: search a node…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._first)
        lay.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        lay.addWidget(self.tree, 1)
        groups = {}
        order = ["Surface", "Volumetric", "Volume", "Displacement", "2D Textures", "3D Textures", "Env Textures", "Other Textures", "Texture"]
        types = [t for t in sn.catalog().values() if t.group[0]]
        types.sort(key=lambda t: (t.group[0] != "Maya", order.index(t.group[1]) if t.group[1] in order else 99, t.group[1], t.name.lower()))
        for t in types:
            top = groups.get(t.group[0])
            if top is None:
                top = groups[t.group[0]] = QtWidgets.QTreeWidgetItem(self.tree, [t.group[0]])
                top.setExpanded(True)
            g = groups.get(t.group)
            if g is None:
                g = groups[t.group] = QtWidgets.QTreeWidgetItem(top, [t.group[1]])
            it = QtWidgets.QTreeWidgetItem(g, [t.name])
            it.setData(0, QtCore.Qt.UserRole, t.name)
            it.setForeground(0, QtGui.QBrush(type_color(t.name).lighter(150)))
        self.tree.itemClicked.connect(lambda it, _c: self._pick(it))

    def _pick(self, it):
        typ = it.data(0, QtCore.Qt.UserRole)
        if typ:
            self.chosen.emit(typ)
        else:
            it.setExpanded(not it.isExpanded())

    def _leaves(self):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                for k in range(top.child(j).childCount()):
                    yield top, top.child(j), top.child(j).child(k)

    def _filter(self, text):
        text = text.strip().lower()
        seen = {}
        for top, g, it in self._leaves():
            hit = text in it.text(0).lower()
            it.setHidden(not hit)
            seen[id(g)] = (g, seen.get(id(g), (g, False))[1] or hit)
        for g, hit in seen.values():
            g.setHidden(not hit)
            g.setExpanded(bool(text))

    def _first(self):
        text = self.search.text().strip().lower()
        hits = [it for _t, _g, it in self._leaves() if not it.isHidden()]
        if text and hits:
            hits.sort(key=lambda it: (it.text(0).lower() != text, not it.text(0).lower().startswith(text), len(it.text(0))))
            self.chosen.emit(hits[0].text(0))


class CreateNodeDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, title="Create Node"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(300, 440)
        self.typ = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.tree = CreateTree()
        lay.addWidget(self.tree)
        self.tree.chosen.connect(self._take)
        self.tree.search.setFocus()

    def _take(self, typ):
        self.typ = typ
        self.accept()


def type_color(typ):
    """Node Editor header colours: materials, textures, utilities, placement, shading groups."""
    t = sn.ntype(typ)
    if typ == "shadingEngine":
        return QtGui.QColor(74, 110, 74)
    if t is None:
        return QtGui.QColor(90, 90, 90)
    if t.is_material:
        return QtGui.QColor(62, 96, 132) if t.group[0] == "Maya" else QtGui.QColor(38, 112, 122)
    if typ.startswith("place"):
        return QtGui.QColor(118, 92, 52)
    if "Texture" in t.group[1]:
        return QtGui.QColor(128, 72, 62)
    return QtGui.QColor(94, 78, 122)
