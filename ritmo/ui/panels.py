"""Timeline, channel box, outliner and graph editor widgets."""
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import speed
from . import theme as _theme   # Color Settings palette

KEY_RED = QtGui.QColor(225, 70, 70)
CURVE_COLORS = [QtGui.QColor(235, 80, 80), QtGui.QColor(90, 220, 90), QtGui.QColor(90, 140, 255),
                QtGui.QColor(240, 200, 80), QtGui.QColor(200, 120, 240), QtGui.QColor(80, 220, 220)]


def display_value(ch, v):
    return math.degrees(v) if ch.kind == "angle" else v


def internal_value(ch, v):
    return math.radians(v) if ch.kind == "angle" else v


# ============================================================================ timeline
from .timeline import Timeline  # noqa: E402,F401  (Maya time slider, its own module)


# ============================================================================ channel box
class ChannelBox(QtWidgets.QTableWidget):
    def __init__(self, app):
        super().__init__(0, 2)
        self.app = app
        self.setHorizontalHeaderLabels(["Channel", "Value"])
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.setEditTriggers(QtWidgets.QAbstractItemView.DoubleClicked | QtWidgets.QAbstractItemView.EditKeyPressed | QtWidgets.QAbstractItemView.AnyKeyPressed)
        self.rows = []
        self._updating = False
        self.itemChanged.connect(self._edited)
        self.drag = None
        self.slider_on = False           # middle-drag in a viewport changes the selected attributes (until W / E / R)
        self.itemSelectionChanged.connect(self._slider_arm)
        self.itemPressed.connect(self._slider_arm)
        self.viewport().installEventFilter(self)
        self.name_mode = str(QtCore.QSettings("toolanim", "toolanim").value("channelBox/names", "nice") or "nice")

    def contextMenuEvent(self, e):
        """Maya's Channel Box right-click menu (Key / Mute / Copy / Break Connections / Lock / Hide...)."""
        from . import channelbox_menu
        it = self.itemAt(e.pos())
        if it is not None and not self.item(it.row(), 0).isSelected():
            self.selectRow(it.row())
        channelbox_menu.build_menu(self).exec(e.globalPos())

    def _label(self, attr, nice):
        if self.name_mode == "long":
            return attr
        if self.name_mode == "short":
            from .channelbox_menu import short_name
            return short_name(attr)
        return nice

    # Maya's channel box colours: (background, text)
    # (Maya's table: Channel Box colors. Animation clip = Light Orange, used for toolanim's time warps)
    STATE_COLORS = {"locked": ((92, 104, 116), (200, 200, 200)), "blend": ((140, 190, 130), (20, 20, 20)),
                    "constraint": ((128, 186, 238), (20, 20, 20)), "connected": ((241, 241, 165), (20, 20, 20)),
                    "expression": ((204, 153, 255), (20, 20, 20)), "driven": ((80, 125, 215), (20, 20, 20)),
                    "nonkeyable": ((60, 60, 60), (170, 170, 170)), "muted": ((203, 143, 72), (20, 20, 20)),
                    "layer": ((92, 176, 92), (20, 20, 20)), "warp": ((240, 182, 112), (20, 20, 20))}
    STATE_TIPS = {"locked": "locked", "blend": "blended (pairBlend: keys + constraint, blendParent)",
                  "constraint": "driven by a constraint", "connected": "connected to another node",
                  "expression": "driven by an expression", "driven": "set driven key", "nonkeyable": "non-keyable",
                  "muted": "muted", "layer": "animated on another animation layer",
                  "warp": "keys played through a time warp"}

    def _channel_states(self, inst, ri):
        """{channel id: state} of what drives a channel besides its own keys: toolanim's constraints (blended when
        the channel is keyed too, as Maya's pairBlend), nodes connected by scripts / tools (graph edits),
        other animation layers, time warps. Built once per refresh."""
        from ..core.constraints import DRIVES
        s = self.app.scene
        g0 = inst.attr_edits.get("graph") or {}
        key = (inst._anim_sig(), len(g0.get("connect") or ()), len(g0.get("nodes") or ()),
               tuple((c.get("name"), c.get("type")) for c in getattr(s, "constraints", ()) or ()), inst.active,
               id(inst.warp), len(inst.layer_curves))
        memo = inst.__dict__.get("_cb_states")
        if memo is not None and memo[0] == key:
            return memo[1]
        out = {}
        for c in getattr(s, "constraints", ()) or ():
            if c.get("driven", [None])[0] != inst.namespace:
                continue
            node = c["driven"][1]
            for a in DRIVES.get(c.get("type"), ()):
                cid = "%s.%s" % (node, a)
                out[cid] = "blend" if inst.layer_curves[0].get(cid) is not None and inst.layer_curves[0][cid].keys \
                    else "constraint"
        g = inst.attr_edits.get("graph") or {}
        types = {n["name"]: n.get("type", "") for n in g.get("nodes") or ()}
        comp_attr = {"translate": "translate", "rotate": "rotate", "scale": "scale"}
        for con in g.get("connect") or ():
            src, dst, plug, comp = con[0], con[3], con[4], con[5]
            base = comp_attr.get(plug)
            attr = (base + "XYZ"[comp]) if base and 0 <= comp < 3 else plug
            cid = "%s.%s" % (dst, attr)
            if cid not in inst.rig.channels:
                continue
            t = types.get(src, "")
            if t.endswith("Constraint"):
                st = "blend" if inst.layer_curves[0].get(cid) is not None and inst.layer_curves[0][cid].keys else "constraint"
            elif t.startswith("animCurveU") or t == "blendWeighted":
                st = "driven"
            elif t == "expression":
                st = "expression"
            elif t == "pairBlend":
                st = "blend"
            else:
                st = "connected"
            out.setdefault(cid, st)
        if len(inst.layer_curves) > 1:
            for li, curves in enumerate(inst.layer_curves):
                if li == inst.active:
                    continue
                for cid, c in curves.items():
                    if c is not None and c.keys:
                        out.setdefault(cid, "layer")
        if inst.warp is not None:
            winst, whole, cids = inst.warp
            for cid, c in inst.curves.items():
                if c is not None and c.keys and (whole or cid in cids):
                    out.setdefault("~warp:" + cid, "warp")
        inst.__dict__["_cb_states"] = (key, out)
        return out

    @staticmethod
    def _node_rows(inst, name):
        """Maya channel box rows of a node from the rig export (every keyable attribute, locked and driven ones
        included, plus the non-keyable ones shown in the channel box). None: older export."""
        data = getattr(getattr(inst.rig, "prog", None), "data", None)
        if not data:
            return None
        idx = inst.rig.__dict__.get("_cb_rows")
        if idx is None:
            idx = {d["name"]: d["channelBox"] for d in data.get("nodes", ()) if d.get("channelBox")}
            inst.rig._cb_rows = idx
        return idx.get(name)

    def _live(self, ri, info):
        """Current value of an attribute that is not a channel (driven / locked): from the evaluated rig when the
        engine holds the plug, else the value it had in Maya. Display units."""
        attr, nice, state, locked, val, typ, src, plug, comp = info[:9]
        inst = self.app.scene.rigs[ri]
        prog = getattr(inst.rig, "prog", None)
        if prog is not None and plug:
            vs = prog.compiler.vslots.get((self._row_node, plug))
            if vs is not None:
                k = vs[0] + (comp if comp is not None and comp >= 0 else 0)
                if k < len(prog.V):
                    v = float(prog.V[k])
                    return math.degrees(v) if typ == "angle" else v
        return float(val)

    def refresh(self):
        self._updating = True
        sel = self.app.selection
        cids = []
        blend = self._blend = set()
        self._row_node = None
        if sel:
            ri, name = sel[-1]
            inst = self.app.scene.rigs[ri]
            node = inst.rig.nodes[name]
            self._row_node = name
            rows = self._node_rows(inst, name)
            shot_cb = ((getattr(inst, "driven", None) or {}).get(name) or {}).get("cb") or {}
            hidden = set(inst.attr_edits.get("hide", ())) if not getattr(self, "show_hidden", False) else set()
            if rows:
                for info in rows:
                    if "%s.%s" % (name, info[0]) in hidden:
                        continue
                    if info[0] in shot_cb:            # driven by a constraint / blendParent made in the Maya shot
                        info = list(info); info[2], info[6] = shot_cb[info[0]]
                    cid = "%s.%s" % (name, info[0])
                    if cid in inst.rig.channels and info[2] in ("free", "blend") and not info[3]:
                        cids.append((ri, cid, info[0]))           # blendParent channels are keyable, like Maya
                        if info[2] == "blend":
                            blend.add(cid)
                    else:
                        cids.append((ri, None, tuple(x if not isinstance(x, list) else tuple(x) for x in info)))
            else:
                ae_only = getattr(inst.rig, "ae_only", ())       # cameras: the rest is in the Attribute Editor
                for an in node.attrs:
                    cid = "%s.%s" % (name, an)
                    if cid in inst.rig.channels and cid not in hidden and (cid not in ae_only or inst.curves.get(cid)):
                        cids.append((ri, cid, an))
            if getattr(inst, "is_model_rig", False) or getattr(inst.rig, "is_model_rig", False) or \
                    (self.app.scene.model(name) is not None and inst is self.app.scene.model_rig()):
                cids += self._input_rows(ri, name)
        elif getattr(self.app.viewport, "set_sel", None) is not None and self.app.viewport.set_sel[0] < len(self.app.scene.sets):
            # a referenced / imported set, one of its groups or objects: Maya's transform channels
            si, path = self.app.viewport.set_sel[:2]
            cids = [(None, None, ("__set__", si, path, a)) for a in self.app.scene.SET_ATTRS]
        elif getattr(self.app, "model_comp", None) and getattr(self.app, "model_mode", "object") != "object":
            mr = self.app.scene.model_rig()        # component mode: Maya keeps showing the object's INPUTS
            if mr is not None:
                cids += self._input_rows(self.app.scene.rigs.index(mr), self.app.model_comp["name"])
        from .theme import KEYED_ON, KEYED, CHANGED
        if [r[:3] for r in self.rows] != [c[:3] for c in cids] or getattr(self, "_names_shown", None) != self.name_mode:
            self._names_shown = self.name_mode
            held = {self._attr_key(self.rows[r]) for r in {i.row() for i in self.selectedIndexes()} if r < len(self.rows)}
            self.setRowCount(len(cids))
            hdr = sel[-1][1] if sel else ""
            if not sel and cids and cids[0][2] and cids[0][2][0] == "__set__":
                st_ = self.app.scene.sets[cids[0][2][1]]
                hdr = (cids[0][2][2].rstrip("/").rsplit("/", 1)[-1] or st_.get("name", "")) if cids[0][2][2] else st_.get("name", "")
            self.setHorizontalHeaderLabels([hdr, ""])
            for i, (ri, cid, an) in enumerate(cids):
                if cid is None and an and an[0] in ("__header__", "__input__"):
                    self._input_items(i, an)
                    continue
                if cid is None and an and an[0] == "__set__":
                    nice = {"translate": "Translate ", "rotate": "Rotate ", "scale": "Scale "}
                    a = an[3]
                    lab = next((v + a[-1] for k, v in nice.items() if a.startswith(k)), "Visibility")
                    it = QtWidgets.QTableWidgetItem(self._label(a, lab))
                    it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                    it.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                    self.setItem(i, 0, it)
                    v = QtWidgets.QTableWidgetItem("")
                    self.setItem(i, 1, v)
                    continue
                if cid is None:
                    label = self._label(an[0], an[1])
                else:
                    label = self._label(cid.split(".", 1)[1], self.app.scene.rigs[ri].rig.channels[cid].nice)
                it = QtWidgets.QTableWidgetItem(label)
                it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)       # Maya: names right-aligned
                it.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                v = QtWidgets.QTableWidgetItem("")
                if cid is None:
                    st = "locked" if an[3] else an[2]
                    tip = self.STATE_TIPS.get(st, st)
                    if an[3] and an[2] not in ("free", "nonkeyable"):
                        tip += ", " + self.STATE_TIPS.get(an[2], an[2])
                    if an[6]:
                        tip += "  (%s)" % an[6]
                    it.setToolTip("%s: %s" % (an[0], tip)); v.setToolTip(it.toolTip())
                    v.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)     # not editable
                    if st == "nonkeyable":
                        it.setForeground(QtGui.QColor(160, 160, 160))
                self.setItem(i, 0, it)
                self.setItem(i, 1, v)
            self.rows = cids
            if held and cids:                        # the same attributes stay selected, not the same row numbers
                keep = QtCore.QItemSelection()
                for i, row in enumerate(cids):
                    if self._attr_key(row) in held:
                        keep.select(self.model().index(i, 0), self.model().index(i, 1))
                self.selectionModel().select(keep, QtCore.QItemSelectionModel.ClearAndSelect)
        s = self.app.scene
        states = {}
        for i, (ri, cid, an) in enumerate(self.rows):
            item = self.item(i, 1)
            if cid is None and an and an[0] == "__header__":
                continue
            if cid is None and an and an[0] == "__set__":
                if an[1] >= len(s.sets):
                    continue
                v = s.set_attr(an[1], an[2], an[3])
                txt = ("on" if v > 0.5 else "off") if an[3] == "visibility" else "%.3f" % v
                if item.text() != txt:
                    item.setText(txt)
                continue
            if cid is None and an and an[0] == "__input__":
                m = s.model(an[1])
                v = (m.get("params") or {}).get(an[2]) if m else None
                txt = "" if v is None else (str(int(v)) if an[4] == "int" else "%.3f" % v)
                if item.text() != txt:
                    item.setText(txt)
                continue
            if cid is None:                      # locked / driven / non-keyable: Maya's colours, not editable
                typ, enum = an[5], an[9] if len(an) > 9 else None
                v = self._live(ri, an)
                if typ == "enum" and enum:
                    k = int(round(v)); txt = enum[k] if 0 <= k < len(enum) else str(k)
                elif typ == "bool":
                    txt = "on" if v > 0.5 else "off"
                else:
                    txt = "%.3f" % v
                if item.text() != txt:
                    item.setText(txt)
                st = "locked" if an[3] else an[2]
                bg, fg = self.STATE_COLORS.get(st, ((43, 43, 43), (220, 220, 220)))
                item.setBackground(QtGui.QColor(*bg)); item.setForeground(QtGui.QColor(*fg))
                continue
            inst_ = s.rigs[ri]
            ch = inst_.rig.channels[cid]
            v = display_value(ch, s.current_value(ri, cid))
            if ch.kind == "enum" and ch.enum:
                txt = ch.enum[int(round(v))] if 0 <= int(round(v)) < len(ch.enum) else str(v)
            elif ch.kind == "bool":
                txt = "on" if v > 0.5 else "off"
            else:
                txt = "%.3f" % v
            if item.text() != txt:
                item.setText(txt)
            c = s.rigs[ri].curves.get(cid)
            fg = _theme.qcolor("cb_text")
            if ri not in states:
                states[ri] = self._channel_states(inst_, ri)
            drive = states[ri].get(cid)
            warped = c is not None and c.keys and "~warp:" + cid in states[ri]
            tip = ""
            if inst_.is_locked(cid):                     # locked here (Lock Selected) or a locked reference
                bg, fg = (QtGui.QColor(*x) for x in self.STATE_COLORS["locked"])
                tip = "locked"
            elif cid in inst_.muted:
                bg, fg = (QtGui.QColor(*x) for x in self.STATE_COLORS["muted"])
                tip = "muted"
            elif drive in ("constraint", "blend", "connected", "driven", "expression"):
                bg, fg = (QtGui.QColor(*x) for x in self.STATE_COLORS[drive])
                tip = self.STATE_TIPS[drive]
            elif warped:
                bg, fg = (QtGui.QColor(*x) for x in self.STATE_COLORS["warp"])
                tip = self.STATE_TIPS["warp"]
            elif (ri, cid) in s.pending:
                bg = QtGui.QColor(*CHANGED); fg = QtGui.QColor(20, 20, 20)
            elif c and c.key_at(s.frame):
                bg = QtGui.QColor(*KEYED_ON); fg = QtGui.QColor(20, 20, 20)
            elif c and c.keys:
                bg = QtGui.QColor(*KEYED); fg = QtGui.QColor(20, 20, 20)
            elif cid in getattr(self, "_blend", ()):
                bg = QtGui.QColor(*self.STATE_COLORS["blend"][0]); fg = QtGui.QColor(20, 20, 20)
                tip = self.STATE_TIPS["blend"]
            elif drive == "layer":
                bg, fg = (QtGui.QColor(*x) for x in self.STATE_COLORS["layer"])
                tip = self.STATE_TIPS["layer"]
            else:
                bg = _theme.qcolor("ui_field")           # Maya field grey (#2b2b2b), Color Settings
            if item.toolTip() != tip:
                item.setToolTip(tip)
            if cid in inst_.attr_edits.get("nonkeyable", ()) and not inst_.is_locked(cid):
                fg = QtGui.QColor(160, 160, 160)
            item.setBackground(bg)
            item.setForeground(fg)
            name_it = self.item(i, 0)
            if name_it is not None:
                name_it.setForeground(QtGui.QColor(150, 150, 150) if cid in inst_.attr_edits.get("nonkeyable", ())
                                      else _theme.qcolor("cb_text"))
        self._updating = False

    # ---- INPUTS (Maya: the construction history of a polygon primitive, polyCube1 width / subdivisions...)
    def _input_rows(self, ri, name):
        s = self.app.scene
        m = s.model(name)
        hist = s.model_history_name(name) if m is not None else None
        if not hist:
            return []
        rows = [(ri, None, ("__header__", "INPUTS")), (ri, None, ("__header__", hist))]
        for attr, key, dv in s.model_inputs(name)[1]:
            rows.append((ri, None, ("__input__", name, key, attr, "int" if isinstance(dv, int) else "float")))
        return rows

    def _input_items(self, i, an):
        if an[0] == "__header__":
            it = QtWidgets.QTableWidgetItem(an[1])
            f = it.font(); f.setBold(an[1] == "INPUTS"); it.setFont(f)
            it.setFlags(QtCore.Qt.ItemIsEnabled)
            it.setForeground(QtGui.QColor(200, 200, 200))
            self.setItem(i, 0, it)
            v = QtWidgets.QTableWidgetItem(""); v.setFlags(QtCore.Qt.ItemIsEnabled)
            self.setItem(i, 1, v)
            return
        import re
        nice = re.sub(r"(?<!^)(?=[A-Z])", " ", an[3]).title()
        it = QtWidgets.QTableWidgetItem(self._label(an[3], nice))
        it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        it.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
        self.setItem(i, 0, it)
        v = QtWidgets.QTableWidgetItem("")
        v.setBackground(_theme.qcolor("ui_field"))
        self.setItem(i, 1, v)

    def _input_edited(self, an, txt):
        try:
            val = float(txt.strip())
        except ValueError:
            self.refresh()
            return
        if self.app.scene.set_model_param(an[1], an[2], int(round(val)) if an[4] == "int" else val):
            vp = self.app.viewport
            for v in getattr(self.app, "all_viewports", None) or [vp]:
                v.update()
            if self.app.model_comp:                   # components no longer match the new topology
                self.app.model_comp["items"] = set()
        self.refresh()

    def selected_cids(self):
        rows = sorted({i.row() for i in self.selectedIndexes()})
        return [(self.rows[r][0], self.rows[r][1]) for r in rows if r < len(self.rows) and self.rows[r][1] is not None]

    def _edited(self, item):
        if self._updating or item.column() != 1:
            return
        ri, cid, an = self.rows[item.row()]
        if cid is None and an and an[0] == "__input__":
            self._input_edited(an, item.text())
            return
        if cid is None and an and an[0] == "__set__":
            txt = item.text().strip().lower()
            try:
                val = (1.0 if txt in ("1", "on", "true", "yes") else 0.0) if an[3] == "visibility" else float(txt)
            except ValueError:
                self.refresh()
                return
            self.app.scene.set_set_attr(an[1], an[2], an[3], val)
            for v in getattr(self.app, "all_viewports", None) or [self.app.viewport]:
                v._pal_layout = None
                v.update()
            self.refresh()
            return
        if cid is None:                          # locked / driven attributes are not edited (Maya)
            self.refresh()
            return
        if self.app.scene.rigs[ri].is_locked(cid):     # Maya: a locked attribute is not edited
            self.refresh()
            return
        ch = self.app.scene.rigs[ri].rig.channels[cid]
        txt = item.text().strip()
        try:
            if ch.kind == "bool":
                v = 1.0 if txt.lower() in ("1", "on", "true", "yes") else 0.0
            elif ch.kind == "enum" and ch.enum and txt in ch.enum:
                v = float(ch.enum.index(txt))
            else:
                v = internal_value(ch, float(txt))
        except ValueError:
            self.refresh()
            return
        targets = self.targets() or [(ri, cid)]
        if (ri, cid) not in targets:
            targets = [(ri, cid)]
        self.app.scene.checkpoint()
        for tri, tcid in targets:
            self.app.scene.set_value(tri, tcid, v, autokey=self.app.autokey)
        self.app.pose_changed(True)

    # ---- virtual slider (Maya): select channel names, then middle-drag here or anywhere in a viewport
    def _slider_arm(self, *_):
        if not self._updating:
            self.slider_on = bool(self.selectedIndexes())

    def _attr_key(self, row):
        """What a row is, whatever the node: channels stay selected when another object is selected (Maya)."""
        _ri, cid, an = row[:3]
        if cid is not None:
            return cid.split(".", 1)[1]
        return an[:1] + an[2:3] if an and an[0] == "__input__" else an[0] if an else None

    def targets(self):
        """[(rig, channel)] of the selected attributes on every selected object that has them (Maya)."""
        s = self.app.scene
        out = list(self.selected_cids())
        attrs = list(dict.fromkeys(cid.split(".", 1)[1] for _ri, cid in out))
        for ri, name in self.app.selection:
            for an in attrs:
                c = (ri, "%s.%s" % (name, an))
                if c[1] in s.rigs[ri].rig.channels and c not in out:
                    out.append(c)
        return [c for c in out if not s.rigs[c[0]].is_locked(c[1])]

    def slider_begin(self, x):
        """Start dragging the selected attributes; False when there is none to change."""
        s = self.app.scene
        inputs = [self.rows[r][2] for r in sorted({i.row() for i in self.selectedIndexes()}) if r < len(self.rows)
                  and self.rows[r][1] is None and self.rows[r][2] and self.rows[r][2][0] == "__input__"]
        vals = {}
        for ri, cid in self.targets():
            ch = s.rigs[ri].rig.channels[cid]
            k = math.radians(0.5) if ch.kind == "angle" else 0.05 if ch.kind in ("bool", "enum") else 0.02
            vals[("ch", ri, cid)] = [float(s.current_value(ri, cid)), k]
        for an in inputs:                                  # INPUTS: the primitive's width, subdivisions...
            v = (s.model(an[1]).get("params") or {}).get(an[2])
            if v is not None:
                vals[("in", an)] = [float(v), 0.05 if an[4] == "int" else 0.02]
        if not vals:
            return False
        s.checkpoint()
        self.drag = [x, vals]
        return True

    def slider_move(self, x, mods):
        """Shift: slowly, Ctrl: fast (from pixel to pixel, so the speed can change on the way)."""
        s = self.app.scene
        d = (x - self.drag[0]) * speed(mods)
        self.drag[0] = x
        if not d:
            return
        for key, st in self.drag[1].items():
            st[0] += d * st[1]
            if key[0] == "in":
                an = key[1]
                st[0] = max(st[0], 1.0 if an[4] == "int" else 0.001)
                v = int(round(st[0])) if an[4] == "int" else st[0]
                if v != (s.model(an[1]).get("params") or {}).get(an[2]):
                    s.set_model_param(an[1], an[2], v, checkpoint=False)
                    if self.app.model_comp:
                        self.app.model_comp["items"] = set()
                continue
            _k, ri, cid = key
            ch = s.rigs[ri].rig.channels[cid]
            lo, hi = ch.minv, ch.maxv
            if ch.kind == "bool":
                lo, hi = 0.0, 1.0
            elif ch.kind == "enum" and ch.enum:
                lo, hi = 0.0, float(len(ch.enum) - 1)
            if lo is not None:                             # past a limit, coming back answers at once
                st[0] = max(lo, st[0])
            if hi is not None:
                st[0] = min(hi, st[0])
            s.set_value(ri, cid, float(round(st[0])) if ch.kind in ("bool", "enum") else st[0])
        self.app.pose_changed(False)

    def slider_end(self):
        self.drag = None
        self.app.pose_changed(True)

    def eventFilter(self, obj, e):
        if e.type() == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.MiddleButton:
            return self.slider_begin(e.position().x())
        if e.type() == QtCore.QEvent.MouseMove and self.drag:
            self.slider_move(e.position().x(), e.modifiers())
            return True
        if e.type() == QtCore.QEvent.MouseButtonRelease and self.drag:
            self.slider_end()
            return True
        return False


