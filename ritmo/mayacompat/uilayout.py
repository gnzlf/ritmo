"""maya.cmds layouts and controls as Qt widgets: columnLayout, rowLayout, frameLayout, formLayout..., text,
button, checkBox, optionMenu, intField, floatField, textField, *SliderGrp, *FieldGrp, separator."""
from . import ui as U
from .ui import _flag, _has, _safe, _call

_STACK = []                 # current parent layouts, innermost last (names)
_WINDOW = [None]


def _new_name(args, kind):
    if args:
        return str(args[0]).split("|")[-1]
    i = 1
    while "%s%d" % (kind, i) in U._UI:
        i += 1
    return "%s%d" % (kind, i)


def _lay(w):
    from PySide6 import QtWidgets
    lay = w.layout()
    if lay is None:
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(3)
        lay.setAlignment(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.AlignTop)
    return lay


def window_opened(name):
    """cmds.window made a window: it is the parent of what comes next."""
    _WINDOW[0] = name
    _STACK[:] = [name]


def set_parent(name=None, up=False):
    if up or name in ("..", None):
        if len(_STACK) > 1:
            _STACK.pop()
    elif name == "|":
        del _STACK[1:]
    else:
        nm = str(name).split("|")[-1]
        if nm in _STACK:
            del _STACK[_STACK.index(nm) + 1:]
        else:
            _STACK.append(nm)
    return _STACK[-1] if _STACK else None


def _parent_widget(kw):
    p = _flag(kw, "parent", "p")
    nm = str(p).split("|")[-1] if p else (_STACK[-1] if _STACK else None)
    return U.widget(nm) if nm else None


def _put(w, kw, name, kind):
    from PySide6 import QtWidgets
    par = _parent_widget(kw)
    if isinstance(par, QtWidgets.QTabWidget):          # tabLayout: each child layout is a tab
        par.addTab(w, name)
    elif par is not None:
        _lay(par).addWidget(w)
    h = _flag(kw, "height", "h")
    if h:
        w.setMinimumHeight(int(h))
    wd = _flag(kw, "width", "w")
    if wd and not isinstance(w, QtWidgets.QGroupBox):
        w.setMinimumWidth(int(wd))
    bg = _flag(kw, "backgroundColor", "bgc")
    if bg:
        c = "rgb(%d,%d,%d)" % tuple(int(max(0.0, min(1.0, float(x))) * 255) for x in bg)
        w.setStyleSheet("background-color: %s;" % c)
    if _has(kw, "enable", "en") or "enable" in kw or "en" in kw:
        w.setEnabled(bool(_flag(kw, "enable", "en", default=True)))
    if "visible" in kw or "vis" in kw:
        w.setVisible(bool(_flag(kw, "visible", "vis")))
    ann = _flag(kw, "annotation", "ann")
    if ann:
        w.setToolTip(str(ann))
    w.setObjectName(name)
    U.register(name, w, kind)
    return name


def _common(kw, name):
    """-exists / -edit of the flags every control has. Returns (handled, result)."""
    w = U.widget(name)
    if _has(kw, "exists", "ex"):
        return True, w is not None
    if w is None and (_has(kw, "query", "q") or _has(kw, "edit", "e")):
        raise RuntimeError("Object '%s' not found." % name)
    if _has(kw, "edit", "e"):
        if "enable" in kw or "en" in kw:
            w.setEnabled(bool(_flag(kw, "enable", "en")))
        if "visible" in kw or "vis" in kw or "manage" in kw or "m" in kw:
            w.setVisible(bool(_flag(kw, "visible", "vis", "manage", "m")))
        if "label" in kw or "l" in kw:
            t = str(_flag(kw, "label", "l"))
            (w.setText if hasattr(w, "setText") else w.setTitle if hasattr(w, "setTitle") else lambda s: None)(t)
        bg = _flag(kw, "backgroundColor", "bgc")
        if bg:
            w.setStyleSheet("background-color: rgb(%d,%d,%d);" % tuple(int(max(0.0, min(1.0, float(x))) * 255) for x in bg))
    return False, None


