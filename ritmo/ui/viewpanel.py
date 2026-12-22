"""Viewport panel, Maya style: panel menus (View / Shading / Show / Panels) and an icon bar inside the panel,
a vertical tool box (Select Q, Move W, Rotate E, Scale R) and a radial marking menu (Ctrl+Shift + click)
to pick the manipulator space."""
import math

from PySide6 import QtCore, QtGui, QtWidgets

SPACES = [("world", "World"), ("local", "Object"), ("gimbal", "Gimbal")]
TOOLS = [("select", "Q", "Select"), ("translate", "W", "Move"), ("rotate", "E", "Rotate"), ("scale", "R", "Scale"),
         ("sculpt", "-", "Sculpt (layer)"), ("pencil", "Shift+D", "Grease pencil")]

PANEL_STYLE = """
QMenuBar#vpMenu { background: #444444; color: #d0d0d0; border: none; padding: 0px; spacing: 2px; font-size: 11px; }
QMenuBar#vpMenu::item { padding: 2px 8px; }
QMenuBar#vpMenu::item:selected { background: #5285a6; color: white; }
QWidget#vpIcons { background: #444444; border-bottom: 1px solid #2a2a2a; }
QWidget#vpTools { background: #444444; border-right: 1px solid #2a2a2a; }
QToolButton { border: 1px solid transparent; border-radius: 2px; padding: 1px; color: #d0d0d0; background: transparent; }
QToolButton:hover { border: 1px solid #6a6a6a; }
QToolButton:checked { background: #5285a6; border: 1px solid #6aa0c4; }
"""


