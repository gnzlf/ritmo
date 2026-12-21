"""Maya panel layouts: up to four panes (single, two side by side, two stacked, three, four), each one a viewport
with its own camera (persp / top / front / side / a shot camera) or an editor (Graph Editor, Dope Sheet, Outliner,
Node Editor) moved into the pane. The pane you last clicked is the active one (menus and tools act on it);
Shift+Space maximizes / restores it (Maya: space bar tap).
"""
from PySide6 import QtCore, QtGui, QtWidgets

LAYOUTS = [
    ("single", "Single Pane"),
    ("side", "Two Panes Side by Side"),
    ("stacked", "Two Panes Stacked"),
    ("three_top", "Three Panes Split Top"),
    ("three_left", "Three Panes Split Left"),
    ("four", "Four Panes"),
    ("persp_graph", "Persp / Graph"),
    ("persp_dope", "Persp / Dope Sheet"),
]
# H / V splitters of pane slots (Maya four view: top | persp / front | side)
STRUCT = {
    "single": 0,
    "side": ("H", [0, 1]),
    "stacked": ("V", [0, 1]),
    "three_top": ("V", [("H", [0, 1]), 2]),
    "three_left": ("H", [("V", [0, 1]), 2]),
    "four": ("V", [("H", [1, 0]), ("H", [2, 3])]),
    "persp_graph": ("V", [0, 1]),
    "persp_dope": ("V", [0, 1]),
}
DEFAULT_VIEWS = {0: "persp", 1: "top", 2: "front", 3: "side"}
EDITORS = ["Graph Editor", "Dope Sheet", "Outliner", "Node Editor"]


class EditorPane(QtWidgets.QWidget):
    """An editor living in a pane: a small panel bar (Panels menu) above the editor widget."""

    def __init__(self, host, slot, title, widget):
        super().__init__()
        self.host, self.slot, self.title, self.widget = host, slot, title, widget
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        bar = QtWidgets.QMenuBar(); bar.setNativeMenuBar(False)
        bar.setStyleSheet("QMenuBar { background: #444; color: #ddd; } QMenuBar::item { padding: 2px 8px; }")
        m = bar.addMenu("Panels")
        host.fill_panels_menu(m, slot)
        lab = QtWidgets.QLabel("  " + title); lab.setStyleSheet("color: #e8c070; background: #444;")
        top = QtWidgets.QHBoxLayout(); top.setContentsMargins(0, 0, 0, 0); top.setSpacing(0)
        top.addWidget(bar); top.addWidget(lab, 1)
        lay.addLayout(top)
        lay.addWidget(widget, 1)
        widget.show()