# ---------------------------------------------------------------------- layouts
def _layout(kind, args, kw, make):
    name = _new_name(args, kind)
    done, r = _common(kw, name)
    if done:
        return r
    if _has(kw, "query", "q") or _has(kw, "edit", "e"):
        return name
    w = make()
    _put(w, kw, name, kind)
    _STACK.append(name)
    return name


def columnLayout(*args, **kw):
    from PySide6 import QtWidgets
    def make():
        w = QtWidgets.QWidget()
        lay = _lay(w)
        lay.setSpacing(int(_flag(kw, "rowSpacing", "rs", default=3)))
        co = _flag(kw, "columnOffset", "co") or _flag(kw, "columnAttach", "cat")
        if co and len(co) == 2 and isinstance(co[1], (int, float)):
            lay.setContentsMargins(int(co[1]), 4, int(co[1]), 4)
        return w
    return _layout("columnLayout", args, kw, make)


def _hbox(kind):
    def fn(*args, **kw):
        from PySide6 import QtWidgets
        def make():
            w = QtWidgets.QWidget()
            lay = QtWidgets.QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            return w
        return _layout(kind, args, kw, make)
    fn.__name__ = kind
    return fn


rowLayout = _hbox("rowLayout")
rowColumnLayout = _hbox("rowColumnLayout")
flowLayout = _hbox("flowLayout")


def _vbox(kind):
    def fn(*args, **kw):
        from PySide6 import QtWidgets
        return _layout(kind, args, kw, QtWidgets.QWidget)
    fn.__name__ = kind
    return fn


formLayout = _vbox("formLayout")
paneLayout = _vbox("paneLayout")


def scrollLayout(*args, **kw):
    from PySide6 import QtWidgets
    name = _new_name(args, "scrollLayout")
    done, r = _common(kw, name)
    if done or _has(kw, "query", "q") or _has(kw, "edit", "e"):
        return r if done else name
    area = QtWidgets.QScrollArea()
    area.setWidgetResizable(True)
    inner = QtWidgets.QWidget()
    area.setWidget(inner)
    _put(area, kw, name + "_area", "scrollArea")
    inner.setObjectName(name)
    U.register(name, inner, "scrollLayout")
    _STACK.append(name)
    return name


def frameLayout(*args, **kw):
    from PySide6 import QtWidgets
    def make():
        w = QtWidgets.QGroupBox(str(_flag(kw, "label", "l", default="")))
        lay = _lay(w)
        lay.setContentsMargins(int(_flag(kw, "marginWidth", "mw", default=4)), 8 + int(_flag(kw, "marginHeight", "mh", default=4)),
                               int(_flag(kw, "marginWidth", "mw", default=4)), int(_flag(kw, "marginHeight", "mh", default=4)))
        if _flag(kw, "collapsable", "cll", default=False):
            w.setCheckable(True)

            def fold(on):
                for c in w.findChildren(QtWidgets.QWidget, options=__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.FindDirectChildrenOnly):
                    c.setVisible(on)
            w._fold = fold
            w.toggled.connect(fold)
            if _flag(kw, "collapse", "cl", default=False):
                __import__("PySide6.QtCore", fromlist=["QTimer"]).QTimer.singleShot(0, lambda: w.setChecked(False))
        return w
    return _layout("frameLayout", args, kw, make)


# ---------------------------------------------------------------------- controls
def _cmd(kw, *names):
    return _flag(kw, *names)


def _simple(kind, args, kw, make, get=None, set_=None):
    name = _new_name(args, kind)
    done, r = _common(kw, name)
    if done:
        return r
    w = U.widget(name)
    if _has(kw, "query", "q"):
        if get is not None:
            return get(w)
        if hasattr(w, "text"):
            return w.text()
        return None
    if _has(kw, "edit", "e"):
        if set_ is not None:
            set_(w)
        return name
    return _put(make(name), kw, name, kind)


