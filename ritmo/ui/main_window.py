"""toolanim main window."""
import os
import sys
import threading
import time

import numpy as np

from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt, DragSpin
from ..core.scene import Scene
from .viewport import Viewport
from .panels import Timeline, ChannelBox, Outliner, GraphEditor
from .anim_panels import LayerPanel, PoseLibrary
from .picker import PickerPanel
from . import animkey_host
from .toolsettings import ToolSettings
from . import extras
from ..core import tools
from .. import crashlog
from .. import __version__, APP_NAME, SCENE_EXT
from .. import updater

from .theme import STYLE  # noqa: E402,F401  (Maya-like look; tests and plugins read mw.STYLE)
from . import theme  # noqa: E402  (Color Settings: palette changes at runtime)

TR = {"tx": ("translate", 0), "ty": ("translate", 1), "tz": ("translate", 2),
      "rx": ("rotate", 0), "ry": ("rotate", 1), "rz": ("rotate", 2),
      "sx": ("scale", 0), "sy": ("scale", 1), "sz": ("scale", 2)}


class _Bridge(QtCore.QObject):
    found = QtCore.Signal(object, str)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("%s %s — open source animation" % (APP_NAME, __version__))
        self.setObjectName("toolanimMainWindow")      # Prism's Toolanim plugin finds the window by this name
        self.pcore = None
        self.resize(1600, 950)
        self.scene = Scene()
        self.selection = []
        self.scene.selection_io = (self._sel_state, self._set_sel_state)
        self._sel_restoring = False
        self.autokey = True
        self.playing = False
        self._chan_cache = {}

        self.viewport = Viewport(self)
        from .viewpanel import ViewportPanel
        self.vpanel = ViewportPanel(self, self.viewport)
        central = QtWidgets.QWidget()
        self._central_lay = QtWidgets.QVBoxLayout(central)
        self._central_lay.setContentsMargins(0, 0, 0, 0)
        self._central_lay.setSpacing(0)
        from .panes import PaneHost
        self.panes = PaneHost(self, self.vpanel)       # Maya panel layouts (1 to 4 panes)
        self._central_lay.addWidget(self.panes, 1)
        self.setCentralWidget(central)
        self.viewport.poseEdited.connect(self.pose_changed)

        self.outliner = Outliner(self)
        self.channelbox = ChannelBox(self)
        self.graph = GraphEditor(self)
        self.timeline = Timeline(self)
        self.timeline.frameChanged.connect(self.goto)

        ctrl_dock = self._dock("Outliner", self.outliner, QtCore.Qt.LeftDockWidgetArea)
        cb_dock = self._dock("Channel Box", self.channelbox, QtCore.Qt.RightDockWidgetArea)
        from .attr_editor import AttributeEditor
        self.attr_editor = AttributeEditor(self)
        ae_dock = self._dock("Attribute Editor", self.attr_editor, QtCore.Qt.RightDockWidgetArea)
        self.tabifyDockWidget(cb_dock, ae_dock)        # Maya: Channel Box and Attribute Editor tabs on the right
        from .camera_panel import CameraPanel
        self.camera_panel = CameraPanel(self)          # shown inside the Attribute Editor (Maya: camera AE)
        self._ae_camera = None                         # None, or the camera the Attribute Editor shows (-1 = persp)
        cb_dock.raise_()
        from .layer_editor import AnimLayerEditor, DisplayLayerEditor
        self.layers_panel = AnimLayerEditor(self)      # Maya Layer Editor: Anim tab
        self.poselib = PoseLibrary(self)
        anim_layers_dock = self._dock("Anim Layers", self.layers_panel, QtCore.Qt.RightDockWidgetArea)
        self.layer_editor = DisplayLayerEditor(self)   # Maya Layer Editor: Display tab
        dl_dock = self._dock("Display Layers", self.layer_editor, QtCore.Qt.RightDockWidgetArea)
        self.tabifyDockWidget(anim_layers_dock, dl_dock)
        anim_layers_dock.raise_()
        # Maya: the left side is the Outliner alone. The options of the paint tools (Sculpt, Paint Skin Weights,
        # Grease Pencil) live in one Tool Settings panel that shows the current tool's page; every other editor is
        # a window of its own, opened from Windows (General / Animation / Relationship Editors) and floating.
        self.sculpt_panel = extras.SculptPanel(self)
        from .skinpaint import SkinPaintPanel
        self.skin_panel = SkinPaintPanel(self)
        from .grease import GreasePanel
        self.grease_panel = GreasePanel(self)
        self.tool_settings = ToolSettings(self, {"Sculpt": self.sculpt_panel, "Paint Skin Weights": self.skin_panel,
                                                 "Grease Pencil": self.grease_panel})
        ts_dock = self._dock("Tool Settings", self.tool_settings, QtCore.Qt.LeftDockWidgetArea)
        self.tabifyDockWidget(ctrl_dock, ts_dock)
        ts_dock.hide()
        self.picker = PickerPanel(self)
        self.dyn_panel = extras.DynamicsPanel(self)
        from .refeditor import ReferenceEditor
        self.ref_editor = ReferenceEditor(self)
        self.selsets = extras.SelectionSets(self)
        self.audio_player = extras.AudioPlayer()
        from .crowd_panel import CrowdPanel
        from .crowd_graph import CrowdGraphEditor
        self.crowd_panel = CrowdPanel(self)
        self.crowd_graph = CrowdGraphEditor(self)        # node-based crowds (Graph tab), agents by hand (Agents tab)
        self.crowd_tabs = QtWidgets.QTabWidget()
        self.crowd_tabs.addTab(self.crowd_graph, "Graph")
        self.crowd_tabs.addTab(self.crowd_panel, "Agents")
        from .collab_panel import CollabPanel
        self.collab_panel = CollabPanel(self)
        for title, widget, size in (("Reference Editor", self.ref_editor, (720, 420)),
                                    ("Pose Library", self.poselib, (420, 520)),
                                    ("Picker", self.picker, (460, 620)),
                                    ("Selection Sets", self.selsets, (320, 420)),
                                    ("Dynamics", self.dyn_panel, (360, 520)),
                                    ("Crowd", self.crowd_tabs, (980, 620)),
                                    ("Collaboration", self.collab_panel, (420, 520))):
            self._window_dock(title, widget, size)
        ctrl_dock.raise_()
        gd = self._dock("Graph Editor", self.graph, QtCore.Qt.BottomDockWidgetArea)
        gd.setMinimumHeight(220)
        from .dopesheet import DopeSheet
        self.dopesheet = DopeSheet(self)
        dsd = self._dock("Dope Sheet", self.dopesheet, QtCore.Qt.BottomDockWidgetArea)
        self.tabifyDockWidget(gd, dsd)
        dsd.hide()
        from .node_editor import NodeEditor
        self.node_editor = NodeEditor(self)
        nd = self._dock("Node Editor", self.node_editor, QtCore.Qt.BottomDockWidgetArea)
        self.tabifyDockWidget(gd, nd)
        nd.hide()
        gd.raise_()
        ctrl_dock.raise_()
        from . import mayalayout
        mayalayout.build_bottom(self)       # Maya: time slider, range slider, command line across the bottom
        mayalayout.build_top(self)          # Maya: status line + shelf
        self._build_menus()
        self.status = self.statusBar()      # Maya's help line
        mayalayout.dock_setup(self)
        from .hotbox import SpaceBar
        self.spacebar = SpaceBar(self)                 # Maya: tap = maximize pane, hold = hotbox
        _st = QtCore.QSettings(*mayalayout.SETTINGS)
        self.scene.set_evaluation(str(_st.value("eval/mode", "parallel")),
                                  str(_st.value("eval/cached", True)).lower() not in ("false", "0"))
        self._sync_eval_ui()
        _lay = QtCore.QSettings(*mayalayout.SETTINGS).value("panes/layout", "single")
        if _lay and _lay != "single" and os.environ.get("RITMO_DEFAULT_LAYOUT") != "1":
            QtCore.QTimer.singleShot(0, lambda: self.panes.set_layout(str(_lay)))
        mayalayout.windows_menu(self, self.windows_menu)
        self.set_menu_set(str(QtCore.QSettings("toolanim", "toolanim").value("ui/menuSet", "Animation") or "Animation"))

        self.play_timer = QtCore.QTimer(self)
        self.play_timer.setTimerType(QtCore.Qt.PreciseTimer)
        self.play_timer.timeout.connect(self._tick)
        self.cache_timer = QtCore.QTimer(self)
        self.cache_timer.timeout.connect(self._cache_step)
        self.scene.listeners.append(self._on_invalidate)
        self.scene.snapshot_hooks.append(self.viewport.prepare_snapshot)   # GPU-ready frames while caching
        self._default_shortcuts = {"%s/%s" % (m, a.text()): a.shortcut().toString() for m, a in extras.all_actions(self)}
        extras.apply_saved_shortcuts(self)
        from . import script_editor
        script_editor.install(self)          # Script Editor history from the start, Echo All Commands hooks
        # autosave (Rumba-like: General -> Autosave). RITMO_AUTOSAVE=seconds, 0 disables.
        self._autosave_slot = 0
        self._autosave_mark = None
        self.autosave_timer = QtCore.QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        # updates (installed builds): check GitHub Releases shortly after start
        self._upd_bridge = _Bridge()
        self._upd_bridge.found.connect(self._update_found)
        if updater.can_self_update() and os.environ.get("RITMO_NO_UPDATE_CHECK") != "1":
            QtCore.QTimer.singleShot(4000, lambda: self.check_updates(manual=False))
        if os.environ.get("RITMO_NO_STARTUP_SCRIPTS") != "1":
            # AnimKey in its panel (like in Maya), and a look for a newer AnimKey on GitHub
            QtCore.QTimer.singleShot(300, lambda: animkey_host.load_into_shelf(self, quiet=True))
            if os.environ.get("RITMO_NO_UPDATE_CHECK") != "1":
                QtCore.QTimer.singleShot(6000, lambda: animkey_host.check_async(self, manual=False))
        from . import prefs
        self._set_autosave()
        prefs.changed.connect(lambda k: self._set_autosave() if k == "files/autosave" else self.viewport.update())
        mayalayout.restore(self)            # the layout the user left (panels moved, tabbed, floated)
        mayalayout.sync_shelf(self)
        if os.environ.get("RITMO_DEFAULT_LAYOUT") != "1":
            animkey_host.migrate_layout(self)
        from .. import api
        api.attach(app=self)                # scripting API: `import toolanim as ta`
        sys.modules.setdefault("toolanim", api)
        from ..mcp import bridge as mcp_bridge
        mcp_bridge.install(self)            # Windows > Claude (MCP): off until the user turns it on
        QtCore.QTimer.singleShot(0, self._run_startup_scripts)
        theme.notifier.changed.connect(self._on_theme_changed)
        if theme.colors() != theme.DEFAULTS:            # a saved palette: panels with their own style sheets
            theme.restyle_widgets()

    # ----------------------------------------------------------------- colours
    def open_color_settings(self):
        return self.open_preferences("Colors").colors

    def open_preferences(self, page=None):
        """Every setting in one window (the gear beside the range slider)."""
        from .preferences import Preferences
        return Preferences.show_for(self, page)

    def _set_autosave(self):
        from . import prefs
        env = os.environ.get("RITMO_AUTOSAVE")
        sec = int(env) if env else prefs.get("files/autosave") * 60
        self.autosave_timer.stop()
        if sec > 0:
            self.autosave_timer.start(sec * 1000)

    # ----------------------------------------------------------------- animate on the geometry
    geo_anim = False

    def set_geo_anim(self, on):
        """Pose the character by its skin (Rumba, Presto): click / drag the mesh, the control is found for you."""
        self.geo_anim = bool(on)
        self.geo_anim_act.blockSignals(True); self.geo_anim_act.setChecked(self.geo_anim); self.geo_anim_act.blockSignals(False)
        b = getattr(self, "geo_anim_btn", None)
        if b is not None and b.isChecked() != self.geo_anim:
            b.blockSignals(True); b.setChecked(self.geo_anim); b.blockSignals(False)
        for v in getattr(self, "all_viewports", [self.viewport]):
            v.hover_pid = 0
            v.update()
        self.status.showMessage("Animate on Geometry: drag the character's skin (Q decides move / turn, W moves, E turns)"
                                if on else "Animate with the controls", 5000)

    def timewarp_menu(self, menu):
        from . import timewarp_ui
        timewarp_ui.fill(self, menu)

    def _on_theme_changed(self):
        """Windows > Settings/Preferences > Color Settings changed the palette: repaint what draws itself."""
        for v in getattr(self, "all_viewports", [self.viewport]):
            v.apply_theme()
        self.refresh_panels()

    def _run_startup_scripts(self):
        """%LOCALAPPDATA%/toolanim/scripts/startup/*.py run once the window is up (shelf buttons, helpers)."""
        from .. import api
        if os.environ.get("RITMO_NO_STARTUP_SCRIPTS") == "1":
            return
        try:
            d = api.startup_dir()
        except OSError:
            return
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".py"):
                con = getattr(self, "_cmd_console", None) or extras.ScriptConsole(self)
                self._cmd_console = con
                with open(os.path.join(d, fn), encoding="utf-8") as fh:
                    con.execute(fh.read(), fn)

    # ----------------------------------------------------------------- layout
    def _dock(self, title, w, area):
        d = QtWidgets.QDockWidget(title, self)
        d.setObjectName(title)
        d.setWidget(w)
        self.addDockWidget(area, d)
        return d

    def _window_dock(self, title, w, size):
        """An editor that opens as a floating window (Maya: Reference Editor, Pose Library...). It can still be
        docked by dragging it onto the main window."""
        d = self._dock(title, w, QtCore.Qt.RightDockWidgetArea)
        d.setFloating(True)
        d.hide()
        d._win_size = size
        return d

    def _build_menus(self):
        mb = self.menuBar()
        self.vp_actions = []
        def act(menu, text, fn, sc=None, ctx=None):
            """ctx: a panel the shortcut belongs to (Maya: F, A, 4-7... act on the panel under the mouse /
            with focus, so the graph editor keeps its own F, A, I)."""
            a = QtGui.QAction(text, self)
            if sc:
                a.setShortcut(QtGui.QKeySequence(sc))
                if ctx is not None:
                    a.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
                    ctx.addAction(a)
                    if ctx is self.vpanel:      # every viewport pane gets it (panes.PaneHost.panel)
                        self.vp_actions.append(a)
                else:
                    a.setShortcutContext(QtCore.Qt.ApplicationShortcut)
            a.triggered.connect(fn)
            menu.addAction(a)
            return a
        # ---------------------------------------------------------------- Maya's menu layout (Animation menu set)
        f = mb.addMenu("&File")
        act(f, "New Scene", self.new_scene, "Ctrl+N")
        act(f, "Open Scene…", self.open_scene, "Ctrl+O")
        act(f, "Open Maya Scene (.ma / .mb)…", self.import_maya_shot)
        act(f, "Save Scene", self.save_scene, "Ctrl+S")
        act(f, "Save Scene As…", lambda: self.save_scene(True), "Ctrl+Shift+S")
        act(f, "Save and Backup", lambda: self.save_scene(backup=True), "Ctrl+Alt+S")
        f.addSeparator()
        act(f, "Reference Editor…", lambda: (self.toggle_dock("Reference Editor", True), self.ref_editor.rebuild()))
        act(f, "Load Rig (.rrig.json)…", self.open_rig, "Ctrl+I")
        act(f, "Import… (Alembic, FBX, USD: into the scene, editable)", self.import_geometry_dialog)
        act(f, "Create Reference: Set / Prop (FBX, Alembic, USD)…", self.reference_set, "Ctrl+Shift+R")
        self.sets_menu = f.addMenu("Set References")
        self.sets_menu.aboutToShow.connect(self._fill_sets_menu)
        f.addSeparator()
        act(f, "Import Animation (.ranim.json)…", self.import_animation_dialog)
        act(f, "Import Camera (Alembic, USD, .rcam.json)…", self.import_camera_dialog)
        act(f, "Import Audio (WAV)…", self.import_audio)
        act(f, "Remove Audio", self.remove_audio)
        f.addSeparator()
        act(f, "Export Animation to Maya…", self._ctrl_e, "Ctrl+E")
        act(f, "Export to Maya Scene (.ma)…", self.export_maya_scene)
        act(f, "Export Alembic (Studio Exporter)…", self.open_studio_export)
        act(f, "Collaboration…", lambda: self.toggle_dock("Collaboration", True))
        act(f, "Playblast…", self.playblast_dialog, "Ctrl+Shift+B")
        act(f, "Render View (Cycles)…", self.open_render_view)
        f.addSeparator()
        act(f, "Exit", self.close, "Ctrl+Q")

        e = mb.addMenu("&Edit")
        act(e, "Undo", self.undo, "Ctrl+Z")
        act(e, "Redo", self.redo, "Ctrl+Y")
        act(e, "Undo (Maya: Z)", self.undo, "Z")
        act(e, "Redo (Maya: Shift+Z)", self.redo, "Shift+Z")
        e.addSeparator()
        act(e, "Copy Pose", self.copy_pose, "Ctrl+C")
        act(e, "Paste Pose", self.paste_pose, "Ctrl+V")
        act(e, "Reset Selected to Rest Pose", self.reset_selected, "Ctrl+R")

        cr = mb.addMenu("C&reate")                    # Maya: Create, between Edit and Select
        self.create_menu = cr
        pp = cr.addMenu("Polygon Primitives")
        for kind in ("sphere", "cube", "cylinder", "cone", "plane", "torus"):
            act(pp, kind.capitalize(), lambda _=False, k=kind: self.create_model(k))
        npm = cr.addMenu("NURBS Primitives")         # Maya: Create > NURBS Primitives
        for kind in ("sphere", "cylinder", "cone", "plane", "torus", "circle"):
            act(npm, kind.capitalize(), lambda _=False, k=kind: self.create_nurbs(k))
        ctm = cr.addMenu("Curve Tools")              # Maya: Create > Curve Tools
        act(ctm, "CV Curve Tool", lambda: self.set_tool("cvcurve"))
        act(ctm, "EP Curve Tool", lambda: self.set_tool("epcurve"))
        lm = cr.addMenu("Lights")
        for typ, label in (("ambient", "Ambient Light"), ("directional", "Directional Light"),
                           ("point", "Point Light"), ("spot", "Spot Light")):
            act(lm, label, lambda _=False, t=typ: self.create_light(t))
        cmn = cr.addMenu("Cameras")                   # Maya: Create > Cameras
        act(cmn, "Camera", lambda: self.create_camera("camera"))
        act(cmn, "Camera and Aim", lambda: self.create_camera("aim"))
        act(cmn, "Camera, Aim, and Up", lambda: self.create_camera("up"))
        cmn.addSeparator()
        act(cmn, "Create Camera from View", lambda: self.create_camera("camera", from_view=True))
        act(cmn, "Delete Selected Cameras", self.delete_selected_cameras)
        se = mb.addMenu("&Select")
        act(se, "All Controls", self.select_all, "Ctrl+Shift+A")
        act(se, "Controls of the Selected Characters", self.select_character_controls)
        act(se, "Mirror Selection (other side)", self.select_mirror)
        se.addSeparator()
        act(se, "Pickwalk Up (parent control)", lambda: self.pickwalk("up"), "Up", self.vpanel)
        act(se, "Pickwalk Down (child control)", lambda: self.pickwalk("down"), "Down", self.vpanel)
        act(se, "Pickwalk Left (previous sibling)", lambda: self.pickwalk("left"), "Left", self.vpanel)
        act(se, "Pickwalk Right (next sibling)", lambda: self.pickwalk("right"), "Right", self.vpanel)
        se.addSeparator()
        self.geo_select_act = act(se, "Select Geometry (click meshes instead of controls)", self.toggle_geo_select)
        self.geo_select_act.setCheckable(True)

        self.geo_anim_act = act(se, "Animate on Geometry (drag the skin, no controls)", lambda on=False: self.set_geo_anim(on), "Ctrl+G")
        self.geo_anim_act.setCheckable(True)

        mo = mb.addMenu("&Modify")
        act(mo, "Select Tool", lambda: self.set_tool("select"), "Q")
        act(mo, "Move Tool", lambda: self.set_tool("translate"), "W")
        act(mo, "Rotate Tool", lambda: self.set_tool("rotate"), "E")
        act(mo, "Scale Tool", lambda: self.set_tool("scale"), "R")
        act(mo, "Next Tool", lambda: self.cycle_tool(1), "T")
        act(mo, "Previous Tool", lambda: self.cycle_tool(-1), "Shift+T")
        mo.addSeparator()
        act(mo, "Toggle World / Object Space", self.toggle_space, "Alt+X")     # Maya: hold X snaps to the grid
        act(mo, "Reset Custom Pivot", lambda: self.viewport.reset_custom_pivot())
        act(mo, "Manipulator Bigger", lambda: self.viewport.manip_size(1.25), "=", self.vpanel)
        act(mo, "Manipulator Smaller", lambda: self.viewport.manip_size(0.8), "-", self.vpanel)
        mo.addSeparator()
        self.dressing_act = act(mo, "Set Dressing (move objects of referenced sets)", self.toggle_set_dressing, "Ctrl+Shift+D")
        self.dressing_act.setCheckable(True)

        uvmenu = mb.addMenu("&UV")                    # Maya Modeling: UV menu
        act(uvmenu, "UV Editor", self.open_uv_editor)
        uvmenu.addSeparator()
        uvp = uvmenu.addMenu("Planar")
        act(uvp, "Best Plane", lambda: self.uv_op("planar", "best"))
        for _ax in "xyz":
            act(uvp, "%s Axis" % _ax.upper(), lambda _ax=_ax: self.uv_op("planar", _ax))
        act(uvmenu, "Cylindrical", lambda: self.uv_op("cylindrical"))
        act(uvmenu, "Spherical", lambda: self.uv_op("spherical"))
        act(uvmenu, "Automatic", lambda: self.uv_op("automatic"))
        uvmenu.addSeparator()
        act(uvmenu, "Unfold", lambda: self.uv_op("unfold"))
        act(uvmenu, "Layout", lambda: self.uv_op("layout"))

        v = mb.addMenu("&Display")
        vp_ctx = self.vpanel
        act(v, "Frame Selection", lambda: self.viewport.frame_selection(), "F", vp_ctx)
        act(v, "Frame All", self.frame_all, "A", vp_ctx)
        v.addSeparator()
        act(v, "Wireframe", lambda: self.display_mode("wire"), "4", vp_ctx)
        act(v, "Smooth Shaded", lambda: self.display_mode("shaded"), "5", vp_ctx)
        act(v, "Smooth Shaded + Textured", lambda: self.display_mode("textured"), "6", vp_ctx)
        act(v, "Use All Lights (scene lights, Maya 7)", lambda: self.set_use_all_lights(not self.viewport.use_all_lights), "7", vp_ctx)
        act(v, "Use Default Lighting", lambda: self.set_use_all_lights(False))
        act(v, "Lighting on / off", lambda: self.vpanel.acts["lit"].toggle())
        act(v, "Cycle Background (Maya Alt+B)", lambda: self.viewport.cycle_background(), "Alt+B", vp_ctx)
        act(v, "X-Ray (see through the geometry)", lambda: self._toggle_vp("xray"))
        act(v, "X-Ray Opacity…", self.xray_opacity_dialog)
        act(v, "X-Ray Controls", lambda: self._toggle_vp("xray_controls"))
        # Maya's two 2D Pan/Zoom hotkeys: the tool key (held: middle drag pans, right drag zooms; tapped: on / off)
        # and the on / off toggle. Both can be rebound in the Hotkey Editor (filter "2D" or "pan").
        pz = v.addMenu("2D Pan/Zoom")
        self.pz_tool_act = act(pz, "2D Pan/Zoom Tool (hold: middle drag pans, right drag zooms)",
                               lambda: self.viewport.toggle_pan_zoom(), "\\", vp_ctx)
        self.pz_toggle_act = act(pz, "Toggle 2D Pan/Zoom", lambda: self.viewport.toggle_pan_zoom())
        self.cull_act = QtGui.QAction("Frustum Culling (skip what the camera does not see)", self, checkable=True)
        _cv = QtCore.QSettings("toolanim", "toolanim").value("viewport/frustumCulling", True)
        self.viewport.frustum_culling = str(_cv).lower() not in ("false", "0")
        self.cull_act.setChecked(self.viewport.frustum_culling)
        self.cull_act.toggled.connect(self.set_frustum_culling)      # (shown in Preferences > Viewport)
        v.addSeparator()
        act(v, "Show / Hide Controls", self.toggle_controls, "Alt+A")
        act(v, "Show / Hide Joints", lambda: self.vpanel.acts["joints"].toggle())
        act(v, "Isolate Select (Maya Ctrl+1)", self.isolate_select, "Ctrl+1")
        act(v, "Hide Selected Characters (Maya Ctrl+H)", self.hide_selected, "Ctrl+H")
        act(v, "Show Last Hidden (Maya Ctrl+Shift+H)", self.show_last_hidden, "Ctrl+Shift+H")
        v.addSeparator()
        self.cam_menu = v.addMenu("Look Through")
        self.cam_menu.aboutToShow.connect(self._fill_cam_menu)
        act(v, "Camera Attributes…", self.camera_attributes)
        pl = v.addMenu("Panel Layouts")
        from .panes import LAYOUTS
        for key, label in LAYOUTS:
            act(pl, label, lambda _=False, k=key: self.panes.set_layout(k))
        act(v, "Maximize / Restore Pane (space bar tap)", lambda: self.panes.toggle_maximize(), "Shift+Space")
        act(v, "Image Plane…", self.image_plane_dialog)
        act(v, "Remove Image Planes", self.remove_image_planes)

        # Maya's Windows menu: Workspaces, the editors by family, UI Elements, then the most used windows
        wn = mb.addMenu("&Windows")
        self.windows_menu = wn
        self.workspaces_menu = wn.addMenu("Workspaces")
        wn.addSeparator()
        ge = wn.addMenu("General Editors")
        act(ge, "Reference Editor", lambda: (self.toggle_dock("Reference Editor", True), self.ref_editor.rebuild()))
        act(ge, "Script Editor", self.open_console, "Ctrl+Shift+P")
        from . import script_editor as _se
        _se.build_user_commands_menu(self, wn.addMenu("User Commands"))
        from ..mcp import bridge as _mcp
        _mcp.build_menu(self, wn.addMenu("Claude (MCP)"))
        act(ge, "Collaboration (several animators, one master)", lambda: self.toggle_dock("Collaboration", True))
        act(ge, "Maya Script Compatibility Report", self.maya_compat_report)
        me = wn.addMenu("Modeling Editors")
        act(me, "Tool Settings", lambda: self.toggle_dock("Tool Settings", True))
        act(me, "Sculpt Tool Settings", lambda: self.toggle_dock("Sculpt", True))
        act(me, "UV Editor", self.open_uv_editor)
        ae = wn.addMenu("Animation Editors")
        act(ae, "Graph Editor", lambda: self.toggle_dock("Graph Editor", True))
        act(ae, "Dope Sheet", lambda: self.toggle_dock("Dope Sheet", True))
        act(ae, "Pose Library", lambda: self.toggle_dock("Pose Library", True))
        act(ae, "Picker", lambda: self.toggle_dock("Picker", True))
        act(ae, "Grease Pencil", lambda: self.toggle_dock("Grease Pencil", True))
        act(ae, "AnimKey (Maya toolbar)", self.show_animkey)
        act(ae, "Tear Off AnimKey", lambda: animkey_host.tear_off(self))
        act(ae, "Dock AnimKey", lambda: animkey_host.dock_back(self))
        act(ae, "Check for AnimKey Updates…", lambda: animkey_host.check_async(self, manual=True))
        ae.addSeparator()
        act(ae, "Crowd Editor", lambda: self.toggle_dock("Crowd", True))
        act(ae, "Dynamics", lambda: self.toggle_dock("Dynamics", True))
        rge = wn.addMenu("Rigging Editors")
        act(rge, "Paint Skin Weights Tool Settings", lambda: self.toggle_dock("Paint Skin Weights", True))
        re_ = wn.addMenu("Relationship Editors")
        act(re_, "Animation Layers", lambda: self.toggle_dock("Anim Layers", True))
        act(re_, "Display Layers", lambda: self.toggle_dock("Display Layers", True))
        act(re_, "Sets (Selection Sets)", lambda: self.toggle_dock("Selection Sets", True))
        rde = wn.addMenu("Rendering Editors")
        act(rde, "Camera Attributes", self.camera_attributes)
        act(rde, "Render View (Cycles)", self.open_render_view)
        act(rde, "Playblast…", self.playblast_dialog)
        self.ui_elements_menu = wn.addMenu("UI Elements")
        wn.addSeparator()
        act(wn, "Attribute Editor", self.show_attribute_editor, "Ctrl+A")
        act(wn, "Channel Box / Layer Editor", lambda: self.toggle_dock("Channel Box", True))
        act(wn, "Outliner", lambda: self.toggle_dock("Outliner", True))
        act(wn, "Node Editor", self.open_node_editor)
        act(wn, "Hypershade (materials: lambert, aiStandardSurface)", self.open_hypershade)
        wn.addSeparator()
        sp = wn.addMenu("Settings/Preferences")        # Maya: Windows > Settings/Preferences
        act(sp, "Preferences…", lambda: self.open_preferences())
        act(sp, "Hotkey Editor (shortcuts)…", lambda: extras.ShortcutsManager(self).exec())
        self.color_settings_action = act(sp, "Color Settings…", self.open_color_settings)
        from . import channelbox_menu as _cbm
        self.ref_lock_action = QtGui.QAction("Allow Locking and Unlocking Edits on Referenced Attributes", self)   # Preferences
        self.ref_lock_action.setCheckable(True)
        self.ref_lock_action.setChecked(_cbm.allow_ref_lock_edits())
        self.ref_lock_action.toggled.connect(_cbm.set_allow_ref_lock_edits)

        k = mb.addMenu("&Key")
        act(k, "Set Key", lambda: self.key_selected(), "S")
        act(k, "Key Translate", lambda: self.key_selected("t"), "Shift+W")
        act(k, "Key Rotate", lambda: self.key_selected("r"), "Shift+E")
        act(k, "Key Scale", lambda: self.key_selected("s"), "Shift+R")
        act(k, "Delete Keys at Current Frame", self.delete_key_selected, "Alt+Shift+S")
        k.addSeparator()
        act(k, "Insert Time (1 frame)", lambda: self.shift_time(1), "Ins")
        act(k, "Remove Time (1 frame)", lambda: self.shift_time(-1), "Shift+Ins")
        twm = k.addMenu("Time Warp")
        twm.aboutToShow.connect(lambda: self.timewarp_menu(twm))
        kc = k.addMenu("Key Color (time slider)")
        for tick, label in ((None, "Red (key)"), ("green", "Green (Maya breakdown)"), ("yellow", "Yellow (Maya special)")):
            act(kc, label, lambda _=False, t=tick: self.timeline.color_keys(t))
        act(k, "Euler Filter", self.euler_filter_selected)
        act(k, "Rotate Order Switch…", self.rotate_order_dialog)
        act(k, "Space Switch (keep world position)…", self.space_switch_dialog, "Ctrl+Shift+W")
        k.addSeparator()
        self.stepped_act = QtGui.QAction("Stepped Preview (blocking: keys held, tangents untouched)", self, checkable=True)
        self.stepped_act.setShortcut(QtGui.QKeySequence("Alt+Shift+B"))
        self.stepped_act.toggled.connect(self.set_stepped_preview)
        k.addAction(self.stepped_act)
        act(k, "Offset Keys Progressively (overlap)…", self.offset_progressive_dialog)
        act(k, "Smooth Keys…", self.smooth_keys_dialog)
        act(k, "Simplify Curves…", self.simplify_dialog)
        k.addSeparator()
        act(k, "Mirror Pose to Other Side", lambda: self.mirror_selected("mirror"), "Ctrl+M")
        act(k, "Flip Pose (swap sides)", lambda: self.mirror_selected("flip"), "Ctrl+Shift+M")
        act(k, "Save Pose to Library…", self.poselib.save)
        k.addSeparator()
        act(k, "New Animation Layer", self.layers_panel.add, "Ctrl+L")
        act(k, "Merge Active Layer into Base", lambda: self.layers_panel.merge("union"))
        act(k, "Bake Active Layer into Base", lambda: self.layers_panel.merge("bake"))

        n = mb.addMenu("&Playback")
        grp = QtGui.QActionGroup(self)
        self.eval_acts = {}
        for key, label in (("parallel", "Parallel (characters in parallel, incremental)"), ("dg", "DG (serial, every node)")):
            a = QtGui.QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.set_evaluation(mode=k))
            grp.addAction(a)                         # (shown in Preferences > Evaluation)
            self.eval_acts[key] = a
        self.cache_act = QtGui.QAction("Cached Playback", self, checkable=True)
        self.cache_act.triggered.connect(lambda on: self.set_evaluation(cached=on))
        act(n, "Play / Stop (Alt+V; the space bar is the hotbox / pane maximize, like Maya)", self.toggle_play)
        act(n, "Play / Stop (Maya)", self.toggle_play, "Alt+V")
        act(n, "Go to Start (Maya)", lambda: self.goto(self.scene.start), "Alt+Shift+V")
        act(n, "Go to Start", lambda: self.goto(self.scene.start), "Home")
        act(n, "Go to End", lambda: self.goto(self.scene.end), "End")
        n.addSeparator()
        act(n, "Next Frame", lambda: self.step(1), "Alt+.")
        act(n, "Previous Frame", lambda: self.step(-1), "Alt+,")
        act(n, "Next Key", lambda: self.step_key(1), ".")
        act(n, "Previous Key", lambda: self.step_key(-1), ",")
        act(n, "Previous Frame (J)", lambda: self.step(-1), "J", self.vpanel)
        act(n, "Next Frame (K tap · K + drag scrubs, like Maya)", lambda: self.step(1))
        act(n, "Previous Key (U)", lambda: self.step_key(-1), "U", self.vpanel)
        act(n, "Next Key (I)", lambda: self.step_key(1), "I", self.vpanel)
        n.addSeparator()
        act(n, "Add Time Slider Bookmark…", self.add_bookmark_dialog, "Ctrl+Shift+K")
        act(n, "Clear Bookmarks", self.clear_bookmarks)

        vz = mb.addMenu("&Visualize")
        act(vz, "Ghosts (onion skin)", lambda: self.ghost_act.toggle(), "G")
        act(vz, "Motion Trails", lambda: self.vpanel.acts["trails"].toggle())
        vz.addSeparator()
        act(vz, "Grease Pencil Tool", lambda: self.set_tool("rotate" if self.viewport.tool == "pencil" else "pencil"), "Shift+D")
        act(vz, "Sculpt Tool", lambda: self.set_tool("sculpt"))
        act(vz, "Delete Sculpt Key at Current Frame", self.delete_sculpt_key, "D")
        act(vz, "Sculpt Brush Smaller", lambda: self._brush_size(0.8), "[")
        act(vz, "Sculpt Brush Bigger", lambda: self._brush_size(1.25), "]")

        self.deform_menu = mb.addMenu("&Deform")
        nl = self.deform_menu.addMenu("Nonlinear")
        for typ, label in (("bend", "Bend"), ("flare", "Flare"), ("sine", "Sine"), ("squash", "Squash"),
                           ("twist", "Twist"), ("wave", "Wave")):
            act(nl, label, lambda _=False, t=typ: self.create_deformer(t))
        act(self.deform_menu, "Cluster", lambda: self.create_deformer("cluster"))
        act(self.deform_menu, "Delta Mush", lambda: self.create_deformer("deltaMush"))
        self.deform_menu.addSeparator()
        act(self.deform_menu, "Paint Skin Weights Tool", lambda: self.set_tool("skinpaint"))
        self.deform_menu.addSeparator()
        act(self.deform_menu, "Select Deformer Handles", self.select_deformer_handles)
        act(self.deform_menu, "Delete Selected Deformers", self.delete_selected_deformers)

        cm = mb.addMenu("C&rowd")
        act(cm, "Crowd Graph (nodes)", lambda: (self.toggle_dock("Crowd", True), self.crowd_tabs.setCurrentIndex(0)))
        act(cm, "Cook Crowd Graph", lambda: self.crowd_graph.cook())
        act(cm, "Crowd Agents Panel (variants, clips, scatter)", lambda: (self.toggle_dock("Crowd", True), self.crowd_tabs.setCurrentIndex(1)))
        act(cm, "Edit Agents (select / move / turn)", lambda: (self.toggle_dock("Crowd", True), self.crowd_tabs.setCurrentIndex(1), self.crowd_panel.edit_b.setChecked(True)))
        act(cm, "Scatter", lambda: (self.toggle_dock("Crowd", True), self.crowd_tabs.setCurrentIndex(1), self.crowd_panel.scatter()))
        act(cm, "Show / Hide Crowd", lambda: self.crowd_panel.toggle_visible())
        cm.addSeparator()
        act(cm, "Export Crowd for Cinema 4D…", lambda: self.crowd_panel.export_c4d())

        msh = mb.addMenu("&Mesh")                     # Maya Modeling: Mesh / Edit Mesh
        act(msh, "Mirror X", lambda: self.mesh_op("mirror", axis=0))
        act(msh, "Mirror Y", lambda: self.mesh_op("mirror", axis=1))
        act(msh, "Mirror Z", lambda: self.mesh_op("mirror", axis=2))
        act(msh, "Smooth (subdivide)", lambda: self.mesh_op("smooth"))
        act(msh, "Smooth Mesh Preview on (Maya 3)", lambda: self.smooth_preview(1), "3", vp_ctx)
        act(msh, "Smooth Mesh Preview off (Maya 1)", lambda: self.smooth_preview(0), "1", vp_ctx)
        em = mb.addMenu("Edit &Mesh")
        act(em, "Extrude (Ctrl+E on faces)", lambda: self.mesh_op("extrude"))
        act(em, "Inset (Extrude with offset)", lambda: self.mesh_op("inset"))
        act(em, "Bevel (Ctrl+B on edges)", lambda: self.mesh_op("bevel"), "Ctrl+B")
        act(em, "Insert Edge Loop (on the selected edge)", lambda: self.mesh_op("loop"))
        act(em, "Delete Faces (Delete)", lambda: self.mesh_op("delete") if self.model_mode == "face" else None,
            "Delete", vp_ctx)
        act(em, "Merge Vertices", lambda: self.mesh_op("merge"))
        em.addSeparator()
        act(em, "Object Mode (F8)", lambda: self.set_model_mode("object"), "F8")
        act(em, "Vertex (F9)", lambda: self.set_model_mode("vertex"), "F9")
        act(em, "Edge (F10)", lambda: self.set_model_mode("edge"), "F10")
        act(em, "Face (F11)", lambda: self.set_model_mode("face"), "F11")

        self.constrain_menu = mb.addMenu("&Constrain")
        for typ, label in (("parent", "Parent"), ("point", "Point"), ("orient", "Orient"), ("scale", "Scale")):
            act(self.constrain_menu, label, lambda _=False, t=typ: self.create_constraint(t))
        self.mo_act = QtGui.QAction("Maintain Offset", self, checkable=True)
        self.mo_act.setChecked(True)
        self.constrain_menu.addAction(self.mo_act)
        self.constrain_menu.addSeparator()
        act(self.constrain_menu, "Select Constraint Nodes (weights / blend)", self.select_constraint_nodes)
        act(self.constrain_menu, "Bake Constraints of Selected", self.bake_selected_constraints)
        act(self.constrain_menu, "Delete Constraints of Selected", self.delete_selected_constraints)

        self.cache_menu = mb.addMenu("Cach&e")             # Maya: Cache > Alembic Cache
        abc = self.cache_menu.addMenu("Alembic Cache")
        act(abc, "Export All to Alembic…", lambda: self.open_alembic_export(False))
        act(abc, "Export Selection to Alembic…", lambda: self.open_alembic_export(True))
        abc.addSeparator()
        act(abc, "Export with Studio Exporter…", self.open_studio_export)

        self.prism_menu = mb.addMenu("&Prism")         # Prism Pipeline (like in Maya); filled when Prism starts
        act(self.prism_menu, "Load Prism", self.load_prism)

        # Maya menu sets: File..Windows are always there; the menus after them depend on the set (F2-F5)
        self.menu_sets = {"Modeling": [msh, em], "Rigging": [self.deform_menu, self.constrain_menu, self.cache_menu],
                          "Animation": [k, n, vz, self.deform_menu, self.constrain_menu, self.cache_menu],
                          "FX": [cm, vz, self.cache_menu]}
        ms_menu = sp.addMenu("Menu Set")
        for key_, name_ in (("F2", "Modeling"), ("F3", "Rigging"), ("F4", "Animation"), ("F5", "FX")):
            act(ms_menu, name_, lambda _=False, m_=name_: self.set_menu_set(m_), key_)

        h = mb.addMenu("&Help")
        act(h, "Scripting Reference (docs/API.md)", self.open_api_docs)
        act(h, "Rig Report", self.rig_report)
        act(h, "Check for Updates…", lambda: self.check_updates(manual=True))
        act(h, "About " + APP_NAME, self.about)

    def set_menu_set(self, name):
        """Maya's menu set (Status Line combo, F2 Modeling / F3 Rigging / F4 Animation / F5 FX): shows the menus of
        that set after Windows. Hotkeys of hidden menus keep working, as in Maya."""
        sets = getattr(self, "menu_sets", {})
        if name not in sets:
            return
        shown = sets[name]
        for menus in sets.values():
            for m in menus:
                m.menuAction().setVisible(any(m is x for x in shown))
        self.menu_set = name
        combo = getattr(self, "menuset_combo", None)
        if combo is not None and combo.currentText() != name:
            combo.blockSignals(True); combo.setCurrentText(name); combo.blockSignals(False)
        QtCore.QSettings("toolanim", "toolanim").setValue("ui/menuSet", name)

    # ----------------------------------------------------------------- channels
    def channels_of(self, ri, name):
        key = (ri, name)
        if key not in self._chan_cache:
            rig = self.scene.rigs[ri].rig
            self._chan_cache[key] = [cid for cid in ("%s.%s" % (name, a) for a in rig.nodes[name].attrs) if cid in rig.channels]
        return self._chan_cache[key]

    def channel_map(self, ri, name):
        rig = self.scene.rigs[ri].rig
        res = {}
        for cid in self.channels_of(ri, name):
            ch = rig.channels[cid]
            for k, (plug, comp) in TR.items():
                if ch.plug == plug and ch.comp == comp:
                    res[k] = cid
        return res

    # ----------------------------------------------------------------- selection
    def select(self, hits, mods=QtCore.Qt.NoModifier):
        """Maya: Shift toggles, Ctrl removes, Ctrl+Shift adds, nothing replaces (clicks and boxes alike)."""
        hits = [h for h in hits if h]
        if mods & QtCore.Qt.ShiftModifier and mods & QtCore.Qt.ControlModifier:
            sel = list(self.selection) + [h for h in hits if h not in self.selection]
        elif mods & QtCore.Qt.ShiftModifier:
            sel = list(self.selection)
            for h in hits:
                if h in sel:
                    sel.remove(h)
                else:
                    sel.append(h)
        elif mods & QtCore.Qt.ControlModifier:
            sel = [s for s in self.selection if s not in hits]
        else:
            sel = hits
        self.set_selection(sel)

    # ----------------------------------------------------------------- selection in the undo queue (as in Maya)
    def _sel_state(self):
        vp = self.viewport
        return (tuple(self.selection), tuple(tuple(g) for g in (getattr(self, "geo_selection", None) or [])),
                getattr(vp, "set_sel", None), getattr(self, "_last_sel_kind", "ctrl"), getattr(self, "geo_clicked", None))

    def _note_selection(self, before):
        """After a selection change made by the user or a script: one undo step (Z selects back)."""
        if self._sel_restoring or before == self._sel_state():
            return
        from .. import api
        if api._STATE.get("chunk") or Scene._drag_undo == "held":    # inside a script's undo chunk / a drag
            return
        self.scene.push_selection(before)

    def _set_sel_state(self, st):
        sel, geo, set_sel, kind, clicked = st
        s = self.scene
        self._sel_restoring = True
        try:
            self.selection = [(ri, n) for ri, n in sel if ri < len(s.rigs) and n in s.rigs[ri].rig.nodes]
            self.geo_selection = [tuple(g) for g in geo if g[0] < len(s.rigs)]
            self._last_sel_kind = kind
            self.geo_clicked = clicked
            for v in getattr(self, "all_viewports", None) or [self.viewport]:
                v.set_sel = set_sel if set_sel is not None and set_sel[0] < len(s.sets) else None
            from . import script_editor
            script_editor.echo_selection(self, self.selection)
            self.outliner.sync()
            if hasattr(self, "picker"):
                self.picker.sync()
            self.refresh_panels()
            if hasattr(self, "attr_editor"):
                self.attr_editor.refresh(force=True)
            self._sync_hypershade()
            for v in getattr(self, "all_viewports", None) or [self.viewport]:
                v.update()
        finally:
            self._sel_restoring = False
        self.maya_event("SelectionChanged")

    def set_selection(self, sel, from_outliner=False):
        before = self._sel_state()
        self._set_selection(sel, from_outliner)
        self._note_selection(before)

    def _set_selection(self, sel, from_outliner=False):
        self._inspected = None
        if from_outliner:
            self.geo_clicked = None
        if sel or not from_outliner:
            self._ae_camera = None                     # selecting anything else leaves the camera's AE
        self.selection = list(dict.fromkeys(sel))
        from . import script_editor
        script_editor.echo_selection(self, self.selection)
        for v in getattr(self, "all_viewports", None) or [self.viewport]:
            v.set_sel = None
        if self.selection:
            self._last_sel_kind = "ctrl"
        if not from_outliner:
            self.outliner.sync()
        if hasattr(self, "picker"):
            self.picker.sync()
        self.refresh_panels()
        self._sync_hypershade()
        self.maya_event("SelectionChanged")

    def maya_event(self, name, *args):
        """Maya scripts running here (maya.cmds compat) listen to these: scriptJob / MMessage events."""
        m = sys.modules.get("ritmo.mayacompat.ui")
        if m is not None:
            m.fire(name, *args)

    def show_animkey(self):
        """AnimKey (the Maya animation toolbar) running inside toolanim on the maya.cmds compatibility layer, in
        its own panel (dock it anywhere or tear it off). It is loaded from where it is installed for Maya (Documents/maya/AnimKey) and
        shares its settings."""
        animkey_host.load_into_shelf(self)

    def maya_compat_report(self):
        from .. import mayacompat
        rows = mayacompat.unsupported()
        txt = "\n".join("%5d  %s" % (n, k) for k, n in rows.items()) or "Every Maya command scripts used is available."
        QtWidgets.QMessageBox.information(self, "Maya Script Compatibility",
                                          "Maya commands asked for by scripts that toolanim does not have yet:\n\n" + txt)

    def select_all(self):
        self.set_selection([(ri, n.name) for ri, inst in enumerate(self.scene.rigs) for n in inst.rig.controls
                            if not getattr(inst.rig, "is_warp_rig", False)])

    # ----------------------------------------------------------------- refresh
    def refresh_panels(self):
        self.channelbox.refresh()
        if hasattr(self, "attr_editor"):
            self.attr_editor.refresh()
        self.graph.refresh()
        self.timeline.update()
        self.viewport.update()
        if hasattr(self, "dopesheet"):
            self.dopesheet.update()

    def set_frustum_culling(self, on):
        self.viewport.frustum_culling = bool(on)
        if self.cull_act.isChecked() != bool(on):
            self.cull_act.setChecked(bool(on))
        QtCore.QSettings("toolanim", "toolanim").setValue("viewport/frustumCulling", bool(on))
        self.viewport.update()

    def pose_changed(self, final=True, autokey=True):
        if final and hasattr(self, "sculpt_panel"):
            self.sculpt_panel.refresh()
        if final and autokey and self.autokey and self.scene.pending:
            by = {}
            for (ri, cid) in list(self.scene.pending):
                by.setdefault(ri, []).append(cid)
            for ri, cids in by.items():
                self.scene.set_key(ri, cids)
        self.channelbox.refresh()
        if hasattr(self, "attr_editor") and self.attr_editor.isVisible():
            self.attr_editor.refresh_values()
        self.viewport.update()
        dragging = not final and (self.viewport.drag is not None or self.channelbox.drag)
        if not dragging:
            self.timeline.update()
        if final:
            if hasattr(self, "dopesheet"):
                self.dopesheet.update()
            self.graph.refresh()
        else:
            # while dragging, the editors follow at ~10 Hz: the viewport gets the time (Maya does the same)
            now = time.perf_counter()
            if now - getattr(self, "_last_editor_paint", 0.0) > 0.1:
                self._last_editor_paint = now
                self.timeline.update()
                self.graph.canvas.update()
                if hasattr(self, "dopesheet"):
                    self.dopesheet.update()

    def _on_invalidate(self):
        if not self.playing and not self.cache_timer.isActive():
            self.cache_timer.start(0)

    def _cache_step(self):
        if getattr(self, "_loading", False):
            return
        if self.viewport.drag or self.channelbox.drag or self.graph.canvas.drag:
            return
        done = self.scene.fill_cache(0.008)
        self.timeline.update()
        if done:
            self.cache_timer.stop()
            QtCore.QTimer.singleShot(1500, self._prepare_rigs_idle)

    def _prepare_rigs_idle(self):
        """Idle time: get one character's incremental evaluation ready (so its first edit does not pause)."""
        if getattr(self, "_loading", False) or self.playing \
                or self.viewport.drag or self.viewport.stroke is not None or QtWidgets.QApplication.mouseButtons():
            return
        for inst in self.scene.rigs:
            prog = getattr(inst.rig, "prog", None)
            if prog is not None and hasattr(prog, "prepare_partial") and not prog._partial_ready:
                prog.prepare_partial()
                QtCore.QTimer.singleShot(400, self._prepare_rigs_idle)
                return
            self.viewport.update()
            # undo copies of every rig made while idle, so the first click on a control does not stall
            QtCore.QTimer.singleShot(0, self._prewarm_undo)

    def _prewarm_undo(self):
        if self.viewport.drag or self.playing:
            return
        for r in self.scene.rigs:
            self.scene._rig_state(r)

    # ----------------------------------------------------------------- time
    def set_ranges(self, start, end, anim=None):
        """Playback and animation range at once: one field at a time would clip the others (and the scene) halfway."""
        start, end = int(start), max(int(start) + 1, int(end))
        a0, a1 = anim or (start, end)
        a0, a1 = min(int(a0), start), max(int(a1), end)
        frame = self.scene.frame
        for sp, v in ((self.anim_start, a0), (self.anim_end, a1), (self.start_spin, start), (self.end_spin, end)):
            sp.blockSignals(True); sp.setValue(v); sp.blockSignals(False)
        self._range_changed()
        self.scene.anim_range = (a0, a1)
        self.scene.frame = max(start, min(end, frame))
        self.range_slider.update()

    def _range_changed(self):
        self.scene.start = self.start_spin.value()
        self.scene.end = max(self.scene.start + 1, self.end_spin.value())
        self.scene.frame = max(self.scene.start, min(self.scene.end, self.scene.frame))
        self._on_invalidate()
        self.refresh_panels()

    # ----------------------------------------------------------------- Maya conveniences
    def _control_parent(self, ri, node):
        p = node.parent
        while p is not None and not p.is_control:
            p = p.parent
        return p

    def pickwalk(self, direction):
        """Maya pickwalk on the control hierarchy: up = parent control, down = first child control,
        left / right = previous / next control with the same parent control."""
        if not self.selection:
            return
        new = []
        for ri, name in self.selection:
            rig = self.scene.rigs[ri].rig
            node = rig.nodes[name]
            target = None
            if direction == "up":
                target = self._control_parent(ri, node)
            elif direction == "down":
                frontier = list(node.children)
                while frontier and target is None:
                    nxt = []
                    for c in frontier:
                        if c.is_control:
                            target = c
                            break
                        nxt += list(c.children)
                    frontier = nxt
            else:
                par = self._control_parent(ri, node)
                sib = [n for n in rig.controls if self._control_parent(ri, n) is par]
                sib.sort(key=lambda n: n.name)
                if len(sib) > 1:
                    i = next(k for k, n in enumerate(sib) if n.name == name)
                    target = sib[(i + (1 if direction == "right" else -1)) % len(sib)]
            new.append((ri, target.name if target is not None else name))
        self.set_selection(new)

    def isolate_select(self):
        """Maya isolate select: only the characters of the selection stay visible (again: everything back)."""
        iso = getattr(self, "_isolate", None)
        mr = self.scene.model_rig()
        if iso is not None:
            for r, v in zip(self.scene.rigs, iso["rigs"]):
                r.visible = v
            self.viewport.show_sets = iso["sets"]
            if mr is not None and "models" in iso:
                mr.hidden_nodes = set(iso["models"])
            if iso.get("set_vis") is not None:
                for st, v in zip(self.scene.sets, iso["set_vis"]):
                    st["visible"] = v
            self._isolate = None
            self.status.showMessage("Isolate select off", 2000)
        else:
            keep = {ri for ri, _n in self.selection}
            set_sel = getattr(self.viewport, "set_sel", None)
            if not keep and set_sel is None:
                self.status.showMessage("Select a control, an object or a set to isolate", 2500)
                return
            self._isolate = {"rigs": [r.visible for r in self.scene.rigs], "sets": self.viewport.show_sets}
            for ri, r in enumerate(self.scene.rigs):
                r.visible = ri in keep
            mri = self.scene.rigs.index(mr) if mr is not None else -1
            if mri in keep:                          # objects made in toolanim: only the selected ones stay
                self._isolate["models"] = set(getattr(mr, "hidden_nodes", ()) or ())
                picked = {n for ri, n in self.selection if ri == mri}
                mr.hidden_nodes = set(self._isolate["models"]) | {m["name"] for m in self.scene.models
                                                                  if m["name"] not in picked}
            if set_sel is not None and not keep:     # a referenced set picked in the viewport: only that set
                self._isolate["set_vis"] = [st.get("visible", True) for st in self.scene.sets]
                for i, st in enumerate(self.scene.sets):
                    st["visible"] = i == set_sel[0]
            else:
                self.viewport.show_sets = False
            self.status.showMessage("Isolate select on — Ctrl+1 again shows everything", 3000)
        self.outliner.rebuild()
        self.viewport.update()

    def hide_selected(self):
        """Maya Ctrl+H: hide the characters of the selection."""
        ris = sorted({ri for ri, _n in self.selection})
        env = self.viewport.set_sel if not ris else None
        if env is not None and env[0] < len(self.scene.sets):      # an object of the environment, or all of it
            self._hide_set_object(env, True)
            self._last_hidden = []
            self._last_hidden_set = env
            self.set_selection([])
            self.outliner.rebuild()
            self.viewport.update()
            return
        if not ris:
            return
        for ri in ris:
            self.scene.rigs[ri].visible = False
        self._last_hidden = ris
        self._last_hidden_set = None
        self.set_selection([])
        self.outliner.rebuild()
        self.viewport.update()

    def _hide_set_object(self, env, hide):
        st = self.scene.sets[env[0]]
        if not env[1]:
            st["visible"] = not hide
            return
        h = set(st.get("hidden") or ())
        (h.add if hide else h.discard)(env[1])
        st["hidden"] = sorted(h)

    def show_last_hidden(self):
        """Maya Ctrl+Shift+H: show what Ctrl+H hid last."""
        env = getattr(self, "_last_hidden_set", None)
        if env is not None and env[0] < len(self.scene.sets):
            self._hide_set_object(env, False)
        for ri in getattr(self, "_last_hidden", []):
            if ri < len(self.scene.rigs):
                self.scene.rigs[ri].visible = True
        self.outliner.rebuild()
        self.viewport.update()

    def add_bookmark_dialog(self):
        s = self.scene
        name, ok = QtWidgets.QInputDialog.getText(self, "Time slider bookmark", "Name:", text="bookmark%d" % (len(s.bookmarks) + 1))
        if not ok:
            return
        from .. import api
        api.add_bookmark(name or "bookmark", s.frame, s.frame)
        self.timeline.update()

    def clear_bookmarks(self):
        self.scene.bookmarks = []
        self.timeline.update()

    def _attrs_only(self, ri, name):
        """Is it a rig mesh's transform that is only here for the attributes added to it (or a time warp)?"""
        if ri < len(self.scene.rigs) and getattr(self.scene.rigs[ri].rig, "is_warp_rig", False):
            return True
        c = getattr(getattr(self.scene.rigs[ri].rig, "prog", None), "compiler", None) if ri < len(self.scene.rigs) else None
        return bool(c is not None and c.nodes.get(name, {}).get("attrsOnly"))

    def _mesh_attr_node(self, ri, mi):
        g = self.scene.rigs[ri].attr_edits.get("graph") or {}
        if not g.get("attrs"):
            return None
        from ..mayacompat.graphwrap import mesh_name
        x = mesh_name(ri, mi).rpartition(":")[2]
        return x if x in g["attrs"] and x in self.scene.rigs[ri].rig.nodes else None

    def select_geometry(self, items, mods=QtCore.Qt.NoModifier):
        """Rig meshes selected (Maya: clicking geometry): [(rig index, mesh index)]. Shift adds, Ctrl removes."""
        before = self._sel_state()
        self._select_geometry(items, mods)
        self._note_selection(before)

    def _select_geometry(self, items, mods=QtCore.Qt.NoModifier):
        cur = list(getattr(self, "geo_selection", []) or [])
        if mods & QtCore.Qt.ShiftModifier and mods & QtCore.Qt.ControlModifier:      # Maya: Ctrl+Shift adds
            sel = cur + [x for x in items if x not in cur]
        elif mods & QtCore.Qt.ShiftModifier:                                        # Shift toggles
            sel = [x for x in cur if x not in items] + [x for x in items if x not in cur]
        elif mods & QtCore.Qt.ControlModifier:
            sel = [x for x in cur if x not in items]
        else:
            sel = list(items)
        self.geo_selection = sel
        self._last_sel_kind = "geo" if sel else "ctrl"
        if sel:
            ri, mi = sel[-1]
            inst = self.scene.rigs[ri]
            m = inst.rig.meshes[mi]
            self.status.showMessage("%s:%s  (%d vertices)" % (inst.namespace, m.get("name", "mesh"), m.get("n", 0)), 4000)
        # a mesh with attributes added in the shot (sculpt sliders): its transform is in the Channel Box / Graph Editor
        own = []
        for ri, mi in sel:
            x = self._mesh_attr_node(ri, mi)
            if x:
                own.append((ri, x))
        # Maya: a plain click replaces the selection (on nothing: deselects everything, manipulator included)
        keep = [] if own or not (mods & (QtCore.Qt.ShiftModifier | QtCore.Qt.ControlModifier)) else \
            [s for s in self.selection if not self._attrs_only(*s)]
        if own != self.selection and (own or len(keep) != len(self.selection)):
            self.selection = own or keep
            self.refresh_panels()
        if hasattr(self, "outliner"):
            self.outliner.sync()
        if hasattr(self, "attr_editor"):
            self.attr_editor.refresh(force=True)
        self._sync_hypershade()
        self.viewport.update()

    def select_set(self, si, path="", from_outliner=False):
        """An object of a referenced set (environment, props), a group of it, or the whole set (path "")."""
        before = self._sel_state()
        self._select_set(si, path, from_outliner)
        self._note_selection(before)

    def _select_set(self, si, path="", from_outliner=False):
        hit = self.scene.set_node(si) if not path else None
        if hit is not None:
            # the whole set: its keyable group is what is selected (Channel Box keys, manipulator), like Maya's
            # top node of a reference / import; the set stays highlighted
            self.geo_selection = []
            self.geo_clicked = None
            self._set_selection([hit], from_outliner)
            for v in getattr(self, "all_viewports", None) or [self.viewport]:
                v.set_sel = (si, "")
                v.update()
            self._sync_hypershade()
            return
        self.geo_selection = []
        self.geo_clicked = None
        self._inspected = None
        self._ae_camera = None
        self._last_sel_kind = "ctrl"
        self.selection = []
        vps = getattr(self, "all_viewports", None) or [self.viewport]
        for v in vps:
            v.set_sel = (si, path)
        if not from_outliner:
            self.outliner.sync()
        if hasattr(self, "picker"):
            self.picker.sync()
        self.refresh_panels()
        self._sync_hypershade()
        for v in vps:
            v.update()
        name = path.split("/")[-1] or self.scene.sets[si].get("name", "set")
        self.status.showMessage(name if self.viewport.set_dressing else
                                "%s  (locked: turn on Set Dressing, Ctrl+Shift+D, to move it)" % name, 5000)
        self.maya_event("SelectionChanged")

    def _sync_hypershade(self):
        hs = getattr(self, "_hypershade", None)
        if hs is not None and hs.isVisible():
            hs.sync_selection()
        uv = getattr(self, "_uv_editor", None)
        if uv is not None and uv.isVisible():
            uv.refresh()

    # ----------------------------------------------------------------- constraints (Constrain menu)
    def _helper_rig(self, ri):
        r = self.scene.rigs[ri].rig
        return getattr(r, "is_deformer_rig", False) or getattr(r, "is_constraint_rig", False) or \
            getattr(r, "is_light_rig", False) or getattr(r, "is_cam_rig", False) or getattr(r, "is_warp_rig", False) or getattr(r, "is_model_rig", False)

    def create_constraint(self, typ):
        """Maya order: select the target(s), then the control to constrain last."""
        sel = [x for x in self.selection if not self._helper_rig(x[0])]
        if len(sel) < 2:
            self.status.showMessage("Select the target(s), then the control to constrain (last)", 4000)
            return None
        try:
            name = self.scene.add_constraint(typ, sel[-1], sel[:-1], maintain_offset=self.mo_act.isChecked())
        except ValueError as e:
            self.status.showMessage(str(e), 5000)
            return None
        self._after_constraints()
        self.status.showMessage("%s: %s follows %s (weights / blend in the Channel Box: Constrain > Select "
                                "Constraint Nodes)" % (name, sel[-1][1], ", ".join(n for _r, n in sel[:-1])), 6000)
        return name

    def _after_constraints(self):
        self._chan_cache = {}
        self.viewport.rebuild()
        self.outliner.rebuild()
        self.pose_changed(True)

    def _constraints_of_selection(self):
        sel = {(self.scene.rigs[ri].namespace, n) for ri, n in self.selection}
        cr = self.scene.constraint_rig()
        cri = self.scene.rigs.index(cr) if cr is not None else None
        out = []
        for c in self.scene.constraints:
            if tuple(c["driven"]) in sel or (cri is not None and (cri, c["name"]) in self.selection):
                out.append(c["name"])
        return out

    def select_constraint_nodes(self):
        cr = self.scene.constraint_rig()
        if cr is None:
            return
        names = self._constraints_of_selection() or [c["name"] for c in self.scene.constraints]
        self.set_selection([(self.scene.rigs.index(cr), n) for n in names])

    def bake_selected_constraints(self):
        names = self._constraints_of_selection()
        for n in names:
            self.scene.bake_constraint(n)
        self._after_constraints()
        self.status.showMessage("Baked %d constraint(s) to keys" % len(names), 4000)

    def delete_selected_constraints(self):
        names = self._constraints_of_selection()
        for n in names:
            self.scene.delete_constraint(n)
        self.selection = [x for x in self.selection if x[0] < len(self.scene.rigs)]
        self._after_constraints()

    # ----------------------------------------------------------------- deformers (Deform menu)
    def _deformer_targets(self):
        geo = [g for g in (getattr(self, "geo_selection", []) or [])
               if not self._helper_rig(g[0])]
        if geo:
            return geo
        ris = sorted({ri for ri, _n in self.selection if not self._helper_rig(ri)})
        return [(ri, mi) for ri in ris for mi, m in enumerate(self.scene.rigs[ri].rig.meshes) if m.get("dynamic")]

    def create_deformer(self, typ):
        """Maya Deform menu: on the selected geometry, else on every mesh of the selected characters."""
        targets = self._deformer_targets()
        if not targets:
            self.status.showMessage("Select geometry (Select > Select Geometry) or a control of the character", 4000)
            return
        try:
            name = self.scene.add_deformer(typ, targets)
        except ValueError as e:
            self.status.showMessage(str(e), 4000)
            return
        self._chan_cache = {}
        self.viewport.rebuild()
        self.outliner.rebuild(); self.ref_editor.rebuild()
        di = self.scene.rigs.index(self.scene.deformer_rig())
        self.set_selection([(di, name)])
        self.status.showMessage("%s on %d mesh(es): animate it in the Channel Box (Maya reads it back on export)" %
                                (name, len(targets)), 5000)

    def select_deformer_handles(self):
        dr = self.scene.deformer_rig()
        if dr is not None:
            di = self.scene.rigs.index(dr)
            self.set_selection([(di, d["name"]) for d in self.scene.deformers])

    def delete_selected_deformers(self):
        dr = self.scene.deformer_rig()
        if dr is None:
            return
        di = self.scene.rigs.index(dr)
        names = [n for ri, n in self.selection if ri == di and any(d["name"] == n for d in self.scene.deformers)]
        for n in names:
            self.scene.delete_deformer(n)
        self.selection = []
        self._chan_cache = {}
        self.viewport.rebuild(); self.outliner.rebuild()
        self.refresh_panels()

    def select_character_controls(self):
        ris = sorted({ri for ri, _n in self.selection})
        self.set_selection([(ri, n.name) for ri in ris for n in self.scene.rigs[ri].rig.controls])

    def select_mirror(self):
        out = []
        for ri, name in self.selection:
            m = tools.mirror_name(name)
            out.append((ri, m) if m and m in self.scene.rigs[ri].rig.nodes else (ri, name))
        self.set_selection(out)

    def toggle_geo_select(self, on=None):
        on = self.geo_select_act.isChecked() if on is None or not isinstance(on, bool) else on
        self.viewport.set_select_mask("geometry", on)
        self.status.showMessage("Click selects %s" % ("geometry" if on else "controls"), 2500)

    def set_select_mask(self, curves=None, joints=None, geometry=None, sets=None):
        """Maya selection mask: which object types a click / box selects."""
        for k, v in (("curves", curves), ("joints", joints), ("geometry", geometry), ("sets", sets)):
            if v is not None:
                self.viewport.set_select_mask(k, v)
        return dict(self.viewport.sel_mask)

    def _sync_selmode(self):
        bs = getattr(self, "selmode_buttons", None)
        if bs:
            b = bs["object" if self.model_mode == "object" else "component"]
            if not b.isChecked():
                b.blockSignals(True); b.setChecked(True); b.blockSignals(False)

    def _sync_select_mask(self):
        m = self.viewport.sel_mask
        for k, b in getattr(self, "mask_buttons", {}).items():
            if b.isChecked() != bool(m[k]):
                b.blockSignals(True); b.setChecked(bool(m[k])); b.blockSignals(False)
        a = getattr(self, "geo_select_act", None)
        if a is not None and a.isChecked() != bool(m["geometry"]):
            a.blockSignals(True); a.setChecked(bool(m["geometry"])); a.blockSignals(False)

    def open_api_docs(self):
        from .. import api
        d = api.examples_dir()
        doc = os.path.join(os.path.dirname(os.path.dirname(d)), "docs", "API.md") if d else None
        if doc and os.path.exists(doc):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(doc))
        else:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://github.com/gnzlf/ritmo/blob/main/docs/API.md"))

    def toggle_dock(self, title, show=None):
        from . import mayalayout
        if title in getattr(self, "tool_settings", ToolSettings).PAGES:
            # Sculpt / Paint Skin Weights / Grease Pencil: pages of Tool Settings (Maya)
            d = mayalayout.docks(self).get("Tool Settings")
            vis = (not (d.isVisible() and self.tool_settings.current() == title)) if show is None else show
            if vis:
                self.tool_settings.show_page(title)
            d.setVisible(vis)
            if vis:
                d.raise_()
            return
        d = mayalayout.docks(self).get(title)
        if d is None:
            return
        vis = (not d.isVisible()) if show is None else show
        if vis and d.isFloating() and getattr(d, "_win_size", None) and not getattr(d, "_placed", False):
            # first time: a window of its own size, centred on the main window
            w_, h_ = d._win_size
            c = self.geometry().center()
            d.resize(w_, h_)
            d.move(c.x() - w_ // 2, c.y() - h_ // 2)
            d._placed = True
        d.setVisible(vis)
        if vis:
            d.raise_()

    def image_plane_dialog(self):
        """Maya: a reference image / sequence on the current camera (behind or in front, opacity, frame offset)."""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Image plane (an image, or one frame of a sequence)", "",
                                                        "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.exr)")
        if not path:
            return
        d = QtWidgets.QDialog(self); d.setWindowTitle("Image plane")
        f = QtWidgets.QFormLayout(d)
        depth = QtWidgets.QComboBox(); depth.addItems(["Behind the scene", "In front (with opacity)"])
        op = DragSpin(); op.setRange(0.05, 1.0); op.setSingleStep(0.05); op.setValue(1.0)
        off = DragInt(); off.setRange(-100000, 100000)
        cam = QtWidgets.QComboBox(); cam.addItems(["This camera (%s)" % self.viewport.cam.name, "Every camera"])
        f.addRow("Depth", depth); f.addRow("Opacity", op); f.addRow("Frame offset (sequences)", off); f.addRow("Camera", cam)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept); bb.rejected.connect(d.reject); f.addRow(bb)
        if d.exec() != QtWidgets.QDialog.Accepted:
            return
        from . import imageplane
        self.scene.checkpoint()
        imageplane.add(self.scene, path, self.viewport.cam.name if cam.currentIndex() == 0 else "*",
                       "back" if depth.currentIndex() == 0 else "front", op.value(), off.value())
        self.viewport.update()

    def remove_image_planes(self):
        if self.scene.image_planes:
            self.scene.checkpoint()
            self.scene.image_planes = []
            self.viewport.update()

    # ----------------------------------------------------------------- Prism Pipeline
    def load_prism(self):
        """Start Prism in this window (it also starts by itself when Prism is installed)."""
        if self.pcore is not None:
            return self.pcore
        from .. import prism_bridge
        if prism_bridge.find_prism() is None:
            QtWidgets.QMessageBox.information(self, "Prism", "Prism 2 was not found (set PRISM_ROOT to its folder).")
            return None
        try:
            prism_bridge.start(self)
        except Exception as e:
            import traceback
            traceback.print_exc()
            QtWidgets.QMessageBox.warning(self, "Prism", "Prism could not start:\n%s" % e)
            return None
        return self.pcore

    def prism_started(self, core):
        """Called by the Toolanim Prism plugin: the Prism menu and shelf, like Maya's."""
        self.pcore = core
        m = self.prism_menu
        m.clear()
        for label, fn in (("Save Version", core.saveScene), ("Save with Comment...", core.saveWithComment),
                          ("Project Browser...", core.projectBrowser), ("State Manager...", core.stateManager),
                          (None, None),
                          ("Import (State Manager)...", lambda: self._prism_state("ImportFile")),
                          ("Export (State Manager)...", lambda: self._prism_state("Export")),
                          ("Playblast (State Manager)...", lambda: self._prism_state("Playblast")),
                          (None, None), ("Settings...", core.prismSettings)):
            if label is None:
                m.addSeparator()
            else:
                m.addAction(label, lambda f=fn: f())
        tabs = getattr(self, "_shelf_tabs", None)
        if tabs is not None and not any(tabs.tabText(i) == "Prism" for i in range(tabs.count())):
            w = QtWidgets.QWidget(); lay = QtWidgets.QHBoxLayout(w); lay.setContentsMargins(2, 2, 2, 2); lay.setSpacing(2)
            for text, tip, fn in (("Save", "Save Version", core.saveScene), ("Comment", "Save with Comment", core.saveWithComment),
                                  ("Browser", "Project Browser", core.projectBrowser), ("States", "State Manager", core.stateManager),
                                  ("Import", "Import a product (rig, set, camera...)", lambda: self._prism_state("ImportFile")),
                                  ("Export", "Export animation / meshes", lambda: self._prism_state("Export")),
                                  ("Playblast", "Playblast to the project", lambda: self._prism_state("Playblast")),
                                  ("Settings", "Prism Settings", core.prismSettings)):
                b = QtWidgets.QPushButton(text); b.setToolTip(tip); b.clicked.connect(lambda _=False, f=fn: f())
                lay.addWidget(b)
            lay.addStretch(1)
            tabs.addTab(w, "Prism")
            mayalayout.sync_shelf(self)
        self.status.showMessage("Prism %s loaded" % getattr(core, "version", ""), 5000)

    def _prism_state(self, kind):
        """Open the State Manager with a new state of that kind (Maya shelf: Import / Export / Playblast)."""
        core = self.pcore
        if core is None:
            return
        core.stateManager()
        sm = getattr(core, "sm", None)
        if sm is not None:
            try:
                sm.createState(kind)
            except Exception:
                pass

    def prism_import_rig(self, path, namespace, replace=None):
        """A Maya rig file as a reference (exported once with mayapy, cached); replace: the namespace of a rig to
        swap to this file / version (its animation stays). Returns the rig index."""
        from .. import mayashot
        dlg = QtWidgets.QProgressDialog("Reading the rig %s in Maya (mayapy)…" % os.path.basename(path), None, 0, 0, self)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show(); QtWidgets.QApplication.processEvents()
        try:
            rrig, cached = mayashot.export_rig_cached(path)
        finally:
            dlg.close()
        if replace:
            ri = next((i for i, r in enumerate(self.scene.rigs) if r.namespace == replace), None)
            if ri is not None:
                self.scene.reload_rig(ri, rrig, source=path)
                self._after_load_light(); self.viewport.rebuild()
                return ri
        used = {r.namespace for r in self.scene.rigs}
        ns, k = namespace, 1
        while ns in used:
            k += 1; ns = "%s%d" % (namespace, k)
        inst = self.scene.add_rig(rrig, ns)
        inst.source = path
        self._after_load()
        return self.scene.rigs.index(inst)

    def prism_import_file(self, path, replace=None):
        """Sets / props (.abc .fbx .usd): a referenced set, or the cameras of a shot-camera file.
        Returns ("set", index) or ("cam", name)."""
        from ..io.sets import load_cameras
        try:
            cams = load_cameras(path, self.scene.fps)
        except Exception:
            cams = []
        meshes = True
        try:
            from ..io import sets as setio
            meshes = bool(setio.load(path)[0])
        except Exception:
            pass
        if cams and not meshes:
            self.import_camera_dialog(path)
            return "cam", cams[0]["name"]
        if replace is not None and str(replace).isdigit() and int(replace) < len(self.scene.sets):
            self.replace_set(int(replace), path)
            return "set", int(replace)
        self.reference_set(path)
        return "set", len(self.scene.sets) - 1

    def prism_playblast(self, output_name, start, end, camera=None, resolution=None, padding=4):
        """Prism Playblast state: images named like Prism wants (<name>.####.jpg) through a camera."""
        import re as _re
        out = output_name
        m = _re.search(r"#+", os.path.basename(out))
        fmt = out.replace(m.group(0), "%%0%dd" % len(m.group(0))) if m else \
            os.path.splitext(out)[0] + ".%%0%dd" % padding + os.path.splitext(out)[1]
        os.makedirs(os.path.dirname(out), exist_ok=True)
        prev = self.viewport.scene_cam
        if camera and camera != "persp":
            idx = next((i for i, c in enumerate(self.scene.camera_names()) if c == camera), None)
            if idx is not None:
                self.look_through(idx)
        elif camera == "persp":
            self.look_through(None)
        vp = self.viewport
        s = self.scene
        keep = s.frame
        old = getattr(vp, "hide_overlay", False)
        vp.hide_overlay = True
        w, h = resolution or tuple(getattr(s, "render_resolution", None) or (1920, 1080))
        try:
            for f in range(int(start), int(end) + 1):
                s.set_frame(f)
                img = vp.grabFramebuffer()
                if w and h:
                    img = img.scaled(int(w), int(h), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                img.save(fmt % f, "JPG" if fmt.lower().endswith((".jpg", ".jpeg")) else None, 92)
                QtWidgets.QApplication.processEvents()
        finally:
            vp.hide_overlay = old
            s.set_frame(keep)
            vp.scene_cam = prev
            vp.update()
        return fmt

    def open_alembic_export(self, selection):
        """Cache > Alembic Cache > Export All / Export Selection to Alembic: written by toolanim (no Maya), Maya's options."""
        from . import alembic_export
        return alembic_export.open_options(self, selection)

    def open_studio_export(self):
        from . import studio_export
        return studio_export.open_dialog(self)

    def open_render_view(self):
        from . import render_view
        return render_view.open_render_view(self)

    def open_uv_editor(self):
        from . import uv_editor
        return uv_editor.open_uv_editor(self)

    def uv_op(self, kind, axis="best"):
        from . import uv_editor
        uv_editor.apply_to_selection(self, kind, axis)

    def open_hypershade(self):
        from . import hypershade
        return hypershade.open_hypershade(self)

    def open_node_editor(self):
        self.toggle_dock("Node Editor", True)
        self.node_editor.graph_selection()

    def inspect_node(self, ri, name):
        """Show any rig node in the Attribute Editor (controls also become the selection)."""
        inst = self.scene.rigs[ri]
        if name in {n.name for n in inst.rig.controls}:
            self._inspected = None
            if (ri, name) not in self.selection:
                self.set_selection([(ri, name)])
        else:
            self._inspected = (ri, name)
        self.attr_editor.refresh(force=True)

    def show_attribute_editor(self):
        """Maya Ctrl+A: Attribute Editor (again: back to the Channel Box)."""
        from . import mayalayout
        d = mayalayout.docks(self)
        ae, cb = d.get("Attribute Editor"), d.get("Channel Box")
        if ae is None:
            return
        if ae.isVisible() and not ae.visibleRegion().isEmpty() and cb is not None:
            cb.show(); cb.raise_()
        else:
            ae.show(); ae.raise_()
            self.attr_editor.refresh()

    def closeEvent(self, e):
        from . import mayalayout
        try:
            mayalayout.save(self)
        except Exception:
            crashlog.warn("window layout not saved")
        super().closeEvent(e)

    def xray_opacity_dialog(self):
        """Display > X-Ray Opacity: a slider that changes the see-through geometry live (and turns X-Ray on)."""
        from . import prefs as _p
        if not self.viewport.xray:
            self._toggle_vp("xray")
        d = QtWidgets.QDialog(self); d.setWindowTitle("X-Ray Opacity")
        lay = QtWidgets.QHBoxLayout(d)
        sl = QtWidgets.QSlider(QtCore.Qt.Horizontal); sl.setRange(5, 95); sl.setValue(int(_p.get("viewport/xrayOpacity")))
        lab = QtWidgets.QLabel("%d %%" % sl.value()); lab.setMinimumWidth(40)

        def changed(v):
            _p.set_("viewport/xrayOpacity", int(v)); lab.setText("%d %%" % v)
            for vp in getattr(self, "all_viewports", None) or [self.viewport]:
                vp.update()
        sl.valueChanged.connect(changed)
        lay.addWidget(sl, 1); lay.addWidget(lab)
        d.resize(320, 60); d.show()
        self._xray_dlg = d
        return d

    def goto(self, f):
        f = int(round(f)) if abs(f - round(f)) < 1e-4 else round(float(f), 3)      # sub-frames stay
        self.scene.set_frame(f)
        self.maya_event("timeChanged")
        if hasattr(self, "cur_spin"):
            self.cur_spin.blockSignals(True); self.cur_spin.setValue(f); self.cur_spin.blockSignals(False)
        self.channelbox.refresh()
        if self.camera_panel.isVisible():
            self.camera_panel.refresh()
        if self.attr_editor.isVisible():
            self.attr_editor.refresh_values()
        self.timeline.update()
        self.graph.canvas.update()
        self.viewport.update()
        if hasattr(self, "dopesheet"):
            self.dopesheet.update()

    def step(self, d):
        s = self.scene
        f = s.frame + d
        if s.frame != int(s.frame):                # from a sub-frame: the next / previous whole frame
            f = int(s.frame) + (1 if d > 0 else 0)
        if f > s.end: f = s.start
        if f < s.start: f = s.end
        self.goto(f)

    def step_key(self, d):
        ts = set()
        items = self.selection or [(ri, n.name) for ri, inst in enumerate(self.scene.rigs) for n in inst.rig.controls]
        for ri, name in items:
            ts.update(self.scene.key_times(ri, self.channels_of(ri, name)))
        ts = sorted(ts)
        f = self.scene.frame
        cand = [t for t in ts if (t > f + 1e-6 if d > 0 else t < f - 1e-6)]
        if cand:
            self.goto(cand[0] if d > 0 else cand[-1])

    def toggle_play(self):
        self.playing = not self.playing
        if self.scene.display_layers:          # Maya: layers with P off hide while playing
            self.scene.apply_display_layers(playing=self.playing)
            self.viewport._vis_key = None; self.viewport._vis_base_key = None
        if self.playing:
            self.cache_timer.stop()
            self._play_t0 = time.perf_counter()
            self._play_f0 = self.scene.frame
            self.play_timer.start(1)
            self._start_audio(self.scene.frame)
        else:
            self.play_timer.stop()
            self.audio_player.stop()
            self._on_invalidate()

    def _start_audio(self, frame):
        au = self.scene.audio
        if au and self.audio_player.ok:
            self.audio_player.play_from((frame - au.get("offset", 1)) / self.scene.fps)

    # ----------------------------------------------------------------- audio / playblast / script
    def import_audio(self, path=None):
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import audio", "", "WAV audio (*.wav)")
        if not path:
            return
        try:
            peaks, dur, rate = extras.load_wave_peaks(path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Audio", "Could not read %s:\n%s" % (path, e))
            return
        self.scene.audio = {"path": os.path.abspath(path), "offset": self.scene.start, "_peaks": peaks, "_rate": rate}
        self.audio_player.set_source(path)
        end = self.scene.start + int(round(dur * self.scene.fps))
        if end > self.scene.end:
            self.end_spin.setValue(end)
        self.timeline.update()
        self.status.showMessage("Audio: %s (%.1fs)" % (os.path.basename(path), dur), 4000)

    def remove_audio(self):
        self.scene.audio = None
        self.audio_player.stop()
        self.timeline.update()

    def _reload_audio(self):
        au = self.scene.audio
        if au and os.path.exists(au.get("path", "")) and au.get("_peaks") is None:
            try:
                au["_peaks"], _, au["_rate"] = extras.load_wave_peaks(au["path"])
                self.audio_player.set_source(au["path"])
            except Exception:
                crashlog.warn("audio not loaded: %s" % au.get("path"))

    def playblast_dialog(self):
        base = os.path.splitext(self.scene.path)[0] + "_playblast" if self.scene.path else \
            os.path.join(os.path.expanduser("~"), APP_NAME + "_playblast")
        s = self.scene
        # Maya Playblast Options: range, size, HUD, MP4 only
        opt = QtWidgets.QDialog(self); opt.setWindowTitle("Playblast Options")
        fl = QtWidgets.QFormLayout(opt)
        st = getattr(self, "_pb_opts", {})
        folder_e = QtWidgets.QLineEdit(st.get("folder") or os.path.dirname(base))
        br = QtWidgets.QPushButton("Browse…")
        br.clicked.connect(lambda: folder_e.setText(QtWidgets.QFileDialog.getExistingDirectory(
            opt, "Playblast folder", folder_e.text()) or folder_e.text()))
        row = QtWidgets.QHBoxLayout(); row.addWidget(folder_e, 1); row.addWidget(br)
        fl.addRow("Folder", row)
        a_e = DragInt(); a_e.setRange(-100000, 100000); a_e.setValue(s.start)
        b_e = DragInt(); b_e.setRange(-100000, 100000); b_e.setValue(s.end)
        rr = QtWidgets.QHBoxLayout(); rr.addWidget(a_e); rr.addWidget(b_e)
        fl.addRow("Time range", rr)
        w_e = DragInt(); w_e.setRange(16, 8192); w_e.setValue(st.get("w", 1920))
        h_e = DragInt(); h_e.setRange(16, 8192); h_e.setValue(st.get("h", 1080))
        sr = QtWidgets.QHBoxLayout(); sr.addWidget(w_e); sr.addWidget(h_e)
        fl.addRow("Display size", sr)
        hud_c = QtWidgets.QCheckBox("Heads-up display (scene, camera, focal length, frame)"); hud_c.setChecked(st.get("hud", True))
        fl.addRow(hud_c)
        only_c = QtWidgets.QCheckBox("MP4 only (delete the image frames after encoding)"); only_c.setChecked(st.get("only", True))
        fl.addRow(only_c)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Playblast")
        bb.accepted.connect(opt.accept); bb.rejected.connect(opt.reject); fl.addRow(bb)
        if opt.exec() != QtWidgets.QDialog.Accepted:
            return
        folder = folder_e.text().strip()
        if not folder:
            return
        self._pb_opts = {"folder": folder, "w": w_e.value(), "h": h_e.value(), "hud": hud_c.isChecked(),
                         "only": only_c.isChecked()}
        a, b = min(a_e.value(), b_e.value()), max(a_e.value(), b_e.value())
        dlg = QtWidgets.QProgressDialog("Playblast…", "Cancel", 0, b - a + 1, self)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show()

        def prog(i, n):
            dlg.setValue(i); QtWidgets.QApplication.processEvents()
            return not dlg.wasCanceled()
        out, mp4 = extras.playblast(self, folder, a, b, width=w_e.value(), height=h_e.value(), progress=prog,
                                    hud=hud_c.isChecked(), keep_frames=not only_c.isChecked())
        dlg.close()
        msg = ("Playblast: %s" % mp4) if mp4 else ("Playblast frames in %s (ffmpeg not found: no MP4)" % out)
        self.status.showMessage(msg, 8000)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(mp4 or out))

    def _toggle_vp(self, attr):
        """A display toggle of the active panel (Display menu, so the Hotkey Editor can give it a key)."""
        vp = self.viewport
        setattr(vp, attr, not getattr(vp, attr))
        vp.update()
        for p in [self.vpanel] + list(getattr(getattr(self, "panes", None), "panels", {}).values()):
            if hasattr(p, "sync"):
                p.sync()

    def open_console(self):
        """Windows > General Editors > Script Editor (Maya's): history, Python / MEL tabs, Echo All Commands."""
        from . import script_editor
        return script_editor.open_editor(self)

    def _tick(self):
        s = self.scene
        span = s.end - s.start + 1
        el = time.perf_counter() - self._play_t0
        f = s.start + int((self._play_f0 - s.start) + el * s.fps) % span
        if f != s.frame:
            s.set_frame(f)
            self.viewport.update()
            self.timeline.update()
            self.graph.canvas.update()

    # ----------------------------------------------------------------- editing
    def set_tool(self, name):
        old = getattr(self.viewport, "tool", None)
        if old in ("cvcurve", "epcurve") and name != old:
            from . import curvetool                     # Maya: picking another tool finishes the curve
            curvetool.finish(self)
        if name in ("cvcurve", "epcurve"):
            self.status.showMessage("%s Curve Tool: click to place points, Enter to finish (hold X: snap to grid)"
                                    % ("EP" if name == "epcurve" else "CV"), 6000)
        if hasattr(self, "channelbox"):
            self.channelbox.slider_on = False            # the middle mouse is the manipulator's again
        for v in getattr(self, "all_viewports", [self.viewport]):
            v.tool = name                            # Maya: the tool is the same in every pane
        for p in getattr(getattr(self, "panes", None), "panels", {}).values():
            p.sync()
        self.vpanel.sync()
        if hasattr(self, "grease_panel"):
            self.grease_panel.refresh()
            if name == "pencil":
                self.toggle_dock("Grease Pencil", True)
        if name == "sculpt":
            self.toggle_dock("Sculpt", True)
        if name == "skinpaint":
            self.toggle_dock("Paint Skin Weights", True)
            from . import skinpaint
            skinpaint.state(self).target_from_selection()
        if hasattr(self, "skin_panel"):
            self.skin_panel.refresh()
        if hasattr(self, "sculpt_panel"):
            self.sculpt_panel.refresh()
        self.viewport.update()

    def _brush_size(self, k):
        if self.viewport.tool == "skinpaint":
            from . import skinpaint
            st = skinpaint.state(self)
            st.radius = max(3.0, min(400.0, st.radius * k))
            self.skin_panel.radius.blockSignals(True); self.skin_panel.radius.setValue(int(st.radius))
            self.skin_panel.radius.blockSignals(False)
            self.viewport.update()
            return
        b = self.viewport.brush
        b["radius"] = max(5.0, min(400.0, b["radius"] * k))
        self.sculpt_panel.radius.blockSignals(True); self.sculpt_panel.radius.setValue(int(b["radius"]))
        self.sculpt_panel.radius.blockSignals(False)
        self.viewport.update()

    def delete_sculpt_key(self):
        fs = {id(inst): int(round(inst.wt(int(round(self.scene.frame))))) for inst in self.scene.rigs}
        f = int(round(self.scene.frame))
        if not any(fs[id(inst)] in keys for inst in self.scene.rigs for keys in inst.sculpt.values()):
            return
        self.scene.checkpoint()
        for inst in self.scene.rigs:
            for mi in list(inst.sculpt):
                inst.sculpt[mi].pop(fs[id(inst)], None)
                if not inst.sculpt[mi]:
                    del inst.sculpt[mi]
        self.scene.invalidate(); self.pose_changed(True)
        self.status.showMessage("Sculpt key removed at %d" % f, 2000)

    def clear_sculpt(self):
        if not any(inst.sculpt for inst in self.scene.rigs):
            return
        self.scene.checkpoint()
        for inst in self.scene.rigs:
            inst.sculpt = {}
        self.scene.invalidate(); self.pose_changed(True)

    def display_mode(self, mode):
        """Maya 4 / 5 / 6: wireframe, smooth shaded, smooth shaded + textures."""
        vp = self.viewport
        vp.wire = mode == "wire"
        vp.show_textures = mode == "textured"
        vp.update()
        self.status.showMessage({"wire": "Wireframe (4)", "shaded": "Smooth shaded (5)",
                                 "textured": "Smooth shaded + textures (6)"}[mode], 1500)

    def cycle_tool(self, step):
        order = ["select", "translate", "rotate", "scale"]
        cur = self.viewport.tool if self.viewport.tool in order else "rotate"
        self.set_tool(order[(order.index(cur) + step) % len(order)])

    def shift_time(self, n):
        """Rumba timeline Insert / Remove time: keys after the current frame move by n frames
        (selected controls, or every control when nothing is selected). Removing deletes the keys in the gap."""
        s = self.scene
        f = s.frame
        s.checkpoint()
        targets = self._selected_by_rig() if self.selection else {ri: None for ri in range(len(s.rigs))}
        for ri, names in targets.items():
            inst = s.rigs[ri]
            cids = None if names is None else set(names)          # _selected_by_rig gives channel ids
            for li, layer in enumerate(inst.layer_curves):
                for cid, c in list(layer.items()):
                    if cids is not None and cid not in cids:
                        continue
                    keep = []
                    for k in c.keys:
                        if n < 0 and f < k.t <= f - n:
                            continue
                        if k.t > f:
                            k.t += n
                        keep.append(k)
                    c.keys = keep
                    c._sync(); c.recompute()
        s.end = max(s.start + 1, s.end + n)
        s.invalidate()
        self.end_spin.setValue(s.end)
        self.pose_changed(True)
        self.status.showMessage("%s 1 frame at %d" % ("Inserted" if n > 0 else "Removed", f), 3000)

    def toggle_controls(self):
        self.vpanel.acts["controls"].toggle()

    def set_space(self, space):
        for v in getattr(self, "all_viewports", [self.viewport]):
            v.space = space
        self.vpanel.sync()
        self.viewport.update()
        self.status.showMessage("Manipulator space: %s" % {"local": "Object"}.get(space, space.capitalize()), 2000)

    def toggle_space(self):
        order = ["world", "local", "gimbal"]
        self.set_space(order[(order.index(self.viewport.space) + 1) % 3])

    def frame_all(self):
        keep = list(self.selection)
        self.selection = []
        self.viewport.frame_selection()
        self.selection = keep

    def _selected_by_rig(self, kind=None):
        by = {}
        for ri, name in self.selection:
            cids = self.channels_of(ri, name)
            skip = getattr(self.scene.rigs[ri].rig, "ae_only", None)      # a camera: what the Channel Box shows
            if skip:
                cids = [c for c in cids if c not in skip or self.scene.rigs[ri].curves.get(c)]
            if kind:
                rig = self.scene.rigs[ri].rig
                plug = {"t": "translate", "r": "rotate", "s": "scale"}[kind]
                cids = [c for c in cids if rig.channels[c].plug == plug]
            by.setdefault(ri, []).extend(cids)
        return by

    def key_selected(self, kind=None):
        cb = self.channelbox.selected_cids() if not kind else []
        self.scene.checkpoint()
        if cb:
            by = {}
            for ri, cid in cb:
                by.setdefault(ri, []).append(cid)
        else:
            by = self._selected_by_rig(kind)
        for ri, cids in by.items():
            self.scene.set_key(ri, cids)
        self.status.showMessage("Key set on %d channels" % sum(len(c) for c in by.values()), 2000)
        # Maya: S keys what is selected; other unkeyed values (a pose held with the middle button) stay unkeyed
        self.pose_changed(True, autokey=False)

    def delete_key_selected(self):
        self.scene.checkpoint()
        for ri, cids in self._selected_by_rig().items():
            self.scene.delete_keys(ri, cids)
        self.pose_changed(True)

    def reset_selected(self):
        self.scene.checkpoint()
        for ri, cids in self._selected_by_rig().items():
            self.scene.reset_channels(ri, cids)
        self.pose_changed(True)

    def _tween(self, v):
        for ri, cids in self._selected_by_rig().items():
            self.scene.tween(ri, cids, v / 100.0)
        self.pose_changed(True)

    def copy_pose(self):
        self._clip = {}
        for ri, cids in self._selected_by_rig().items():
            for cid in cids:
                self._clip[(ri, cid)] = self.scene.current_value(ri, cid)
        self.status.showMessage("Copied %d channels" % len(self._clip), 2000)

    def paste_pose(self):
        clip = getattr(self, "_clip", {})
        if not clip:
            return
        self.scene.checkpoint()
        for (ri, cid), v in clip.items():
            if ri < len(self.scene.rigs):
                self.scene.set_value(ri, cid, v, autokey=self.autokey)
        self.pose_changed(True)

    # ----------------------------------------------------------------- key tools (Rumba)
    def _target_curves(self):
        """[(ri, cid, curve)] of the channels selected in the Channel Box, else every animated channel of the
        selected controls (active layer)."""
        s = self.scene
        pairs = self.channelbox.selected_cids() or [(ri, cid) for ri, n in self.selection for cid in self.channels_of(ri, n)]
        out = []
        for ri, cid in pairs:
            c = s.rigs[ri].curves.get(cid)
            if c is not None and c.keys:
                out.append((ri, cid, c))
        return out

    # ----------------------------------------------------------------- polygon modelling (Create / Mesh / Edit Mesh)
    model_mode = "object"
    model_comp = None

    def create_model(self, kind):
        """Maya Create > Polygon Primitives: at the world origin with Maya's default size; its creation
        attributes (polyCube1 width, subdivisions...) are edited in the Channel Box INPUTS."""
        name = self.scene.add_model(kind, size=1.0, t=[0.0, 0.0, 0.0])
        self._chan_cache = {}
        self.viewport.rebuild(); self.outliner.rebuild()
        mr = self.scene.model_rig()
        self.set_model_mode("object")
        self.set_selection([(self.scene.rigs.index(mr), name)])
        self.status.showMessage("%s: W / E / R move it; F9 / F10 / F11 vertices / edges / faces" % name, 5000)
        return name

    def create_nurbs(self, kind):
        """Maya Create > NURBS Primitives: at the origin with Maya's defaults; INPUTS in the Channel Box."""
        name = self.scene.add_nurbs(kind, size=1.0, t=[0.0, 0.0, 0.0])
        self._chan_cache = {}
        self.viewport.rebuild(); self.outliner.rebuild()
        mr = self.scene.model_rig()
        self.set_model_mode("object")
        self.set_selection([(self.scene.rigs.index(mr), name)])
        self.status.showMessage("%s: W / E / R move it; F9 Control Vertex" % name, 5000)
        return name

    def _model_target(self):
        mr = self.scene.model_rig()
        if mr is None:
            return None
        ri = self.scene.rigs.index(mr)
        names = [n for r, n in self.selection if r == ri]
        if names:
            return names[-1]
        return (self.model_comp or {}).get("name")

    def set_model_mode(self, mode):
        """Maya F8 object / F9 vertex / F10 edge / F11 face on the selected model."""
        from . import rigverts
        if mode == "object":
            rigverts.leave(self)
            target = (self.model_comp or {}).get("name")
            self.model_mode = "object"
            self.model_comp = None
            self._sync_selmode()
            if target and self.scene.model(target) is not None:
                mr = self.scene.model_rig()
                self.set_selection([(self.scene.rigs.index(mr), target)])
            self.viewport.update()
            return
        name = self._model_target()
        if name is None:
            if mode == "vertex" and self.scene.rigs:          # the characters' meshes: vertices for cluster / softMod
                geo = list(getattr(self, "geo_selection", []) or [])
                self.rig_vtx = True
                self.rig_vtx_mesh = tuple(geo[-1]) if geo else None
                self.model_mode, self.model_comp = "vertex", None
                self._sync_selmode()
                self.selection = []
                self.refresh_panels()
                self.status.showMessage("Vertex: click the character's mesh, then click or box select (Shift adds, Ctrl "
                                        "removes); F8 goes back to the controls", 6000)
                self.viewport.update()
                return
            self.status.showMessage("Select a polygon model first (Create > Polygon Primitives)", 4000)
            return
        rigverts.leave(self)
        if self.scene.model(name).get("nurbs") and mode != "vertex":
            self.status.showMessage("NURBS: F9 shows the Control Vertices (no edges / faces)", 4000)
            mode = "vertex"
        if self.model_comp is None or self.model_comp.get("name") != name or self.model_mode != mode:
            self.model_comp = {"name": name, "items": set()}
        self.model_mode = mode
        self._sync_selmode()
        self.selection = []
        self.refresh_panels()
        self.status.showMessage("%s mode on %s: click / box select (Shift toggles), W / E / R move them" % (mode.capitalize(), name), 4000)
        self.viewport.update()

    def mesh_op(self, op, **kw):
        """Edit Mesh / Mesh operations on the selected model or its selected components."""
        from ..core import polymesh as pm
        name = (self.model_comp or {}).get("name") if self.model_mode != "object" else self._model_target()
        name = name or self._model_target()
        m = self.scene.model(name) if name else None
        if m is None:
            self.status.showMessage("Select a polygon model (or its faces / edges)", 4000)
            return
        if m.get("nurbs"):
            self.status.showMessage("%s is NURBS: Edit Mesh works on polygons" % name, 4000)
            return
        mesh = pm.PolyMesh.from_dict(m["mesh"])
        items = set((self.model_comp or {}).get("items", set())) if self.model_mode != "object" else set()
        new_sel = None
        if op in ("extrude", "inset", "delete") and (self.model_mode != "face" or not items):
            self.status.showMessage("Select faces first (F11)", 3000); return
        if op in ("bevel", "loop") and (self.model_mode != "edge" or not items):
            self.status.showMessage("Select edges first (F10)", 3000); return
        if op == "extrude":
            mesh, new_sel = pm.extrude(mesh, items, 0.0)            # Maya: then drag the manipulator
            self.set_tool("translate")
        elif op == "inset":
            mesh, new_sel = pm.inset(mesh, items, 0.2)
        elif op == "delete":
            mesh = pm.delete_faces(mesh, items); new_sel = set()
        elif op == "bevel":
            mesh = pm.bevel(mesh, sorted(items), kw.get("width", 0.08 * float(np.ptp(mesh.points, axis=0).max())))
            new_sel = set()
        elif op == "loop":
            for e in sorted(items)[:1]:
                mesh = pm.insert_edge_loop(mesh, e, 0.5)
            new_sel = set()
        elif op == "merge":
            mesh = pm.merge_vertices(mesh, kw.get("tol", 1e-3 * float(np.ptp(mesh.points, axis=0).max())))
            new_sel = set()
        elif op == "mirror":
            mesh = pm.mirror(mesh, kw.get("axis", 0), tol=1e-3 * float(np.ptp(mesh.points, axis=0).max()))
            new_sel = set()
        elif op == "smooth":
            mesh = pm.smooth(mesh, 1); new_sel = set()
        self.scene.set_model_mesh(name, mesh)
        if self.model_comp is not None and new_sel is not None:
            self.model_comp["items"] = set(new_sel)
        self.viewport.update()
        self.status.showMessage("%s: %s (%d faces)" % (name, op, len(mesh.faces)), 3000)

    def smooth_preview(self, level):
        """Maya 3 / 1: smooth mesh preview of the selected models (display only, exported as Maya's)."""
        mr = self.scene.model_rig()
        if mr is None:
            return
        ri = self.scene.rigs.index(mr)
        names = [n for r, n in self.selection if r == ri] or ([self.model_comp["name"]] if self.model_comp else [])
        for n in names:
            m = self.scene.model(n)
            if m is not None and not m.get("nurbs"):
                m["smooth"] = int(level) * 2 if level else 0
        self.viewport.update()

    def _ctrl_e(self):
        """Ctrl+E: Extrude on selected faces (Maya), else Export Animation."""
        if self.model_mode == "face" and (self.model_comp or {}).get("items"):
            self.mesh_op("extrude")
        else:
            self.export_anim()

    # ----------------------------------------------------------------- lights (Create > Lights)
    def create_light(self, typ):
        vp = self.viewport
        c = np.asarray(vp.cam.target if getattr(vp.cam, "target", None) is not None else (0, 0, 0), float)
        d = float(getattr(vp.cam, "dist", 100.0))
        t = c + np.array([0.0, d * 0.35, d * 0.2]) if typ != "ambient" else c + np.array([0.0, d * 0.25, 0.0])
        name = self.scene.add_light(typ, t=t.tolist(), icon=max(1.0, d * 0.04))
        self._chan_cache = {}
        self.viewport.rebuild(); self.outliner.rebuild()
        self.set_use_all_lights(True)
        lr = self.scene.light_rig()
        self.set_selection([(self.scene.rigs.index(lr), name)])
        self.status.showMessage("%s: move / rotate it, intensity and colour in the Channel Box (7: Use All Lights)" % name, 5000)
        return name

    # ----------------------------------------------------------------- cameras (Create > Cameras)
    def create_camera(self, typ="camera", from_view=False, name=None, look=None):
        """Maya Create > Cameras. from_view: where the panel looks from, and the panel looks through it."""
        vp = self.viewport
        d = float(getattr(vp.cam, "dist", 100.0))
        t = r = params = aim = None
        if from_view:
            from ..core import mathutil as mu
            from ..core.constraints import _euler_near
            W = np.asarray(vp.cam.world(), float)
            t = W[3, :3].tolist()
            r = np.degrees(_euler_near(mu.normalize_rows(W[:3, :3].copy()), 0, [0.0, 0.0, 0.0])).tolist()
            p = vp.cam.params()
            params = {a: p[a] for a in ("focalLength", "horizontalFilmAperture", "verticalFilmAperture", "filmFit",
                                        "horizontalFilmOffset", "verticalFilmOffset", "lensSqueezeRatio")}
            params["centerOfInterest"] = d
            params["farClipPlane"] = max(10000.0, d * 200)
        elif typ != "camera":
            t = [0.0, 0.0, 5.0 * max(1.0, d * 0.04)]
            params, aim = {}, [0.0, 0.0, 0.0]
        nm = self.scene.add_camera(typ, t=t, r=r, name=name, params=params, icon=max(1.0, d * 0.04), aim=aim)
        self._after_cameras(nm)
        if from_view if look is None else look:
            self.look_through(self.scene.camera_names().index(nm))
        self.status.showMessage("%s: look through it (View > Look Through) and navigate to place it; its attributes are in "
                                "the Attribute Editor" % nm, 6000)
        return nm

    def _after_cameras(self, name=None):
        self._chan_cache = {}
        self.viewport.rebuild(); self.outliner.rebuild()
        inst = self.scene.cam_rig()
        if name and inst is not None and name in inst.rig.nodes:
            self.set_selection([(self.scene.rigs.index(inst), name)])
        else:
            self.set_selection([x for x in self.selection if x[0] < len(self.scene.rigs)
                                and x[1] in self.scene.rigs[x[0]].rig.nodes])
        self.pose_changed(True)
        self.attr_editor.refresh(force=True)
        self._cam_changed()

    def editable_camera(self, i):
        """A camera read from a file -> a camera of the scene with the same motion and attributes, as keys."""
        from ..core import cams
        src = self._scene_camera(i) if 0 <= i < len(self.scene.cameras) else None
        if src is None:
            return None
        ov = {a: v for a, v in src.overrides().items() if not a.startswith("_")}
        nm = cams.from_samples(self.scene, src.name.split(":")[-1].split("|")[-1] + "_edit", src.samples,
                               lambda f: (src.at(f)[0], dict(src.at(f)[1], **ov)))
        self.scene.cam(nm)["icon"] = max(1.0, float(getattr(self.viewport.persp, "dist", 100.0)) * 0.04)
        self.scene.rebuild_cam_rig()
        self._after_cameras(nm)
        self.look_through(self.scene.camera_names().index(nm))
        self.status.showMessage("%s: an editable copy of %s" % (nm, src.name), 5000)
        return nm

    def rename_camera(self, name, new):
        shown = [v for v in self.all_viewports if getattr(v.scene_cam, "native", False) and v.scene_cam.name == name]
        new = self.scene.rename_camera(name, new)
        for v in shown:
            v.scene_cam.name = new
        self._after_cameras(new)
        return new

    def delete_camera(self, name):
        for v in self.all_viewports:
            if getattr(v.scene_cam, "native", False) and v.scene_cam.name == name:
                v.look_through(None)
        self.selection = []
        self.scene.delete_camera(name)
        self._after_cameras()

    def delete_selected_cameras(self):
        inst = self.scene.cam_rig()
        names = [n for ri, n in self.selection if inst is not None and self.scene.rigs[ri] is inst and self.scene.cam(n)]
        if not names:
            self.status.showMessage("Select the cameras to delete (the ones made here)", 4000)
        for n in names:
            self.delete_camera(n)

    def set_use_all_lights(self, on):
        for v in getattr(self, "all_viewports", [self.viewport]):
            v.use_all_lights = bool(on)
        self.viewport.update()

    def set_evaluation(self, mode=None, cached=None):
        """Maya Evaluation mode (DG / Parallel) and Cached Playback, remembered between sessions."""
        from . import mayalayout
        self.scene.set_evaluation(mode, cached)
        st = QtCore.QSettings(*mayalayout.SETTINGS)
        st.setValue("eval/mode", self.scene.eval_mode); st.setValue("eval/cached", self.scene.cached_playback)
        self._sync_eval_ui()
        if self.scene.cached_playback:
            self._on_invalidate()
        self.timeline.update()
        self.status.showMessage("Evaluation: %s, cached playback %s" % (
            "Parallel" if self.scene.eval_mode == "parallel" else "DG", "on" if self.scene.cached_playback else "off"), 4000)

    def _sync_eval_ui(self):
        for k, a in getattr(self, "eval_acts", {}).items():
            a.setChecked(self.scene.eval_mode == k)
        if hasattr(self, "cache_act"):
            self.cache_act.setChecked(self.scene.cached_playback)
        b = getattr(self, "eval_combo", None)
        if b is not None:
            b.blockSignals(True); b.setCurrentIndex(0 if self.scene.eval_mode == "parallel" else 1); b.blockSignals(False)
        c = getattr(self, "cache_btn", None)
        if c is not None:
            c.blockSignals(True); c.setChecked(self.scene.cached_playback); c.blockSignals(False)

    def set_stepped_preview(self, on):
        self.scene.set_stepped_preview(on)
        if self.stepped_act.isChecked() != bool(on):
            self.stepped_act.setChecked(bool(on))
        self.status.showMessage("Stepped preview %s" % ("on: keys are held" if on else "off"), 3000)
        self.pose_changed(True)

    def offset_progressive(self, step):
        """Rumba overlap: the 2nd selected control's keys move by step frames, the 3rd by 2 * step..."""
        s = self.scene
        items = []
        rigs = set()
        for ri, n in self.selection:
            cs = [s.rigs[ri].curves[c] for c in self.channels_of(ri, n) if s.rigs[ri].curves.get(c) is not None and s.rigs[ri].curves[c].keys]
            items.append(cs); rigs.add(ri)
        if len(items) < 2:
            self.status.showMessage("Select the controls in order (base of the chain first)", 4000)
            return
        from ..core import keytools
        s.checkpoint()
        keytools.offset_progressive(items, step)
        s.invalidate(rigs=sorted(rigs))
        self.pose_changed(True)

    def offset_progressive_dialog(self):
        v, ok = QtWidgets.QInputDialog.getInt(self, "Offset keys progressively",
                                              "Frames between each selected control (selection order):", 2, -100, 100)
        if ok:
            self.offset_progressive(v)

    def smooth_keys(self, strength=0.5, iterations=1):
        from ..core import keytools
        cs = self._target_curves()
        if not cs:
            return 0
        self.scene.checkpoint()
        n = sum(keytools.smooth(c, strength, iterations=iterations) for _r, _c, c in cs)
        self.scene.invalidate(rigs=sorted({r for r, _c, _k in cs}))
        self.pose_changed(True)
        self.status.showMessage("Smoothed %d keys" % n, 3000)
        return n

    def smooth_keys_dialog(self):
        v, ok = QtWidgets.QInputDialog.getDouble(self, "Smooth keys", "Strength (0-1):", 0.5, 0.0, 1.0, 2)
        if ok:
            self.smooth_keys(v)

    def simplify_curves(self, tolerance=0.01):
        from ..core import keytools
        cs = self._target_curves()
        if not cs:
            return 0
        self.scene.checkpoint()
        n = 0
        for ri, cid, c in cs:
            ch = self.scene.rigs[ri].rig.channels.get(cid)
            tol = tolerance if getattr(ch, "kind", "") != "angle" else tolerance * 0.0174533   # degrees for angles
            n += keytools.simplify(c, tol)
        self.scene.invalidate(rigs=sorted({r for r, _c, _k in cs}))
        self.pose_changed(True)
        self.status.showMessage("Removed %d keys" % n, 3000)
        return n

    def simplify_dialog(self):
        v, ok = QtWidgets.QInputDialog.getDouble(self, "Simplify curves",
                                                 "Tolerance (units, degrees for rotations):", 0.05, 0.0, 100.0, 3)
        if ok:
            self.simplify_curves(v)

    def undo(self):
        n = len(self.scene.rigs)
        only_sel = bool(self.scene.undo_stack) and "__sel__" in self.scene.undo_stack[-1]
        if self.scene.undo():
            if not only_sel:                       # a selection step restored itself (Maya: Z selects back)
                self._after_history(n)
            self.maya_event("Undo")

    def redo(self):
        n = len(self.scene.rigs)
        only_sel = bool(self.scene.redo_stack) and "__sel__" in self.scene.redo_stack[-1]
        if self.scene.redo():
            if not only_sel:
                self._after_history(n)
            self.maya_event("Redo")

    def _after_history(self, nrigs_before):
        s = self.scene
        # helper rigs (deformers / constraints) can come and go with the history: keep a valid selection
        self.selection = [(ri, n) for ri, n in self.selection if ri < len(s.rigs) and n in s.rigs[ri].rig.nodes]
        self.geo_selection = [g for g in (getattr(self, "geo_selection", []) or []) if g[0] < len(s.rigs)]
        if len(s.rigs) != nrigs_before:
            self._chan_cache = {}
            self.viewport.rebuild(); self.outliner.rebuild()
        if self.scene.cams or getattr(self, "_cams_shown", None):     # a camera can have changed its name or its nodes
            names = [(c["name"], c.get("type")) for c in self.scene.cams]
            if names != getattr(self, "_cams_shown", None):
                self._cams_shown = names
                self._chan_cache = {}
                self.viewport.rebuild(); self.outliner.rebuild()
        self._cam_changed()
        self.layers_panel.rebuild(); self.layer_editor.rebuild()
        if hasattr(self, "crowd_panel"):
            ids = {a["id"] for a in (self.scene.crowd or {}).get("agents", [])}
            self.crowd_sel = [i for i in getattr(self, "crowd_sel", []) if i in ids]
            self.crowd_panel.refresh()
            self.crowd_graph.rebuild()
        hs = getattr(self, "_hypershade", None)
        if hs is not None and hs.isVisible():
            hs.graph.rebuild(); hs._graph_changed()
        self.viewport._vis_key = None; self.viewport._vis_base_key = None; self.viewport._cb_data_key = None
        self.pose_changed(True)

    # ----------------------------------------------------------------- animation tools
    def _selected_controls(self):
        by = {}
        for ri, name in self.selection:
            by.setdefault(ri, []).append(name)
        return by

    def mirror_selected(self, mode):
        by = self._selected_controls()
        if not by:
            self.status.showMessage("Select controls to mirror", 2000)
            return
        self.scene.checkpoint()
        n = 0
        for ri, ctrls in by.items():
            for cid, v in tools.mirror_pose(self.scene, ri, ctrls, mode).items():
                self.scene.set_value(ri, cid, v, autokey=self.autokey)
                n += 1
        self.status.showMessage("%s: %d channels" % ("Flipped" if mode == "flip" else "Mirrored", n), 2500)
        self.pose_changed(True)

    def space_switch_dialog(self):
        if not self.selection:
            self.status.showMessage("Select a control", 2000)
            return
        ri, ctrl = self.selection[0]
        rig = self.scene.rigs[ri].rig
        attrs = [c for c in self.channels_of(ri, ctrl)
                 if not c.split(".", 1)[1].startswith(("translate", "rotate", "scale", "visibility"))]
        if not attrs:
            self.status.showMessage("%s has no space / follow attributes" % ctrl, 3000)
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Space switch — " + ctrl)
        form = QtWidgets.QFormLayout(dlg)
        box = QtWidgets.QComboBox(); box.addItems([c.split(".", 1)[1] for c in attrs])
        pref = [i for i, c in enumerate(attrs) if any(k in c.lower() for k in ("follow", "space", "global", "parent"))]
        if pref:
            box.setCurrentIndex(pref[0])
        val = DragSpin(); val.setRange(-1e6, 1e6); val.setDecimals(3)
        cur = QtWidgets.QLabel()

        def upd(i):
            cid = attrs[i]
            v = self.scene.current_value(ri, cid)
            ch = rig.channels[cid]
            cur.setText("current %.3f   range [%s, %s]" % (v, ch.minv, ch.maxv))
            hi = ch.maxv if ch.maxv is not None else 10.0
            lo = ch.minv if ch.minv is not None else 0.0
            val.setValue(hi if abs(v - hi) > abs(v - lo) else lo)
        box.currentIndexChanged.connect(upd); upd(box.currentIndex())
        rng = QtWidgets.QComboBox(); rng.addItems(["Current frame", "All keys in the timeline range"])
        form.addRow("Attribute", box); form.addRow("", cur); form.addRow("New value", val); form.addRow("Apply to", rng)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); form.addRow(bb)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        cid = attrs[box.currentIndex()]
        self.scene.checkpoint()
        frames = None
        if rng.currentIndex() == 1:
            ks = self.scene.key_times(ri, self.channels_of(ri, ctrl))
            frames = [f for f in ks if self.scene.start <= f <= self.scene.end] or [self.scene.frame]
        tools.space_switch(self.scene, ri, ctrl, cid, val.value(), frames, key=self.autokey or frames is not None)
        self.status.showMessage("Space switch %s -> %.3f on %d frame(s)" % (cid, val.value(), len(frames or [1])), 3000)
        self.pose_changed(True)

    def rotate_order_dialog(self):
        if not self.selection:
            self.status.showMessage("Select controls", 2000)
            return
        ri, ctrl = self.selection[0]
        node = self.scene.rigs[ri].rig.nodes[ctrl]
        cur = int(node.values.get("rotateOrder", 0) or 0)
        best = tools.best_rotate_order(self.scene, ri, ctrl)
        items = ["Best (least gimbal lock): %s" % tools.ORDER_NAMES[best]] + tools.ORDER_NAMES
        it, ok = QtWidgets.QInputDialog.getItem(self, "Rotate order switch",
                                                "%s: current order %s\nNew order:" % (ctrl, tools.ORDER_NAMES[cur]),
                                                items, 0, False)
        if not ok:
            return
        new = best if items.index(it) == 0 else items.index(it) - 1
        self.scene.checkpoint()
        n = 0
        for sri, sname in self.selection:
            n += tools.rotate_order_switch(self.scene, sri, sname, new)
        self.status.showMessage("Rotate order -> %s (%d keys converted)" % (tools.ORDER_NAMES[new], n), 3000)
        self.pose_changed(True)

    def euler_filter_selected(self):
        by = self._selected_controls()
        self.scene.checkpoint()
        n = sum(tools.euler_filter(self.scene, ri, ctrls) for ri, ctrls in by.items())
        self.status.showMessage("Euler filter: %d keys changed" % n, 2500)
        self.pose_changed(True)

    def autosave(self):
        if not self.scene.rigs:
            return
        full = [x for x in self.scene.undo_stack[-5:] if "__sel__" not in x]   # selection steps change nothing to save
        mark = (sum(1 for x in self.scene.undo_stack if "__sel__" not in x), id(full[-1]) if full else 0)
        if mark == self._autosave_mark:
            return
        self._autosave_mark = mark
        p = tools.autosave_path(self.scene.path, self._autosave_slot)
        self._autosave_slot += 1
        try:
            self.scene.save(p, set_path=False)
            self.status.showMessage("Autosaved " + p, 2000)
            crashlog.mark_running(self.scene.path)
        except Exception as e:
            crashlog.warn("autosave failed")
            self.status.showMessage("Autosave failed: %s" % e, 6000)

    # ----------------------------------------------------------------- files
    def load_rig(self, path, namespace=None):
        inst = self.scene.add_rig(path, namespace)
        self._after_load()
        self.status.showMessage("Loaded %s: %d controls, %d nodes, eval %.2f ms" % (
            inst.namespace, len(inst.rig.controls), len(inst.rig.order), self._bench(inst) * 1000), 8000)
        if inst.rig.warnings:
            print("Rig warnings:\n  " + "\n  ".join(inst.rig.warnings))

    def _bench(self, inst):
        t0 = time.perf_counter()
        for _ in range(3):                 # only for the status line: 20 runs cost a third of a second per rig
            inst.rig.evaluate()
        return (time.perf_counter() - t0) / 3

    def _after_load_light(self):
        """After a reference reload: panels that list controls / rigs."""
        self._chan_cache = {}
        self.selection = [x for x in self.selection if x[0] < len(self.scene.rigs) and x[1] in self.scene.rigs[x[0]].rig.nodes]
        self.outliner.rebuild()
        self.picker.rebuild()
        self.refresh_panels()

    def _after_load(self):
        from ..mayacompat import graphcmds
        graphcmds.reset()
        crashlog.mark_running(self.scene.path)
        self.rig_vtx, self.rig_vtx_mesh = False, None
        self.maya_event("SceneOpened")
        self._chan_cache = {}
        self.selection = []
        if hasattr(self, "collab_panel"):            # another scene: join again to collaborate on it
            self.collab_panel.collab = None
            self.collab_panel.refresh()
        if hasattr(self, "eval_combo"):              # a new scene keeps the Maya evaluation settings
            self.scene.set_evaluation("parallel" if self.eval_combo.currentIndex() == 0 else "dg",
                                      self.cache_btn.isChecked())
        self.crowd_sel = []
        if hasattr(self, "crowd_panel"):
            self.crowd_panel.refresh()
            self.crowd_graph.rebuild()
            if getattr(self.scene, "crowd", None) and self.scene.crowd.get("agents"):
                self.crowd_panel.ensure_baked()
        self.set_ranges(self.scene.start, self.scene.end, self.scene.anim_range)
        self.fps_spin.setValue(self.scene.fps)
        self.grease_panel.refresh()
        self.ref_editor.rebuild()
        self.scene.apply_display_layers(False)
        self.outliner.rebuild()
        self.layers_panel.rebuild()
        self.layer_editor.rebuild()
        self.picker.rebuild()
        self.selsets.rebuild()
        self._reload_audio()
        self.viewport.rebuild()
        self.viewport.frame_selection()
        self.refresh_panels()
        self._on_invalidate()
        # the characters' incremental evaluation, while the user looks around (not after the whole cache fills)
        QtCore.QTimer.singleShot(1500, self._prepare_rigs_idle)

    def import_geometry_dialog(self, path=None):
        """Maya File > Import: the file's meshes come into the scene (editable models; caches that deform or move
        keep their animation) instead of a reference."""
        if not path:
            from ..io.sets import SET_FILTER
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import", "", SET_FILTER)
        if not path:
            return None
        t0 = time.time()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            res = self.scene.import_geometry(path)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._chan_cache = {}
        self.viewport.rebuild()
        self.outliner.rebuild()
        self.refresh_panels()
        msg = "Imported %s: %d editable meshes" % (os.path.basename(path), len(res["models"]))
        if res["animated"]:
            msg += ", %d animated (they keep reading their animation from the file)" % res["animated"]
        self.status.showMessage(msg + " in %.1fs" % (time.time() - t0), 6000)
        return res

    def reference_set(self, path=None, rebuild=True):
        if not path:
            from ..io.sets import SET_FILTER
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Reference set or prop", "", SET_FILTER)
        if not path:
            return
        t0 = time.time()
        st = self.scene.add_set(path)
        if not rebuild:          # the caller rebuilds the viewport once for several sets
            return st
        self.viewport.rebuild()
        self.outliner.rebuild()                 # Maya: whatever is referenced or imported shows in the outliner
        n = sum(1 for g in self.viewport.mesh_gpu if g.get("set") == len(self.scene.sets) - 1)
        self.status.showMessage("Referenced %s: %d meshes in %.1fs" % (st["name"], n, time.time() - t0), 5000)

    def _fill_sets_menu(self):
        m = self.sets_menu
        m.clear()
        if not self.scene.sets:
            a = m.addAction("(no references)"); a.setEnabled(False)
            return
        for i, st in enumerate(self.scene.sets):
            a = m.addAction(st["name"]); a.setCheckable(True); a.setChecked(st.get("visible", True))
            a.toggled.connect(lambda v, i=i: self._set_visible(i, v))
        from ..io.sets import latest_version
        for i, st in enumerate(self.scene.sets):
            m.addSeparator()
            n = len(st.get("overrides", {}))
            m.addAction("%s: replace with another file / version…" % st["name"], lambda i=i: self.replace_set(i))
            nxt = latest_version(st["path"])
            a = m.addAction("%s: update to latest%s" % (st["name"], (" (" + os.path.basename(nxt) + ")") if nxt else " (up to date)"),
                            lambda i=i: self.update_set_latest(i))
            a.setEnabled(bool(nxt))
            if self.viewport.set_sel and self.viewport.set_sel[0] == i:
                m.addAction("%s: reset selected object" % st["name"],
                            lambda i=i: self.reset_set_overrides(i, self.viewport.set_sel[1]))
            a = m.addAction("%s: reset all overrides (%d)" % (st["name"], n), lambda i=i: self.reset_set_overrides(i))
            a.setEnabled(n > 0)
            m.addAction("Remove " + st["name"], lambda i=i: self._remove_set(i))

    # ----------------------------------------------------------------- shots: animation + cameras
    def import_animation_dialog(self, path=None):
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import animation", "", "Animation (*.ranim.json *.json)")
        if not path:
            return
        self.scene.checkpoint()
        touched, n, missing = self.scene.import_animation(path)
        self.start_spin.setValue(self.scene.start); self.end_spin.setValue(self.scene.end); self.fps_spin.setValue(self.scene.fps)
        self.status.showMessage("Animation: %d channels on %d rig(s)%s" % (n, touched, (", %d not found" % len(missing)) if missing else ""), 6000)
        self.pose_changed(True)

    def import_camera_dialog(self, path=None):
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import camera", "", "Cameras (*.abc *.usd *.usda *.usdc *.rcam.json)")
        if not path:
            return
        from ..io.sets import load_cameras
        cams = load_cameras(path, self.scene.fps)
        res = next((c.get("resolution") for c in cams if c.get("resolution")), None)
        if res:                                      # render resolution of the Maya scene (resolution gate)
            self.scene.render_resolution = list(res)
        for c in cams:
            self.scene.cameras.append({"path": os.path.abspath(path), "name": c["name"]})
        self._cam_cache = {}
        self.outliner.rebuild()
        if cams:
            self.look_through(len(self.scene.cameras) - len(cams))
        self.status.showMessage("Imported %d camera(s) from %s" % (len(cams), os.path.basename(path)), 5000)

    def _scene_camera(self, i):
        from .scenecam import SceneCamera
        from ..io.sets import load_cameras
        if i >= len(self.scene.cameras):                          # made here: a node of the scene
            from .scenecam import NodeCamera
            k = i - len(self.scene.cameras)
            return NodeCamera(self, self.scene.cams[k]["name"]) if k < len(self.scene.cams) else None
        cache = self.__dict__.setdefault("_cam_cache", {})
        ent = self.scene.cameras[i]
        if ent["path"] not in cache:
            cache[ent["path"]] = load_cameras(ent["path"], self.scene.fps)
        for c in cache[ent["path"]]:
            if c["name"] == ent["name"]:
                return SceneCamera(c["name"], c["samples"], self.scene)
        return None

    def look_through(self, i):
        self.viewport.look_through(None if (i is None or i < 0) else self._scene_camera(i))
        self._cam_changed()

    def _cam_changed(self):
        if hasattr(self, "vpanel"):
            self.vpanel.sync()
        if hasattr(self, "camera_panel"):
            self.camera_panel.refresh()

    def camera_attributes(self, index=None):
        """Maya: the camera's Attribute Editor. index: a scene camera (Outliner), None: the one the viewport
        looks through."""
        if index is None:
            sc = self.viewport.scene_cam
            index = next((i for i, c in enumerate(self.scene.camera_names()) if sc is not None and c == sc.name), -1)
        if index >= len(self.scene.cameras):                      # made here: it is selected, like any node
            self._after_cameras(self.scene.camera_names()[index])
            index = None
        self._ae_camera = index
        self._inspected = None
        from . import mayalayout
        ae = mayalayout.docks(self).get("Attribute Editor")
        if ae is not None:
            ae.show(); ae.raise_()
        self.attr_editor.refresh(force=True)
        self.camera_panel.refresh()

    def _fill_cam_menu(self, menu=None):
        m = menu if menu is not None else self.cam_menu
        m.clear()
        a = m.addAction("Perspective"); a.setCheckable(True); a.setChecked(self.viewport.scene_cam is None)
        a.triggered.connect(lambda: self.look_through(None))
        for i, nm in enumerate(self.scene.camera_names()):
            a = m.addAction(nm); a.setCheckable(True)
            a.setChecked(self.viewport.scene_cam is not None and self.viewport.scene_cam.name == nm)
            a.triggered.connect(lambda _=None, i=i: self.look_through(i))
        m.addSeparator()
        m.addAction("New Camera", lambda: self.create_camera("camera", look=True))
        m.addAction("Create Camera from View", lambda: self.create_camera("camera", from_view=True))

    def import_maya_shot(self, path=None):
        """Open a Maya animation scene: its referenced rigs (exported once and cached), the animation,
        the scene props (with their motion) and the shot camera."""
        from .. import mayashot
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open Maya scene", "", "Maya scenes (*.ma *.mb)")
        if not path:
            return
        dlg = QtWidgets.QProgressDialog("Opening %s in Maya (mayapy)…" % os.path.basename(path), None, 0, 0, self)
        dlg.setWindowTitle("Open Maya scene"); dlg.setMinimumWidth(520)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show(); QtWidgets.QApplication.processEvents()
        box = {}

        def work():           # mayapy runs in a thread so the window keeps repainting
            try:
                box["res"] = mayashot.open_maya_scene(path, progress=lambda m: box.__setitem__("msg", m))
            except Exception as e:
                box["err"] = e
        th = threading.Thread(target=work, daemon=True); th.start()
        t0 = time.time()
        while th.is_alive():
            dlg.setLabelText("%s\n%s  (%ds)" % (os.path.basename(path), box.get("msg", "Starting Maya…"), time.time() - t0))
            QtWidgets.QApplication.processEvents(); th.join(0.1)
        dlg.close()
        if "err" in box:
            QtWidgets.QMessageBox.warning(self, "Open Maya scene", "Could not read the Maya scene:\n%s" % box["err"])
            return
        res = box["res"]
        if not res.get("rig_files") and not self.scene.rigs and not res.get("sets") and not res.get("props") \
                and not res.get("cameras"):
            QtWidgets.QMessageBox.warning(self, "Open Maya scene", "Nothing toolanim can show was found in this scene.")
            return
        loaded = {r.namespace for r in self.scene.rigs}
        srcs = res.get("rig_sources", {})
        for ns, rig in res.get("rig_files", []):
            if ns not in loaded:           # the rigs stay references to their Maya files
                inst = self.scene.add_rig(rig, ns)
                inst.source = srcs.get(ns)
                if inst.rig.warnings:
                    print("Rig warnings: " + "; ".join(inst.rig.warnings))
        # the scene references the Maya shot: only what changes in toolanim is saved
        self.scene.maya_reference = {"scene": os.path.abspath(path), "anim": res["anim"]}
        touched, nch, missing = self.scene.import_animation(res["anim"], reference=True)
        self._after_load()
        have = {os.path.normcase(st["path"]) for st in self.scene.sets}
        layers = {}
        if res.get("layers") and os.path.exists(res["layers"]):
            import json as _json
            with open(res["layers"]) as fh:
                layers = _json.load(fh)
        if res.get("shading") and os.path.exists(res["shading"]):
            import json as _json
            from ..core import shadenet
            with open(res["shading"], encoding="utf-8") as fh:
                shadenet.merge_base(self.scene, _json.load(fh))
        nsets0 = len(self.scene.sets)
        have_m = {(os.path.normcase(st["path"]), repr(st.get("matrix"))) for st in self.scene.sets}
        for st in res.get("sets", []):     # referenced sets of the shot, GPU caches and USD stages, one entry each
            if (os.path.normcase(st["abc"]), repr(st.get("matrix"))) not in have_m:
                self.reference_set(st["abc"], rebuild=False)
                if self.scene.sets:
                    self.scene.sets[-1]["name"] = st["namespace"] or os.path.basename(st["path"])
                    self.scene.sets[-1]["source"] = st["path"]
                    if st.get("matrix"):                 # placed where the node is in Maya
                        self.scene.sets[-1]["matrix"] = list(st["matrix"])
                    if st.get("kind"):
                        self.scene.sets[-1]["kind"] = st["kind"]
        if res.get("props"):
            if os.path.normcase(res["props"]) not in have:
                self.reference_set(res["props"], rebuild=False)
                if self.scene.sets:
                    self.scene.sets[-1]["name"] = "scene props"
        for k, v in layers.items():                # Maya display layers drive what is shown, like in Maya
            self.scene.shot_layers.setdefault(k, dict(v))
        for st in self.scene.sets[nsets0:]:
            st["layers"] = self.scene.shot_layers
        if len(self.scene.sets) > nsets0:
            self.viewport.rebuild()          # once for every set of the shot
            self.outliner.rebuild()
        self.scene.apply_display_layers(False)
        if layers:
            self.viewport.update()
            if hasattr(self, "layer_editor"):
                self.layer_editor.rebuild()
        probs = list(res.get("problems") or []) + ["%s: rig skipped" % ns for ns in res.get("skipped", [])]
        if probs:
            self.show_load_problems(probs, os.path.basename(path))
        if res.get("cameras"):
            n0 = len(self.scene.cameras)
            self.import_camera_dialog(res["cameras"])
            if self.scene.cameras:
                # prefer the render camera, then any non-perspective shot camera
                names = [c["name"].lower() for c in self.scene.cameras]
                pick = next((i for i, n in enumerate(names) if "render" in n), None)
                if pick is None:
                    pick = next((i for i in range(n0, len(names)) if not names[i].startswith("persp")), len(names) - 1)
                self.look_through(pick)
        self.scene.set_frame(self.scene.start)
        self.setWindowTitle(APP_NAME + " — " + os.path.basename(path))
        self.status.showMessage("%s: %d rigs, %d animated channels%s, frames %d-%d" % (
            os.path.basename(path), len(res.get("rig_files", [])), nch,
            (", %d not found" % len(missing)) if missing else "", res["start"], res["end"]), 15000)

    def toggle_set_dressing(self, on=None):
        vp = self.viewport
        vp.set_dressing = (not vp.set_dressing) if on is None or isinstance(on, bool) and on == vp.set_dressing else bool(on)
        self.dressing_act.setChecked(vp.set_dressing)
        self._sync_select_mask()
        self.status.showMessage("Set dressing %s" % ("ON: click set objects, W/E to move/rotate" if vp.set_dressing else "off"), 4000)
        vp.update()

    def replace_set(self, i, path=None):
        """Point a reference to another file / version, keeping its overrides (matched by object path)."""
        from ..io.sets import SET_FILTER
        st = self.scene.sets[i]
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Replace %s" % st["name"], os.path.dirname(st["path"]), SET_FILTER)
        if not path:
            return
        self.scene.checkpoint()
        st["path"] = os.path.abspath(path)
        self.viewport.rebuild()
        self.outliner.rebuild()
        found = {g["path"] for g in self.viewport.mesh_gpu if g.get("static") and g["set"] == i}
        lost = [p for p in st.get("overrides", {}) if p not in found]
        msg = "%s -> %s: %d overrides kept" % (st["name"], os.path.basename(path), len(st.get("overrides", {})) - len(lost))
        if lost:
            msg += ", %d objects not found in the new version (%s)" % (len(lost), ", ".join(lost[:4]))
        self.status.showMessage(msg, 10000)
        return lost

    def update_set_latest(self, i):
        from ..io.sets import latest_version
        nxt = latest_version(self.scene.sets[i]["path"])
        if nxt:
            return self.replace_set(i, nxt)
        self.status.showMessage("%s is already the latest version" % self.scene.sets[i]["name"], 4000)

    def reset_set_overrides(self, i, path=None):
        self.scene.checkpoint()
        ov = self.scene.sets[i].setdefault("overrides", {})
        if path:
            ov.pop(path, None)
        else:
            ov.clear()
        self.viewport.update()

    def _set_visible(self, i, v):
        self.scene.sets[i]["visible"] = v
        self.viewport.update()

    def _remove_set(self, i):
        del self.scene.sets[i]
        self.scene.rebuild_model_rig()
        self.selection = [s for s in self.selection if s[0] < len(self.scene.rigs)]
        self.viewport.rebuild()
        self.outliner.rebuild()

    def open_rig(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load rig", "", "Rig (*.rrig.json)")
        if p:
            self.load_rig(p)

    def new_scene(self):
        """Maya File > New Scene (Ctrl+N): an empty scene (asks first when the scene has rigs)."""
        import tempfile
        if self.scene.rigs and not os.environ.get("RITMO_NO_DIALOGS"):
            r = QtWidgets.QMessageBox.question(self, "New Scene", "Save changes to the current scene first?",
                                               QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
            if r == QtWidgets.QMessageBox.Cancel:
                return
            if r == QtWidgets.QMessageBox.Save:
                self.save_scene()
        tmp = os.path.join(tempfile.mkdtemp(prefix="toolanim_new_"), "new" + SCENE_EXT)
        Scene().save(tmp)
        self.selection = []
        self.scene.load(tmp)
        self.scene.path = None
        self.scene.undo_stack.clear(); self.scene.redo_stack.clear()
        self._after_load()
        self.setWindowTitle(APP_NAME)

    def open_scene(self, path=None):
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open scene", "", "%s or Maya scene (*%s *.ritmo *.ma *.mb)" % (APP_NAME, SCENE_EXT))
        if path and path.lower().endswith((".ma", ".mb")):
            return self.import_maya_shot(path)
        if path:
            # a scene that references a Maya shot may need Maya to read it again: load in the background
            dlg = QtWidgets.QProgressDialog("Opening %s…" % os.path.basename(path), None, 0, 0, self)
            dlg.setWindowTitle("Open scene"); dlg.setMinimumWidth(460)
            dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show(); QtWidgets.QApplication.processEvents()
            box = {}

            def work():
                try:
                    self.scene.load(path)
                except Exception as e:
                    box["err"] = e
            self.selection = []
            self._loading = True               # panels must not draw a half-loaded scene
            th = threading.Thread(target=work, daemon=True); th.start()
            while th.is_alive():
                QtWidgets.QApplication.processEvents(); th.join(0.05)
            self._loading = False
            dlg.close()
            if "err" in box:
                QtWidgets.QMessageBox.warning(self, "Open scene", "Could not open the scene:" + chr(10) + "%s" % box["err"])
                return
            self._after_load()
            self.setWindowTitle(APP_NAME + " — " + os.path.basename(path))
            if getattr(self.scene, "load_problems", None):
                self.show_load_problems(self.scene.load_problems, os.path.basename(path))

    def show_load_problems(self, problems, what):
        """Files of the scene this computer does not have: listed, never silently left out."""
        print("Missing in %s:" % what, *problems, sep="\n  ")
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, "Missing files",
                                    "%s opened, but %d item(s) could not be found on this computer:" % (what, len(problems)),
                                    QtWidgets.QMessageBox.Ok, self)
        box.setInformativeText("\n".join("• " + p for p in problems[:12]) + ("\n…" if len(problems) > 12 else ""))
        box.setDetailedText("\n".join(problems))
        if os.environ.get("RITMO_NO_DIALOGS") == "1":
            return
        box.exec()

    def save_scene(self, ask=False, backup=False):
        p = self.scene.path
        if ask or not p:
            p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save scene", "", "%s scene (*%s)" % (APP_NAME, SCENE_EXT))
            if p and not p.lower().endswith((SCENE_EXT, ".ritmo")):
                p += SCENE_EXT
        if p:
            if backup:
                b = tools.backup_file(p)
                if b:
                    print("backup:", b)
            self.scene.save(p)
            crashlog.mark_running(self.scene.path)
            self.status.showMessage("Saved " + p, 3000)
            self.setWindowTitle(APP_NAME + " — " + os.path.basename(p))

    def export_anim(self):
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export animation", "", "Animation (*.ranim.json)")
        if p:
            if not p.endswith(".ranim.json"):
                p = os.path.splitext(p)[0] + ".ranim.json"
            self.scene.export_animation(p)
            self.status.showMessage("Exported " + p + " — in Maya: ritmo_maya.import_animation()", 6000)

    def export_maya_scene(self, path=None):
        """A Maya scene ready to open: the Maya shot this came from (or a new scene), every rig and set
        referenced with its namespace, and the animation applied. Only the chosen file is written."""
        from .. import mayashot
        if not path:
            shot = (self.scene.maya_reference or {}).get("scene")
            start = os.path.splitext(shot)[0] + "_toolanim.ma" if shot else ""
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export to Maya scene", start,
                                                            "Maya ASCII (*.ma);;Maya Binary (*.mb)")
        if not path:
            return None
        protected = {os.path.normcase(os.path.abspath(x)) for x in
                     [(self.scene.maya_reference or {}).get("scene")] + [r.source for r in self.scene.rigs] if x}
        if os.path.normcase(os.path.abspath(path)) in protected:
            QtWidgets.QMessageBox.warning(self, "Export to Maya scene",
                                          "Choose a new file: the Maya shot and the rig files are never overwritten.")
            return None
        dlg = QtWidgets.QProgressDialog("Building %s in Maya (mayapy)…" % os.path.basename(path), None, 0, 0, self)
        dlg.setWindowTitle("Export to Maya scene"); dlg.setMinimumWidth(520)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show(); QtWidgets.QApplication.processEvents()
        box = {}

        def work():
            try:
                box["res"] = mayashot.build_maya_scene(self.scene, path)
            except Exception as e:
                box["err"] = e
        th = threading.Thread(target=work, daemon=True); th.start()
        t0 = time.time()
        while th.is_alive():
            dlg.setLabelText("%s\nReferencing rigs and sets, applying the animation…  (%ds)" % (os.path.basename(path), time.time() - t0))
            QtWidgets.QApplication.processEvents(); th.join(0.1)
        dlg.close()
        if "err" in box:
            QtWidgets.QMessageBox.warning(self, "Export to Maya scene", "Could not build the Maya scene:\n%s" % box["err"])
            return None
        res = box["res"]
        msg = "Saved %s\n\nRigs: %s\nSets: %s\nAnimated channels: %d" % (
            res["out"], ", ".join(res["rigs"]) or "none", ", ".join(s for s in res["sets"] if s) or "none", res["curves"])
        if res.get("warnings"):
            msg += "\n\nWarnings:\n" + "\n".join(res["warnings"])
        if not os.environ.get("RITMO_NO_DIALOGS"):
            QtWidgets.QMessageBox.information(self, "Export to Maya scene", msg)
        self.status.showMessage("Saved " + res["out"], 6000)
        return res

    # ----------------------------------------------------------------- updates
    def check_updates(self, manual=False):
        self._upd_manual = manual
        if manual:
            self.status.showMessage("Checking for updates (%s)…" % updater.repo(), 3000)
        updater.check_async(lambda info, err: self._upd_bridge.found.emit(info, str(err) if err else ""))

    def _update_found(self, info, err):
        if not info:
            if getattr(self, "_upd_manual", False):
                msg = ("Could not check for updates:\n%s" % err) if err else "%s %s is up to date." % (APP_NAME, __version__)
                QtWidgets.QMessageBox.information(self, "Updates", msg)
            return
        if sys.platform != "win32":         # the installer is for Windows; on Linux the folder is updated by hand
            QtWidgets.QMessageBox.information(self, "Updates", "%s %s is available (you have %s).\n\nTo update: git pull "
                                              "in the toolanim folder (or unpack the new release over it), then run\n"
                                              "bash packaging/install_linux.sh" % (APP_NAME, info["version"], __version__))
            return
        txt = "%s %s is available (you have %s).\n\n%s\n\nDownload and install now? %s will restart." % (
            APP_NAME, info["version"], __version__, (info.get("notes") or "")[:800], APP_NAME)
        if QtWidgets.QMessageBox.question(self, "Update available", txt) != QtWidgets.QMessageBox.Yes:
            return
        if not updater.can_self_update():
            QtWidgets.QMessageBox.information(self, "Updates", "Running from source: update with git pull.\n" + info["url"])
            return
        if self.scene.rigs and any("__sel__" not in x for x in self.scene.undo_stack):
            r = QtWidgets.QMessageBox.question(self, "Save", "Save the scene before updating?",
                                               QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No | QtWidgets.QMessageBox.Cancel)
            if r == QtWidgets.QMessageBox.Cancel:
                return
            if r == QtWidgets.QMessageBox.Yes:
                self.save_scene()
        dlg = QtWidgets.QProgressDialog("Downloading %s…" % info["name"], None, 0, 100, self)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show()

        def prog(done, total):
            if total:
                dlg.setValue(int(done * 100 / total))
            QtWidgets.QApplication.processEvents()
        try:
            path = updater.download(info, prog)
        except Exception as e:
            dlg.close()
            QtWidgets.QMessageBox.warning(self, "Updates", "Download failed: %s" % e)
            return
        dlg.close()
        updater.run_installer(path)
        QtWidgets.QApplication.quit()

    def about(self):
        QtWidgets.QMessageBox.about(self, "About " + APP_NAME, "%s %s\nOpen source animation for Maya rigs.\nUpdates: github.com/%s" % (
            APP_NAME, __version__, updater.repo()))

    def rig_report(self):
        lines = []
        for inst in self.scene.rigs:
            r = inst.rig
            lines.append("%s: %d nodes, %d controls, %d channels, %d meshes, eval %.2f ms" % (
                inst.namespace, len(r.order), len(r.controls), len(r.channels), len(r.meshes), self._bench(inst) * 1000))
            lines += ["   ⚠ " + w for w in r.warnings]
        QtWidgets.QMessageBox.information(self, "Rig report", "\n".join(lines) or "No rigs loaded")

    def keyPressEvent(self, e):
        super().keyPressEvent(e)


