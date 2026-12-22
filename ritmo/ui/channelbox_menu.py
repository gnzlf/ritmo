"""Channel Box right-click menu and edits, like Maya's Channel Box > Edit menu.

Key Selected / Key All Keyable, Mute / Unmute (Selected / All), Cut / Copy / Paste / Delete Selected (keys),
Duplicate Values, Break Connections, Select Connection, Lock / Unlock / Hide / Lock and Hide Selected,
Unhide Hidden Channels, Make Selected Keyable / Nonkeyable, Channel Names (Nice / Long / Short).

Referenced attributes, like Maya's File References preference "Allow locking and unlocking edits on referenced
attributes": every rig comes from a referenced Maya file, so locking or unlocking its attributes needs that
preference on here (Windows > Settings/Preferences > File References, the only place to change it, as in Maya), and the same preference on in Maya when the
animation is applied there (ritmo_maya.import_attr_edits: Maya refuses otherwise). A locked reference (Reference
Editor > Lock Reference) takes no edits at all. Unlock, Make Keyable and Break Connections on rig attributes change
the rig itself: it compiles again with those edits (they are kept with the scene and sent to Maya).
"""
from PySide6 import QtCore, QtGui, QtWidgets

PREF_KEY = "references/allowLockEdits"
_CLIPBOARD = {}

SHORT = {"translateX": "tx", "translateY": "ty", "translateZ": "tz", "rotateX": "rx", "rotateY": "ry",
         "rotateZ": "rz", "scaleX": "sx", "scaleY": "sy", "scaleZ": "sz", "visibility": "v",
         "rotateOrder": "ro", "shearXY": "shxy", "shearXZ": "shxz", "shearYZ": "shyz"}


def allow_ref_lock_edits():
    v = QtCore.QSettings("toolanim", "toolanim").value(PREF_KEY, False)
    return v in (True, "true", "1", 1)


def set_allow_ref_lock_edits(on):
    QtCore.QSettings("toolanim", "toolanim").setValue(PREF_KEY, bool(on))


CURVE_PREF_KEY = "references/allowCurveEdits"


def allow_ref_curve_edits():
    """Maya's File References preference "Allow edits on referenced animation curves" (off by default)."""
    v = QtCore.QSettings("toolanim", "toolanim").value(CURVE_PREF_KEY, False)
    return v in (True, "true", "1", 1)


def set_allow_ref_curve_edits(on):
    QtCore.QSettings("toolanim", "toolanim").setValue(CURVE_PREF_KEY, bool(on))


def short_name(attr):
    if attr in SHORT:
        return SHORT[attr]
    return "".join([attr[0]] + [c.lower() for c in attr[1:] if c.isupper()]) if attr else attr


# ----------------------------------------------------------------------------- targets
def _row_info(cb, inst, node, attr):
    rows = cb._node_rows(inst, node) or []
    for r in rows:
        if r[0] == attr:
            return r
    return None


def targets(cb):
    """[(ri, node, attr, cid)] of the selected Channel Box rows on every selected object (Maya)."""
    attrs = []
    for r in sorted({i.row() for i in cb.selectedIndexes()}):
        if r < len(cb.rows):
            ri, cid, an = cb.rows[r]
            if cid is None and an and str(an[0]).startswith("__"):     # INPUTS header / history rows
                continue
            attrs.append(cid.split(".", 1)[1] if cid else an[0])
    out = []
    for ri, node in cb.app.selection:
        inst = cb.app.scene.rigs[ri]
        for a in attrs:
            if node in inst.rig.nodes:
                out.append((ri, node, a, "%s.%s" % (node, a)))
    return out


def all_channels(cb):
    out = []
    for ri, node in cb.app.selection:
        for cid in cb.app.channels_of(ri, node):
            out.append((ri, node, cid.split(".", 1)[1], cid))
    return out


def _msg(cb, text):
    st = getattr(cb.app, "status", None)
    if st is not None:
        st.showMessage(text, 8000)
    if hasattr(cb.app, "log"):
        try:
            cb.app.log(text)
        except Exception:
            pass