def text(*args, **kw):
    from PySide6 import QtCore, QtWidgets
    def make(_n):
        w = QtWidgets.QLabel(str(_flag(kw, "label", "l", default="")))
        if "bold" in str(_flag(kw, "font", "fn", default="")).lower():
            w.setStyleSheet("font-weight: bold;")
        w.setAlignment({"center": QtCore.Qt.AlignCenter, "right": QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter}.get(
            _flag(kw, "align", "al"), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft))
        return w
    return _simple("text", args, kw, make)


def separator(*args, **kw):
    from PySide6 import QtWidgets
    def make(_n):
        w = QtWidgets.QFrame()
        w.setFrameShape(QtWidgets.QFrame.VLine if _flag(kw, "horizontal", "hr", default=True) is False else QtWidgets.QFrame.HLine)
        return w
    return _simple("separator", args, {k: v for k, v in kw.items() if k not in ("height", "h", "style", "st")}, make)


def button(*args, **kw):
    from PySide6 import QtWidgets
    def make(_n):
        b = QtWidgets.QPushButton(str(_flag(kw, "label", "l", default=_n)))
        b.clicked.connect(lambda _c=False: _safe(_call, b._cmd, (False,)) if b._cmd else None)
        b._cmd = _cmd(kw, "command", "c")
        return b

    def set_(b):
        c = _cmd(kw, "command", "c")
        if c is not None:
            b._cmd = c
    return _simple("button", args, kw, make, set_=set_)


def checkBox(*args, **kw):
    from PySide6 import QtWidgets
    def make(_n):
        w = QtWidgets.QCheckBox(str(_flag(kw, "label", "l", default=_n)))
        w.setChecked(bool(_flag(kw, "value", "v", default=False)))
        cc = _cmd(kw, "changeCommand", "cc"); on = _cmd(kw, "onCommand", "onc"); off = _cmd(kw, "offCommand", "ofc")

        def ch(v):
            for c in (cc, on if v else off):
                if c:
                    _safe(_call, c, (bool(v),))
        w.toggled.connect(ch)
        return w

    def set_(w):
        if "value" in kw or "v" in kw:
            w.blockSignals(True); w.setChecked(bool(_flag(kw, "value", "v"))); w.blockSignals(False)
    return _simple("checkBox", args, kw, make, get=lambda w: w.isChecked(), set_=set_)


def optionMenu(*args, **kw):
    from PySide6 import QtWidgets
    def make(_n):
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lab = _flag(kw, "label", "l")
        if lab:
            lay.addWidget(QtWidgets.QLabel(str(lab)))
        cb = QtWidgets.QComboBox()
        lay.addWidget(cb, 1)
        box.combo = cb
        cc = _cmd(kw, "changeCommand", "cc")
        if cc:
            cb.activated.connect(lambda i: _safe(_call, cc, (cb.itemText(i),)))
        _OPTION[0] = box
        return box

    def get(w):
        if _has(kw, "select", "sl"):
            return w.combo.currentIndex() + 1
        if _has(kw, "numberOfItems", "ni"):
            return w.combo.count()
        if _has(kw, "itemListLong", "ill", "itemListShort", "ils"):
            return [w.combo.itemText(i) for i in range(w.combo.count())]
        return w.combo.currentText()

    def set_(w):
        if "value" in kw or "v" in kw:
            w.combo.setCurrentText(str(_flag(kw, "value", "v")))
        if "select" in kw or "sl" in kw:
            w.combo.setCurrentIndex(int(_flag(kw, "select", "sl")) - 1)
    return _simple("optionMenu", args, kw, make, get, set_)


_OPTION = [None]