# ============================================================================ outliner
class _OutlinerDelegate(QtWidgets.QStyledItemDelegate):
    """Maya outliner look: type icon, grey namespace prefix, node name in its Maya outliner colour."""
    def paint(self, p, opt, idx):
        p.save()
        r = opt.rect
        sel = opt.state & QtWidgets.QStyle.State_Selected
        if sel:
            p.fillRect(r, _theme.qcolor("ui_highlight"))
        elif opt.state & QtWidgets.QStyle.State_MouseOver:
            p.fillRect(r, QtGui.QColor(70, 70, 70) if not _theme.is_light() else _theme.qcolor("ui_hover"))
        kind = idx.data(KIND_ROLE) or "group"
        ico = OUTLINER_ICONS.get(kind)
        x = r.x() + 2
        if ico is not None:
            p.drawPixmap(x, r.y() + (r.height() - 16) // 2, ico)
        x += 20
        ns = idx.data(NS_ROLE) or ""
        owner = self.parent().parent() if self.parent() is not None else None
        if not getattr(getattr(owner, "show_ns", None), "isChecked", lambda: False)():
            ns = ""
        name = idx.data(QtCore.Qt.DisplayRole) or ""
        col = idx.data(QtCore.Qt.ForegroundRole)
        hidden = idx.data(HIDDEN_ROLE) or idx.data(DIM_ROLE)
        fm = opt.fontMetrics
        if idx.data(SHAPE_ROLE):
            f_ = QtGui.QFont(opt.font); f_.setItalic(True); p.setFont(f_)
        y = r.y() + (r.height() + fm.ascent() - fm.descent()) // 2
        if ns:
            p.setPen(QtGui.QColor(125, 125, 125) if not sel else QtGui.QColor(220, 230, 240))
            p.drawText(x, y, ns + ":")
            x += fm.horizontalAdvance(ns + ":")
        c = col.color() if isinstance(col, QtGui.QBrush) else (col if isinstance(col, QtGui.QColor) else QtGui.QColor(200, 200, 200))
        if _theme.is_light() and c.saturation() < 30 and c.lightness() > 128:
            c = _theme.qcolor("ui_text")              # plain grey names stay readable on a light palette
        if hidden and not sel:
            b = _theme.qcolor("ui_bg")                # Maya: hidden nodes fade toward the background
            c = QtGui.QColor((c.red() + b.red()) // 2 + 8, (c.green() + b.green()) // 2 + 8, (c.blue() + b.blue()) // 2 + 8)
        ref = idx.data(REF_ROLE)
        if ref == "unloaded":
            c = QtGui.QColor(120, 120, 120)
        p.setPen(QtGui.QColor(255, 255, 255) if sel else c)
        p.drawText(x, y, name)
        x += fm.horizontalAdvance(name) + 6
        if ref:                                       # Maya: referenced nodes carry a blue reference marker
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            cy = r.y() + r.height() / 2
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(QtGui.QColor(70, 140, 230) if ref == "ref" else QtGui.QColor(110, 110, 110))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x + 5, cy - 5), QtCore.QPointF(x + 10, cy), QtCore.QPointF(x + 5, cy + 5),
                                           QtCore.QPointF(x, cy)]))
            p.setPen(QtGui.QColor(235, 235, 235))
            f2 = p.font(); f2.setPointSizeF(max(6.0, f2.pointSizeF() - 3)); f2.setBold(True); p.setFont(f2)
            p.drawText(QtCore.QRectF(x, cy - 5, 10, 10), QtCore.Qt.AlignCenter, "R")
            if ref == "unloaded":
                p.setPen(QtGui.QColor(130, 130, 130)); p.setFont(opt.font)
                p.drawText(int(x + 14), y, "(unloaded)")
        vis = idx.data(VIS_ROLE)
        if vis is not None:                           # visibility eye on the right (click toggles)
            ex = opt.widget.viewport().width() - 18 if opt.widget is not None else r.right() - 18
            ico = OUTLINER_ICONS.get("eye_on" if vis else "eye_off")
            if ico is not None:
                p.drawPixmap(int(ex), r.y() + (r.height() - 16) // 2, ico)
        p.restore()

    def sizeHint(self, opt, idx):
        s = super().sizeHint(opt, idx)
        return QtCore.QSize(s.width() + 40, 20)


def _outliner_icon(kind):
    pm = QtGui.QPixmap(16, 16)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    if kind == "joint":
        p.setPen(QtGui.QPen(QtGui.QColor(210, 210, 210), 1.3)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawEllipse(QtCore.QPointF(5, 11), 3, 3); p.drawLine(QtCore.QPointF(7, 9), QtCore.QPointF(13, 3))
        p.drawEllipse(QtCore.QPointF(13, 3), 1.6, 1.6)
    elif kind == "control":
        p.setPen(QtGui.QPen(QtGui.QColor(70, 170, 255), 1.6)); p.setBrush(QtCore.Qt.NoBrush)
        path = QtGui.QPainterPath(QtCore.QPointF(2, 11)); path.cubicTo(5, 1, 11, 15, 14, 5); p.drawPath(path)
    elif kind == "curve":
        p.setPen(QtGui.QPen(QtGui.QColor(150, 150, 150), 1.4)); p.setBrush(QtCore.Qt.NoBrush)
        path = QtGui.QPainterPath(QtCore.QPointF(2, 11)); path.cubicTo(5, 1, 11, 15, 14, 5); p.drawPath(path)
    elif kind == "mesh":
        p.setPen(QtGui.QPen(QtGui.QColor(40, 40, 40), 1)); p.setBrush(QtGui.QColor(90, 170, 220))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(8, 2), QtCore.QPointF(14, 6), QtCore.QPointF(14, 12),
                                       QtCore.QPointF(8, 15), QtCore.QPointF(2, 12), QtCore.QPointF(2, 6)]))
    elif kind == "surface":
        p.setPen(QtGui.QPen(QtGui.QColor(120, 200, 160), 1.4)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(QtCore.QRectF(3, 4, 10, 8)); p.drawLine(QtCore.QPointF(3, 8), QtCore.QPointF(13, 8))
    elif kind == "ik":
        p.setPen(QtGui.QPen(QtGui.QColor(230, 190, 80), 1.4))
        p.drawLine(QtCore.QPointF(3, 13), QtCore.QPointF(8, 4)); p.drawLine(QtCore.QPointF(8, 4), QtCore.QPointF(13, 13))
    elif kind == "locator":
        p.setPen(QtGui.QPen(QtGui.QColor(210, 210, 210), 1.3))
        p.drawLine(QtCore.QPointF(8, 2), QtCore.QPointF(8, 14)); p.drawLine(QtCore.QPointF(2, 8), QtCore.QPointF(14, 8))
    elif kind == "constraint":
        p.setPen(QtGui.QPen(QtGui.QColor(200, 120, 220), 1.4)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawEllipse(QtCore.QPointF(6, 8), 3.5, 3.5); p.drawEllipse(QtCore.QPointF(10, 8), 3.5, 3.5)
    elif kind in ("eye_on", "eye_off"):
        col = QtGui.QColor(200, 200, 200) if kind == "eye_on" else QtGui.QColor(95, 95, 95)
        p.setPen(QtGui.QPen(col, 1.3)); p.setBrush(QtCore.Qt.NoBrush)
        path = QtGui.QPainterPath(QtCore.QPointF(1.5, 8)); path.quadTo(8, 1.5, 14.5, 8); path.quadTo(8, 14.5, 1.5, 8)
        p.drawPath(path)
        if kind == "eye_on":
            p.setBrush(col); p.drawEllipse(QtCore.QPointF(8, 8), 2.2, 2.2)
        else:
            p.drawLine(QtCore.QPointF(3, 13), QtCore.QPointF(13, 3))
    elif kind == "camera":
        p.setPen(QtGui.QPen(QtGui.QColor(210, 210, 210), 1.2)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(QtCore.QRectF(2, 5, 8, 6))
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(10, 7), QtCore.QPointF(14, 5), QtCore.QPointF(14, 11), QtCore.QPointF(10, 9)]))
    elif kind == "set":
        p.setPen(QtGui.QPen(QtGui.QColor(40, 40, 40), 1)); p.setBrush(QtGui.QColor(200, 150, 90))
        p.drawRect(QtCore.QRectF(2, 7, 5, 7)); p.setBrush(QtGui.QColor(170, 120, 70)); p.drawRect(QtCore.QRectF(8, 3, 6, 11))
    elif kind == "rig":
        p.setPen(QtCore.Qt.NoPen); p.setBrush(QtGui.QColor(230, 160, 70))
        p.drawEllipse(QtCore.QPointF(8, 4.5), 2.8, 2.8); p.drawRoundedRect(QtCore.QRectF(4, 8, 8, 7), 2, 2)
    else:     # group / plain transform
        p.setPen(QtGui.QPen(QtGui.QColor(185, 185, 185), 1.2)); p.setBrush(QtCore.Qt.NoBrush)
        p.drawRect(QtCore.QRectF(2.5, 4.5, 11, 8)); p.drawLine(QtCore.QPointF(2.5, 6.5), QtCore.QPointF(13.5, 6.5))
    p.end()
    return pm


