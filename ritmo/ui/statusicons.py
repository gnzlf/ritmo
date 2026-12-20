"""Small pictograms for the Maya-style Status Line (drawn here, same meaning and place as Maya's icons)."""
import math

from PySide6 import QtCore, QtGui

S = 20


def _pen(c, w=1.4):
    p = QtGui.QPen(QtGui.QColor(*c), w)
    p.setCapStyle(QtCore.Qt.RoundCap)
    p.setJoinStyle(QtCore.Qt.RoundJoin)
    return p


def _new(draw):
    pm = QtGui.QPixmap(S * 2, S * 2)
    pm.fill(QtCore.Qt.transparent)
    pm.setDevicePixelRatio(2.0)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    draw(p)
    p.end()
    return pm


def _fg():
    """Stroke colour of the plain (grey) pictograms: dark on a light theme, light on a dark one (Maya)."""
    from . import theme                  # Color Settings palette, not the system's
    return (70, 70, 70) if theme.is_light() else (215, 215, 215)


def icon(kind):
    pm = _new(DRAW[kind])
    ic = QtGui.QIcon(pm)
    # disabled look: Maya greys the icon
    g = pm.toImage().convertToFormat(QtGui.QImage.Format_ARGB32)
    for y in range(g.height()):
        for x in range(g.width()):
            c = g.pixelColor(x, y)
            if c.alpha():
                v = int(0.3 * c.red() + 0.59 * c.green() + 0.11 * c.blue())
                g.setPixelColor(x, y, QtGui.QColor(v // 2 + 40, v // 2 + 40, v // 2 + 40, c.alpha()))
    dp = QtGui.QPixmap.fromImage(g); dp.setDevicePixelRatio(2.0)
    ic.addPixmap(dp, QtGui.QIcon.Disabled)
    return ic


# ---------------------------------------------------------------------- drawings (20 x 20)
def _new_scene(p):
    p.setPen(_pen((210, 210, 210))); p.setBrush(QtGui.QColor(235, 235, 235))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(5, 3), QtCore.QPointF(12, 3), QtCore.QPointF(15, 6),
                                   QtCore.QPointF(15, 17), QtCore.QPointF(5, 17)]))
    p.setPen(_pen((120, 120, 120), 1)); p.drawLine(QtCore.QPointF(12, 3), QtCore.QPointF(12, 6)); p.drawLine(QtCore.QPointF(12, 6), QtCore.QPointF(15, 6))


def _open(p):
    p.setPen(_pen((150, 110, 40))); p.setBrush(QtGui.QColor(225, 180, 80))
    p.drawRect(QtCore.QRectF(3, 6, 14, 10))
    p.setBrush(QtGui.QColor(245, 205, 110))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(5, 9), QtCore.QPointF(18, 9), QtCore.QPointF(16, 16), QtCore.QPointF(3, 16)]))


def _save(p):
    p.setPen(_pen((40, 70, 120))); p.setBrush(QtGui.QColor(70, 120, 190))
    p.drawRoundedRect(QtCore.QRectF(3.5, 3.5, 13, 13), 1.5, 1.5)
    p.setBrush(QtGui.QColor(230, 230, 230)); p.setPen(QtCore.Qt.NoPen)
    p.drawRect(QtCore.QRectF(6, 4, 8, 5))
    p.setBrush(QtGui.QColor(40, 70, 120)); p.drawRect(QtCore.QRectF(7, 11, 6, 5))


def _arrow(p, back):
    p.setPen(_pen(_fg(), 1.8)); p.setBrush(QtCore.Qt.NoBrush)
    path = QtGui.QPainterPath()
    if back:
        path.moveTo(15, 15); path.cubicTo(16, 8, 11, 6, 5, 8)
        p.drawPath(path)
        p.setBrush(QtGui.QColor(*_fg()))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(3, 8), QtCore.QPointF(8, 4.5), QtCore.QPointF(8, 11)]))
    else:
        path.moveTo(5, 15); path.cubicTo(4, 8, 9, 6, 15, 8)
        p.drawPath(path)
        p.setBrush(QtGui.QColor(*_fg()))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(17, 8), QtCore.QPointF(12, 4.5), QtCore.QPointF(12, 11)]))


def _hierarchy(p):
    p.setPen(_pen(_fg(), 1.2))
    p.drawLine(QtCore.QPointF(10, 6), QtCore.QPointF(10, 10)); p.drawLine(QtCore.QPointF(5, 10), QtCore.QPointF(15, 10))
    p.drawLine(QtCore.QPointF(5, 10), QtCore.QPointF(5, 13)); p.drawLine(QtCore.QPointF(15, 10), QtCore.QPointF(15, 13))
    p.setBrush(QtGui.QColor(120, 190, 240))
    for x, y in ((10, 4.5), (5, 15), (15, 15)):
        p.drawRect(QtCore.QRectF(x - 2.5, y - 2.5, 5, 5))