def _done(cb):
    cb.rows = []                                  # rebuild the rows (hidden / locked / new channels)
    cb.refresh()
    cb.app.pose_changed(True)
    if hasattr(cb.app, "timeline"):
        cb.app.timeline.update()


def _reload(cb, ris):
    """Compile the rigs again with their reference edits (unlock / keyable / break)."""
    if not ris:
        return
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        for ri in sorted(ris):
            inst = cb.app.scene.rigs[ri]
            cb.app.scene.reload_rig(ri, edits=inst.engine_edits())
        cb.app._chan_cache = {}
        if hasattr(cb.app, "viewport"):
            cb.app.viewport.rebuild()
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


def _ref_guard(cb, inst, what):
    if inst.ref_locked:
        _msg(cb, "%s: the reference %s is locked (Reference Editor > Unlock Reference)." % (what, inst.namespace))
        return False
    return True


# ----------------------------------------------------------------------------- actions
def key_selected(cb):
    cb.app.key_selected()


def key_all(cb):
    s = cb.app.scene
    s.checkpoint()
    by = {}
    for ri, _n, _a, cid in all_channels(cb):
        by.setdefault(ri, []).append(cid)
    for ri, cids in by.items():
        s.set_key(ri, cids)
    _done(cb)


def mute(cb, on, everything=False):
    s = cb.app.scene
    s.checkpoint()
    for ri, _n, _a, cid in (all_channels(cb) if everything else targets(cb)):
        inst = s.rigs[ri]
        if cid not in inst.rig.channels:
            continue
        if on and cid not in inst.muted:
            inst.muted[cid] = float(s.current_value(ri, cid))
        elif not on:
            inst.muted.pop(cid, None)
    s.invalidate()
    _done(cb)


def copy_selected(cb, cut=False):
    s = cb.app.scene
    _CLIPBOARD.clear()
    order = []
    for ri, node, a, cid in targets(cb):
        if (ri, node) != tuple(cb.app.selection[-1]):
            continue
        inst = s.rigs[ri]
        if cid not in inst.rig.channels:
            continue
        c = inst.curves.get(cid)
        _CLIPBOARD[a] = c.copy() if c is not None and c.keys else float(s.current_value(ri, cid))
        order.append(a)
    _CLIPBOARD["__order__"] = order
    if cut and order:
        delete_selected(cb)
    _msg(cb, "Copied %d channel(s)." % len(order))


def paste_selected(cb):
    s = cb.app.scene
    order = _CLIPBOARD.get("__order__") or []
    if not order:
        return
    s.checkpoint()
    tg = targets(cb) or all_channels(cb)
    by_obj = {}
    for ri, node, a, cid in tg:
        by_obj.setdefault((ri, node), []).append((a, cid))
    for (ri, node), lst in by_obj.items():
        inst = s.rigs[ri]
        for i, (a, cid) in enumerate(lst):
            src = _CLIPBOARD.get(a, _CLIPBOARD.get(order[i % len(order)]))
            if cid not in inst.rig.channels or not inst.is_keyable(cid) or src is None:
                continue
            if isinstance(src, float):
                s.set_value(ri, cid, src)
            else:
                inst.curves[cid] = src.copy()
    s.invalidate()
    _done(cb)


def delete_selected(cb):
    """Maya: deletes the keys (animation curves) of the selected channels."""
    s = cb.app.scene
    s.checkpoint()
    for ri, _n, _a, cid in targets(cb):
        inst = s.rigs[ri]
        if cid not in inst.rig.channels or inst.is_locked(cid):
            continue
        v = float(s.current_value(ri, cid))
        if inst.curves.pop(cid, None) is not None and inst.active == 0:
            inst.static[cid] = v
    s.invalidate()
    _done(cb)