KIND_ROLE = QtCore.Qt.UserRole + 1
NS_ROLE = QtCore.Qt.UserRole + 2
HIDDEN_ROLE = QtCore.Qt.UserRole + 3
REF_ROLE = QtCore.Qt.UserRole + 4      # "ref" / "unloaded" for referenced rigs and sets
VIS_ROLE = QtCore.Qt.UserRole + 5      # True / False: the eye; None: no eye
OBJ_ROLE = QtCore.Qt.UserRole + 6      # ("rig", ri) ("node", ri, name) ("set", si) ("setnode", si, path)
SHAPE_ROLE = QtCore.Qt.UserRole + 8    # a shape node (Display > Shapes)
DIM_ROLE = QtCore.Qt.UserRole + 9      # hidden by the eye of the node itself or of a parent
KIND_NAMES = {"rig": "Referenced rig", "control": "Control (transform + NURBS curve)", "joint": "Joint", "mesh": "Mesh",
              "curve": "NURBS curve", "surface": "NURBS surface", "ik": "IK handle", "locator": "Locator",
              "constraint": "Constraint", "group": "Group (transform)", "set": "Referenced set / props", "camera": "Camera"}
OUTLINER_ICONS = {}


class _OutlinerTree(QtWidgets.QTreeWidget):
    """Maya's outliner arrows: a small triangle (right = collapsed, down = expanded) on nodes with children."""
    def drawBranches(self, p, rect, idx):
        p.fillRect(rect, _theme.qcolor("ui_field"))
        if not self.model().hasChildren(idx):
            return
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        cx = rect.right() - self.indentation() / 2.0
        cy = rect.center().y() + 0.5
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(190, 190, 190) if not _theme.is_light() else _theme.qcolor("ui_text_dim"))
        if self.isExpanded(idx):
            pts = [QtCore.QPointF(cx - 4, cy - 2), QtCore.QPointF(cx + 4, cy - 2), QtCore.QPointF(cx, cy + 3)]
        else:
            pts = [QtCore.QPointF(cx - 2, cy - 4), QtCore.QPointF(cx + 3, cy), QtCore.QPointF(cx - 2, cy + 4)]
        p.drawPolygon(QtGui.QPolygonF(pts))
        p.restore()


class _TopLevel:
    """Stands in for a rig's group item: its children go straight to the top of the tree, or under the node
    place(name) gives (Maya: a constraint is a child of the object it constrains)."""
    def __init__(self, tree, place=None):
        self.tree = tree
        self.items = []
        self.place = place

    def addChild(self, it):
        par = self.place(it.text(0)) if self.place is not None else None
        if par is not None:
            par.addChild(it)
        else:
            self.tree.addTopLevelItem(it)
        self.items.append(it)


