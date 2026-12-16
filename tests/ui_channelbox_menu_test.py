"""python tests/ui_channelbox_menu_test.py rig.rrig.json outdir [engine_rig.rrig.json]
Channel Box right-click menu (Maya): Key / Mute / Copy-Paste / Delete / Lock / Hide / Keyable / Break Connections,
the File References preference (lock edits on referenced attributes), Lock Reference, undo, save / open and the
export to Maya. With an engine rig exported from Maya: Unlock and Break Connections compile the rig again."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_NO_DIALOGS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
ENGINE = sys.argv[3] if len(sys.argv) > 3 else None
fails = []


def check(name, cond, extra=""):
    print("%-60s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def select_rows(cb, attrs):
    cb.clearSelection()
    for i, (ri, cid, an) in enumerate(cb.rows):
        a = cid.split(".", 1)[1] if cid else an[0]
        if a in attrs:
            for c in range(cb.columnCount()):
                it = cb.item(i, c)
                if it is not None:
                    it.setSelected(True)


def run():
    from ritmo.ui import channelbox_menu as M
    prev_pref = M.allow_ref_lock_edits()
    M.set_allow_ref_lock_edits(False)
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; inst = s.rigs[0]; cb = w.channelbox
    ctrl = inst.rig.controls[0].name
    w.set_selection([(0, ctrl)]); cb.rows = []; cb.refresh(); app.processEvents()
    attrs = [cid.split(".", 1)[1] for ri, cid, an in cb.rows
             if cid and inst.rig.channels[cid].kind not in ("bool", "enum")]
    a0, a1 = attrs[0], attrs[1]
    c0, c1 = "%s.%s" % (ctrl, a0), "%s.%s" % (ctrl, a1)

    menu = M.build_menu(cb)
    texts = [a.text() for a in menu.actions() if a.text()]
    for t in ("Key Selected", "Mute Selected", "Break Connections", "Lock Selected", "Unlock Selected",
              "Hide Selected", "Lock and Hide Selected", "Make Selected Nonkeyable", "Make Selected Keyable",
              "Copy Selected", "Paste Selected", "Delete Selected", "Select Connection", "Channel Names"):
        check("menu has %s" % t, t in texts)

    # key selected
    select_rows(cb, [a0]); s.frame = 1; s.set_value(0, c0, 2.0); M.key_selected(cb)
    check("Key Selected keys the channel", c0 in inst.curves and len(inst.curves[c0].keys) == 1)
    # mute
    s.frame = 10; s.set_value(0, c0, 5.0); s.set_key(0, [c0])
    s.frame = 1; M.mute(cb, True)
    check("Mute holds the value", c0 in inst.muted and abs(inst.channel_value(c0, 10) - 2.0) < 1e-6,
          "%.3f" % inst.channel_value(c0, 10))
    M.mute(cb, False)
    check("Unmute plays the curve again", not inst.muted and abs(inst.channel_value(c0, 10) - 5.0) < 1e-6)

    # lock: referenced attribute needs the File References preference
    select_rows(cb, [a1]); M.lock(cb, True)
    check("Lock refused without the preference (Maya)", not inst.is_locked(c1))
    M.set_allow_ref_lock_edits(True)
    M.lock(cb, True)
    check("Lock with the preference on", inst.is_locked(c1))
    v = s.current_value(0, c1); s.set_value(0, c1, v + 3.0)
    check("a locked channel keeps its value", abs(s.current_value(0, c1) - v) < 1e-6)
    s.set_key(0, [c1])
    check("a locked channel takes no keys", c1 not in inst.curves)
    cb.refresh()
    row = next(i for i, r in enumerate(cb.rows) if r[1] == c1)
    bg = cb.item(row, 1).background().color().getRgb()[:3]
    check("locked colour in the Channel Box", bg == tuple(cb.STATE_COLORS["locked"][0]), str(bg))
    s.undo(); cb.rows = []; cb.refresh()
    check("undo unlocks", not inst.is_locked(c1))
    s.redo()
    check("redo locks again", inst.is_locked(c1))
    M.lock(cb, False)
    check("Unlock Selected", not inst.is_locked(c1))

    # hide / unhide
    select_rows(cb, [a1]); M.hide(cb)
    check("Hide Selected takes the row out", all(r[1] != c1 for r in cb.rows))
    M.unhide_all(cb)
    check("Unhide Hidden Channels", any(r[1] == c1 for r in cb.rows))
    select_rows(cb, [a1]); M.lock(cb, True, hide=True)
    check("Lock and Hide", inst.is_locked(c1) and all(r[1] != c1 for r in cb.rows))
    M.unhide_all(cb); select_rows(cb, [a1]); M.lock(cb, False)

    # nonkeyable
    select_rows(cb, [a1]); M.keyable(cb, False)
    s.set_key(0, [c1])
    check("Nonkeyable: no keys, value still edits", c1 not in inst.curves and not inst.is_keyable(c1))
    M.keyable(cb, True)
    check("Make Keyable back", inst.is_keyable(c1))

    # copy / paste / delete
    select_rows(cb, [a0]); M.copy_selected(cb)
    M.delete_selected(cb)
    check("Delete Selected removes the keys", c0 not in inst.curves)
    M.paste_selected(cb)
    check("Paste Selected brings the curve back", c0 in inst.curves and len(inst.curves[c0].keys) == 2)
    # break connections on a keyed channel deletes its curve (Maya)
    M.break_connections(cb)
    check("Break Connections on keys deletes the curve", c0 not in inst.curves)

    # channel names
    M.set_names(cb, "long")
    check("Channel Names: Long", cb.item(0, 0).text() == cb.rows[0][1].split(".", 1)[1] if cb.rows[0][1] else True,
          cb.item(0, 0).text())
    M.set_names(cb, "nice")

    # Lock Reference: no edits at all
    w.toggle_dock("Reference Editor", True); w.ref_editor.rebuild(); app.processEvents()
    ed = w.ref_editor; ed.select(("rig", 0)); ed.set_locked(True)
    v = s.current_value(0, c0); s.set_value(0, c0, v + 1.0)
    check("Lock Reference: values do not change", abs(s.current_value(0, c0) - v) < 1e-6)
    select_rows(cb, [a1]); M.lock(cb, True)
    check("Lock Reference: no lock edits", c1 not in inst.attr_edits.get("lock", ()))
    check("Reference Editor marks it locked", "🔒" in ed.tree.topLevelItem(0).text(1))
    ed.set_locked(False)

    # save / open keep the edits; export carries them to Maya
    select_rows(cb, [a1]); M.lock(cb, True); select_rows(cb, [a0]); M.mute(cb, True)
    p = os.path.join(OUT, "cb_edits.toolanim"); s.save(p)
    w.open_scene(p); app.processEvents()
    i2 = w.scene.rigs[0]
    check("open keeps lock and mute", i2.is_locked(c1) and c0 in i2.muted)
    ep = os.path.join(OUT, "cb_edits.ranim.json"); w.scene.export_animation(ep)
    with open(ep) as fh:
        rd = json.load(fh)["rigs"][0]
    check("export to Maya carries the edits", c1 in rd.get("attrEdits", {}).get("lock", []) and c0 in rd.get("muted", []))

    if ENGINE:
        engine_checks(M)
    M.set_allow_ref_lock_edits(prev_pref)
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def engine_checks(M):
    w.new_scene() if hasattr(w, "new_scene") else None
    w.load_rig(ENGINE); app.processEvents()
    s = w.scene; ri = len(s.rigs) - 1; inst = s.rigs[ri]; cb = w.channelbox
    data = inst.rig.prog.compiler.data
    locked = conn = None
    for n in data["nodes"]:
        if not n.get("isControl"):
            continue
        for r in n.get("channelBox") or ():
            if locked is None and r[3] and r[2] == "free" and r[0].startswith("translate"):
                locked = (n["name"], r[0])
            if conn is None and r[2] == "connected" and not r[3] and r[5] in ("double", "distance", "angle", "bool"):
                conn = (n["name"], r[0])
    check("engine rig has a locked and a connected attribute", locked and conn, "%s %s" % (locked, conn))
    if not (locked and conn):
        return
    lc = "%s.%s" % locked
    w.set_selection([(ri, locked[0])]); cb.rows = []; cb.refresh(); app.processEvents()
    check("locked rig attribute is not a channel", lc not in inst.rig.channels)
    select_rows(cb, [locked[1]]); M.lock(cb, False)
    inst = s.rigs[ri]
    check("Unlock compiles the rig with it as a channel", lc in inst.rig.channels and lc in inst.attr_edits.get("unlock", []))
    s.set_value(ri, lc, 1.5); s.evaluate()
    check("the unlocked attribute animates", abs(s.current_value(ri, lc) - 1.5) < 1e-6)
    cc = "%s.%s" % conn
    w.set_selection([(ri, conn[0])]); cb.rows = []; cb.refresh(); app.processEvents()
    select_rows(cb, [conn[1]]); M.break_connections(cb)
    inst = s.rigs[ri]
    check("Break Connections frees a rig connection", cc in inst.rig.channels and cc in inst.attr_edits.get("break", []))
    s.undo(); inst = s.rigs[ri]
    check("undo puts the connection back", cc not in inst.rig.channels)


def safe_run():
    from ritmo.ui import channelbox_menu as M
    prev = M.allow_ref_lock_edits()
    try:
        run()
    except Exception:
        import traceback; traceback.print_exc()
        print("FAILED (exception)")
        app.exit(1)
    finally:
        M.set_allow_ref_lock_edits(prev)          # the user's own preference stays as it was


QtCore.QTimer.singleShot(300, safe_run)
sys.exit(app.exec())