def _object(p):
    p.setPen(_pen((40, 60, 90), 1))
    top = QtGui.QPolygonF([QtCore.QPointF(10, 3), QtCore.QPointF(17, 6.5), QtCore.QPointF(10, 10), QtCore.QPointF(3, 6.5)])
    left = QtGui.QPolygonF([QtCore.QPointF(3, 6.5), QtCore.QPointF(10, 10), QtCore.QPointF(10, 17.5), QtCore.QPointF(3, 14)])
    right = QtGui.QPolygonF([QtCore.QPointF(17, 6.5), QtCore.QPointF(10, 10), QtCore.QPointF(10, 17.5), QtCore.QPointF(17, 14)])
    p.setBrush(QtGui.QColor(150, 200, 245)); p.drawPolygon(top)
    p.setBrush(QtGui.QColor(80, 140, 210)); p.drawPolygon(left)
    p.setBrush(QtGui.QColor(55, 105, 175)); p.drawPolygon(right)


def _component(p):
    p.setPen(_pen(_fg(), 1)); p.setBrush(QtCore.Qt.NoBrush)
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(10, 3), QtCore.QPointF(17, 6.5), QtCore.QPointF(17, 14),
                                   QtCore.QPointF(10, 17.5), QtCore.QPointF(3, 14), QtCore.QPointF(3, 6.5)]))
    p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(220, 60, 220))
    for x, y in ((10, 3), (17, 6.5), (17, 14), (10, 17.5), (3, 14), (3, 6.5), (10, 10)):
        p.drawEllipse(QtCore.QPointF(x, y), 1.8, 1.8)


def _mask_menu(p):
    p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(*_fg()))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(5, 8), QtCore.QPointF(15, 8), QtCore.QPointF(10, 14)]))


def _handles(p):
    p.setPen(_pen((240, 215, 90), 1.4)); p.setBrush(QtCore.Qt.NoBrush)
    p.drawEllipse(QtCore.QPointF(10, 10), 5.5, 5.5)
    p.drawLine(QtCore.QPointF(10, 2), QtCore.QPointF(10, 18)); p.drawLine(QtCore.QPointF(2, 10), QtCore.QPointF(18, 10))


def _joints(p):
    p.setPen(_pen(_fg(), 1.2)); p.setBrush(QtGui.QColor(90, 160, 230))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(6.5, 7), QtCore.QPointF(14, 12.5), QtCore.QPointF(5, 9.5)]))
    p.setBrush(QtCore.Qt.NoBrush)
    p.drawEllipse(QtCore.QPointF(6, 7), 3, 3)
    p.drawEllipse(QtCore.QPointF(14.5, 14), 2.6, 2.6)


def _curves(p):
    p.setPen(_pen((120, 220, 255), 1.8)); p.setBrush(QtCore.Qt.NoBrush)
    path = QtGui.QPainterPath(); path.moveTo(3, 15); path.cubicTo(6, 2, 12, 18, 17, 5)
    p.drawPath(path)


def _surfaces(p):
    g = QtGui.QRadialGradient(QtCore.QPointF(8, 7), 9)
    g.setColorAt(0, QtGui.QColor(170, 220, 160)); g.setColorAt(1, QtGui.QColor(50, 120, 60))
    p.setPen(_pen((30, 70, 35), 1)); p.setBrush(g)
    p.drawEllipse(QtCore.QPointF(10, 10), 7, 7)


def _deformations(p):
    p.setPen(_pen((210, 130, 230), 1.1)); p.setBrush(QtCore.Qt.NoBrush)
    for i in range(3):
        x = 4 + i * 6
        p.drawLine(QtCore.QPointF(x, 3 + i), QtCore.QPointF(x + 1, 17 - i))
        y = 4 + i * 6
        p.drawLine(QtCore.QPointF(3, y), QtCore.QPointF(17, y + 1))


def _dynamics(p):
    p.setPen(QtCore.Qt.NoPen)
    for (x, y, r) in ((5, 14, 2.2), (9, 9, 1.8), (13, 13, 2.0), (15, 6, 1.6), (7, 4.5, 1.4)):
        p.setBrush(QtGui.QColor(250, 150, 70)); p.drawEllipse(QtCore.QPointF(x, y), r, r)


def _rendering(p):
    p.setPen(_pen((240, 220, 120), 1.1)); p.setBrush(QtGui.QColor(250, 235, 140))
    p.drawEllipse(QtCore.QPointF(10, 8), 5, 5)
    p.setBrush(QtGui.QColor(160, 160, 160)); p.setPen(_pen((120, 120, 120), 1))
    p.drawRect(QtCore.QRectF(7.5, 13, 5, 4))


def _misc(p):
    p.setPen(_pen((230, 90, 90), 1.4))
    p.drawLine(QtCore.QPointF(10, 3), QtCore.QPointF(10, 17)); p.drawLine(QtCore.QPointF(3, 10), QtCore.QPointF(17, 10))
    p.drawLine(QtCore.QPointF(5, 5), QtCore.QPointF(15, 15)); p.drawLine(QtCore.QPointF(15, 5), QtCore.QPointF(5, 15))