def duplicate_values(cb):
    """The values of the selected channels from the lead object (the one the Channel Box shows) to the others."""
    s = cb.app.scene
    if len(cb.app.selection) < 2:
        _msg(cb, "Duplicate Values: select two or more objects (the last one gives its values).")
        return
    lead = tuple(cb.app.selection[-1])
    tg = targets(cb)
    vals = {a: float(s.current_value(ri, cid)) for ri, node, a, cid in tg
            if (ri, node) == lead and cid in s.rigs[ri].rig.channels}
    s.checkpoint()
    for ri, node, a, cid in tg:
        if (ri, node) != lead and a in vals and cid in s.rigs[ri].rig.channels:
            s.set_value(ri, cid, vals[a], autokey=cb.app.autokey)
    _done(cb)


def break_connections(cb):
    s = cb.app.scene
    s.checkpoint()
    eng = set()
    msgs = []
    for ri, node, a, cid in targets(cb):
        inst = s.rigs[ri]
        if not _ref_guard(cb, inst, "Break Connections"):
            return
        if inst.is_locked(cid):
            msgs.append("%s is locked" % cid)
            continue
        shot = ((getattr(inst, "driven", None) or {}).get(node) or {}).get("cb") or {}
        if a in shot:
            msgs.append("%s is driven by the Maya shot (break it there)" % cid)
            continue
        info = _row_info(cb, inst, node, a)
        if cid in inst.rig.channels and (info is None or info[2] in ("free", "nonkeyable", "blend")):
            removed = False
            v = float(s.current_value(ri, cid))
            for lc in inst.layer_curves:                 # Maya deletes the animation curve
                removed = lc.pop(cid, None) is not None or removed
            inst.muted.pop(cid, None)
            inst.static[cid] = v
            if not removed:
                msgs.append("%s has no connection" % cid)
            continue
        if info is None or info[2] in ("free", "nonkeyable"):
            msgs.append("%s has no connection" % cid)
            continue
        if info[3]:
            msgs.append("%s is locked in the rig file: unlock it first" % cid)
            continue
        inst.set_edit("break", [cid])
        eng.add(ri)
    _reload(cb, eng)
    s.invalidate()
    _done(cb)
    if msgs:
        _msg(cb, "Break Connections: " + "; ".join(msgs[:6]))


def select_connection(cb):
    for ri, node, a, cid in targets(cb)[:1]:
        inst = cb.app.scene.rigs[ri]
        info = _row_info(cb, inst, node, a)
        src = info[6] if info else ""
        if src and src in inst.rig.nodes and any(n.name == src for n in getattr(inst.rig, "controls", [])):
            cb.app.set_selection([(ri, src)])
            return
        _msg(cb, "%s: %s" % (cid, ("input from %s (not a control)" % src) if src else "no input connection"))


def lock(cb, on, hide=False):
    s = cb.app.scene
    s.checkpoint()
    allow = allow_ref_lock_edits()
    eng = set()
    refused = []
    for ri, node, a, cid in targets(cb):
        inst = s.rigs[ri]
        if not _ref_guard(cb, inst, "Lock" if on else "Unlock"):
            return
        if hide:
            inst.set_edit("hide", [cid])
        info = _row_info(cb, inst, node, a)
        rig_locked = bool(info and info[3])               # locked in the referenced rig file
        if on:
            if cid in inst.attr_edits.get("unlock", ()):  # unlocked here before: back as the rig had it
                inst.set_edit("unlock", [cid], False)
                if not s.fast_unlock(ri, cid, False):
                    eng.add(ri)
            elif not rig_locked:
                if not allow:
                    refused.append(cid)
                    continue
                inst.set_edit("lock", [cid])
        else:
            if cid in inst.attr_edits.get("lock", ()):
                if not allow:
                    refused.append(cid)
                    continue
                inst.set_edit("lock", [cid], False)
            elif rig_locked:
                if not allow:
                    refused.append(cid)
                    continue
                inst.set_edit("unlock", [cid])
                if not s.fast_unlock(ri, cid, True):     # no compile when the value is a plain slot (instant)
                    eng.add(ri)
    _reload(cb, eng)
    _done(cb)
    if refused:
        _msg(cb, "Cannot %s %s: it is a referenced attribute. Turn on Windows > Settings/Preferences > File "
                 "References > Allow Locking and Unlocking Edits on Referenced Attributes (and the same File "
                 "References preference in Maya)." % ("lock" if on else "unlock", ", ".join(refused[:4])))