class PaneHost(QtWidgets.QWidget):
    def __init__(self, app, first_panel):
        super().__init__()
        self.app = app
        self.lay = QtWidgets.QVBoxLayout(self); self.lay.setContentsMargins(0, 0, 0, 0); self.lay.setSpacing(0)
        self.panels = {0: first_panel}       # slot -> ViewportPanel (created on demand)
        self.content = {}                    # slot -> editor title (else the slot shows its viewport)
        self.borrowed = {}                   # editor title -> (dock, widget)
        self.layout_name = "single"
        self.active = 0
        self.root = None
        self._max = None                     # (layout, slot) while a pane is maximized
        # Every pane lives in this one container for good and is only moved / shown / hidden: a QOpenGLWidget
        # that changes parent gets a new GL context and uploads the whole scene again (seconds on a production
        # shot). Maya switches layouts instantly because its panels are never rebuilt; neither are ours.
        self.area = QtWidgets.QWidget(self)
        self.area.installEventFilter(self)
        self.lay.addWidget(self.area, 1)
        self._holder = QtWidgets.QWidget(self)    # editors between two layouts (never GL widgets)
        self._holder.hide()
        self._struct = 0                     # the tree being shown (STRUCT entry, or a slot when maximized)
        self._fracs = {}                     # (layout, splitter path) -> fractions the user dragged
        self._handles = []
        self._editors = {}                   # slot -> EditorPane shown in it
        first_panel.setParent(self.area)
        first_panel.show()
        self.root = first_panel
        self.watch(first_panel, 0)

    # ------------------------------------------------------------------ panes
    def panel(self, slot):
        p = self.panels.get(slot)
        if p is None:
            from .viewport import Viewport
            from .viewpanel import ViewportPanel
            vp = Viewport(self.app)
            vp.poseEdited.connect(self.app.pose_changed)
            vp.tool = self.app.viewport.tool
            vp.space = self.app.viewport.space
            p = self.panels[slot] = ViewportPanel(self.app, vp, toolbox=False)
            p.setParent(self.area)
            p.hide()
            p.addActions(getattr(self.app, "vp_actions", []))     # F, A, 4-7... work in every pane
            if DEFAULT_VIEWS.get(slot, "persp") != "persp":
                vp.set_view(DEFAULT_VIEWS[slot])
            self.watch(p, slot)
            QtCore.QTimer.singleShot(60, lambda v=vp: self._frame_new(v))     # a new pane frames the scene
        return p

    def _frame_new(self, vp):
        sel = self.app.selection
        self.app.selection = []
        try:
            vp.frame_selection()
        finally:
            self.app.selection = sel

    def watch(self, panel, slot):
        panel.slot = slot
        # a click anywhere in the pane (its 3D view, its tool bar, a button) makes it the active pane, so the
        # pane's own menus and buttons act on it
        for w in [panel] + panel.findChildren(QtWidgets.QWidget):
            w.installEventFilter(self)

    def _slot_of(self, obj):
        for slot, p in self.panels.items():
            w = obj
            while w is not None:
                if w is p:
                    return slot
                w = w.parentWidget() if isinstance(w, QtWidgets.QWidget) else None
        return None

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.area:
            if t == QtCore.QEvent.Resize:
                self._apply_geometry()
            return False
        if t in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.FocusIn):
            slot = self._slot_of(obj)
            if slot is not None and slot != self.active:
                self.set_active(slot)
            if t == QtCore.QEvent.MouseButtonPress and slot is not None:
                vp = self.panels[slot].vp
                fw = QtWidgets.QApplication.focusWidget()
                # the pane's tool bar / menus: its 3D view takes the keyboard focus, so focus does not go back
                # to the pane used before when the menu closes
                if obj is not vp and (fw is None or any(fw is q.vp for q in self.panels.values())):
                    vp.setFocus(QtCore.Qt.MouseFocusReason)
        elif t == QtCore.QEvent.Enter:
            # Maya: hotkeys (F, A, 4, 5...) act on the panel under the mouse. Focus follows the mouse between
            # viewport panes, never away from a text field or an editor that has it
            for slot, p in self.panels.items():
                if p.vp is obj:
                    fw = QtWidgets.QApplication.focusWidget()
                    if fw is not obj and (fw is None or any(fw is q.vp for q in self.panels.values())) \
                            and QtWidgets.QApplication.mouseButtons() == QtCore.Qt.NoButton \
                            and QtWidgets.QApplication.activePopupWidget() is None:
                        obj.setFocus(QtCore.Qt.MouseFocusReason)
                    break
        return False

    def set_active(self, slot):
        p = self.panels.get(slot)
        if p is None or self.content.get(slot):
            return
        self.active = slot
        if self.app.viewport is not p.vp:
            self.app.viewport = p.vp
            self.app.vpanel = p
            if hasattr(self.app, "camera_panel"):
                self.app.camera_panel.refresh()
        for s_, q in self.panels.items():
            q.setProperty("activePane", "true" if s_ == slot else "false")
            q.vp.active_pane = (s_ == slot)

    def _widget(self, slot):
        title = self.content.get(slot)
        if title:
            return self._editor_pane(slot, title)
        return self.panel(slot)

    def _editor_pane(self, slot, title):
        from . import mayalayout
        if title not in self.borrowed:
            dock = mayalayout.docks(self.app).get(title)
            if dock is None:
                return self.panel(slot)
            w = dock.widget()
            dock.setWidget(QtWidgets.QLabel("  (shown in a viewport pane)"))
            dock.hide()
            self.borrowed[title] = (dock, w)
        ep = self._editors.get(slot)
        if ep is not None and ep.title == title:
            return ep
        if ep is not None:
            self._drop_editor(slot)
        ep = EditorPane(self, slot, title, self.borrowed[title][1])
        ep.setParent(self.area)
        self._editors[slot] = ep
        return ep

    def _drop_editor(self, slot):
        ep = self._editors.pop(slot, None)
        if ep is None:
            return
        ep.widget.setParent(self._holder)      # the editor itself survives (it goes back to its dock or a pane)
        ep.hide()
        ep.deleteLater()

    def _return_editor(self, title):
        dock, w = self.borrowed.pop(title)
        dock.setWidget(w)

    def _slots(self, st):
        if isinstance(st, int):
            return [st]
        return [x for it in st[1] for x in self._slots(it)]

    # ------------------------------------------------------------------ geometry (no splitters: nothing reparents)
    HANDLE = 4

    def _show_struct(self, st):
        """Show the panes of a layout tree and hide the rest; their places are set by _apply_geometry."""
        self._struct = st
        slots = self._slots(st)
        for s_ in list(self._editors):
            if s_ not in slots or self.content.get(s_) != self._editors[s_].title:
                self._drop_editor(s_)
        for t in list(self.borrowed):
            if t not in [self.content.get(s_) for s_ in slots]:
                self._return_editor(t)
        want = [self._widget(s_) for s_ in slots]
        for w in [*self.panels.values(), *self._editors.values()]:
            if not any(w is x for x in want):
                w.hide()
        for h in self._handles:
            h.hide(); h.deleteLater()
        self._handles = []
        self._make_handles(st, ())
        self._apply_geometry()
        for w in want:
            w.show()
            w.raise_()
        for h in self._handles:
            h.show(); h.raise_()
        self.root = want[0] if isinstance(st, int) else self.area

    def _key(self):
        return self.layout_name if not isinstance(self._struct, int) else None

    def _fr(self, path, n):
        f = self._fracs.get((self._key(), path))
        return f if f is not None and len(f) == n else [1.0 / n] * n

    def _make_handles(self, st, path):
        if isinstance(st, int):
            return
        kind, items = st
        for i in range(len(items) - 1):
            self._handles.append(_Handle(self, kind, path, i))
        for i, it in enumerate(items):
            self._make_handles(it, path + (i,))

    def _apply_geometry(self):
        r = self.area.rect()
        self._handle_rects = {}
        self._layout(self._struct, r, ())
        for h in self._handles:
            g = self._handle_rects.get((h.path, h.index))
            if g is not None:
                h.setGeometry(g)

    def _layout(self, st, r, path):
        if isinstance(st, int):
            w = self._editors.get(st) if self.content.get(st) and st in self._editors else self.panels.get(st)
            if w is not None:
                w.setGeometry(r)
            return
        kind, items = st
        n = len(items)
        horiz = kind == "H"
        total = (r.width() if horiz else r.height()) - self.HANDLE * (n - 1)
        fr = self._fr(path, n)
        pos = r.x() if horiz else r.y()
        for i, it in enumerate(items):
            size = max(1, int(round(total * fr[i]))) if i < n - 1 else (r.right() + 1 if horiz else r.bottom() + 1) - pos
            sub = QtCore.QRect(pos, r.y(), size, r.height()) if horiz else QtCore.QRect(r.x(), pos, r.width(), size)
            self._layout(it, sub, path + (i,))
            pos += size
            if i < n - 1:
                self._handle_rects[(path, i)] = (QtCore.QRect(pos, r.y(), self.HANDLE, r.height()) if horiz
                                                 else QtCore.QRect(r.x(), pos, r.width(), self.HANDLE))
                pos += self.HANDLE

    def _drag_handle(self, h, delta):
        """Move the border between two panes (like a splitter handle), keeping every pane at least 40 px."""
        n = len(self._node(h.path)[1])
        fr = list(self._fr(h.path, n))
        length = self._node_len(h.path, self.area.rect())
        if length <= 0:
            return
        d = delta / float(length)
        a, b = fr[h.index], fr[h.index + 1]
        lo = min(40.0 / length, (a + b) / 2)
        d = max(-(a - lo), min(d, b - lo))
        fr[h.index] = a + d; fr[h.index + 1] = b - d
        self._fracs[(self._key(), h.path)] = fr
        self._apply_geometry()

    def _node_len(self, path, r):
        """Pixels shared by the panes of the splitter at `path` (its rectangle minus its handles)."""
        found = {}

        def walk(st_, rr, p):
            if p == path:
                found["r"] = rr
                return
            if isinstance(st_, int):
                return
            kind_, items_ = st_
            n_ = len(items_)
            hz = kind_ == "H"
            tot = (rr.width() if hz else rr.height()) - self.HANDLE * (n_ - 1)
            f_ = self._fr(p, n_)
            pos = rr.x() if hz else rr.y()
            for k, it in enumerate(items_):
                size = max(1, int(round(tot * f_[k]))) if k < n_ - 1 else (rr.right() + 1 if hz else rr.bottom() + 1) - pos
                sub = QtCore.QRect(pos, rr.y(), size, rr.height()) if hz else QtCore.QRect(rr.x(), pos, rr.width(), size)
                walk(it, sub, p + (k,))
                pos += size + self.HANDLE
        walk(self._struct, r, ())
        node = self._node(path)
        rr = found.get("r")
        if rr is None or isinstance(node, int):
            return 0
        n = len(node[1])
        return (rr.width() if node[0] == "H" else rr.height()) - self.HANDLE * (n - 1)

    def _node(self, path):
        st = self._struct
        for i in path:
            st = st[1][i]
        return st

    def set_layout(self, name, keep_content=False):
        """Maya Panels > Layouts."""
        if name not in STRUCT:
            raise ValueError("layouts: %s" % ", ".join(STRUCT))
        st = STRUCT[name]
        slots = self._slots(st)
        if not keep_content:
            self.content = {}
            if name == "persp_graph":
                self.content[1] = "Graph Editor"
            elif name == "persp_dope":
                self.content[1] = "Dope Sheet"
        self._max = None
        self.layout_name = name
        self._show_struct(st)
        shown = [s_ for s_ in slots if not self.content.get(s_)]
        for s_ in shown:
            self.panel(s_).toolbox.setVisible(s_ == shown[0])     # one tool box, in the first pane
        if self.active not in slots or self.content.get(self.active):
            self.set_active(next(s_ for s_ in slots if not self.content.get(s_)))
        else:
            self.set_active(self.active)
        from . import mayalayout
        QtCore.QSettings(*mayalayout.SETTINGS).setValue("panes/layout", name)
        self.app.viewport.update()

    def set_content(self, slot, what):
        """A pane shows a view ("persp", "top", "front", "side") or an editor (EDITORS)."""
        if what in EDITORS:
            for s_, t in list(self.content.items()):
                if t == what and s_ != slot:
                    del self.content[s_]
            self.content[slot] = what
        else:
            self.content.pop(slot, None)
            self.panel(slot).vp.set_view(what)
        self.set_layout(self.layout_name, keep_content=True)

    def toggle_maximize(self):
        """Maya space bar tap: the active pane alone / back to the layout."""
        if self._max is not None:
            name, slot = self._max
            self._max = None
            self.set_layout(name, keep_content=True)
            return
        if self.layout_name == "single":
            # Maya: from a single pane the space bar opens the four views (or the last multi-pane layout)
            self.set_layout(getattr(self, "_last_multi", None) or "four")
            return
        self._last_multi = self.layout_name
        cur = self.active
        self._show_struct(cur)
        self._max = (self.layout_name, cur)
        if not self.content.get(cur):
            self.panel(cur).toolbox.setVisible(True)


    # ------------------------------------------------------------------ menus
    def fill_panels_menu(self, m, slot):
        """Maya's Panels menu of one pane: Perspective, Orthographic, Look Through, Panel, Layouts."""
        app = self.app
        m.clear()
        m.addAction("Perspective", lambda: self.set_content(slot, "persp"))
        ortho = m.addMenu("Orthographic")
        for v in ("top", "front", "side"):
            ortho.addAction(v, lambda v=v: self.set_content(slot, v))
        lt = m.addMenu("Look Through")
        lt.aboutToShow.connect(lambda: (self.set_active(slot), app._fill_cam_menu(lt)))
        pm = m.addMenu("Panel")
        for t in EDITORS:
            pm.addAction(t, lambda t=t: self.set_content(slot, t))
        m.addSeparator()
        lm = m.addMenu("Layouts")
        for key, label in LAYOUTS:
            a = lm.addAction(label, lambda k=key: self.set_layout(k))
            a.setCheckable(True); a.setChecked(key == self.layout_name)
        m.addAction("Maximize / Restore Pane\tShift+Space", self.toggle_maximize)
        m.addSeparator()
        vp = self.panels[slot].vp if slot in self.panels and slot not in self.content else app.viewport
        m.addAction("Tear Off Copy", lambda: tear_off_copy(app, vp))


