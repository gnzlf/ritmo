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
        # panes not in the current layout wait here: same top-level window, so their GL context survives
        self._holder = QtWidgets.QWidget(self)
        self._holder.hide()
        self._place(first_panel)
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
        return EditorPane(self, slot, title, self.borrowed[title][1])

    def _return_editor(self, title):
        dock, w = self.borrowed.pop(title)
        dock.setWidget(w)

    def _build(self, st):
        if isinstance(st, int):
            return self._widget(st)
        kind, items = st
        sp = QtWidgets.QSplitter(QtCore.Qt.Horizontal if kind == "H" else QtCore.Qt.Vertical)
        sp.setChildrenCollapsible(False)
        sp.setHandleWidth(4)
        sp.setStyleSheet("QSplitter::handle { background: #2a2a2a; }")
        for it in items:
            sp.addWidget(self._build(it))
        sp.setSizes([10000] * len(items))
        return sp

    def _slots(self, st):
        if isinstance(st, int):
            return [st]
        return [x for it in st[1] for x in self._slots(it)]

    def _drop_root(self):
        """Remove the current layout tree. Pane panels are never deleted (they live on in the holder); only the
        splitters / editor wrappers go."""
        old = self.root
        self.root = None
        if old is None:
            return
        self.lay.removeWidget(old)
        if any(old is p for p in self.panels.values()):
            old.setParent(self._holder)
            return
        old.hide()
        old.deleteLater()

    def _place(self, w):
        if self.root is not None:
            self.lay.removeWidget(self.root)
        self.root = w
        self.lay.addWidget(w, 1)

    def set_layout(self, name, keep_content=False):
        """Maya Panels > Layouts."""
        if name not in STRUCT:
            raise ValueError("layouts: %s" % ", ".join(STRUCT))
        st = STRUCT[name]
        slots = self._slots(st)
        if not keep_content:
            for t in [t for s_, t in self.content.items()]:
                pass
            self.content = {}
            if name == "persp_graph":
                self.content[1] = "Graph Editor"
            elif name == "persp_dope":
                self.content[1] = "Dope Sheet"
        # detach every pane widget from the old tree (they are reused)
        for p in self.panels.values():
            p.setParent(self._holder)
        for t, (dock, w) in list(self.borrowed.items()):
            if t not in self.content.values():
                self._return_editor(t)
            else:
                w.setParent(self._holder)
        self._drop_root()
        self._place(self._build(st))
        shown = [s_ for s_ in slots if not self.content.get(s_)]
        for s_ in shown:
            self.panel(s_).show()
            self.panel(s_).toolbox.setVisible(s_ == shown[0])     # one tool box, in the first pane
        self.layout_name = name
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
            if self.content.pop(slot, None):
                pass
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
        self._max = (self.layout_name, cur)
        content = dict(self.content)
        for p in self.panels.values():
            p.setParent(self._holder)
        self._drop_root()
        self._place(self._widget(cur))
        self.panel(cur).show()
        self.panel(cur).toolbox.setVisible(True)
        self.content = content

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