def option_item(args, kw):
    """menuItem inside an optionMenu: an entry of the box. Returns its name, or None when there is no box."""
    w = U.widget(str(_flag(kw, "parent", "p")).split("|")[-1]) if _flag(kw, "parent", "p") else _OPTION[0]
    if w is None or not hasattr(w, "combo") or not U._alive(w) or _has(kw, "query", "q") or _has(kw, "edit", "e"):
        return None
    w.combo.addItem(str(_flag(kw, "label", "l", default=args[0] if args else "")))
    return args[0] if args else "optionItem%d" % w.combo.count()


def _field(kind, as_int=False, textual=False, slider=False, group=False):
    """One numeric / text field, alone or in a *Grp with its label (and slider)."""
    def fn(*args, **kw):
        from PySide6 import QtCore, QtWidgets
        val_flags = ("value1", "v1", "value", "v") if group else ("value", "v")
        if textual:
            val_flags = ("text", "tx")
        step = 1.0 if as_int else 0.001

        def make(_n):
            box = QtWidgets.QWidget()
            lay = QtWidgets.QHBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lab = _flag(kw, "label", "l")
            if lab is not None and (group or slider):
                q = QtWidgets.QLabel(str(lab)); q.setMinimumWidth(90)
                lay.addWidget(q)
            cc = _cmd(kw, "changeCommand", "cc", "enterCommand", "ec")
            dc = _cmd(kw, "dragCommand", "dc")
            if textual:
                e = QtWidgets.QLineEdit(str(_flag(kw, "text", "tx", default="")))
                if cc:
                    e.editingFinished.connect(lambda: _safe(_call, cc, (e.text(),)))
            else:
                e = (QtWidgets.QSpinBox if as_int else QtWidgets.QDoubleSpinBox)()
                lo = _flag(kw, "fieldMinValue", "fmn", "minValue", "min", "mnv", default=-1e6)
                hi = _flag(kw, "fieldMaxValue", "fmx", "maxValue", "max", "mxv", default=1e6)
                e.setRange(int(lo) if as_int else float(lo), int(hi) if as_int else float(hi))
                if not as_int:
                    e.setDecimals(int(_flag(kw, "precision", "pre", default=3)))
                v = _flag(kw, *val_flags, default=0)
                e.setValue(int(v) if as_int else float(v))
                e.setKeyboardTracking(False)
                if cc:
                    e.valueChanged.connect(lambda x: None if getattr(e, "_drag", False) else _safe(_call, cc, (x,)))
            lay.addWidget(e, 1)
            box.edit = e
            if slider:
                lo = float(_flag(kw, "minValue", "min", "mnv", default=0.0)); hi = float(_flag(kw, "maxValue", "max", "mxv", default=100.0 if as_int else 1.0))
                s = QtWidgets.QSlider(QtCore.Qt.Horizontal)
                s.setRange(0, max(1, int(round((hi - lo) / step))) if as_int else 1000)
                n = s.maximum()
                to = lambda i: (int(round(lo + (hi - lo) * i / n)) if as_int else lo + (hi - lo) * i / n)
                back = lambda x: int(round((float(x) - lo) / ((hi - lo) or 1.0) * n))
                s.setValue(back(e.value()))

                def moved(i):
                    e._drag = True
                    e.setValue(to(i))
                    e._drag = False
                    if dc:
                        _safe(_call, dc, (e.value(),))
                s.sliderMoved.connect(moved)
                s.sliderReleased.connect(lambda: _safe(_call, cc, (e.value(),)) if cc else None)
                e.valueChanged.connect(lambda x: (s.blockSignals(True), s.setValue(back(x)), s.blockSignals(False)))
                lay.addWidget(s, 2)
                box.slider = s
                if not _flag(kw, "field", "f", default=slider and group):
                    e.setVisible(bool(_flag(kw, "field", "f", default=True)))
            return box

        def get(w):
            if textual:
                return w.edit.text()
            v = w.edit.value()
            return [v] if group and not slider and any(k in kw for k in ("value", "v")) else v

        def set_(w):
            for k in val_flags:
                if k in kw:
                    w.edit.blockSignals(True)
                    if textual:
                        w.edit.setText(str(kw[k]))
                    else:
                        x = kw[k][0] if isinstance(kw[k], (list, tuple)) else kw[k]
                        w.edit.setValue(int(x) if as_int else float(x))
                        if hasattr(w, "slider"):
                            w.slider.blockSignals(True)
                            lo, hi = w.edit.minimum(), w.edit.maximum()
                            w.slider.setValue(int(round((w.edit.value() - lo) / ((hi - lo) or 1.0) * w.slider.maximum())))
                            w.slider.blockSignals(False)
                    w.edit.blockSignals(False)
        return _simple(kind, args, kw, make, get, set_)
    fn.__name__ = kind
    return fn


