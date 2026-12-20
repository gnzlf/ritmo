"""Time Warp menu (Key > Time Warp, and the time slider's right-click menu)."""
from PySide6 import QtWidgets

from ..core import timewarp as tw


def _done(app, name=None):
    app._chan_cache = {}
    app.viewport.rebuild()
    app.outliner.rebuild()
    if name:
        show(app, name)
    else:
        app.set_selection([s for s in app.selection if s[0] < len(app.scene.rigs) and s[1] in app.scene.rigs[s[0]].rig.nodes])
    app.refresh_panels()
    app.timeline.update(); app.viewport.update()


def show(app, name):
    """Select a warp: its curve in the Graph Editor, Enable in the Channel Box."""
    r = tw.warp_rig(app.scene)
    app.set_selection([(app.scene.rigs.index(r), name)])
    app.toggle_dock("Graph Editor", True)


def _targets(app, whole):
    by = {}
    s = app.scene
    for ri, name in app.selection:
        r = s.rigs[ri]
        if getattr(r.rig, "is_warp_rig", False):
            continue
        by.setdefault(r.namespace, []).extend([] if whole and not getattr(r.rig, "is_model_rig", False) else app.channels_of(ri, name))
    return [{"ns": ns, "cids": sorted(set(c)) or None} for ns, c in by.items()]


def add(app, kind):
    """kind: "scene", "characters" (the selected controls' characters) or "controls" (only the selection)."""
    ts = None
    if kind != "scene":
        ts = _targets(app, kind == "characters")
        if not ts:
            app.status.showMessage("Select the controls or objects to warp first", 4000)
            return None
    elif any(w.get("scene") for w in app.scene.timewarps):
        show(app, next(w["name"] for w in app.scene.timewarps if w.get("scene")))       # Maya has one per scene
        return None
    name = tw.add(app.scene, ts, {"characters": "characterTimeWarp"}.get(kind))
    _done(app, name)
    app.status.showMessage("%s: move its keys in the Graph Editor (flat = hold, steep = fast)" % name, 7000)
    return name


def delete(app, name):
    tw.delete(app.scene, name); _done(app)


def bake(app, name, every_frame=False):
    tw.bake(app.scene, name, every_frame); _done(app)


def enable(app, name, on):
    tw.set_enabled(app.scene, name, on); _done(app, None)


def fill(app, menu):
    menu.clear()
    menu.addAction("Whole Scene", lambda: add(app, "scene"))
    menu.addAction("Selected Characters", lambda: add(app, "characters"))
    menu.addAction("Selected Controls / Objects Only", lambda: add(app, "controls"))
    if app.scene.timewarps:
        menu.addSeparator()
    for w in app.scene.timewarps:
        n = w["name"]
        what = "scene" if w.get("scene") else ", ".join(t["ns"] + ("" if t.get("cids") is None else " (%d channels)" % len(t["cids"]))
                                                        for t in w["targets"])
        m = menu.addMenu("%s  —  %s" % (n, what))
        m.addAction("Edit Curve", lambda n=n: show(app, n))
        a = m.addAction("Enable"); a.setCheckable(True); a.setChecked(tw.enabled(app.scene, n))
        a.triggered.connect(lambda on, n=n: enable(app, n, on))
        m.addSeparator()
        m.addAction("Apply to the Keys", lambda n=n: bake(app, n))
        m.addAction("Bake Every Frame", lambda n=n: bake(app, n, True))
        m.addAction("Delete", lambda n=n: delete(app, n))