class Outliner(QtWidgets.QWidget):
    """Maya-like outliner: the rig's full DAG (groups, joints, controls, meshes) with Maya's outliner text
    colours, type icons and a filter field. Selecting a control selects it in the scene."""
    def __init__(self, app):
        super().__init__()
        self.app = app
        if not OUTLINER_ICONS:
            for k in ("joint", "control", "curve", "mesh", "surface", "ik", "locator", "constraint", "rig", "group",
                      "eye_on", "eye_off", "camera", "set"):
                OUTLINER_ICONS[k] = _outliner_icon(k)
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(2)
        top = QtWidgets.QHBoxLayout(); top.setContentsMargins(2, 2, 2, 0)
        self.search = QtWidgets.QLineEdit(); self.search.setPlaceholderText("Search…  (e.g. *IK*, Arm_L)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.only_ctrls = QtWidgets.QToolButton(); self.only_ctrls.setText("Ctrl"); self.only_ctrls.setCheckable(True)
        self.only_ctrls.setToolTip("Show only animation controls")
        self.only_ctrls.toggled.connect(lambda _: self.rebuild())
        top.addWidget(self.only_ctrls)
        self.show_ns = QtWidgets.QToolButton(); self.show_ns.setText("ns:"); self.show_ns.setCheckable(True)
        self.show_ns.setToolTip("Show namespaces on every node (Maya: Display > Namespaces)")
        self.show_ns.toggled.connect(lambda _: self.tree.viewport().update())
        top.addWidget(self.show_ns)
        self.only_cons = QtWidgets.QToolButton(); self.only_cons.setText("Cns"); self.only_cons.setCheckable(True)
        self.only_cons.setToolTip("Show only the constraints made in this scene (not the ones of the referenced rigs): "
                                  "select one to key its weights / blend")
        self.only_cons.toggled.connect(lambda _: self.rebuild())
        top.addWidget(self.only_cons)
        self.show_shapes = QtWidgets.QToolButton(); self.show_shapes.setText("Shapes"); self.show_shapes.setCheckable(True)
        self.show_shapes.setToolTip("Show the shape nodes under their transforms (Maya: Display > Shapes)")
        self.show_shapes.toggled.connect(lambda _: self.rebuild())
        top.addWidget(self.show_shapes)
        lay.addLayout(top)
        self.tree = _OutlinerTree()
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.setItemDelegate(_OutlinerDelegate(self.tree))
        self.tree.setMouseTracking(True)
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.setStyleSheet("QTreeWidget { background: #2b2b2b; border: none; } QTreeView::branch { background: #2b2b2b; }")
        self.tree.itemSelectionChanged.connect(self._sel)
        self.tree.viewport().installEventFilter(self)
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        lay.addWidget(self.tree, 1)
        self._updating = False
        self.items = {}

    # compatibility with code that used the outliner as the tree itself
    def selectedItems(self):
        return self.tree.selectedItems()

    _brushes = {}                       # one brush per colour, shared by the items (a shot lists tens of thousands)

    def _brush(self, key):
        b = self._brushes.get(key)
        if b is None:
            c = QtGui.QColor.fromRgbF(*key) if isinstance(key[0], float) else QtGui.QColor(*key)
            b = self._brushes[key] = QtGui.QBrush(c)
        return b

    def _item(self, name, kind, ns, color, hidden, key):
        it = QtWidgets.QTreeWidgetItem([name])
        it.setData(0, KIND_ROLE, kind)
        it.setData(0, NS_ROLE, ns)
        it.setData(0, HIDDEN_ROLE, bool(hidden))
        if color:
            it.setForeground(0, self._brush(tuple(float(x) for x in color[:3])))
        elif kind == "control":
            it.setForeground(0, self._brush((215, 215, 215)))
        else:
            it.setForeground(0, self._brush((185, 185, 185)))
        it.setData(0, QtCore.Qt.UserRole, key)
        it.setToolTip(0, "%s  —  %s" % (name, KIND_NAMES.get(kind, kind)))
        if key is None:
            it.setFlags(it.flags() & ~QtCore.Qt.ItemIsSelectable)
        return it

    def _scene_constraints(self):
        """Only the constraints made in this scene: toolanim's (their weights and blend are keyable channels) and
        the ones scripts / tools added on the rigs (graph edits), under the object each one drives."""
        s = self.app.scene
        cr = s.constraint_rig() if hasattr(s, "constraint_rig") else None
        drv = {c["name"]: c["driven"] for c in getattr(s, "constraints", ()) or ()}
        if cr is not None:
            cri = s.rigs.index(cr)
            for n in cr.rig.controls:
                d = drv.get(n.name)
                it = self._item(n.name, "constraint", "", None, False, (cri, n.name))
                it.setToolTip(0, "%s  —  constrains %s" % (n.name, "%s:%s" % tuple(d) if d else "?"))
                it.setData(0, VIS_ROLE, True)
                it.setData(0, OBJ_ROLE, ("node", cri, n.name))
                self.items[(cri, n.name)] = it
                self.tree.addTopLevelItem(it)
        for ri, inst in enumerate(s.rigs):
            g = inst.attr_edits.get("graph") or {}
            cons = [n for n in g.get("nodes") or () if str(n.get("type", "")).endswith("Constraint")]
            for n in cons:
                mc = n.get("mayaCmd") or {}
                it = self._item(n["name"], "constraint", inst.namespace, None, False, None)
                it.setToolTip(0, "%s  —  %s on %s:%s" % (n["name"], n.get("type"), inst.namespace, mc.get("object", "?")))
                it.setData(0, OBJ_ROLE, ("node", ri, n["name"]))
                it.setData(0, QtCore.Qt.UserRole + 7, (ri, n["name"]))     # its Attribute Editor
                self.tree.addTopLevelItem(it)
        if not self.tree.topLevelItemCount():
            it = QtWidgets.QTreeWidgetItem(["(no constraints made in this scene)"])
            it.setFlags(QtCore.Qt.NoItemFlags)
            self.tree.addTopLevelItem(it)

    def rebuild(self):
        self._updating = True
        self.tree.clear()
        self.items = {}
        if self.only_cons.isChecked():
            self._scene_constraints()
            self._updating = False
            if self.search.text():
                self._filter(self.search.text())
            self.sync()
            return
        node_items = {}                 # (namespace, node) -> item: where constraints made in toolanim go
        only = self.only_ctrls.isChecked()
        import re as _re
        shapes_on = self.show_shapes.isChecked()
        for ri, inst in enumerate(self.app.scene.rigs):
            ns = inst.namespace
            top = self._item(ns, "rig", "", None, False, None)
            top.setData(0, REF_ROLE, ("ref" if inst.loaded else "unloaded") if getattr(inst, "source", None) else None)
            top.setData(0, VIS_ROLE, bool(getattr(inst, "_visible", inst.visible)))
            top.setData(0, OBJ_ROLE, ("rig", ri))
            if getattr(inst, "source", None):
                top.setToolTip(0, "%s  —  reference to %s%s" % (ns, inst.source, "" if inst.loaded else " (unloaded)"))
            rig = inst.rig
            # objects made in toolanim (models, lights, constraints, deformers) sit at the top like in Maya,
            # not inside a group named after their helper rig
            helper = any(getattr(rig, f, False) for f in ("is_model_rig", "is_light_rig", "is_cam_rig", "is_warp_rig", "is_constraint_rig",
                                                         "is_deformer_rig"))
            # Maya: every node read from a referenced file carries the reference marker; what is made in toolanim
            # (constraints, deformers, models...) does not, so it is clear it is not part of the rig file
            ref_mark = None if helper else top.data(0, REF_ROLE)
            if helper:
                place = None
                if getattr(rig, "is_constraint_rig", False):
                    drv = {c["name"]: tuple(c["driven"]) for c in self.app.scene.constraints}
                    place = lambda nm, d=drv: node_items.get(d.get(nm))
                top = _TopLevel(self.tree, place)
            else:
                self.tree.addTopLevelItem(top)
            hidden = getattr(inst, "hidden_nodes", set())
            ctrl_names = {n.name for n in rig.controls}
            mesh_of = {}
            for mi, m in enumerate(rig.meshes):
                mesh_of[_re.sub(r"_?Shape(Deformed)?\d*$", "", m.get("name", ""))] = mi
            data = getattr(getattr(rig, "prog", None), "data", None) or {}
            outl = data.get("outliner")
            if outl and not only:
                made = {}
                for row in outl:
                    name, par, kind, col, mhidden = row[:5]
                    key = (ri, name) if name in ctrl_names else None
                    if kind == "mesh" and name in mesh_of:
                        key = ("mesh", ri, mesh_of[name])
                    it = self._item(name, "control" if key and key[0] != "mesh" else kind, ns, col, mhidden, key)
                    it.setData(0, VIS_ROLE, name not in hidden)          # every node has its eye, like Maya
                    edit_row = len(row) > 6 and row[6]                    # added in the shot: not from the reference
                    it.setData(0, REF_ROLE, None if edit_row else ref_mark)
                    node_items[(ns, name)] = it
                    it.setData(0, OBJ_ROLE, ("node", ri, name))
                    made[name] = it
                    if key:
                        self.items[key] = it
                    else:
                        it.setData(0, QtCore.Qt.UserRole + 7, (ri, name))     # any node: Attribute Editor
                    if shapes_on:
                        shp = row[5] if len(row) > 5 else None
                        if shp is None:
                            if key and key[0] == "mesh":
                                shp = [[rig.meshes[key[2]].get("name", name + "Shape"), "mesh"]]
                            elif name in ctrl_names:
                                shp = [[name + "Shape", "nurbsCurve"]]
                            else:
                                shp = []
                        for sn, st_ in shp:
                            sk = {"mesh": "mesh", "nurbsCurve": "curve", "nurbsSurface": "surface",
                                  "locator": "locator", "camera": "camera"}.get(st_, "group")
                            sit = self._item(sn, sk, ns, None, mhidden, None)
                            sit.setData(0, SHAPE_ROLE, True)
                            sit.setData(0, REF_ROLE, None if edit_row else ref_mark)
                            sit.setToolTip(0, "%s  —  %s shape of %s" % (sn, st_, name))
                            if name in ctrl_names:                    # a control's curve shape: the control
                                sit.setData(0, VIS_ROLE, name not in hidden)
                                sit.setData(0, OBJ_ROLE, ("node", ri, name))
                            else:
                                sit.setData(0, VIS_ROLE, sn not in hidden)
                                sit.setData(0, OBJ_ROLE, ("node", ri, sn))
                            sit.setData(0, QtCore.Qt.UserRole + 10, key)        # selecting a shape picks its transform
                            sit.setData(0, QtCore.Qt.UserRole + 7, (ri, name))
                            it.addChild(sit)
                for row in outl:
                    (made.get(row[1]) or top).addChild(made[row[0]])
            else:
                def ctl_parent(n):
                    p = n.parent
                    while p is not None and not p.is_control:
                        p = p.parent
                    return p
                cols = {}
                for row in (outl or []):
                    if row[3]:
                        cols[row[0]] = row[3]
                set_groups = {st.get("node") for st in self.app.scene.sets} if getattr(rig, "is_model_rig", False) else ()
                for n in rig.controls:
                    if n.name in set_groups:          # a set's group: its item is the set itself (below)
                        continue
                    kind_ = "constraint" if getattr(rig, "is_constraint_rig", False) else "control"
                    if getattr(rig, "is_cam_rig", False):
                        kind_ = "camera" if self.app.scene.cam(n.name) else "locator" if n.shapes else "group"
                    it = self._item(n.name, kind_, "" if helper else ns, cols.get(n.name), False, (ri, n.name))
                    it.setData(0, VIS_ROLE, n.name not in hidden)
                    it.setData(0, REF_ROLE, ref_mark)
                    if not helper:
                        node_items[(ns, n.name)] = it
                    it.setData(0, OBJ_ROLE, ("node", ri, n.name))
                    self.items[(ri, n.name)] = it
                for n in rig.controls:
                    if (ri, n.name) not in self.items:
                        continue
                    p = ctl_parent(n)
                    (self.items[(ri, p.name)] if p is not None and (ri, p.name) in self.items else top).addChild(self.items[(ri, n.name)])
            if helper:
                for it in top.items:
                    self._dim(it, False)
                continue
            top.setExpanded(True)
            for i in range(top.childCount()):
                top.child(i).setExpanded(True)
            self._dim(top, False)
        set_paths = {}
        for g in getattr(self.app.viewport, "mesh_gpu", []) or []:
            if g.get("static") and g.get("set", -1) >= 0:
                set_paths.setdefault(g["set"], []).append(g["path"])
        for si, st in enumerate(self.app.scene.sets):
            it = self._item(st.get("name", "set"), "set", "", None, False, None)
            it.setData(0, VIS_ROLE, bool(st.get("visible", True)))
            it.setData(0, OBJ_ROLE, ("set", si))
            it.setFlags(it.flags() | QtCore.Qt.ItemIsSelectable)
            self.items[("set", si, "")] = it
            hit_ = self.app.scene.set_node(si)
            if hit_ is not None:
                self.items[hit_] = it                 # its keyable group: selected, the set item is highlighted
            it.setData(0, REF_ROLE, "ref" if (st.get("source") or st.get("path")) and not st.get("imported") else None)
            self.tree.addTopLevelItem(it)
            self._set_children(it, si, st, sorted(set(set_paths.get(si, ()))), shapes_on)
            self._dim(it, False)
        for ci, cam in enumerate(self.app.scene.cameras):
            it = self._item(cam["name"], "camera", "", None, False, None)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsSelectable)
            it.setData(0, OBJ_ROLE, ("camera", ci))
            it.setData(0, REF_ROLE, "ref")               # read from a file (the Maya shot / an Alembic)
            self.tree.addTopLevelItem(it)
        self._updating = False
        if self.search.text():
            self._filter(self.search.text())
        self.sync()

    def _set_children(self, top, si, st, paths, shapes_on):
        """The objects of a referenced set as Maya shows them: its groups and meshes, each with its eye."""
        hidden = set(st.get("hidden") or ())
        made = {}
        for path in paths:
            parts = [x for x in path.split("/") if x]
            if not parts:
                continue
            cur = ""
            parent = top
            for k, part in enumerate(parts):
                cur = cur + "/" + part
                it = made.get(cur)
                if it is None:
                    leaf = k == len(parts) - 1
                    ns, _, short = part.rpartition(":")
                    it = self._item(short, "mesh" if leaf else "group", ns, None, False, None)
                    it.setData(0, VIS_ROLE, cur not in hidden)
                    it.setData(0, OBJ_ROLE, ("setnode", si, cur))
                    it.setFlags(it.flags() | QtCore.Qt.ItemIsSelectable)
                    self.items[("set", si, cur)] = it
                    it.setToolTip(0, cur)
                    parent.addChild(it)
                    made[cur] = it
                    if leaf and shapes_on:
                        sit = self._item(short + "Shape", "mesh", ns, None, False, None)
                        sit.setData(0, SHAPE_ROLE, True)
                        sit.setData(0, VIS_ROLE, cur not in hidden)
                        sit.setData(0, OBJ_ROLE, ("setnode", si, cur))
                        it.addChild(sit)
                parent = it

    def _dim(self, it, parent_off):
        """Grey out a node hidden by its own eye or by a parent's (Maya outliner)."""
        own = it.data(0, VIS_ROLE)
        off = parent_off or own is False
        it.setData(0, DIM_ROLE, bool(off))
        for i in range(it.childCount()):
            self._dim(it.child(i), off)

    def _filter(self, text):
        import fnmatch
        pat = text.strip()
        if pat and not any(c in pat for c in "*?"):
            pat = "*" + pat + "*"

        def walk(it):
            vis = False
            for i in range(it.childCount()):
                vis = walk(it.child(i)) or vis
            own = (not pat) or fnmatch.fnmatch(it.text(0).lower(), pat.lower())
            it.setHidden(not (own or vis))
            if pat and vis:
                it.setExpanded(True)
            return own or vis
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def sync(self):
        self._updating = True
        sel = set(self.app.selection) | {("mesh", ri, mi) for ri, mi in (getattr(self.app, "geo_selection", None) or [])}
        env = getattr(self.app.viewport, "set_sel", None)
        if env is not None and not self.app.selection:
            sel.add(("set",) + tuple(env))
        first = None
        for k, it in self.items.items():
            on = k in sel
            if on != it.isSelected():
                it.setSelected(on)
            if on and first is None:
                first = it
        if first is not None:
            p = first.parent()
            while p is not None:
                p.setExpanded(True); p = p.parent()
            self.tree.scrollToItem(first)
        self._updating = False

    def _sel(self):
        if self._updating:
            return
        ctrls, geo = [], []
        node = None
        cams = [it.data(0, OBJ_ROLE)[1] for it in self.tree.selectedItems()
                if isinstance(it.data(0, OBJ_ROLE), tuple) and it.data(0, OBJ_ROLE)[0] == "camera"]
        if cams and hasattr(self.app, "camera_attributes"):     # Maya: a camera shows its attributes in the AE
            self.app.set_selection([], from_outliner=True)
            self.app.camera_attributes(cams[-1])
            return
        env = None
        for it in self.tree.selectedItems():
            obj = it.data(0, OBJ_ROLE)
            if obj and obj[0] in ("set", "setnode"):        # an environment, or a group / mesh of it
                env = (obj[1], obj[2] if obj[0] == "setnode" else "")
                continue
            key = it.data(0, QtCore.Qt.UserRole) or it.data(0, QtCore.Qt.UserRole + 10)
            if not key:
                node = it.data(0, QtCore.Qt.UserRole + 7) or node
                continue
            if key[0] == "mesh":
                geo.append((key[1], key[2]))
            else:
                ctrls.append(tuple(key))
        if env is not None and not ctrls and not geo and hasattr(self.app, "select_set"):
            self.app.select_set(*env, from_outliner=True)
            return
        if geo:
            self.app.select_geometry(geo)
        self.app.set_selection(ctrls, from_outliner=True)
        if node is not None and not ctrls and not geo and hasattr(self.app, "inspect_node"):
            self.app.inspect_node(*node)            # groups, joints, deformers...: their attributes

    # ------------------------------------------------------------------ eye / references (Maya outliner)
    def eventFilter(self, obj, e):
        if obj is self.tree.viewport() and e.type() == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.LeftButton:
            pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
            it = self.tree.itemAt(pos)
            if it is not None and it.data(0, VIS_ROLE) is not None and pos.x() >= self.tree.viewport().width() - 22:
                self._toggle_visibility(it)
                return True
        return super().eventFilter(obj, e)

    def _toggle_visibility(self, it, on=None):
        """The eye (Maya: H / Shift+H): the clicked node, or every selected node when it is selected."""
        if on is None:
            on = not bool(it.data(0, VIS_ROLE))
        items = self.tree.selectedItems() if it.isSelected() else [it]
        for x in items:
            self._set_visible(x.data(0, OBJ_ROLE), on)
        self.after_visibility()

    def _set_visible(self, obj, on):
        s = self.app.scene
        if not obj:
            return
        if obj[0] == "rig":
            s.rigs[obj[1]].visible = on
        elif obj[0] == "set":
            s.sets[obj[1]]["visible"] = on
        elif obj[0] == "setnode":
            st = s.sets[obj[1]]
            h = set(st.get("hidden") or ())
            (h.discard if on else h.add)(obj[2])
            st["hidden"] = sorted(h)
        elif obj[0] == "node":
            inst = s.rigs[obj[1]]
            h = inst.__dict__.setdefault("hidden_nodes", set())
            (h.discard if on else h.add)(obj[2])
        elif obj[0] == "mesh":                          # older callers
            name = s.rigs[obj[1]].rig.meshes[obj[2]].get("name", "")
            self._set_visible(("node", obj[1], name), on)
        elif obj[0] == "ctrl":
            self._set_visible(("node", obj[1], obj[2]), on)

    def after_visibility(self):
        """Apply the eyes to the viewports and repaint the outliner's eyes and grey names."""
        app = self.app
        app.scene.apply_display_layers(getattr(app, "playing", False))
        for v in getattr(app, "all_viewports", None) or [app.viewport]:
            v._vis_key = None; v._vis_base_key = None; v._cb_data_key = None
            v.update()
        s = app.scene

        def walk(it):
            obj = it.data(0, OBJ_ROLE)
            if obj:
                if obj[0] == "rig":
                    it.setData(0, VIS_ROLE, bool(getattr(s.rigs[obj[1]], "_visible", True)))
                elif obj[0] == "set":
                    it.setData(0, VIS_ROLE, bool(s.sets[obj[1]].get("visible", True)))
                elif obj[0] == "setnode":
                    it.setData(0, VIS_ROLE, obj[2] not in set(s.sets[obj[1]].get("hidden") or ()))
                elif obj[0] == "node":
                    it.setData(0, VIS_ROLE, obj[2] not in getattr(s.rigs[obj[1]], "hidden_nodes", set()))
            for i in range(it.childCount()):
                walk(it.child(i))
        for i in range(self.tree.topLevelItemCount()):
            t = self.tree.topLevelItem(i)
            walk(t)
            self._dim(t, False)
        self.tree.viewport().update()
        if hasattr(app, "mark_modified"):
            app.mark_modified()

    def hide_selected(self, on=False):
        """Maya: Ctrl+H hides the selection, Shift+H shows it."""
        for it in self.tree.selectedItems():
            self._set_visible(it.data(0, OBJ_ROLE), on)
        self.after_visibility()

    def _context_menu(self, pos):
        it = self.tree.itemAt(pos)
        obj = it.data(0, OBJ_ROLE) if it is not None else None
        m = QtWidgets.QMenu(self)
        s = self.app.scene
        if obj and obj[0] == "rig":
            ri = obj[1]
            inst = s.rigs[ri]
            if inst.loaded:
                m.addAction("Unload Reference", lambda: self._ref(ri, False))
            else:
                m.addAction("Load Reference", lambda: self._ref(ri, True))
            if getattr(inst, "source", None):
                m.addAction("Reload Reference", lambda: self._reload(ri))
            m.addSeparator()
            m.addAction("Select All Controls", lambda: self.app.set_selection([(ri, n.name) for n in inst.rig.controls]))
            m.addAction("Hide" if inst.visible else "Show", lambda: self._toggle_visibility(it))
            m.addAction("Isolate Select", lambda: (self.app.set_selection([(ri, inst.rig.controls[0].name)]) if inst.rig.controls else None,
                                                   self.app.isolate_select()))
        elif obj and obj[0] == "set":
            m.addAction("Hide" if s.sets[obj[1]].get("visible", True) else "Show", lambda: self._toggle_visibility(it))
        elif obj and obj[0] == "camera":                 # read from a file: plays what was exported
            m.addAction("Look Through", lambda: self.app.look_through(obj[1]))
            m.addAction("Make an Editable Copy", lambda: self.app.editable_camera(obj[1]))
        elif obj and obj[0] == "node" and s.cam(obj[2]) and getattr(s.rigs[obj[1]].rig, "is_cam_rig", False):
            m.addAction("Look Through", lambda: self.app.look_through(s.camera_names().index(obj[2])))
            m.addAction("Delete Camera", lambda: self.app.delete_camera(obj[2]))
            m.addSeparator()
            m.addAction("Hide" if it.data(0, VIS_ROLE) else "Show", lambda: self._toggle_visibility(it))
        elif obj:
            m.addAction("Hide" if it.data(0, VIS_ROLE) else "Show", lambda: self._toggle_visibility(it))
        m.addSeparator()
        m.addAction("Expand All", self.tree.expandAll)
        m.addAction("Collapse All", self.tree.collapseAll)
        m.addAction("Reference Editor…", lambda: (self.app.toggle_dock("Reference Editor", True), self.app.ref_editor.rebuild()))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _ref(self, ri, load):
        self.app.scene.set_rig_loaded(ri, load)
        self.app.ref_editor.rebuild()
        self.rebuild()
        self.app.viewport.update()

    def _reload(self, ri):
        ed = self.app.ref_editor
        ed.rebuild()
        ed.select(("rig", ri))
        ed.reload()
        self.rebuild()