floatField = _field("floatField")
intField = _field("intField", as_int=True)
textField = _field("textField", textual=True)
floatFieldGrp = _field("floatFieldGrp", group=True)
intFieldGrp = _field("intFieldGrp", as_int=True, group=True)
textFieldGrp = _field("textFieldGrp", textual=True, group=True)
floatSlider = _field("floatSlider", slider=True)
intSlider = _field("intSlider", as_int=True, slider=True)
floatSliderGrp = _field("floatSliderGrp", slider=True, group=True)
intSliderGrp = _field("intSliderGrp", as_int=True, slider=True, group=True)


def tabLayout(*args, **kw):
    """tabLayout: the layouts made in it are its tabs (-tabLabel ((child, label), ...), -selectTabIndex)."""
    from PySide6 import QtWidgets
    name = _new_name(args, "tabLayout")
    w = U.widget(name)
    if w is not None and (_has(kw, "edit", "e") or _has(kw, "query", "q")):
        if _has(kw, "query", "q"):
            if _has(kw, "selectTabIndex", "sti"):
                return w.currentIndex() + 1
            if _has(kw, "selectTab", "st"):
                return w.currentWidget().objectName() if w.currentWidget() else None
            if _has(kw, "childArray", "ca"):
                return [w.widget(i).objectName() for i in range(w.count())]
            if _has(kw, "numberOfChildren", "nch"):
                return w.count()
            return None
        for child, label in (_flag(kw, "tabLabel", "tl") or ()):
            for i in range(w.count()):
                if w.widget(i).objectName() == str(child).split("|")[-1]:
                    w.setTabText(i, str(label))
        if _has(kw, "selectTabIndex", "sti"):
            w.setCurrentIndex(int(_flag(kw, "selectTabIndex", "sti")) - 1)
        if _has(kw, "selectTab", "st"):
            for i in range(w.count()):
                if w.widget(i).objectName() == str(_flag(kw, "selectTab", "st")).split("|")[-1]:
                    w.setCurrentIndex(i)
        return name
    return _layout("tabLayout", args, kw, QtWidgets.QTabWidget)


def _icon_button(kind, args, kw):
    from PySide6 import QtCore, QtGui, QtWidgets

    def make(_n):
        b = QtWidgets.QToolButton()
        lab = _flag(kw, "label", "l")
        img = _flag(kw, "image", "i", "image1", "i1")
        if img:
            b.setIcon(QtGui.QIcon(str(img)))
        if lab:
            b.setText(str(lab))
        st = str(_flag(kw, "style", "st", default="iconOnly" if img else "textOnly"))
        b.setToolButtonStyle({"iconOnly": QtCore.Qt.ToolButtonIconOnly, "textOnly": QtCore.Qt.ToolButtonTextOnly,
                              "iconAndTextHorizontal": QtCore.Qt.ToolButtonTextBesideIcon,
                              "iconAndTextVertical": QtCore.Qt.ToolButtonTextUnderIcon}.get(st, QtCore.Qt.ToolButtonTextBesideIcon))
        b._cmd = _cmd(kw, "command", "c")
        b._dcc = _cmd(kw, "doubleClickCommand", "dcc")
        b.clicked.connect(lambda _c=False: _safe(_call, b._cmd, ()) if b._cmd else None)
        return b

    def set_(b):
        c = _cmd(kw, "command", "c")
        if c is not None:
            b._cmd = c
        if "label" in kw or "l" in kw:
            b.setText(str(_flag(kw, "label", "l")))
        img = _flag(kw, "image", "i", "image1", "i1")
        if img:
            from PySide6 import QtGui
            b.setIcon(QtGui.QIcon(str(img)))
    return _simple(kind, args, kw, make, get=lambda b: b.text(), set_=set_)