def _icon(kind, size=22, color=QtGui.QColor(215, 215, 215)):
    """Small painted icons (no image files to ship)."""
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    pen = QtGui.QPen(color, 1.6)
    p.setPen(pen)
    s = size
    c = QtCore.QPointF(s / 2, s / 2)
    r = s * 0.32
    red, green, blue = QtGui.QColor(230, 80, 80), QtGui.QColor(110, 210, 110), QtGui.QColor(90, 140, 240)
    if kind == "select":
        path = QtGui.QPainterPath()
        path.moveTo(s * 0.3, s * 0.18); path.lineTo(s * 0.3, s * 0.82); path.lineTo(s * 0.46, s * 0.66)
        path.lineTo(s * 0.58, s * 0.88); path.lineTo(s * 0.66, s * 0.84); path.lineTo(s * 0.55, s * 0.62)
        path.lineTo(s * 0.76, s * 0.62); path.closeSubpath()
        p.setBrush(QtGui.QColor(235, 235, 235)); p.drawPath(path)
    elif kind == "translate":
        for col, dx, dy in ((red, 1, 0), (green, 0, -1), (blue, -0.7, 0.7)):
            p.setPen(QtGui.QPen(col, 2))
            e = c + QtCore.QPointF(dx * r * 1.25, dy * r * 1.25)
            p.drawLine(c, e)
            p.setBrush(col)
            ang = math.atan2(dy, dx)
            tip = [e + QtCore.QPointF(math.cos(ang) * 3, math.sin(ang) * 3),
                   e + QtCore.QPointF(math.cos(ang + 2.4) * 4, math.sin(ang + 2.4) * 4),
                   e + QtCore.QPointF(math.cos(ang - 2.4) * 4, math.sin(ang - 2.4) * 4)]
            p.drawPolygon(QtGui.QPolygonF(tip))
    elif kind == "rotate":
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(red, 1.8)); p.drawEllipse(QtCore.QRectF(c.x() - r * 0.45, c.y() - r * 1.2, r * 0.9, r * 2.4))
        p.setPen(QtGui.QPen(green, 1.8)); p.drawEllipse(QtCore.QRectF(c.x() - r * 1.2, c.y() - r * 0.45, r * 2.4, r * 0.9))
        p.setPen(QtGui.QPen(blue, 1.8)); p.drawEllipse(QtCore.QRectF(c.x() - r * 1.1, c.y() - r * 1.1, r * 2.2, r * 2.2))
    elif kind == "scale":
        for col, dx, dy in ((red, 1, 0), (green, 0, -1), (blue, -0.7, 0.7)):
            p.setPen(QtGui.QPen(col, 2))
            e = c + QtCore.QPointF(dx * r * 1.2, dy * r * 1.2)
            p.drawLine(c, e)
            p.setBrush(col); p.drawRect(QtCore.QRectF(e.x() - 2.5, e.y() - 2.5, 5, 5))
        p.setBrush(QtGui.QColor(230, 230, 120)); p.setPen(QtCore.Qt.NoPen)
        p.drawRect(QtCore.QRectF(c.x() - 2.5, c.y() - 2.5, 5, 5))
    elif kind == "camera":
        p.drawRect(QtCore.QRectF(s * 0.16, s * 0.34, s * 0.5, s * 0.36))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(s * 0.66, s * 0.46), QtCore.QPointF(s * 0.86, s * 0.34),
                                       QtCore.QPointF(s * 0.86, s * 0.7), QtCore.QPointF(s * 0.66, s * 0.58)]))
    elif kind == "camattr":               # Maya: Camera Attribute Editor (a camera over an attribute list)
        p.drawRect(QtCore.QRectF(s * 0.12, s * 0.16, s * 0.4, s * 0.28))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(s * 0.52, s * 0.25), QtCore.QPointF(s * 0.68, s * 0.16),
                                       QtCore.QPointF(s * 0.68, s * 0.44), QtCore.QPointF(s * 0.52, s * 0.35)]))
        for k in range(3):
            y = s * (0.58 + 0.13 * k)
            p.drawLine(QtCore.QPointF(s * 0.14, y), QtCore.QPointF(s * 0.3, y))
            p.drawLine(QtCore.QPointF(s * 0.38, y), QtCore.QPointF(s * 0.86, y))
    elif kind == "filmgate":
        p.drawRect(QtCore.QRectF(s * 0.14, s * 0.26, s * 0.72, s * 0.48))
        p.drawRect(QtCore.QRectF(s * 0.26, s * 0.36, s * 0.48, s * 0.28))
    elif kind == "resgate":
        p.setPen(QtGui.QPen(color, 1.2)); p.drawRect(QtCore.QRectF(s * 0.12, s * 0.22, s * 0.76, s * 0.56))
        p.setPen(QtGui.QPen(QtGui.QColor(240, 225, 80), 1.6)); p.drawRect(QtCore.QRectF(s * 0.22, s * 0.32, s * 0.56, s * 0.36))
    elif kind == "gatemask":
        p.setBrush(QtGui.QColor(90, 90, 90)); p.setPen(QtCore.Qt.NoPen)
        p.drawRect(QtCore.QRectF(s * 0.1, s * 0.2, s * 0.8, s * 0.6))
        p.setBrush(QtGui.QColor(200, 200, 200)); p.drawRect(QtCore.QRectF(s * 0.26, s * 0.32, s * 0.48, s * 0.36))
    elif kind == "panzoom":
        p.drawRect(QtCore.QRectF(s * 0.12, s * 0.2, s * 0.62, s * 0.5))
        p.drawEllipse(QtCore.QPointF(s * 0.62, s * 0.6), s * 0.16, s * 0.16)
        p.drawLine(QtCore.QPointF(s * 0.73, s * 0.72), QtCore.QPointF(s * 0.9, s * 0.88))
    elif kind == "dof":
        p.setBrush(QtGui.QColor(215, 215, 215)); p.drawEllipse(QtCore.QPointF(s * 0.5, s * 0.5), s * 0.12, s * 0.12)
        p.setBrush(QtCore.Qt.NoBrush)
        p.setPen(QtGui.QPen(QtGui.QColor(215, 215, 215, 120), 3.0))
        p.drawEllipse(QtCore.QPointF(s * 0.24, s * 0.5), s * 0.1, s * 0.1)
        p.drawEllipse(QtCore.QPointF(s * 0.78, s * 0.5), s * 0.12, s * 0.12)
    elif kind == "frame":
        for a, b, d1, d2 in ((0.18, 0.18, 1, 1), (0.82, 0.18, -1, 1), (0.18, 0.82, 1, -1), (0.82, 0.82, -1, -1)):
            p.drawLine(QtCore.QPointF(s * a, s * b), QtCore.QPointF(s * a + d1 * 5, s * b))
            p.drawLine(QtCore.QPointF(s * a, s * b), QtCore.QPointF(s * a, s * b + d2 * 5))
        p.setBrush(color); p.drawEllipse(c, 2.5, 2.5)
    elif kind == "controls":
        p.setPen(QtGui.QPen(QtGui.QColor(240, 225, 80), 1.8)); p.drawEllipse(c, r * 1.1, r * 0.6)
    elif kind == "joints":
        p.drawLine(QtCore.QPointF(s * 0.25, s * 0.75), QtCore.QPointF(s * 0.5, s * 0.4))
        p.drawLine(QtCore.QPointF(s * 0.5, s * 0.4), QtCore.QPointF(s * 0.78, s * 0.28))
        for x, y in ((0.25, 0.75), (0.5, 0.4), (0.78, 0.28)):
            p.drawEllipse(QtCore.QPointF(s * x, s * y), 2.5, 2.5)
    elif kind == "mesh":
        p.setBrush(QtGui.QColor(150, 150, 160)); p.drawEllipse(c, r, r)
    elif kind == "sets":
        p.setBrush(QtGui.QColor(140, 140, 150))
        p.drawRect(QtCore.QRectF(s * 0.18, s * 0.5, s * 0.25, s * 0.3)); p.drawRect(QtCore.QRectF(s * 0.5, s * 0.3, s * 0.3, s * 0.5))
    elif kind == "lit":
        p.setBrush(QtGui.QColor(250, 220, 120)); p.drawEllipse(c, r * 0.6, r * 0.6)
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(c + QtCore.QPointF(math.cos(a) * r * 0.85, math.sin(a) * r * 0.85),
                       c + QtCore.QPointF(math.cos(a) * r * 1.25, math.sin(a) * r * 1.25))
    elif kind == "shadows":
        p.setBrush(QtGui.QColor(60, 60, 60)); p.setPen(QtCore.Qt.NoPen)
        p.drawEllipse(QtCore.QRectF(s * 0.2, s * 0.64, s * 0.6, s * 0.18))
        p.setBrush(QtGui.QColor(200, 200, 200)); p.drawEllipse(QtCore.QPointF(s * 0.5, s * 0.42), r * 0.75, r * 0.75)
    elif kind == "ao":
        g = QtGui.QRadialGradient(c, r * 1.3)
        g.setColorAt(0, QtGui.QColor(230, 230, 230)); g.setColorAt(1, QtGui.QColor(60, 60, 60))
        p.setBrush(g); p.setPen(QtCore.Qt.NoPen); p.drawEllipse(c, r * 1.2, r * 1.2)
    elif kind == "floor":
        for k in range(4):
            y = s * (0.5 + k * 0.1)
            p.drawLine(QtCore.QPointF(s * (0.3 - k * 0.05), y), QtCore.QPointF(s * (0.7 + k * 0.05), y))
    elif kind == "ghosts":
        for k, a in enumerate((70, 130, 230)):
            p.setBrush(QtGui.QColor(160, 200, 255, a)); p.setPen(QtCore.Qt.NoPen)
            p.drawEllipse(QtCore.QPointF(s * (0.3 + k * 0.2), s * 0.5), r * 0.6, r * 0.9)
    elif kind == "sculpt":
        p.setPen(QtGui.QPen(QtGui.QColor(255, 170, 60), 2))
        p.drawLine(QtCore.QPointF(s * 0.25, s * 0.8), QtCore.QPointF(s * 0.7, s * 0.3))
        p.setBrush(QtGui.QColor(255, 170, 60)); p.drawEllipse(QtCore.QPointF(s * 0.72, s * 0.28), 3.5, 3.5)
        p.setPen(QtGui.QPen(color, 1.2)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawArc(QtCore.QRectF(s * 0.1, s * 0.55, s * 0.5, s * 0.35), 0, 180 * 16)
    elif kind == "pencil":
        p.setPen(QtGui.QPen(QtGui.QColor(255, 150, 40), 2.2))
        p.drawLine(QtCore.QPointF(s * 0.22, s * 0.78), QtCore.QPointF(s * 0.74, s * 0.26))
        p.setPen(QtGui.QPen(QtGui.QColor(240, 240, 240), 1.2))
        p.drawLine(QtCore.QPointF(s * 0.16, s * 0.84), QtCore.QPointF(s * 0.24, s * 0.76))
        p.setPen(QtGui.QPen(QtGui.QColor(90, 200, 255), 1.6))
        path = QtGui.QPainterPath(QtCore.QPointF(s * 0.12, s * 0.5))
        path.cubicTo(QtCore.QPointF(s * 0.3, s * 0.2), QtCore.QPointF(s * 0.45, s * 0.75), QtCore.QPointF(s * 0.6, s * 0.55))
        p.drawPath(path)
    elif kind == "xraymesh":
        # a translucent body
        p.setPen(QtGui.QPen(QtGui.QColor(220, 220, 220, 200), 1.2)); p.setBrush(QtGui.QColor(200, 200, 200, 70))
        p.drawRoundedRect(QtCore.QRectF(s * 0.28, s * 0.12, s * 0.44, s * 0.76), s * 0.16, s * 0.16)
        p.drawLine(QtCore.QPointF(s * 0.28, s * 0.62), QtCore.QPointF(s * 0.72, s * 0.62))
    elif kind == "xray":
        # a control circle seen through a translucent body
        p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(200, 200, 200, 90))
        p.drawRoundedRect(QtCore.QRectF(s * 0.3, s * 0.12, s * 0.4, s * 0.76), s * 0.15, s * 0.15)
        p.setBrush(QtCore.Qt.NoBrush); p.setPen(QtGui.QPen(QtGui.QColor(90, 140, 240), 1.6))
        p.drawEllipse(c, r * 1.2, r * 0.45)
    elif kind == "selvis":
        p.setBrush(QtCore.Qt.NoBrush); p.setPen(QtGui.QPen(color, 1.2, QtCore.Qt.DashLine))
        p.drawRect(QtCore.QRectF(s * 0.12, s * 0.2, s * 0.76, s * 0.6))
        p.setPen(QtGui.QPen(color, 1.5)); p.drawEllipse(QtCore.QPointF(s * 0.5, s * 0.5), r * 0.7, r * 0.45)
        p.setBrush(color); p.drawEllipse(QtCore.QPointF(s * 0.5, s * 0.5), 2, 2)
    elif kind == "trails":
        path = QtGui.QPainterPath(QtCore.QPointF(s * 0.15, s * 0.7))
        path.cubicTo(s * 0.35, s * 0.2, s * 0.6, s * 0.9, s * 0.85, s * 0.3)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 190, 60), 1.8)); p.drawPath(path)
    p.end()
    return QtGui.QIcon(pm)