# ============================================================================ graph editor
class GraphCanvas(QtWidgets.QWidget):
    def __init__(self, editor):
        super().__init__()
        self.ed = editor
        self.app = editor.app
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.ClickFocus)
        self.x0, self.x1 = 0.0, 120.0
        self.y0, self.y1 = -2.0, 2.0
        self.sel_keys = set()   # (ri, cid, key index)
        self.drag = None
        self.box = None
        self.last = None

    def tx(self, t):
        return (t - self.x0) / (self.x1 - self.x0) * self.width()

    def ty(self, v):
        return self.height() - (v - self.y0) / (self.y1 - self.y0) * self.height()

    def ft(self, x):
        return self.x0 + x / max(1, self.width()) * (self.x1 - self.x0)

    def fv(self, y):
        return self.y0 + (self.height() - y) / max(1, self.height()) * (self.y1 - self.y0)

    def curves(self):
        res = []
        s = self.app.scene
        mode = self.ed.view_mode
        self._norm = {}
        for i, (ri, cid) in enumerate(self.ed.visible_cids()):
            c = s.rigs[ri].curves.get(cid)
            if c and c.keys:
                ch = s.rigs[ri].rig.channels[cid]
                res.append((ri, cid, c, ch, axis_color(cid)))
        if mode != "absolute":
            # Maya Normalized (3): every curve in -1..1; Stacked (2): each one also in its own lane (display only)
            n = len(res)
            for j, (ri, cid, c, ch, col) in enumerate(res):
                vs = [display_value(ch, k.v) for k in c.keys]
                lo, hi = min(vs), max(vs)
                off = 2.4 * (n - 1 - j) if mode == "stacked" else 0.0
                self._norm[id(ch)] = (0.5 * (lo + hi), max(0.5 * (hi - lo), 1e-6), off)
        return res

    def disp(self, ch, v):
        v = display_value(ch, v)
        n = getattr(self, "_norm", {}).get(id(ch)) if self.ed.view_mode != "absolute" else None
        return (v - n[0]) / n[1] + n[2] if n else v

    def nscale(self, ch):
        """Display units per channel unit beyond degrees (normalized / stacked view: the curve's half range)."""
        n = getattr(self, "_norm", {}).get(id(ch)) if self.ed.view_mode != "absolute" else None
        return n[1] if n else 1.0

    def frame_all(self, everything=False):
        cs = self.curves()
        if not cs:
            return
        ts = [k.t for _, _, c, _, _ in cs for k in c.keys]
        vs = [self.disp(ch, k.v) for _, _, c, ch, _ in cs for k in c.keys]
        if self.sel_keys and not everything:
            ts2, vs2 = [], []
            for ri, cid, c, ch, _ in cs:
                for i, k in enumerate(c.keys):
                    if (ri, cid, i) in self.sel_keys:
                        ts2.append(k.t); vs2.append(self.disp(ch, k.v))
            if ts2:
                ts, vs = ts2, vs2
        t0, t1 = min(ts), max(ts)
        v0, v1 = min(vs), max(vs)
        if t1 - t0 < 1: t0 -= 5; t1 += 5
        if v1 - v0 < 1e-3: v0 -= 1; v1 += 1
        pt = (t1 - t0) * 0.08; pv = (v1 - v0) * 0.12
        self.x0, self.x1, self.y0, self.y1 = t0 - pt, t1 + pt, v0 - pv, v1 + pv
        self.update()

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), _theme.qcolor("ge_bg"))           # Color Settings > Animation
        # grid
        p.setPen(QtGui.QColor(70, 70, 70))
        def nice(span, px):
            raw = span / max(1, px / 60)
            mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
            for m in (1, 2, 5, 10):
                if raw <= m * mag:
                    return m * mag
            return 10 * mag
        st = nice(self.x1 - self.x0, self.width())
        t = math.floor(self.x0 / st) * st
        while t <= self.x1:
            x = self.tx(t)
            p.setPen(QtGui.QColor(72, 72, 72)); p.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
            p.setPen(QtGui.QColor(160, 160, 160)); p.drawText(QtCore.QPointF(x + 2, 12), "%g" % t)
            t += st
        sv = nice(self.y1 - self.y0, self.height())
        v = math.floor(self.y0 / sv) * sv
        while v <= self.y1:
            y = self.ty(v)
            p.setPen(QtGui.QColor(90, 90, 90) if abs(v) < 1e-9 else QtGui.QColor(72, 72, 72))
            p.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
            p.setPen(QtGui.QColor(160, 160, 160)); p.drawText(QtCore.QPointF(2, y - 2), "%g" % round(v, 6))
            v += sv
        # current frame
        s = self.app.scene
        p.setPen(QtGui.QPen(QtGui.QColor(220, 60, 60), 1.5))
        p.drawLine(QtCore.QPointF(self.tx(s.frame), 0), QtCore.QPointF(self.tx(s.frame), self.height()))
        # Maya's time ruler on top: click / drag it to change the time (K + drag does it anywhere)
        p.fillRect(QtCore.QRectF(0, 0, self.width(), self.RULER_PX), QtGui.QColor(0, 0, 0, 70))
        p.setPen(QtGui.QColor(230, 230, 230))
        fx = self.tx(s.frame)
        p.fillRect(QtCore.QRectF(fx - 14, 0, 28, self.RULER_PX), QtGui.QColor(200, 55, 55))
        p.drawText(QtCore.QRectF(fx - 14, 0, 28, self.RULER_PX), QtCore.Qt.AlignCenter, "%g" % s.frame)
        # curves
        view = (self.x0, self.x1, self.y0, self.y1, self.width(), self.height())
        cache = getattr(self, "_pcache", None)
        if cache is None or getattr(self, "_pcache_view", None) != view:
            cache = self._pcache = {}           # a curve is sampled again only when it or the view changes
            self._pcache_view = view
        used = set()
        from ..core import buffercurves
        for ri, cid, c, ch, col in self.curves():
            b = buffercurves.get(self.app.scene, ri, cid) if getattr(self.ed, "show_buffers", True) else None
            if b is not None and b.keys:
                bp = QtGui.QPainterPath()
                n = max(2, self.width() // 4)
                for i in range(n + 1):
                    t = self.x0 + (self.x1 - self.x0) * i / n
                    y = self.ty(self.disp(ch, b.evaluate(t)))
                    (bp.moveTo if i == 0 else bp.lineTo)(self.tx(t), y)
                p.setPen(QtGui.QPen(QtGui.QColor(140, 140, 140, 170), 1.0))
                p.drawPath(bp)
        for ri, cid, c, ch, col in self.curves():
            ck = (ri, cid)
            used.add(ck)
            ent = cache.get(ck)
            if ent is None or ent[0] is not c or ent[1] != c.rev:
                path = QtGui.QPainterPath()
                n = max(2, self.width() // 3)
                for i in range(n + 1):
                    t = self.x0 + (self.x1 - self.x0) * i / n
                    y = self.ty(self.disp(ch, c.evaluate(t)))
                    if i == 0:
                        path.moveTo(self.tx(t), y)
                    else:
                        path.lineTo(self.tx(t), y)
                kxy = [(self.tx(k.t), self.ty(self.disp(ch, k.v))) for k in c.keys]
                ent = cache[ck] = (c, c.rev, path, kxy)
            path, kxy = ent[2], ent[3]
            if self.is_locked(ri, cid):                 # locked (H): drawn faint, dashed
                lc = QtGui.QColor(col); lc.setAlpha(110)
                p.setPen(QtGui.QPen(lc, 1.2, QtCore.Qt.DashLine))
            else:
                p.setPen(QtGui.QPen(col, 1.5))
            p.drawPath(path)
            for i, k in enumerate(c.keys):
                x, y = kxy[i] if i < len(kxy) else (self.tx(k.t), self.ty(self.disp(ch, k.v)))
                selected = (ri, cid, i) in self.sel_keys
                if selected:
                    # tangent handles (drag them to edit the slope; broken tangents are drawn in two colours)
                    for side in ("i", "o"):
                        hx, hy = self.handle_pos(ch, k, side, c, i)
                        col_h = QtGui.QColor(90, 160, 230) if (k.broken and side == "o") else QtGui.QColor(165, 110, 70)
                        p.setPen(QtGui.QPen(col_h, 1))
                        p.drawLine(QtCore.QPointF(x, y), QtCore.QPointF(hx, hy))
                        p.setBrush(col_h)
                        p.drawEllipse(QtCore.QPointF(hx, hy), 3.5, 3.5)
                        p.setBrush(QtCore.Qt.NoBrush)
                p.setPen(QtCore.Qt.NoPen)
                p.setBrush(QtGui.QColor(255, 235, 60) if selected else QtGui.QColor(15, 15, 15))
                p.drawEllipse(QtCore.QPointF(x, y), 3.2, 3.2)
                p.setBrush(QtCore.Qt.NoBrush)
        for ck in [k for k in cache if k not in used]:
            del cache[ck]
        if self.box:
            p.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine))
            p.drawRect(QtCore.QRectF(self.box[0], self.box[1]).normalized())
        if getattr(self.ed, "sculpt_tool", None) and getattr(self, "brush_pos", None) is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(255, 200, 80), 1))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawEllipse(self.brush_pos, self.BRUSH, self.BRUSH)
            p.drawText(self.brush_pos + QtCore.QPointF(self.BRUSH + 4, -4), self.ed.sculpt_tool.capitalize())
        if getattr(self, "zbox", None) is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(230, 230, 230), 1, QtCore.Qt.DashLine))
            p.drawRect(QtCore.QRectF(self.zbox[0], self.zbox[1]).normalized())
        p.end()

    HANDLE_PX = 45.0
    RULER_PX = 16

    def handle_pos(self, ch, k, side, c=None, i=None):
        """Screen position of a key's tangent handle: fixed on-screen length, or on weighted curves the real
        tangent end (its length is the weight, as in Maya)."""
        slope = k.islope if side == "i" else k.oslope
        sg = -1.0 if side == "i" else 1.0
        sx = self.width() / max(1e-9, self.x1 - self.x0)          # px per frame
        sy = self.height() / max(1e-9, self.y1 - self.y0)         # px per display unit
        dslope = slope * (57.29577951308232 if ch.kind == "angle" else 1.0) / self.nscale(ch)
        x, y = self.tx(k.t), self.ty(self.disp(ch, k.v))
        if c is not None and i is not None and c.weighted:
            w = c.weight(i, side)
            return x + sg * w * sx, y - sg * dslope * w * sy
        vx, vy = sx, -dslope * sy
        n = math.hypot(vx, vy) or 1.0
        return x + sg * vx / n * self.HANDLE_PX, y + sg * vy / n * self.HANDLE_PX

    def handle_at(self, pos):
        s = self.app.scene
        for ri, cid, i in self.sel_keys:
            c = s.rigs[ri].curves.get(cid)
            if c is None or i >= len(c.keys):
                continue
            ch = s.rigs[ri].rig.channels[cid]
            for side in ("i", "o"):
                hx, hy = self.handle_pos(ch, c.keys[i], side, c, i)
                if abs(hx - pos.x()) < 6 and abs(hy - pos.y()) < 6:
                    return (ri, cid, i, side)
        return None

    def is_locked(self, ri, cid):
        return (ri, cid) in self.ed.locked_curves

    def key_at(self, pos):
        for ri, cid, c, ch, col in self.curves():
            if self.is_locked(ri, cid):            # Maya H: a locked curve's keys are not picked or edited
                continue
            for i, k in enumerate(c.keys):
                if abs(self.tx(k.t) - pos.x()) < 6 and abs(self.ty(self.disp(ch, k.v)) - pos.y()) < 6:
                    return (ri, cid, i)
        return None

    BRUSH = 60.0

    def _brush_keys(self, pos):
        """(ri, cid, key index, falloff 0..1) of the keys of unlocked curves inside the brush."""
        out = []
        r = self.BRUSH
        for ri, cid, c, ch, col in self.curves():
            if self.is_locked(ri, cid):
                continue
            for i, k in enumerate(c.keys):
                d = math.hypot(self.tx(k.t) - pos.x(), self.ty(self.disp(ch, k.v)) - pos.y())
                if d < r:
                    f = 1.0 - d / r
                    out.append((ri, cid, i, f * f * (3 - 2 * f)))        # smooth falloff
        return out

    def _sculpt_begin(self, pos, mods):
        """Maya's curve sculpting tools (Graph Editor): Grab moves the keys under the brush with the mouse, Smooth
        evens their values, Smear drags them along the stroke. B + drag left / right sizes the brush."""
        self.app.scene.checkpoint()
        self.sculpt = {"start": pos, "keys": self._brush_keys(pos)}
        if getattr(self, "brush_resize", False):
            self.sculpt["resize"] = self.BRUSH

    def _sculpt_move(self, pos, d):
        sc = self.sculpt
        if "resize" in sc:
            self.BRUSH = max(8.0, sc["resize"] + (pos.x() - sc["start"].x()))
            return
        s = self.app.scene
        tool = self.ed.sculpt_tool
        dv = -d.y() / max(1, self.height()) * (self.y1 - self.y0)
        dt = d.x() / max(1, self.width()) * (self.x1 - self.x0)
        keys = sc["keys"] if tool == "grab" else self._brush_keys(pos)
        touched = set()
        for ri, cid, i, f in keys:
            c = s.rigs[ri].curves.get(cid)
            if c is None or i >= len(c.keys):
                continue
            ch = s.rigs[ri].rig.channels[cid]
            k = c.keys[i]
            scale = self.nscale(ch) * (math.radians(1.0) if ch.kind == "angle" else 1.0)
            if tool == "smooth":
                if 0 < i < len(c.keys) - 1:
                    avg = 0.5 * (c.keys[i - 1].v + c.keys[i + 1].v)
                    k.v += (avg - k.v) * 0.25 * f
            elif tool == "smear":
                k.v += dv * scale * f
                nt = k.t + dt * f                     # keys follow the stroke in time too, never past their neighbours
                lo = c.keys[i - 1].t + 1e-3 if i > 0 else -1e9
                hi = c.keys[i + 1].t - 1e-3 if i + 1 < len(c.keys) else 1e9
                k.t = min(max(nt, lo), hi)
            else:                                     # grab: the keys picked at the start follow the mouse
                k.v += dv * scale * f
            touched.add((ri, cid))
        for ri, cid in touched:
            c = s.rigs[ri].curves[cid]
            c._sync(); c.recompute()
        if touched:
            s.invalidate()
            self.app.pose_changed(False)

    def _scrub_to(self, x):
        f = round(self.ft(x))
        if f != self.app.scene.frame:
            self.app.goto(f)

    def mousePressEvent(self, e):
        self.last = e.position()
        self.press = e.position()
        self.setFocus()
        mods = e.modifiers()
        if mods & QtCore.Qt.AltModifier:
            if mods & QtCore.Qt.ControlModifier and e.button() == QtCore.Qt.LeftButton:
                self.zbox = [e.position(), e.position()]            # Ctrl+Alt+LMB: box zoom
            self.nav_axis = None
            self._push_view()
            return
        if getattr(self.ed, "sculpt_tool", None) and e.button() == QtCore.Qt.LeftButton:
            self._sculpt_begin(e.position(), e.modifiers())
            return
        if getattr(self, "k_held", False) or (e.button() == QtCore.Qt.LeftButton and e.position().y() < self.RULER_PX):
            self.scrub = True                                       # K + drag / the time ruler: change the time
            self._scrub_to(e.position().x())
            return
        if e.button() == QtCore.Qt.MiddleButton and getattr(self, "insert_mode", False):
            self.insert_key(e.position())
            return
        if e.button() == QtCore.Qt.LeftButton and e.modifiers() & QtCore.Qt.ControlModifier:
            hit = self.key_at(e.position())
            if hit:
                self.sel_keys.discard(hit)
                self.ed.update_stats(); self.update()
                return
        if e.button() == QtCore.Qt.LeftButton:
            h = self.handle_at(e.position())
            if h:
                self.app.scene.checkpoint()
                self.drag = {"handle": h}
                return
        if e.button() in (QtCore.Qt.LeftButton, QtCore.Qt.MiddleButton):
            hit = self.key_at(e.position()) if e.button() == QtCore.Qt.LeftButton else None
            if hit:
                if e.modifiers() & QtCore.Qt.ShiftModifier:
                    self.sel_keys ^= {hit}
                elif hit not in self.sel_keys:
                    self.sel_keys = {hit}
            if (hit or e.button() == QtCore.Qt.MiddleButton) and self.sel_keys:
                self.app.scene.checkpoint()
                s = self.app.scene
                orig = {}
                for ri, cid, i in self.sel_keys:
                    k = s.rigs[ri].curves[cid].keys[i]
                    orig[(ri, cid, i)] = (k.t, k.v)
                self.drag = {"start": e.position(), "orig": orig, "axis": None,
                             "scale": bool(getattr(self, "scale_mode", False))}
            else:
                if not (e.modifiers() & QtCore.Qt.ShiftModifier):
                    self.sel_keys = set()
                self.box = [e.position(), e.position()]
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = pos - (self.last or pos)
        self.last = pos
        if getattr(self, "scrub", False) and e.buttons():
            self._scrub_to(pos.x())
            return
        if getattr(self.ed, "sculpt_tool", None):
            self.brush_pos = pos
            if getattr(self, "sculpt", None) is not None and e.buttons() & QtCore.Qt.LeftButton:
                self._sculpt_move(pos, d)
            self.update()
            if getattr(self, "sculpt", None) is not None:
                return
        if getattr(self, "zbox", None) is not None:
            self.zbox[1] = pos
            self.update()
            return
        if e.modifiers() & QtCore.Qt.AltModifier and e.buttons():
            # Maya: Alt+MMB pans, Alt+RMB zooms (about the point clicked); with Shift only along the first direction
            if e.modifiers() & QtCore.Qt.ShiftModifier and getattr(self, "nav_axis", None) is None:
                tot = pos - getattr(self, "press", pos)
                if tot.manhattanLength() > 4:
                    self.nav_axis = "x" if abs(tot.x()) > abs(tot.y()) else "y"
            ax = getattr(self, "nav_axis", None) if e.modifiers() & QtCore.Qt.ShiftModifier else None
            if e.buttons() & QtCore.Qt.MiddleButton or e.buttons() & QtCore.Qt.LeftButton:
                dt = -d.x() / max(1, self.width()) * (self.x1 - self.x0) if ax != "y" else 0.0
                dv = d.y() / max(1, self.height()) * (self.y1 - self.y0) if ax != "x" else 0.0
                self.x0 += dt; self.x1 += dt; self.y0 += dv; self.y1 += dv
            elif e.buttons() & QtCore.Qt.RightButton:
                fx = 1 - d.x() * 0.006 if ax != "y" else 1.0
                fy = 1 + d.y() * 0.006 if ax != "x" else 1.0
                pp = getattr(self, "press", pos)
                cx, cy = self.ft(pp.x()), self.fv(pp.y())
                self.x0 = cx + (self.x0 - cx) * fx; self.x1 = cx + (self.x1 - cx) * fx
                self.y0 = cy + (self.y0 - cy) * fy; self.y1 = cy + (self.y1 - cy) * fy
            self.update()
            return
        if self.drag and "handle" in self.drag:
            s = self.app.scene
            ri, cid, i, side = self.drag["handle"]
            c = s.rigs[ri].curves[cid]
            ch = s.rigs[ri].rig.channels[cid]
            k = c.keys[i]
            dt = self.ft(pos.x()) - k.t
            dv = (self.fv(pos.y()) - self.disp(ch, k.v)) * self.nscale(ch)
            if side == "i":
                dt = min(dt, -1e-3)
            else:
                dt = max(dt, 1e-3)
            slope = dv / dt / (57.29577951308232 if ch.kind == "angle" else 1.0)
            if c.weighted:                         # weighted: the handle's length is the tangent weight
                if side == "i":
                    k.iw = abs(dt)
                else:
                    k.ow = abs(dt)
            if side == "i" or not k.broken:
                k.islope = slope; k.itype = "fixed"
            if side == "o" or not k.broken:
                k.oslope = slope; k.otype = "fixed"
            s.invalidate()
            self.app.pose_changed(False)
            self.update()
            return
        if self.drag:
            s = self.app.scene
            tot = pos - self.drag["start"]
            if self.drag["axis"] is None and tot.manhattanLength() > 5 and e.modifiers() & QtCore.Qt.ShiftModifier:
                self.drag["axis"] = "t" if abs(tot.x()) > abs(tot.y()) else "v"
            dt = tot.x() / max(1, self.width()) * (self.x1 - self.x0)
            dv = -tot.y() / max(1, self.height()) * (self.y1 - self.y0)
            if self.drag["axis"] == "t": dv = 0
            if self.drag["axis"] == "v": dt = 0
            dt = round(dt)
            touched = set()
            if self.drag.get("scale"):
                ts = [o[0] for o in self.drag["orig"].values()]
                piv_t = min(ts)
                fx = max(0.05, 1.0 + tot.x() / 200.0) if self.drag["axis"] != "v" else 1.0
                fy = max(0.05, 1.0 - tot.y() / 200.0) if self.drag["axis"] != "t" else 1.0
                vm = {}
                for (ri, cid, i), (t0, v0) in self.drag["orig"].items():
                    vm.setdefault((ri, cid), []).append(v0)
                for (ri, cid, i), (t0, v0) in self.drag["orig"].items():
                    c = s.rigs[ri].curves[cid]
                    k = c.keys[i]
                    mv = sum(vm[(ri, cid)]) / len(vm[(ri, cid)])
                    k.t = round(piv_t + (t0 - piv_t) * fx)
                    k.v = mv + (v0 - mv) * fy
                    touched.add((ri, cid))
                for ri, cid in touched:
                    c = s.rigs[ri].curves[cid]
                    c._times = [k.t for k in c.keys]
                    c.recompute()
                s.invalidate()
                self.app.pose_changed(False)
                self.update()
                return
            for (ri, cid, i), (t0, v0) in self.drag["orig"].items():
                c = s.rigs[ri].curves[cid]
                ch = s.rigs[ri].rig.channels[cid]
                k = c.keys[i]
                k.t = t0 + dt
                dvn = dv * self.drag.setdefault("nsc", {}).setdefault((ri, cid), self.nscale(ch))
                k.v = v0 + (math.radians(dvn) if ch.kind == "angle" else dvn)
                touched.add((ri, cid))
            for ri, cid in touched:
                c = s.rigs[ri].curves[cid]
                c._times = [k.t for k in c.keys]
                c.recompute()
            s.invalidate()
            self.app.pose_changed(False)
            self.update()
            return
        if self.box:
            self.box[1] = pos
            self.update()

    def mouseReleaseEvent(self, e):
        if getattr(self, "sculpt", None) is not None:
            self.sculpt = None
            self.app.pose_changed(True)
            self.update()
            return
        if getattr(self, "scrub", False):
            self.scrub = False
            return
        zb = getattr(self, "zbox", None)
        if zb is not None:
            self.zbox = None
            r = QtCore.QRectF(zb[0], zb[1]).normalized()
            if r.width() > 4 and r.height() > 4:
                x0, x1 = self.ft(r.left()), self.ft(r.right())
                y0, y1 = self.fv(r.bottom()), self.fv(r.top())
                self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
            self.update()
            return
        if self.drag and "handle" in self.drag:
            self.drag = None
            self.app.pose_changed(True)
            self.update()
            return
        if self.drag:
            s = self.app.scene
            # re-sort keys if order changed, keep selection consistent
            newsel = set()
            for ri, cid, i in self.sel_keys:
                newsel.add((ri, cid, s.rigs[ri].curves[cid].keys[i]))
            for ri, cid in {(a, b) for a, b, _ in self.sel_keys}:
                c = s.rigs[ri].curves[cid]
                c._sync(); c.recompute()
            self.sel_keys = {(ri, cid, s.rigs[ri].curves[cid].keys.index(k)) for ri, cid, k in newsel}
            self.drag = None
            self.app.pose_changed(True)
        if self.box:
            r = QtCore.QRectF(self.box[0], self.box[1]).normalized()
            for ri, cid, c, ch, col in self.curves():
                if self.is_locked(ri, cid):
                    continue
                for i, k in enumerate(c.keys):
                    if r.contains(QtCore.QPointF(self.tx(k.t), self.ty(self.disp(ch, k.v)))):
                        self.sel_keys.add((ri, cid, i))
            self.box = None
        self.ed.update_stats()
        self.update()

    def wheelEvent(self, e):
        self._push_view()
        f = 0.85 if e.angleDelta().y() > 0 else 1 / 0.85
        mx = self.ft(e.position().x()); my = self.fv(e.position().y())
        if not (e.modifiers() & QtCore.Qt.ShiftModifier):
            self.x0 = mx + (self.x0 - mx) * f; self.x1 = mx + (self.x1 - mx) * f
        if not (e.modifiers() & QtCore.Qt.ControlModifier):
            self.y0 = my + (self.y0 - my) * f; self.y1 = my + (self.y1 - my) * f
        self.update()

    # ---------------------------------------------------------------- Maya Graph Editor keys
    MAYA_KEYS = {QtCore.Qt.Key_1, QtCore.Qt.Key_2, QtCore.Qt.Key_3, QtCore.Qt.Key_T, QtCore.Qt.Key_K, QtCore.Qt.Key_D,
                 QtCore.Qt.Key_H, QtCore.Qt.Key_J,
                 QtCore.Qt.Key_A, QtCore.Qt.Key_F, QtCore.Qt.Key_Z, QtCore.Qt.Key_Y, QtCore.Qt.Key_ParenLeft,
                 QtCore.Qt.Key_ParenRight, QtCore.Qt.Key_9, QtCore.Qt.Key_0, QtCore.Qt.Key_Comma, QtCore.Qt.Key_Period,
                 QtCore.Qt.Key_Slash}

    def event(self, e):
        # the Graph Editor's own keys win over the application's shortcuts while it has the focus (as in Maya)
        if e.type() == QtCore.QEvent.ShortcutOverride and e.key() in self.MAYA_KEYS:
            m = e.modifiers() & ~QtCore.Qt.KeypadModifier
            alt, ctrl, shift = bool(m & QtCore.Qt.AltModifier), bool(m & QtCore.Qt.ControlModifier), bool(m & QtCore.Qt.ShiftModifier)
            k = e.key()
            ours = ((not m and k in (QtCore.Qt.Key_1, QtCore.Qt.Key_2, QtCore.Qt.Key_3, QtCore.Qt.Key_T, QtCore.Qt.Key_K,
                                     QtCore.Qt.Key_D, QtCore.Qt.Key_A, QtCore.Qt.Key_F, QtCore.Qt.Key_H, QtCore.Qt.Key_J))
                    or (alt and not ctrl and k in (QtCore.Qt.Key_Z, QtCore.Qt.Key_Y, QtCore.Qt.Key_Slash))
                    or (k in (QtCore.Qt.Key_ParenLeft, QtCore.Qt.Key_ParenRight))
                    or (shift and not alt and not ctrl and k in (QtCore.Qt.Key_9, QtCore.Qt.Key_0))
                    or (ctrl and alt and k in (QtCore.Qt.Key_Comma, QtCore.Qt.Key_Period)))
            if ours:
                e.accept()
                return True
        return super().event(e)

    def _push_view(self):
        v = (self.x0, self.x1, self.y0, self.y1)
        st = self.__dict__.setdefault("_view_undo", [])
        if not st or st[-1] != v:
            st.append(v)
            del st[:-50]
        self.__dict__["_view_redo"] = []

    def view_undo(self, redo=False):
        """Maya Alt+Z / Alt+Y: undo / redo a view change (pan, zoom, framing)."""
        a = self.__dict__.setdefault("_view_redo" if redo else "_view_undo", [])
        b = self.__dict__.setdefault("_view_undo" if redo else "_view_redo", [])
        if not a:
            return
        b.append((self.x0, self.x1, self.y0, self.y1))
        self.x0, self.x1, self.y0, self.y1 = a.pop()
        self.update()

    def center_time(self):
        """Maya T: the current time in the middle of the view."""
        self._push_view()
        f = self.app.scene.frame
        h = 0.5 * (self.x1 - self.x0)
        self.x0, self.x1 = f - h, f + h
        self.update()

    def nudge_keys(self, d):
        """Maya Shift+9 / Shift+0: selected keys one frame left / right."""
        if not self.sel_keys:
            return
        s = self.app.scene
        s.checkpoint()
        touched = set()
        for ri, cid, i in self.sel_keys:
            k = s.rigs[ri].curves[cid].keys[i]
            k.t += d
            touched.add((ri, cid))
        for ri, cid in touched:
            c = s.rigs[ri].curves[cid]
            c._sync(); c.recompute()
        s.invalidate()
        self.app.pose_changed(True)
        self.update()

    def step_key_selection(self, d):
        """Maya Ctrl+Alt+, / .: select the previous / next key of the curves with selected keys."""
        s = self.app.scene
        new = set()
        for ri, cid, i in self.sel_keys:
            n = len(s.rigs[ri].curves[cid].keys)
            new.add((ri, cid, max(0, min(n - 1, i + d))))
        if new:
            self.sel_keys = new
            self.ed.update_stats()
            self.update()

    def snap_time_to_key(self):
        """Maya Alt+/: the time marker to the selected key."""
        s = self.app.scene
        ts = sorted(s.rigs[ri].curves[cid].keys[i].t for ri, cid, i in self.sel_keys)
        if ts:
            self.app.goto(ts[0])

    def keyPressEvent(self, e):
        m = e.modifiers() & ~QtCore.Qt.KeypadModifier
        k = e.key()
        alt, ctrl, shift = bool(m & QtCore.Qt.AltModifier), bool(m & QtCore.Qt.ControlModifier), bool(m & QtCore.Qt.ShiftModifier)
        if not m and k in (QtCore.Qt.Key_1, QtCore.Qt.Key_2, QtCore.Qt.Key_3):
            self.ed.set_view_mode({QtCore.Qt.Key_1: "absolute", QtCore.Qt.Key_2: "stacked", QtCore.Qt.Key_3: "normalized"}[k])
            return
        if not m and k == QtCore.Qt.Key_T:
            self.center_time(); return
        if not m and k == QtCore.Qt.Key_K:
            self.k_held = True; return
        if not m and k == QtCore.Qt.Key_D:
            self.set_tangent("auto"); return
        if not m and k in (QtCore.Qt.Key_H, QtCore.Qt.Key_J):
            self.ed.lock_curves(k == QtCore.Qt.Key_H); return
        if not m and k == QtCore.Qt.Key_B and getattr(self.ed, "sculpt_tool", None):
            self.brush_resize = True; return
        if alt and not ctrl and k in (QtCore.Qt.Key_Z, QtCore.Qt.Key_Y):
            self.view_undo(redo=k == QtCore.Qt.Key_Y); return
        if alt and not ctrl and k == QtCore.Qt.Key_Slash:
            self.snap_time_to_key(); return
        if k in (QtCore.Qt.Key_ParenLeft, QtCore.Qt.Key_ParenRight) or (shift and not alt and not ctrl and k in (QtCore.Qt.Key_9, QtCore.Qt.Key_0)):
            self.nudge_keys(-1 if k in (QtCore.Qt.Key_ParenLeft, QtCore.Qt.Key_9) else 1); return
        if ctrl and alt and k in (QtCore.Qt.Key_Comma, QtCore.Qt.Key_Period):
            self.step_key_selection(-1 if k == QtCore.Qt.Key_Comma else 1); return
        if e.modifiers() & QtCore.Qt.ShiftModifier:
            # Rumba curve editor tangent shortcuts
            tmap = {QtCore.Qt.Key_A: "auto", QtCore.Qt.Key_S: "spline", QtCore.Qt.Key_C: "clamped",
                    QtCore.Qt.Key_L: "linear", QtCore.Qt.Key_F: "flat", QtCore.Qt.Key_P: "step"}
            if e.key() in tmap:
                self.set_tangent(tmap[e.key()]); return
            if e.key() == QtCore.Qt.Key_B:
                self.set_broken(True); return
            if e.key() == QtCore.Qt.Key_U:
                self.set_broken(False); return
        if e.key() == QtCore.Qt.Key_R and not e.isAutoRepeat():
            self.scale_mode = True
        if e.key() == QtCore.Qt.Key_I and not e.isAutoRepeat():
            self.insert_mode = True
        if e.key() == QtCore.Qt.Key_A:
            self._push_view(); self.frame_all(True)
        elif e.key() == QtCore.Qt.Key_F:
            self._push_view(); self.frame_all()
        elif e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace):
            self.delete_selected()
        elif e.key() == QtCore.Qt.Key_B:
            self.set_broken(True)
        elif e.key() == QtCore.Qt.Key_U:
            self.set_broken(False)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == QtCore.Qt.Key_K and not e.isAutoRepeat():
            self.k_held = False
        if e.key() == QtCore.Qt.Key_B and not e.isAutoRepeat():
            self.brush_resize = False
        if e.key() == QtCore.Qt.Key_R and not e.isAutoRepeat():
            self.scale_mode = False
        if e.key() == QtCore.Qt.Key_I and not e.isAutoRepeat():
            self.insert_mode = False
        super().keyReleaseEvent(e)

    def insert_key(self, pos):
        """Maya 'I + MMB': key on the visible curve closest to the cursor, at the cursor frame, on the curve."""
        t = round(self.ft(pos.x()))
        best, bd = None, 1e9
        for ri, cid, c, ch, col in self.curves():
            d = abs(self.ty(self.disp(ch, c.evaluate(t))) - pos.y())
            if d < bd:
                best, bd = (ri, cid, c), d
        if best is None:
            return
        ri, cid, c = best
        self.app.scene.checkpoint()
        c.set_key(t, c.evaluate(t))
        self.sel_keys = {(ri, cid, [k.t for k in c.keys].index(t))}
        self.app.scene.invalidate()
        self.app.pose_changed(True)
        self.update()

    def contextMenuEvent(self, e):
        m = QtWidgets.QMenu(self)
        for name in ("auto", "spline", "clamped", "linear", "flat", "step"):
            m.addAction("Tangents: " + name, lambda n=name: self.set_tangent(n))
        m.addSeparator()
        m.addAction("Break tangents\tB", lambda: self.set_broken(True))
        m.addAction("Unify tangents\tU", lambda: self.set_broken(False))
        m.addSeparator()
        m.addAction("Frame all\tA", lambda: self.frame_all(True))
        m.addAction("Frame selection\tF", self.frame_all)
        m.addSeparator()
        m.addAction("Delete keys\tDel", self.delete_selected)
        m.exec(e.globalPos())

    def delete_selected(self):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        by = {}
        for ri, cid, i in self.sel_keys:
            by.setdefault((ri, cid), []).append(i)
        for (ri, cid), idx in by.items():
            c = s.rigs[ri].curves[cid]
            for i in sorted(idx, reverse=True):
                del c.keys[i]
            c._sync(); c.recompute()
            if not c.keys:
                del s.rigs[ri].curves[cid]
        self.sel_keys = set()
        s.invalidate()
        self.app.pose_changed(True)

    def set_weighted(self, on):
        """Maya Curves > Weighted / Non-Weighted Tangents on the curves of the selected keys (else the shown ones)."""
        s = self.app.scene
        cids = {(ri, cid) for ri, cid, _i in self.sel_keys} or {(ri, cid) for ri, cid, *_ in self.curves()}
        if not cids:
            return
        s.checkpoint()
        for ri, cid in cids:
            c = s.rigs[ri].curves.get(cid)
            if c is not None:
                c.set_weighted(on)
        s.invalidate()
        self.app.pose_changed(True)
        self.app.status.showMessage("%s tangents on %d curve(s)" % ("Weighted" if on else "Non-weighted", len(cids)), 3000)
        self.update()

    def set_broken(self, broken):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        for ri, cid, i in self.sel_keys:
            k = s.rigs[ri].curves[cid].keys[i]
            k.broken = broken
            if not broken:     # unify: average the two slopes
                m = 0.5 * (k.islope + k.oslope)
                k.islope = k.oslope = m
                k.itype = k.otype = "fixed"
        s.invalidate()
        self.app.pose_changed(True)
        self.update()

    def set_tangent(self, typ):
        s = self.app.scene
        if not self.sel_keys:
            return
        s.checkpoint()
        touched = set()
        for ri, cid, i in self.sel_keys:
            k = s.rigs[ri].curves[cid].keys[i]
            k.itype = k.otype = typ
            touched.add((ri, cid))
        for ri, cid in touched:
            s.rigs[ri].curves[cid].recompute()
        s.invalidate()
        self.app.pose_changed(True)
        self.update()