def hide(cb):
    s = cb.app.scene
    s.checkpoint()
    for ri, _n, _a, cid in targets(cb):
        s.rigs[ri].set_edit("hide", [cid])
    cb.clearSelection()
    _done(cb)


def unhide_all(cb):
    s = cb.app.scene
    s.checkpoint()
    for ri, _node in cb.app.selection:
        inst = s.rigs[ri]
        inst.attr_edits.pop("hide", None)
    _done(cb)


def keyable(cb, on):
    s = cb.app.scene
    s.checkpoint()
    eng = set()
    for ri, node, a, cid in targets(cb):
        inst = s.rigs[ri]
        if not _ref_guard(cb, inst, "Make Keyable" if on else "Make Nonkeyable"):
            return
        info = _row_info(cb, inst, node, a)
        rig_nonkeyable = bool(info and info[2] == "nonkeyable")
        if on:
            if cid in inst.attr_edits.get("nonkeyable", ()):
                inst.set_edit("nonkeyable", [cid], False)
            elif rig_nonkeyable or cid not in inst.rig.channels:
                inst.set_edit("keyable", [cid])
                eng.add(ri)
        else:
            if cid in inst.attr_edits.get("keyable", ()):
                inst.set_edit("keyable", [cid], False)
                eng.add(ri)
            else:
                inst.set_edit("nonkeyable", [cid])
    _reload(cb, eng)
    _done(cb)


def set_names(cb, mode):
    cb.name_mode = mode
    QtCore.QSettings("toolanim", "toolanim").setValue("channelBox/names", mode)
    cb.rows = []
    cb.refresh()


# ----------------------------------------------------------------------------- menu
def build_menu(cb):
    m = QtWidgets.QMenu(cb)
    has = bool(targets(cb))

    def a(text, fn, enabled=True, checked=None):
        act = m.addAction(text, lambda: fn(cb))
        act.setEnabled(enabled)
        if checked is not None:
            act.setCheckable(True); act.setChecked(checked)
        return act
    a("Key Selected", key_selected, has)
    a("Key All Keyable", key_all)
    m.addSeparator()
    a("Mute Selected", lambda c: mute(c, True), has)
    a("Mute All", lambda c: mute(c, True, True))
    a("Unmute Selected", lambda c: mute(c, False), has)
    a("Unmute All", lambda c: mute(c, False, True))
    m.addSeparator()
    a("Cut Selected", lambda c: copy_selected(c, True), has)
    a("Copy Selected", copy_selected, has)
    a("Paste Selected", paste_selected, bool(_CLIPBOARD.get("__order__")))
    a("Delete Selected", delete_selected, has)
    m.addSeparator()
    a("Duplicate Values", duplicate_values, has and len(cb.app.selection) > 1)
    a("Break Connections", break_connections, has)
    a("Select Connection", select_connection, has)
    m.addSeparator()
    a("Lock Selected", lambda c: lock(c, True), has)
    a("Unlock Selected", lambda c: lock(c, False), has)
    a("Hide Selected", hide, has)
    a("Lock and Hide Selected", lambda c: lock(c, True, hide=True), has)
    a("Unhide Hidden Channels", unhide_all)
    m.addSeparator()
    a("Make Selected Nonkeyable", lambda c: keyable(c, False), has)
    a("Make Selected Keyable", lambda c: keyable(c, True), has)
    m.addSeparator()
    nm = m.addMenu("Channel Names")
    for mode in ("Nice", "Long", "Short"):
        act = nm.addAction(mode, lambda _=False, md=mode.lower(): set_names(cb, md))
        act.setCheckable(True); act.setChecked(getattr(cb, "name_mode", "nice") == mode.lower())
    return m