class MarkingMenu(QtWidgets.QWidget):
    """Maya-like radial menu: drag towards an item and release (or click it)."""
    def __init__(self, parent, items, current=None, on_pick=None):
        super().__init__(parent, QtCore.Qt.Popup | QtCore.Qt.FramelessWindowHint)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.items = items          # [(key, label)]
        self.current = current
        self.on_pick = on_pick
        self.hot = None
        self.R = 70
        self.resize(2 * self.R + 160, 2 * self.R + 60)
        self.setMouseTracking(True)

    def _pos(self, i):
        n = len(self.items)
        a = -math.pi / 2 + 2 * math.pi * i / n          # first item north, clockwise
        c = QtCore.QPointF(self.width() / 2, self.height() / 2)
        return c + QtCore.QPointF(math.cos(a) * self.R, math.sin(a) * self.R), a

    def popup_at(self, global_pos):
        self.move(global_pos - QtCore.QPoint(self.width() // 2, self.height() // 2))
        self.show()
        self.grabMouse()

    def _hot_at(self, pos):
        c = QtCore.QPointF(self.width() / 2, self.height() / 2)
        d = pos - c
        if math.hypot(d.x(), d.y()) < 14:
            return None
        ang = math.atan2(d.y(), d.x())
        best, bd = None, 9.0
        for i in range(len(self.items)):
            _, a = self._pos(i)
            diff = abs((ang - a + math.pi) % (2 * math.pi) - math.pi)
            if diff < bd:
                best, bd = i, diff
        return best

    def mouseMoveEvent(self, e):
        h = self._hot_at(e.position())
        if h != self.hot:
            self.hot = h
            self.update()

    def mouseReleaseEvent(self, e):
        self.releaseMouse()
        h = self._hot_at(e.position())
        if h is not None and self.on_pick:
            self.on_pick(self.items[h][0])
        self.close()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        c = QtCore.QPointF(self.width() / 2, self.height() / 2)
        p.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20, 200), 1))
        p.setBrush(QtGui.QColor(60, 60, 60, 210))
        p.drawEllipse(c, 6, 6)
        f = p.font(); f.setPointSize(10); p.setFont(f)
        fm = QtGui.QFontMetrics(f)
        for i, (key, label) in enumerate(self.items):
            pt, _ = self._pos(i)
            p.setPen(QtGui.QPen(QtGui.QColor(150, 150, 150, 160), 1))
            p.drawLine(c, pt)
            w = fm.horizontalAdvance(label) + 22
            rect = QtCore.QRectF(pt.x() - w / 2, pt.y() - 11, w, 22)
            hot = i == self.hot
            p.setBrush(QtGui.QColor(82, 133, 166) if hot else QtGui.QColor(68, 68, 68, 235))
            p.setPen(QtGui.QPen(QtGui.QColor(25, 25, 25), 1))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QtGui.QColor(255, 255, 255) if hot else QtGui.QColor(220, 220, 220))
            txt = ("● " if key == self.current else "") + label
            p.drawText(rect, QtCore.Qt.AlignCenter, txt)
        p.end()