def axis_color(cid):
    """Maya graph editor colours: X red, Y green, Z blue; other attributes keep a stable colour."""
    attr = cid.split(".", 1)[-1]
    if attr and attr[-1] in "XYZ" and attr[:-1] in ("translate", "rotate", "scale"):
        return {"X": QtGui.QColor(230, 75, 75), "Y": QtGui.QColor(95, 215, 95), "Z": QtGui.QColor(85, 135, 250)}[attr[-1]]
    h = sum(ord(c) for c in attr) % len(CURVE_COLORS)
    return [QtGui.QColor(240, 200, 80), QtGui.QColor(210, 130, 240), QtGui.QColor(80, 215, 215),
            QtGui.QColor(240, 150, 90), QtGui.QColor(170, 220, 120), QtGui.QColor(230, 120, 170)][h]


GE_STYLE = """
QWidget#geBar { background: #444444; }
QWidget#geBar QToolButton { color: #dddddd; border: 1px solid transparent; padding: 1px 4px; background: transparent; }
QWidget#geBar QToolButton:hover { border: 1px solid #777; }
QWidget#geBar QLineEdit { background: #2b2b2b; color: #e0e0e0; border: 1px solid #222; max-width: 70px; }
QWidget#geBar QLabel { color: #bbbbbb; }
QTreeWidget#geTree { background: #2b2b2b; border: none; color: #d0d0d0; }
"""