def _sets(p):
    p.setPen(_pen((60, 45, 25), 1)); p.setBrush(QtGui.QColor(185, 140, 80))
    p.drawRect(QtCore.QRectF(3, 10, 6, 7)); p.drawRect(QtCore.QRectF(11, 6, 6, 11))
    p.setBrush(QtGui.QColor(110, 170, 90)); p.drawEllipse(QtCore.QPointF(6, 6.5), 3.2, 3.2)


def _lock(p):
    p.setPen(_pen(_fg(), 1.4)); p.setBrush(QtCore.Qt.NoBrush)
    p.drawArc(QtCore.QRectF(6, 3, 8, 9), 0, 180 * 16)
    p.setBrush(QtGui.QColor(215, 175, 70)); p.setPen(_pen((120, 90, 30), 1))
    p.drawRoundedRect(QtCore.QRectF(4.5, 8.5, 11, 8.5), 1.5, 1.5)


def _attr_editor(p):
    p.setPen(_pen((200, 200, 200), 1)); p.setBrush(QtGui.QColor(70, 70, 70))
    p.drawRect(QtCore.QRectF(3.5, 3.5, 13, 13))
    p.setPen(_pen((130, 200, 255), 1.4))
    for y in (7, 10, 13):
        p.drawLine(QtCore.QPointF(6, y), QtCore.QPointF(14, y))


def _channel_box(p):
    p.setPen(_pen((200, 200, 200), 1)); p.setBrush(QtGui.QColor(70, 70, 70))
    p.drawRect(QtCore.QRectF(3.5, 3.5, 13, 13))
    p.setPen(_pen((200, 200, 200), 1)); p.drawLine(QtCore.QPointF(10, 4), QtCore.QPointF(10, 16))
    p.setPen(_pen((240, 120, 120), 1.4))
    for y in (7, 10, 13):
        p.drawLine(QtCore.QPointF(11.5, y), QtCore.QPointF(15, y))


def _tool_settings(p):
    p.setPen(_pen((200, 200, 200), 1)); p.setBrush(QtGui.QColor(70, 70, 70))
    p.drawRect(QtCore.QRectF(3.5, 3.5, 13, 13))
    p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(230, 200, 90))
    for y, x in ((7, 12), (10, 8), (13, 13)):
        p.drawEllipse(QtCore.QPointF(x, y), 1.8, 1.8)


def _outliner(p):
    p.setPen(_pen((200, 200, 200), 1)); p.setBrush(QtGui.QColor(70, 70, 70))
    p.drawRect(QtCore.QRectF(3.5, 3.5, 13, 13))
    p.setPen(QtCore.Qt.NoPen)
    for y, x, c in ((6.5, 6, (120, 190, 240)), (10, 8.5, (120, 220, 150)), (13.5, 8.5, (120, 220, 150))):
        p.setBrush(QtGui.QColor(*c)); p.drawRect(QtCore.QRectF(x - 1.5, y - 1.2, 3, 2.4))
        p.setBrush(QtGui.QColor(190, 190, 190)); p.drawRect(QtCore.QRectF(x + 2.5, y - 0.6, 15 - x - 2.5, 1.2))


def _prefs(p):
    """A gear."""
    import math
    p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(205, 205, 205))
    path = QtGui.QPainterPath()
    n = 8
    for i in range(n * 4):
        r = 8.0 if i % 4 in (1, 2) else 5.8
        a = math.pi * 2 * i / (n * 4)
        pt = QtCore.QPointF(10 + r * math.cos(a), 10 + r * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    path.addEllipse(QtCore.QPointF(10, 10), 2.6, 2.6)
    path.setFillRule(QtCore.Qt.OddEvenFill)
    p.drawPath(path)


def _geo_anim(p):
    """A figure with one part lit: posing by the skin."""
    p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(175, 175, 175))
    p.drawEllipse(QtCore.QPointF(8, 4.5), 2.6, 2.6)
    p.drawRoundedRect(QtCore.QRectF(5.5, 8, 5, 6), 1.5, 1.5)
    p.drawRoundedRect(QtCore.QRectF(5.5, 14, 2, 5), 0.8, 0.8); p.drawRoundedRect(QtCore.QRectF(8.5, 14, 2, 5), 0.8, 0.8)
    p.setPen(QtGui.QPen(QtGui.QColor(90, 190, 255), 2.6, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
    p.drawLine(QtCore.QPointF(11.5, 9.5), QtCore.QPointF(17, 5.5))


DRAW = {
    "prefs": _prefs, "geo_anim": _geo_anim,
    "new": _new_scene, "open": _open, "save": _save, "undo": lambda p: _arrow(p, True), "redo": lambda p: _arrow(p, False),
    "hierarchy": _hierarchy, "object": _object, "component": _component, "mask_menu": _mask_menu,
    "handles": _handles, "joints": _joints, "curves": _curves, "surfaces": _surfaces, "deformations": _deformations,
    "dynamics": _dynamics, "rendering": _rendering, "misc": _misc, "sets": _sets, "lock": _lock,
    "attr_editor": _attr_editor, "channel_box": _channel_box, "tool_settings": _tool_settings, "outliner": _outliner,
}