class TornOffWindow(QtWidgets.QWidget):
    """Maya's Panels > Tear Off Copy: a copy of a viewport (same camera, same view settings) in its own window.
    It shows the same scene and follows every edit; closing it frees its viewport."""

    def __init__(self, app, panel):
        super().__init__(app, QtCore.Qt.Window)
        self.app, self.panel = app, panel
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(panel)
        self.retitle()

    def retitle(self):
        self.setWindowTitle("Tear Off - %s" % self.panel.vp.cam.name)

    def closeEvent(self, e):
        vps = getattr(self.app, "all_viewports", [])
        if self.panel.vp in vps:
            vps.remove(self.panel.vp)
        torn = getattr(self.app, "torn_panels", [])
        if self in torn:
            torn.remove(self)
        super().closeEvent(e)


_VIEW_ATTRS = ("show_curves", "show_joints", "show_mesh", "show_sets", "show_grid", "floor", "ghosts", "show_trails",
               "wire", "lit", "show_textures", "shadows", "ssao", "xray", "silhouette", "use_all_lights",
               "show_film_gate", "show_res_gate", "gate_mask")


def _copy_cam(cam):
    import copy
    import numpy as np
    c = copy.copy(cam)
    for k, v in list(vars(c).items()):
        if isinstance(v, np.ndarray):
            setattr(c, k, v.copy())
        elif isinstance(v, (list, dict)):
            setattr(c, k, copy.copy(v))
    return c


