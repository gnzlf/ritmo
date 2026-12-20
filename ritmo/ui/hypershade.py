"""Hypershade (Maya: Windows > Rendering Editors > Hypershade): the Create list with every Maya and Arnold node, the
browser (materials, textures, utilities of the scene), the node graph of what is selected and the attributes of the
node picked in it. Networks that came from the Maya shot are shown as they are there; changing one keeps the change
as an edit of that node, applied in Maya to the same node."""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from ..core import materials as mt
from ..core import shadenet as sn
from .nodeattrs import ColorButton, CreateTree, NodeAttrs  # noqa: F401  (ColorButton: used by others)
from .shadegraph import ShadeGraph

ROLE = QtCore.Qt.UserRole + 1


_SWATCH = {}


def swatch(v, size=56):
    key = (v.get("texture"), tuple(round(float(x), 3) for x in (v.get("color") or [0.7] * 3)[:3]), bool(v.get("pbr")), size)
    if key not in _SWATCH:
        _SWATCH[key] = _swatch(v, size)
    return _SWATCH[key]


def _swatch(v, size):
    """Maya-like material ball: the colour shaded as a sphere (the texture when there is one)."""
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtGui.QColor(43, 43, 43))
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    r = QtCore.QRectF(4, 4, size - 8, size - 8)
    tex = v.get("texture")
    if tex and os.path.exists(tex.replace("<UDIM>", "1001")):
        img = QtGui.QImage(tex.replace("<UDIM>", "1001"))
        if not img.isNull():
            path = QtGui.QPainterPath(); path.addEllipse(r)
            p.setClipPath(path)
            p.drawImage(r, img.scaled(size, size, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation))
            p.setClipping(False)
            tex = True
        else:
            tex = None
    c = [max(0, min(255, int(x * 255))) for x in (v.get("color") or [0.7, 0.7, 0.7])[:3]]
    g = QtGui.QRadialGradient(r.center() + QtCore.QPointF(-size * 0.15, -size * 0.18), size * 0.6)
    if tex is True:
        g.setColorAt(0.0, QtGui.QColor(255, 255, 255, 90)); g.setColorAt(1.0, QtGui.QColor(0, 0, 0, 150))
    else:
        hi = QtGui.QColor(*[min(255, x + 90) for x in c]) if v.get("pbr") else QtGui.QColor(*[min(255, x + 40) for x in c])
        g.setColorAt(0.0, hi); g.setColorAt(0.55, QtGui.QColor(*c))
        g.setColorAt(1.0, QtGui.QColor(*[int(x * 0.25) for x in c]))
    p.setPen(QtCore.Qt.NoPen); p.setBrush(g); p.drawEllipse(r)
    p.end()
    return QtGui.QIcon(pm)