class GraphEditor(QtWidgets.QWidget):
    """Maya-like graph editor: outliner of the selected controls with their animated channels on the left
    (X red / Y green / Z blue), tool bar with key stats (frame / value) and tangent types on top.
    Canvas: LMB select / box (Shift toggle, Ctrl remove), MMB drag moves selected keys (Shift constrains),
    Alt+MMB pan, Alt+RMB zoom, wheel zoom, F frame selection, A frame all, hold I + MMB click inserts a key,
    right click for tangents / delete."""
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setStyleSheet(GE_STYLE)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        bar = QtWidgets.QWidget(); bar.setObjectName("geBar")
        bl = QtWidgets.QHBoxLayout(bar); bl.setContentsMargins(4, 2, 4, 2); bl.setSpacing(2)
        bl.addWidget(QtWidgets.QLabel("Stats"))
        self.f_edit = QtWidgets.QLineEdit(); self.f_edit.setPlaceholderText("frame"); self.f_edit.setToolTip("Frame of the selected keys")
        self.v_edit = QtWidgets.QLineEdit(); self.v_edit.setPlaceholderText("value"); self.v_edit.setToolTip("Value of the selected keys")
        self.f_edit.returnPressed.connect(lambda: self._apply_stats("t"))
        self.v_edit.returnPressed.connect(lambda: self._apply_stats("v"))
        bl.addWidget(self.f_edit); bl.addWidget(self.v_edit)
        bl.addSpacing(10)

        def tb(text, tip, fn):
            b = QtWidgets.QToolButton(); b.setText(text); b.setToolTip(tip); b.clicked.connect(fn)
            b.setFocusPolicy(QtCore.Qt.NoFocus); bl.addWidget(b)
            return b
        tb("Frame all", "Frame all curves (A)", lambda: self.canvas.frame_all(True))
        tb("Frame sel", "Frame selected keys (F)", lambda: self.canvas.frame_all())
        bl.addSpacing(10)
        for name, label in (("auto", "Auto"), ("spline", "Spline"), ("clamped", "Clamped"), ("linear", "Linear"),
                            ("flat", "Flat"), ("step", "Stepped")):
            tb(label, "%s tangents on selected keys" % label, lambda _=None, n=name: self.canvas.set_tangent(n))
        bl.addSpacing(10)
        tb("Break", "Break tangents (B)", lambda: self.canvas.set_broken(True))
        tb("Unify", "Unify tangents (U)", lambda: self.canvas.set_broken(False))
        bl.addSpacing(10)
        tb("Weighted", "Weighted Tangents: the selected curves' handles get a length (drag it to shape the curve)",
           lambda: self.canvas.set_weighted(True))
        tb("Non-weighted", "Non-Weighted Tangents on the selected curves", lambda: self.canvas.set_weighted(False))
        self.view_btns = {}
        for mode, label, key in (("absolute", "Absolute", "1"), ("stacked", "Stacked", "2"), ("normalized", "Normalized", "3")):
            b = tb(label, "Maya %s view (%s)" % (label, key), lambda _=None, m=mode: self.set_view_mode(m))
            b.setCheckable(True)
            self.view_btns[mode] = b
        self.norm_b = self.view_btns["normalized"]
        bl.addSpacing(10)
        tb("Buffer", "Buffer Curve Snapshot: keep a copy of the shown curves (drawn grey behind them)", self.buffer_snapshot)
        tb("Swap", "Swap Buffer Curve: exchange the shown curves with their buffer copy", self.buffer_swap)
        bl.addSpacing(10)
        self.sculpt_btns = {}
        for name, tip in (("grab", "Grab: drag the keys under the brush (B + drag sizes the brush)"),
                          ("smooth", "Smooth: even out the keys under the brush"),
                          ("smear", "Smear: drag the keys under the brush along the stroke")):
            b = tb(name.capitalize(), "Maya curve sculpting: " + tip, lambda _=None, t=name: self.set_sculpt_tool(t))
            b.setCheckable(True)
            self.sculpt_btns[name] = b
        bl.addStretch(1)
        outer.addWidget(bar)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.tree = QtWidgets.QTreeWidget(); self.tree.setObjectName("geTree")
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.itemSelectionChanged.connect(self._tree_sel)
        self.tree.setIndentation(12)
        split.addWidget(self.tree)
        self.canvas = GraphCanvas(self)
        split.addWidget(self.canvas)
        split.setStretchFactor(1, 1)
        split.setSizes([210, 900])
        outer.addWidget(split, 1)
        self.cids = []
        self._shown = None
        self.show_buffers = True
        self.locked_curves = set()
        self.sculpt_tool = None
        self.view_mode = "absolute"
        self.view_btns["absolute"].setChecked(True)

    @property
    def normalized(self):
        return self.view_mode == "normalized"

    @normalized.setter
    def normalized(self, on):
        self.view_mode = "normalized" if on else "absolute"

    def set_sculpt_tool(self, tool):
        """Grab / Smooth / Smear brush on the curves (the same button again turns it off)."""
        self.sculpt_tool = None if self.sculpt_tool == tool else tool
        for t, b in self.sculpt_btns.items():
            b.blockSignals(True); b.setChecked(t == self.sculpt_tool); b.blockSignals(False)
        self.canvas.update()

    def lock_curves(self, lock=True):
        """Maya H / J: lock / unlock the selected curves (in the list, or the ones with selected keys; all shown
        when nothing is selected). A locked curve's keys are not picked, moved or sculpted."""
        cids = {(ri, cid) for ri, cid, _i in self.canvas.sel_keys}
        sel_items = self.tree.selectedItems()
        for it in sel_items:
            d = it.data(0, QtCore.Qt.UserRole)
            if d is None:                          # an object row: all its curves
                for i in range(it.childCount()):
                    cd = it.child(i).data(0, QtCore.Qt.UserRole)
                    if cd:
                        cids.add(tuple(cd))
            elif len(d) == 2:
                cids.add(tuple(d))
        if not cids:
            cids = set(self.visible_cids())
        if lock:
            self.locked_curves |= cids
            self.canvas.sel_keys = {k for k in self.canvas.sel_keys if (k[0], k[1]) not in cids}
        else:
            self.locked_curves -= cids
        self.canvas.update()
        self.app.status.showMessage("%s %d curve(s)" % ("Locked" if lock else "Unlocked", len(cids)), 2000)

    def set_view_mode(self, mode):
        """Maya's Graph Editor views: 1 Absolute, 2 Stacked (each curve in its own lane, -1..1), 3 Normalized."""
        self.view_mode = mode
        for m, b in self.view_btns.items():
            b.blockSignals(True); b.setChecked(m == mode); b.blockSignals(False)
        self.canvas._pcache = {}
        self.canvas._push_view()
        self.canvas.frame_all(True)

    def _toggle_normalize(self):
        self.set_view_mode("absolute" if self.view_mode == "normalized" else "normalized")

    # compatibility: old code / tests used .list
    @property
    def list(self):
        return self.tree

    def refresh(self):
        s = self.app.scene
        cids = []
        for ri, name in self.app.selection:
            for cid in self.app.channels_of(ri, name):
                c = s.rigs[ri].curves.get(cid)
                if c and c.keys:
                    cids.append((ri, cid))
        if cids != self.cids:
            self.cids = cids
            self.tree.blockSignals(True)
            self.tree.clear()
            objs = {}
            for ri, cid in cids:
                node, attr = cid.split(".", 1)
                key = (ri, node)
                if key not in objs:
                    it = QtWidgets.QTreeWidgetItem([node])
                    it.setForeground(0, QtGui.QBrush(QtGui.QColor(225, 225, 225)))
                    it.setData(0, QtCore.Qt.UserRole, None)
                    self.tree.addTopLevelItem(it)
                    objs[key] = it
                ch = QtWidgets.QTreeWidgetItem([attr])
                ch.setForeground(0, QtGui.QBrush(axis_color(cid)))
                ch.setData(0, QtCore.Qt.UserRole, (ri, cid))
                objs[key].addChild(ch)
            self.tree.expandAll()
            self.tree.blockSignals(False)
            self._shown = None
            self.canvas.sel_keys = set()
            self.canvas.frame_all(True)
        self.update_stats()
        self.canvas.update()

    def _tree_sel(self):
        picked = []
        for it in self.tree.selectedItems():
            d = it.data(0, QtCore.Qt.UserRole)
            if d is None:                      # object row: all its channels
                for i in range(it.childCount()):
                    picked.append(tuple(it.child(i).data(0, QtCore.Qt.UserRole)))
            else:
                picked.append(tuple(d))
        self._shown = list(dict.fromkeys(picked)) or None
        self.canvas.update()

    def _buffer_targets(self):
        sel = {(ri, cid) for ri, cid, _ in self.canvas.sel_keys}
        return [(ri, cid) for ri, cid, *_ in self.canvas.curves() if not sel or (ri, cid) in sel]

    def buffer_snapshot(self):
        from ..core import buffercurves
        n = buffercurves.snapshot(self.app.scene, self._buffer_targets())
        self.app.status.showMessage("Buffer curve snapshot: %d curves" % n, 3000)
        self.canvas.update()

    def buffer_swap(self):
        from ..core import buffercurves
        self.app.scene.checkpoint()
        n = buffercurves.swap(self.app.scene, self._buffer_targets())
        self.app.status.showMessage("Swapped %d buffer curves" % n, 3000)
        self.app.pose_changed(True)
        self.app.refresh_panels()

    def visible_cids(self):
        if self._shown:
            return [c for c in self.cids if c in self._shown]
        return self.cids

    def update_stats(self):
        s = self.app.scene
        ts, vs = set(), set()
        for ri, cid, i in self.canvas.sel_keys:
            c = s.rigs[ri].curves.get(cid)
            if c is None or i >= len(c.keys):
                continue
            ch = s.rigs[ri].rig.channels[cid]
            ts.add(round(c.keys[i].t, 3)); vs.add(round(display_value(ch, c.keys[i].v), 4))
        for edit, vals in ((self.f_edit, ts), (self.v_edit, vs)):
            if not edit.hasFocus():
                edit.setText("" if not vals else ("%g" % next(iter(vals)) if len(vals) == 1 else "-"))

    def _apply_stats(self, what):
        s = self.app.scene
        txt = (self.f_edit if what == "t" else self.v_edit).text().strip()
        try:
            val = float(txt)
        except ValueError:
            return
        if not self.canvas.sel_keys:
            return
        s.checkpoint()
        touched = set()
        newsel = set()
        for ri, cid, i in self.canvas.sel_keys:
            c = s.rigs[ri].curves[cid]
            k = c.keys[i]
            ch = s.rigs[ri].rig.channels[cid]
            if what == "t":
                k.t = val
            else:
                k.v = math.radians(val) if ch.kind == "angle" else val
            touched.add((ri, cid)); newsel.add((ri, cid, k))
        for ri, cid in touched:
            c = s.rigs[ri].curves[cid]; c._sync(); c.recompute()
        self.canvas.sel_keys = {(ri, cid, s.rigs[ri].curves[cid].keys.index(k)) for ri, cid, k in newsel}
        s.invalidate()
        self.app.pose_changed(True)
        self.canvas.update()