class ViewportPanel(QtWidgets.QWidget):
    def __init__(self, app, viewport, toolbox=True):
        super().__init__()
        self.app = app
        self.vp = viewport
        self.setStyleSheet(PANEL_STYLE)
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        # ---- vertical tool box (Maya's left tool box)
        tools = QtWidgets.QWidget(); tools.setObjectName("vpTools"); tools.setFixedWidth(34)
        tl = QtWidgets.QVBoxLayout(tools); tl.setContentsMargins(3, 6, 3, 6); tl.setSpacing(3)
        self.tool_buttons = {}
        grp = QtWidgets.QButtonGroup(self)
        for name, key, label in TOOLS:
            b = QtWidgets.QToolButton(); b.setIcon(_icon(name, 24)); b.setIconSize(QtCore.QSize(24, 24))
            b.setCheckable(True); b.setToolTip("%s tool (%s)" % (label, key)); b.setFocusPolicy(QtCore.Qt.NoFocus)
            b.clicked.connect(lambda _=None, n=name: app.set_tool(n))
            grp.addButton(b); tl.addWidget(b)
            self.tool_buttons[name] = b
        tl.addSpacing(8)
        self.space_btn = QtWidgets.QToolButton()
        self.space_btn.setFixedSize(28, 18); self.space_btn.setFocusPolicy(QtCore.Qt.NoFocus)
        self.space_btn.setStyleSheet("QToolButton { font-size: 9px; border: 1px solid #555; background: #3a3a3a; }")
        self.space_btn.setToolTip("Manipulator space: World / Object / Gimbal  (Ctrl+Shift+click in the viewport, X cycles)")
        self.space_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        sm = QtWidgets.QMenu(self.space_btn)
        for key, label in SPACES:
            sm.addAction(label, lambda k=key: app.set_space(k))
        self.space_btn.setMenu(sm)
        tl.addWidget(self.space_btn, 0, QtCore.Qt.AlignHCenter)
        tl.addStretch(1)
        outer.addWidget(tools)
        tools.setVisible(toolbox)            # Maya: one tool box, on the left of the window
        self.toolbox = tools
        # ---- panel: menus + icon bar + viewport
        right = QtWidgets.QVBoxLayout(); right.setContentsMargins(0, 0, 0, 0); right.setSpacing(0)
        self.menu = QtWidgets.QMenuBar(); self.menu.setObjectName("vpMenu"); self.menu.setNativeMenuBar(False)
        right.addWidget(self.menu)
        icons = QtWidgets.QWidget(); icons.setObjectName("vpIcons")
        il = QtWidgets.QHBoxLayout(icons); il.setContentsMargins(4, 1, 4, 1); il.setSpacing(1)
        right.addWidget(icons)
        right.addWidget(viewport, 1)
        outer.addLayout(right, 1)

        self.acts = {}

        def toggle(key, label, attr, icon=None, menu=None, shortcut=None):
            a = QtGui.QAction(label, self, checkable=True, checked=bool(getattr(viewport, attr)))
            if icon:
                a.setIcon(_icon(icon, 18))
            if shortcut:
                a.setToolTip("%s (%s)" % (label, shortcut))
            a.toggled.connect(lambda v, at=attr: (setattr(viewport, at, v), viewport.update()))
            self.acts[key] = a
            if menu is not None:
                menu.addAction(a)
            return a

        # Maya panel menus: View (camera, framing, camera settings), Shading, Lighting, Show, Panels
        view = self.menu.addMenu("View")
        self.cam_menu = view.addMenu("Select Camera")
        self.cam_menu.aboutToShow.connect(lambda: app._fill_cam_menu(self.cam_menu))
        view.addAction("Default Perspective", lambda: app.look_through(-1))
        view.addAction("Camera Attribute Editor...", lambda: app.camera_attributes())
        view.addSeparator()
        view.addAction("Frame All\tA", lambda: app.frame_all())
        view.addAction("Frame Selection\tF", viewport.frame_selection)
        view.addSeparator()
        self.cam_settings = view.addMenu("Camera Settings")      # filled below with the gate / pan-zoom toggles
        shading = self.menu.addMenu("Shading")
        toggle("xraymesh", "X-Ray (see through the geometry)", "xray", "xraymesh", shading)
        toggle("xray", "X-Ray Controls (see controls through the geometry)", "xray_controls", "xray", shading)
        toggle("selvis", "Select Visible Only (box selection ignores hidden controls)", "select_visible", "selvis", shading)
        lighting = self.menu.addMenu("Lighting")
        toggle("lit", "Lighting", "lit", "lit", lighting)
        toggle("mayalight", "Use Default Lighting (like a playblast)", "maya_lighting", None, lighting)
        toggle("alllights", "Use All Lights (7)", "use_all_lights", None, lighting)
        lighting.addSeparator()
        toggle("shadows", "Shadows", "shadows", "shadows", lighting)
        toggle("ao", "Screen Space Ambient Occlusion", "ssao", "ao", lighting)
        show = self.menu.addMenu("Show")
        show.addAction("All", lambda: self._show_all(True))
        show.addAction("None", lambda: self._show_all(False))
        show.addSeparator()
        toggle("controls", "Controls (NURBS curves)", "show_curves", "controls", show, "Alt+A")
        toggle("joints", "Joints", "show_joints", "joints", show)
        toggle("mesh", "Character meshes", "show_mesh", "mesh", show)
        toggle("sets", "Sets and props", "show_sets", "sets", show)
        toggle("grid", "Grid", "show_grid", "floor", show)
        toggle("floor", "Floor with shadows", "floor", None, show)
        show.addSeparator()
        toggle("ghosts", "Ghosts (onion skin)", "ghosts", "ghosts", show, "G")
        toggle("trails", "Motion trails", "show_trails", "trails", show)
        panels = self.menu.addMenu("Panels")
        self.panels_menu = panels

        def fill_panels():
            host = getattr(app, "panes", None)
            if getattr(self, "torn", False):            # a Tear Off Copy window: its own camera choices
                from . import panes as P
                panels.clear()
                panels.addAction("Perspective", lambda: (self.vp.look_through(None), self.vp.set_view("persp"),
                                                         self.window().retitle()))
                ortho = panels.addMenu("Orthographic")
                for v in ("top", "front", "side"):
                    ortho.addAction(v, lambda v=v: (self.vp.look_through(None), self.vp.set_view(v),
                                                    self.window().retitle()))
                lt = panels.addMenu("Look Through")
                for i, nm in enumerate(app.scene.camera_names()):
                    lt.addAction(nm, lambda i=i: (self.vp.look_through(app._scene_camera(i)), self.window().retitle()))
                panels.addSeparator()
                panels.addAction("Tear Off Copy", lambda: P.tear_off_copy(app, self.vp))
                return
            if host is not None:
                host.set_active(getattr(self, "slot", 0))
                host.fill_panels_menu(panels, getattr(self, "slot", 0))
            else:
                panels.clear()
                lt = panels.addMenu("Look through")
                lt.aboutToShow.connect(lambda: app._fill_cam_menu(lt))
                panels.addAction("Default perspective", lambda: app.look_through(-1))
                from . import panes as P
                panels.addSeparator()
                panels.addAction("Tear Off Copy", lambda: P.tear_off_copy(app, self.vp))
        panels.aboutToShow.connect(fill_panels)
        for mn in (view, shading, lighting, show):
            mn.aboutToShow.connect(lambda: getattr(app, "panes", None) and app.panes.set_active(getattr(self, "slot", 0)))

        # camera display toggles (Maya: View > Camera Settings and the panel toolbar)
        for key, label, attr, icon in (("filmgate", "Film Gate", "show_film_gate", "filmgate"),
                                       ("resgate", "Resolution Gate", "show_res_gate", "resgate"),
                                       ("gatemask", "Gate Mask", "gate_mask", "gatemask"),
                                       ("panzoom", "2D Pan/Zoom (\\ toggles it, \\ + middle drag pans, \\ + right drag zooms)", "pan_zoom_ui", "panzoom"),
                                       ("dof", "Depth of Field", "show_dof", "dof")):
            a = QtGui.QAction(_icon(icon, 18), label, self, checkable=True, checked=bool(getattr(viewport, attr)))
            a.toggled.connect(lambda v, at=attr: viewport.set_camera_display(at, v))
            self.acts[key] = a
            self.cam_settings.addAction(a)

        # icon bar in Maya's order: camera | gates and grid | lighting | x-ray | what is shown | animation aids
        def btn(key):
            b = QtWidgets.QToolButton(); b.setDefaultAction(self.acts[key]); b.setFocusPolicy(QtCore.Qt.NoFocus)
            b.setAutoRaise(True)
            il.addWidget(b)
            return b

        def divider():
            ln = QtWidgets.QFrame(); ln.setObjectName("vpDivider"); ln.setFrameShape(QtWidgets.QFrame.VLine)
            ln.setFixedWidth(9); ln.setStyleSheet("QFrame#vpDivider { color: #555; margin: 3px 4px; }")
            il.addWidget(ln)

        cam_b = QtWidgets.QToolButton(); cam_b.setIcon(_icon("camera", 18)); cam_b.setToolTip("Select Camera (look through)")
        cam_b.setPopupMode(QtWidgets.QToolButton.InstantPopup); cam_b.setAutoRaise(True)
        cm = QtWidgets.QMenu(cam_b); cm.aboutToShow.connect(lambda: app._fill_cam_menu(cm)); cam_b.setMenu(cm)
        il.addWidget(cam_b)
        ca = QtWidgets.QToolButton(); ca.setIcon(_icon("camattr", 18)); ca.setAutoRaise(True)
        ca.setToolTip("Camera Attribute Editor: focal length, film back, film fit, overscan, 2D pan/zoom, "
                      "depth of field, resolution")
        ca.clicked.connect(lambda: app.camera_attributes()); il.addWidget(ca)
        btn("panzoom")
        divider()
        for key in ("grid", "filmgate", "resgate", "gatemask"):
            btn(key)
        divider()
        for key in ("lit", "shadows", "ao", "dof"):
            b = btn(key)
        from . import dof
        dm = QtWidgets.QMenu(b); dm.aboutToShow.connect(lambda: dof.fill_menu(dm, self.vp))
        b.setMenu(dm); b.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup); b.setMinimumWidth(42)     # the arrow: focus and amount
        divider()
        for key in ("xraymesh", "xray", "selvis"):
            btn(key)
        divider()
        for key in ("controls", "joints", "mesh", "sets"):
            btn(key)
        divider()
        for key in ("ghosts", "trails"):
            btn(key)
        il.addStretch(1)
        self.cam_label = QtWidgets.QLabel(" persp ")             # the camera this panel looks through
        self.cam_label.setStyleSheet("color: #e8c070; font-size: 11px;")
        il.addWidget(self.cam_label)
        viewport.markingMenu.connect(self.marking_menu)
        self.sync()

    def _show_all(self, on):
        for k in ("controls", "joints", "mesh", "sets", "grid"):
            self.acts[k].setChecked(on)

    def marking_menu(self, gpos):
        mm = MarkingMenu(self, SPACES, self.vp.space, on_pick=self.app.set_space)
        mm.popup_at(gpos)

    def sync(self):
        """Reflect tool, space and camera in the panel widgets."""
        for name, b in self.tool_buttons.items():
            b.setChecked(self.vp.tool == name)
        self.space_btn.setText({"world": "Wld", "local": "Obj", "gimbal": "Gmb"}.get(self.vp.space, "?"))
        sc = self.vp.scene_cam
        self.cam_label.setText(" %s " % (sc.name if sc is not None else getattr(self.vp.persp, "name", "persp")))
        for k, a in self.acts.items():
            attr = {"lit": "lit", "shadows": "shadows", "ao": "ssao", "controls": "show_curves", "joints": "show_joints",
                    "mesh": "show_mesh", "sets": "show_sets", "floor": "floor", "ghosts": "ghosts", "trails": "show_trails",
                    "mayalight": "maya_lighting", "selvis": "select_visible", "grid": "show_grid",
                    "filmgate": "show_film_gate", "resgate": "show_res_gate", "gatemask": "gate_mask",
                    "panzoom": "pan_zoom_ui", "dof": "show_dof", "alllights": "use_all_lights", "xray": "xray_controls",
                    "xraymesh": "xray"}[k]
            if a.isChecked() != bool(getattr(self.vp, attr)):
                a.blockSignals(True); a.setChecked(bool(getattr(self.vp, attr))); a.blockSignals(False)