def tear_off_copy(app, src=None):
    """A new viewport window looking like `src` (the active pane by default)."""
    from .viewport import Viewport
    from .viewpanel import ViewportPanel
    src = src or app.viewport
    vp = Viewport(app)
    vp.poseEdited.connect(app.pose_changed)
    vp.tool, vp.space = src.tool, src.space
    vp.persp = _copy_cam(src.persp)
    if getattr(src, "_persp_cam", None) is not None:
        vp._persp_cam = _copy_cam(src._persp_cam)
    vp.scene_cam = src.scene_cam
    for a in _VIEW_ATTRS:
        if hasattr(src, a):
            try:
                setattr(vp, a, getattr(src, a))
            except Exception:
                pass
    panel = ViewportPanel(app, vp, toolbox=False)
    panel.torn = True
    panel.addActions(getattr(app, "vp_actions", []))
    win = TornOffWindow(app, panel)
    app.__dict__.setdefault("torn_panels", []).append(win)
    g = app.geometry()
    win.resize(max(480, src.width()), max(360, src.height()))
    win.move(g.x() + 80, g.y() + 80)
    win.show(); win.raise_()
    panel.sync()
    return win


class _Handle(QtWidgets.QWidget):
    """The border between two panes: drag it to resize them (Maya panel separators)."""

    def __init__(self, host, kind, path, index):
        super().__init__(host.area)
        self.host, self.kind, self.path, self.index = host, kind, path, index
        self.setCursor(QtCore.Qt.SplitHCursor if kind == "H" else QtCore.Qt.SplitVCursor)
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setStyleSheet("background: #2a2a2a;")
        self._last = None

    def mousePressEvent(self, e):
        self._last = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        p = e.globalPosition().toPoint()
        d = (p.x() - self._last.x()) if self.kind == "H" else (p.y() - self._last.y())
        if d:
            self.host._drag_handle(self, d)
            self._last = p

    def mouseReleaseEvent(self, e):
        self._last = None

    def mouseDoubleClickEvent(self, e):        # double click: equal sizes again
        self.host._fracs.pop((self.host._key(), self.path), None)
        self.host._apply_geometry()