class Hypershade(QtWidgets.QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._extra = {}                               # shaders of clicked meshes, by name
        self.setWindowTitle("Hypershade")
        self.resize(1280, 760)
        self.setWindowFlag(QtCore.Qt.WindowContextHelpButtonHint, False)
        self.setWindowFlag(QtCore.Qt.WindowMaximizeButtonHint, True)
        self._node = None                              # the node whose attributes are shown
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(4, 4, 4, 4)
        bar = QtWidgets.QHBoxLayout()
        lay.addLayout(bar)

        def tb(text, tip, fn):
            b = QtWidgets.QToolButton(); b.setText(text); b.setToolTip(tip); b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        tb("Lambert", "Create a Maya lambert material", lambda: self.create("lambert"))
        tb("aiStandardSurface", "Create an Arnold aiStandardSurface material", lambda: self.create("aiStandardSurface"))
        bar.addSpacing(10)
        tb("Assign", "Assign the material to the selected objects (or selected faces in face mode)", self.assign_sel)
        tb("Select Objects", "Select the objects that use the material", self.select_users)
        bar.addSpacing(10)
        tb("Duplicate", "Duplicate the material", self.duplicate)
        tb("Delete", "Delete the material (its objects go back to their own shader)", self.delete)
        bar.addSpacing(10)
        tb("Graph Selected", "Graph the materials of the selected objects", lambda: self.sync_selection(True))
        tb("Graph Material", "Graph the network of the material picked in the browser", self.graph_current)
        tb("Rearrange", "Lay the graph out again", lambda: self.graph.arrange())
        self.read_btn = tb("Read Networks from Maya", "This scene was read before toolanim kept the shading nodes: read them now (runs Maya in the background)", self.read_networks)
        bar.addStretch(1)
        self.filter = QtWidgets.QLineEdit(); self.filter.setPlaceholderText("Filter materials…")
        self.filter.textChanged.connect(self.refresh); self.filter.setMaximumWidth(200)
        bar.addWidget(self.filter)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        lay.addWidget(split, 1)
        self.create_tree = CreateTree()
        self.create_tree.chosen.connect(self.create)
        split.addWidget(self.create_tree)
        mid = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        left = QtWidgets.QWidget(); ll = QtWidgets.QVBoxLayout(left); ll.setContentsMargins(0, 0, 0, 0)
        self.tabs = QtWidgets.QTabBar(); self.tabs.addTab("Materials"); self.tabs.addTab("Scene Shaders")
        self.tabs.addTab("Textures"); self.tabs.addTab("Utilities")
        self.tabs.currentChanged.connect(self.refresh)
        ll.addWidget(self.tabs)
        self.list = QtWidgets.QListWidget()
        self.list.setViewMode(QtWidgets.QListView.IconMode); self.list.setIconSize(QtCore.QSize(56, 56))
        self.list.setGridSize(QtCore.QSize(96, 86)); self.list.setResizeMode(QtWidgets.QListView.Adjust)
        self.list.setMovement(QtWidgets.QListView.Static); self.list.setWordWrap(True)
        self.list.currentItemChanged.connect(lambda *_: self._list_picked())
        self.list.itemDoubleClicked.connect(lambda _it: self.assign_sel())
        self.list.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        ll.addWidget(self.list, 1)
        mid.addWidget(left)
        self.graph = ShadeGraph(self.app)
        self.graph.picked.connect(self._graph_picked)
        self.graph.changed.connect(self._graph_changed)
        self.graph.assign.connect(lambda n: (self._show(n), self.assign_sel()))
        self.graph.select_objects.connect(lambda n: (self._show(n), self.select_users()))
        mid.addWidget(self.graph)
        mid.setSizes([210, 470])
        split.addWidget(mid)
        self.attr_scroll = QtWidgets.QScrollArea(); self.attr_scroll.setWidgetResizable(True)
        split.addWidget(self.attr_scroll)
        split.setSizes([190, 730, 360]); split.setStretchFactor(1, 1)
        self.refresh()

    # ------------------------------------------------------------------ lists
    def scene_shaders(self):
        """Shaders that came with the sets / rigs (from the viewport's meshes), by name."""
        s, out = self.app.scene, {}
        for g in getattr(self.app.viewport, "mesh_gpu", []) or []:
            mats = g.get("materials") or []
            if not mats:
                continue
            ns = (self.app.viewport.mat_target(g) or (None, None))[1]
            for md in mats:
                nm = md.get("name")
                if nm:
                    nm = sn.canon(s, nm, ns)
                    if nm not in out:
                        out[nm] = md
        return out

    def refresh(self, *_):
        s = self.app.scene
        cur = self.current_name()
        self.list.blockSignals(True)
        self.list.clear()
        flt = self.filter.text().lower()
        if self.tabs.currentIndex() == 0:
            entries = [(m["name"], mt.look(s, m), m["type"] + (" (shot shader)" if m.get("ref") else "")) for m in s.materials]
        elif self.tabs.currentIndex() == 1:
            entries = [(nm, mt.resolve(s, dict(md, name=nm)), (sn.node_type(s, nm) or "") + " from the shot (edit to change it)")
                       for nm, md in sorted(self.scene_shaders().items())]
        else:
            entries = []
            for nm in sorted(sn.names(s), key=str.lower):
                t = sn.ntype(sn.node_type(s, nm) or "")
                if t is None or t.is_material or t.name == "shadingEngine":
                    continue
                if ("Texture" in t.group[1]) == (self.tabs.currentIndex() == 2):
                    from ..core import shadeeval as ev
                    v = {"texture": ev.file_path(s, nm) or None} if t.name in ("file", "aiImage") else {"color": [x / 255.0 for x in type_rgb(t.name)]}
                    entries.append((nm, v, t.name))
        for nm, v, tip in entries:
            if flt and flt not in nm.lower():
                continue
            it = QtWidgets.QListWidgetItem(swatch(v), nm)
            it.setData(ROLE, nm); it.setToolTip("%s\n%s · %d object(s)" % (nm, tip, len(mt.users(s, nm))))
            self.list.addItem(it)
            if nm == cur:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        self.read_btn.setVisible(self._needs_networks())
        self._list_picked()

    def _list_picked(self):
        nm = self.current_name()
        if nm is not None or self._node is None or not sn.exists(self.app.scene, self._node):
            self._node = nm
        self.show_attrs()

    def current_name(self):
        it = self.list.currentItem() if hasattr(self, "list") else None
        return it.data(ROLE) if it is not None else None

    def current(self, adopt=False):
        """The selected material; a shot shader becomes editable (a toolanim edit of it) when adopt."""
        nm = self.current_name()
        if nm is None:
            return None
        s = self.app.scene
        m = mt.get(s, nm)
        if m is None and adopt:
            md = self.scene_shaders().get(nm)
            if md is not None:
                s.checkpoint()
                m = mt.adopt(s, md)
        return m

    # ------------------------------------------------------------------ actions
    def _changed(self, refresh=True):
        mt.bump(self.app.scene)
        self.app.viewport.update()
        if refresh:
            it = self.list.currentItem()
            m = self.current()
            if it is not None and m is not None:
                it.setIcon(swatch(mt.look(self.app.scene, m)))

    def create(self, typ):
        s = self.app.scene
        if not sn.is_material(typ) or typ == "displacementShader":
            nm = self.graph.create(typ)
            self._show(nm)
            self.app.status.showMessage("Created %s %s" % (typ, nm), 3000)
            return nm
        s.checkpoint()
        nm = mt.new(s, typ)["name"] if typ in mt.TYPES else sn.create(s, typ)
        self.tabs.setCurrentIndex(0)
        self.refresh()
        self._select(nm)
        if self._targets():
            self.assign_sel()
        self.graph_current()
        self.app.status.showMessage("Created %s %s" % (typ, nm), 3000)
        return nm

    def _select(self, name):
        for i in range(self.list.count()):
            if self.list.item(i).data(ROLE) == name:
                self.list.setCurrentRow(i)
                return True
        return False

    def duplicate(self):
        m = self.current(adopt=True)
        if m is None:
            return
        self.app.scene.checkpoint()
        d = mt.duplicate(self.app.scene, m["name"])
        d.pop("ref", None)
        self.tabs.setCurrentIndex(0)
        self.refresh(); self._select(d["name"])

    def delete(self):
        nm = self.current_name()
        if nm is None or mt.get(self.app.scene, nm) is None:
            return
        self.app.scene.checkpoint()
        mt.delete(self.app.scene, nm)
        self._changed(False)
        self.refresh(); self.graph.rebuild()

    def rename(self):
        m = self.current(adopt=False)
        if m is None or m.get("ref"):
            self.app.status.showMessage("Shot shaders keep their name (Maya finds them by it)", 3000)
            return
        nm, ok = QtWidgets.QInputDialog.getText(self, "Rename", "Material name", text=m["name"])
        if ok and nm and nm != m["name"]:
            self.app.scene.checkpoint()
            if not mt.rename(self.app.scene, m["name"], nm.strip()):
                self.app.status.showMessage("A node named %s already exists" % nm, 3000)
            self.refresh(); self._select(nm.strip()); self.graph_current()

    def _menu(self, pos):
        m = QtWidgets.QMenu(self)
        m.addAction("Assign Material to Selection", self.assign_sel)
        m.addAction("Select Objects with Material", self.select_users)
        m.addSeparator()
        m.addAction("Rename…", self.rename)
        m.addAction("Duplicate", self.duplicate)
        m.addAction("Delete", self.delete)
        m.exec(self.list.mapToGlobal(pos))

    def _targets(self):
        """What the selection assigns to: [(target, faces or None)]."""
        app, s, vp = self.app, self.app.scene, self.app.viewport
        out = []
        comp = getattr(app, "model_comp", None)
        if comp and getattr(app, "model_mode", "object") == "face" and comp.get("items"):
            return [(["model", comp["name"]], sorted(comp["items"]))]
        if vp.set_sel is not None and not app.selection:
            si, path = vp.set_sel[:2]
            if si < len(s.sets):
                return [(["set", s.sets[si].get("name", ""), p], None)
                        for p in dict.fromkeys(g["path"] for g in vp._set_meshes(si, path))]
        mr = s.model_rig()
        for ri, name in app.selection:
            inst = s.rigs[ri]
            if inst is mr:
                out.append((["model", name], None))
                continue
            if getattr(inst.rig, "is_light_rig", False) or getattr(inst.rig, "is_cam_rig", False) or getattr(inst.rig, "is_warp_rig", False) or getattr(inst.rig, "is_constraint_rig", False):
                continue
            meshes = inst.rig.meshes
            mine = []
            for m in meshes:
                pk = m.get("pick") or (m.get("src") or {}).get("pick")
                if pk is not None and name in list(pk.get("names", [])):
                    mine.append(m)
                elif "inf_nodes" in m and getattr(inst, "pick_map", None):
                    if any(x is not None and getattr(inst.pick_map.get(x.name), "name", None) == name
                           for x in m["inf_nodes"]):
                        mine.append(m)
            for m in (mine or meshes):
                t = ["rig", inst.namespace, m.get("name")]
                if (t, None) not in out:
                    out.append((t, None))
        return out

    def assign_sel(self):
        m = self.current(adopt=True)
        if m is None:
            self.app.status.showMessage("Pick a material first", 2500)
            return
        tg = self._targets()
        if not tg:
            self.app.status.showMessage("Select objects (or faces in face mode) to assign %s" % m["name"], 3000)
            return
        s = self.app.scene
        s.checkpoint()
        for t, faces in tg:
            mt.assign(s, t, m["name"], faces)
        self._changed(False)
        self.refresh()
        self.app.status.showMessage("Assigned %s to %d object(s)" % (m["name"], len(tg)), 3000)

    def select_users(self):
        nm = self.current_name()
        if nm is None:
            return
        s = self.app.scene
        mr = s.model_rig()
        mri = s.rigs.index(mr) if mr is not None else -1
        models = [a["target"][1] for a in mt.users(s, nm) if a["target"][0] == "model"]
        if models and mri >= 0:
            self.app.set_selection([(mri, n) for n in models])
        n = len(mt.users(s, nm))
        self.app.status.showMessage("%s: %d object(s) use it%s" % (nm, n, "" if models or not n else
                                                                    " (set / character meshes)"), 3000)

    # ------------------------------------------------------------------ attributes
    def show_attrs(self):
        nm = self._node
        if nm is None:
            w = QtWidgets.QLabel("Select an object, a material or a node of the graph.")
            w.setAlignment(QtCore.Qt.AlignTop); w.setMargin(8); w.setWordWrap(True)
        else:
            w = NodeAttrs(self.app, nm, self._shader(nm), title=True)
            w.edited.connect(self.node_changed)
            w.picked.connect(self._show)
        self.attr_scroll.setWidget(w)

    def _show(self, name):
        """Attributes of a node; it is picked in the graph too when it is there."""
        self._node = name
        self.show_attrs()
        self.graph._quiet = True
        self.graph.select(name)
        self.graph._quiet = False
        self.list.blockSignals(True)
        if not self._select(name):
            self.list.setCurrentItem(None)
        self.list.blockSignals(False)

    def _graph_picked(self, name):
        if name != self._node:
            self._show(name)

    def _graph_changed(self):
        n = self._node
        self.list.blockSignals(True)
        self.refresh()
        self.list.blockSignals(False)
        self._node = n if n is not None and sn.exists(self.app.scene, n) else None
        self.show_attrs()

    def graph_current(self):
        nm = self.current_name() or self._node
        if nm is not None:
            self.graph.show_network([nm])
            self.graph.select(nm)

    def _shader(self, nm):
        md = self._extra.get(nm)
        return md if md is not None else self.scene_shaders().get(nm, {}) if not sn.exists(self.app.scene, nm) else {}

    def node_changed(self, name):
        """An attribute was changed (here or in the Attribute Editor): swatches and wires follow."""
        s = self.app.scene
        if sn.exists(s, name) and name not in self.graph.members and not self.graph.members:
            self.graph.show_network([name])
        self.graph.node_changed(name)
        for i in range(self.list.count()):
            nm = self.list.item(i).data(ROLE)
            if sn.is_material(sn.node_type(s, nm) or "") and (nm == name or name in sn.upstream(s, nm)):
                self.list.item(i).setIcon(swatch(mt.look(s, nm)))
        if self._node == name and not isinstance(self.sender(), NodeAttrs):
            self.show_attrs()

    def sync_selection(self, force=False):
        """Show the materials of what is selected (Maya: Graph Materials on Selected Objects)."""
        mats = selected_shaders(self.app)
        if not mats:
            return
        names = [nm for nm, _md in mats]
        for nm, md in mats:
            self._extra[nm] = md
        if force or self.graph.roots != [n for n in names[:12] if sn.exists(self.app.scene, n)] or not self.graph.members:
            self.graph.show_network(names[:12])
        if self.current_name() in names:
            self._node = self.current_name()
            self.graph.select(self._node)
            return
        nm = names[0]
        tab = 0 if mt.get(self.app.scene, nm) is not None and not mt.get(self.app.scene, nm).get("ref") else 1
        if self.tabs.currentIndex() != tab:
            self.tabs.setCurrentIndex(tab)                       # refreshes the list
        if self.filter.text():
            self.filter.clear()
        if not self._select(nm):
            self.refresh(); self._select(nm)
        self._node = nm
        self.show_attrs()
        self.graph.select(nm)
        it = self.list.currentItem()
        if it is not None:
            self.list.scrollToItem(it)

    # ------------------------------------------------------------------ networks of scenes read by older versions
    def _sources(self):
        """[(Maya file, namespace or None)] whose networks are not in the scene yet."""
        s, b = self.app.scene, sn.base(self.app.scene)
        shot = (getattr(s, "maya_reference", None) or {}).get("scene")
        if shot:
            return [] if b else [(shot, None)]
        out = []
        for r in s.rigs:
            src = getattr(r, "source", None) or ((getattr(getattr(r.rig, "prog", None), "compiler", None) and
                                                  (getattr(r.rig.prog.compiler, "data", None) or {}).get("source")) or None)
            if src and str(src).lower().endswith((".ma", ".mb")) and not any(n.startswith(r.namespace + ":") for n in b):
                out.append((src, r.namespace))
        return out

    def _needs_networks(self):
        return any(os.path.exists(p) for p, _ns in self._sources())

    def read_networks(self):
        import threading
        import time
        from .. import mayashot
        todo, s = self._sources(), self.app.scene
        dlg = QtWidgets.QProgressDialog("Reading the shading networks with Maya…", None, 0, 0, self)
        dlg.setWindowTitle("Hypershade"); dlg.setMinimumDuration(0); dlg.show()
        errs = []
        for p, ns in todo:
            box = {}

            def run():
                try:
                    box["net"] = mayashot.export_shading(p)
                except Exception as e:
                    box["err"] = str(e)
            th = threading.Thread(target=run, daemon=True); th.start(); t0 = time.time()
            while th.is_alive():
                dlg.setLabelText("%s\nReading its materials with Maya…  (%ds)" % (os.path.basename(p), time.time() - t0))
                QtWidgets.QApplication.processEvents(); th.join(0.1)
            if "err" in box:
                errs.append("%s: %s" % (os.path.basename(p), box["err"]))
            else:
                sn.merge_base(s, box["net"], ns)
        dlg.close()
        self.refresh(); self.sync_selection(True)
        if errs:
            QtWidgets.QMessageBox.warning(self, "Hypershade", "\n".join(errs))


def type_rgb(typ):
    from .nodeattrs import type_color
    c = type_color(typ)
    return c.red(), c.green(), c.blue()


MaterialAttrs = NodeAttrs           # the Attribute Editor shows the same editor


def selected_shaders(app):
    """[(name, shader)] of the object that is selected: a mesh, an object of a set, a model, or the mesh that was
    clicked to select its control. What the Hypershade assigned to it comes first, like the viewport draws it."""
    s, vp = app.scene, app.viewport
    out = {}

    def named(nm, md=None, ns=None):
        nm = sn.canon(s, nm, ns) if nm else nm
        if nm and nm not in out:
            out[nm] = md or {}

    def gpu(g):
        tgt = vp.mat_target(g)
        whole = mt.assigned(s, tgt)[0] if tgt else None
        if whole:
            named(whole)
            return
        mats = g.get("materials") or []
        ns = tgt[1] if tgt else None
        for grp in g.get("groups") or []:
            if 0 <= grp[2] < len(mats):
                named(mats[grp[2]].get("name"), mats[grp[2]], ns)
        if not g.get("groups") and len(mats) == 1:
            named(mats[0].get("name"), mats[0], ns)

    sel = list(app.selection or [])
    if vp.set_sel is not None and not sel:
        for g in vp._set_meshes(*vp.set_sel[:2]):
            gpu(g)
        return list(out.items())
    mr = s.model_rig()
    if sel and mr is not None and s.rigs[sel[-1][0]] is mr:
        whole, faces = mt.assigned(s, ["model", sel[-1][1]])
        for nm in ([whole] if whole else []) + sorted(set(faces.values())):
            named(nm)
        return list(out.items())
    geo = [tuple(x) for x in (getattr(app, "geo_selection", None) or [])] if getattr(app, "_last_sel_kind", "") == "geo" else []
    if not geo and sel:
        c = getattr(app, "geo_clicked", None)
        geo = [tuple(c)] if c and c[0] == sel[-1][0] else []
    for key in geo[-1:]:
        g = next((g for g in vp.mesh_gpu if not g.get("static") and (g["ri"], g["mi"]) == key), None)
        if g is not None:
            gpu(g)
    return list(out.items())


def open_hypershade(app):
    hs = getattr(app, "_hypershade", None)
    if hs is None:
        hs = app._hypershade = Hypershade(app)
    else:
        hs.refresh()
    if not app.scene.materials and hs.tabs.currentIndex() == 0:
        hs.tabs.setCurrentIndex(1)                     # nothing made here yet: the shot's own shaders
    hs.show(); hs.raise_()
    hs.sync_selection()
    return hs