def iconTextButton(*args, **kw):
    return _icon_button("iconTextButton", args, kw)


def symbolButton(*args, **kw):
    return _icon_button("symbolButton", args, kw)


_RADIO = [None]


def radioCollection(*args, **kw):
    """radioCollection: the radioButtons made after it are exclusive (-query -select gives the chosen one)."""
    from PySide6 import QtWidgets
    name = _new_name(args, "radioCollection")
    g = U._UI.get(name, (None, None))[1]
    if _has(kw, "query", "q"):
        if g is None:
            return None
        b = g.checkedButton()
        return b.objectName() if b is not None else "NONE"
    if _has(kw, "edit", "e"):
        sel = _flag(kw, "select", "sl")
        if g is not None and sel:
            for b in g.buttons():
                if b.objectName() == str(sel).split("|")[-1]:
                    b.setChecked(True)
        return name
    g = QtWidgets.QButtonGroup(U.widget(_STACK[-1]) if _STACK else None)
    g.setExclusive(True)
    U.register(name, g, "radioCollection")
    _RADIO[0] = g
    return name


def radioButton(*args, **kw):
    from PySide6 import QtWidgets

    def make(_n):
        b = QtWidgets.QRadioButton(str(_flag(kw, "label", "l", default=_n)))
        col = _flag(kw, "collection", "cl")
        g = U._UI.get(str(col).split("|")[-1], (None, None))[1] if col else _RADIO[0]
        if g is not None:
            g.addButton(b)
        b.setChecked(bool(_flag(kw, "select", "sl", default=False)))
        cc = _cmd(kw, "changeCommand", "cc"); on = _cmd(kw, "onCommand", "onc"); off = _cmd(kw, "offCommand", "ofc")

        def ch(v):
            for c in (cc, on if v else off):
                if c:
                    _safe(_call, c, (bool(v),))
        b.toggled.connect(ch)
        return b

    def set_(b):
        if _has(kw, "select", "sl"):
            b.setChecked(True)
    return _simple("radioButton", args, kw, make, get=lambda b: b.isChecked(), set_=set_)


def iconTextCheckBox(*args, **kw):
    """A checkable button with a label / icon (-value, -onCommand, -offCommand, -changeCommand)."""
    from PySide6 import QtWidgets

    def make(_n):
        w = QtWidgets.QToolButton()
        w.setCheckable(True)
        w.setText(str(_flag(kw, "label", "l", default="") or ""))
        img = _flag(kw, "image", "i", "image1", "i1")
        if img:
            from PySide6 import QtGui
            w.setIcon(QtGui.QIcon(str(img)))
        w.setChecked(bool(_flag(kw, "value", "v", default=False)))
        cc = _cmd(kw, "changeCommand", "cc"); on = _cmd(kw, "onCommand", "onc"); off = _cmd(kw, "offCommand", "ofc")

        def ch(v):
            for c in (cc, on if v else off):
                if c:
                    _safe(_call, c, (bool(v),))
        w.toggled.connect(ch)
        return w

    def set_(w):
        if "value" in kw or "v" in kw:
            w.blockSignals(True); w.setChecked(bool(_flag(kw, "value", "v"))); w.blockSignals(False)
    return _simple("iconTextCheckBox", args, kw, make, get=lambda w: w.isChecked(), set_=set_)