def _autostart_prism(w):
    """Prism starts with toolanim when it is installed (like the Maya integration); off with RITMO_NO_PRISM=1
    or ~/.ritmo/prism.json {"enabled": false}."""
    from .. import prism_bridge
    if os.environ.get("RITMO_NO_PRISM") == "1" or prism_bridge.config().get("enabled", True) is False:
        return
    if prism_bridge.find_prism() is not None:
        QtCore.QTimer.singleShot(400, w.load_prism)


def set_gl_format():
    """The viewport's OpenGL format. Called before the QApplication is made (tests/bench_drag.py uses it too)."""
    fmt = QtGui.QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
    fmt.setSamples(8)
    # vertical sync off by default: the viewport answers a drag a frame or two sooner (Preferences > Viewport)
    from . import prefs as _prefs
    fmt.setSwapInterval(1 if _prefs.get("viewport/vsync") else 0)
    QtGui.QSurfaceFormat.setDefaultFormat(fmt)


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    from .. import crashlog
    crashlog.setup()
    set_gl_format()
    app = QtWidgets.QApplication(argv)
    app.setStyle("Fusion")
    app.setPalette(theme.palette())
    app.setStyleSheet(theme.STYLE)          # the saved palette (Color Settings)
    w = MainWindow()
    w.show()
    crashlog.attach(w)
    crashlog.offer_recovery(w)                 # the last session did not close normally
    crashlog.mark_running(w.scene.path)
    _autostart_prism(w)
    t0 = time.time()
    for a in argv[1:]:
        if a.lower().endswith((SCENE_EXT, ".ritmo")):
            w.open_scene(a)
        elif a.lower().endswith((".ma", ".mb")):
            w.import_maya_shot(a)
        elif a.endswith(".rrig.json"):
            w.load_rig(a)
        elif a.lower().endswith((".fbx", ".abc", ".usd", ".usda", ".usdc", ".usdz")):
            w.reference_set(a)
        elif a.lower().endswith(".wav"):
            w.import_audio(a)
    shot = os.environ.get("RITMO_SMOKE_SHOT")
    if shot:   # automated check of installed builds: screenshot + timings, then quit
        def _shot():
            w.grab().save(shot)
            with open(shot + ".txt", "w") as f:
                f.write("version %s\nload %.1fs\nrigs %d\n" % (__version__, time.time() - t0, len(w.scene.rigs)))
            app.quit()
        QtCore.QTimer.singleShot(3000, _shot)
    rc = app.exec()
    crashlog.mark_closed()
    return rc