def textScrollList(*args, **kw):
    """A list of strings (QListWidget): append / removeAll / removeItem / selectItem / deselectAll, the selection
    queried by item, index (1-based) or count, selectCommand / doubleClickCommand."""
    from PySide6 import QtWidgets

    def lst(w):
        return w

    def make(_n):
        w = QtWidgets.QListWidget()
        multi = bool(_flag(kw, "allowMultiSelection", "ams", default=False))
        w.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection if multi
                           else QtWidgets.QAbstractItemView.SingleSelection)
        rows = _flag(kw, "numberOfRows", "nr")
        if rows and not _flag(kw, "height", "h"):
            w.setMinimumHeight(int(rows) * 16)
        w._cmds = {}
        w.itemSelectionChanged.connect(lambda: w._cmds.get("sc") and _safe(_call, w._cmds["sc"], ()))
        w.itemDoubleClicked.connect(lambda _i: w._cmds.get("dcc") and _safe(_call, w._cmds["dcc"], ()))
        edit(w)
        return w

    def edit(w):
        if _has(kw, "removeAll", "ra"):
            w.clear()
        for it in _items(_flag(kw, "removeItem", "ri")):
            for x in w.findItems(str(it), QtCore_match()):
                w.takeItem(w.row(x))
        rip = _flag(kw, "removeIndexedItem", "rii")
        for i in sorted(_items(rip), reverse=True):
            w.takeItem(int(i) - 1)
        for it in _items(_flag(kw, "append", "a")):
            w.addItem(str(it))
        if _has(kw, "deselectAll", "da"):
            w.clearSelection()
        for it in _items(_flag(kw, "selectItem", "si")):
            for x in w.findItems(str(it), QtCore_match()):
                x.setSelected(True)
        for i in _items(_flag(kw, "selectIndexedItem", "sii")):
            x = w.item(int(i) - 1)
            if x is not None:
                x.setSelected(True)
        sc = _flag(kw, "selectCommand", "sc")
        if sc is not None:
            w._cmds["sc"] = sc
        dcc = _flag(kw, "doubleClickCommand", "dcc")
        if dcc is not None:
            w._cmds["dcc"] = dcc

    def get(w):
        rows = sorted(w.row(x) for x in w.selectedItems())
        if _has(kw, "selectItem", "si"):
            return [w.item(r).text() for r in rows] or None
        if _has(kw, "selectIndexedItem", "sii"):
            return [r + 1 for r in rows] or None
        if _has(kw, "numberOfSelectedItems", "nsi"):
            return len(rows)
        if _has(kw, "allItems", "ai"):
            return [w.item(i).text() for i in range(w.count())] or None
        if _has(kw, "numberOfItems", "ni"):
            return w.count()
        return None
    return _simple("textScrollList", args, kw, make, get=get, set_=edit)


def _items(v):
    if v is None or v is False or v is True:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def QtCore_match():
    from PySide6 import QtCore
    return QtCore.Qt.MatchExactly


def control(name=None, **kw):
    """control -exists / -edit -enable -visible on any widget."""
    done, r = _common(kw, str(name).split("|")[-1])
    return r if done else name


def names():
    return ["columnLayout", "rowLayout", "rowColumnLayout", "flowLayout", "formLayout", "paneLayout", "scrollLayout",
            "frameLayout", "text", "separator", "button", "checkBox", "optionMenu", "intField", "floatField", "textField",
            "floatFieldGrp", "intFieldGrp", "textFieldGrp", "floatSlider", "intSlider", "floatSliderGrp", "intSliderGrp", "textScrollList", "iconTextCheckBox", "iconTextButton", "symbolButton", "tabLayout",
            "radioCollection", "radioButton", "control"]
