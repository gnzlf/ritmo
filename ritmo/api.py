"""toolanim scripting API.

    import toolanim as ta            # inside toolanim: Windows > Script, the Command Line, or any .py you run
    ta.select("hero:FKShoulder_L")
    ta.set_attr("hero:FKShoulder_L.rotateZ", 45, key=True)
    for f in ta.key_times():         # keys of the selected controls
        print(f, ta.get_attr("hero:FKShoulder_L.rz", frame=f))

Names work like Maya:
  * control:   "namespace:Control"  (the namespace is the rig name in the Outliner; it may be left out when
               only one rig has a control with that name)
  * attribute: "namespace:Control.rotateX"; Maya short names work too (tx ty tz rx ry rz sx sy sz v).
  * rotations are in degrees, translations in scene units, like Maya's Channel Box.
Commands that take `targets` accept a control, an attribute, or a list of them; None means the selection.
Every editing command is one undo step (group several with `with ta.undo_chunk():`).

Outside the program (no window) the same commands work on a scene of their own:
    from ritmo import api as ta
    ta.load_rig("hero.rrig.json"); ta.set_key("hero:Root_M.tx", frame=10, value=5); ta.save_scene("shot.toolanim")

`ta.commands()` lists every command, `ta.help("set_key")` documents one. docs/API.md is generated from this file.
"""
import contextlib
import fnmatch
import math
import os

__all__ = []
_REGISTRY = {}          # name -> (category, function)
_STATE = {"app": None, "scene": None, "chunk": 0}

CATEGORIES = ["Scene", "Rigs and controls", "Selection", "Time", "Attributes", "Keys", "Animation layers",
              "World space", "Constraints", "Deform", "Tools", "Poses", "Viewport and UI", "Undo", "Help"]

SHORT = {"tx": "translateX", "ty": "translateY", "tz": "translateZ", "rx": "rotateX", "ry": "rotateY",
         "rz": "rotateZ", "sx": "scaleX", "sy": "scaleY", "sz": "scaleZ", "v": "visibility"}
ROTATE_ORDERS = ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"]
TANGENTS = ["auto", "spline", "clamped", "linear", "flat", "step", "fixed"]


def command(category):
    def deco(fn):
        _REGISTRY[fn.__name__] = (category, fn)
        __all__.append(fn.__name__)
        return fn
    return deco


class ToolanimError(Exception):
    """Raised for a name that does not exist, an ambiguous name, or a bad argument."""


# ----------------------------------------------------------------------------- plumbing
def attach(scene=None, app=None):
    """Bind the API to a scene (and the main window when there is one). toolanim does this itself."""
    _STATE["app"] = app
    _STATE["scene"] = scene if scene is not None else (app.scene if app is not None else None)


def _app():
    return _STATE["app"]


def _scene():
    a = _STATE["app"]
    if a is not None:
        return a.scene
    if _STATE["scene"] is None:
        from .core.scene import Scene
        _STATE["scene"] = Scene()
    return _STATE["scene"]


def _checkpoint():
    if _STATE["chunk"] == 0:
        _scene().checkpoint()


def _changed(final=True):
    a = _app()
    if a is not None and _STATE["chunk"] == 0:
        a.pose_changed(final)


def _rig_index(ns):
    for i, r in enumerate(_scene().rigs):
        if r.namespace == ns:
            return i
    raise ToolanimError("no rig %r (rigs: %s)" % (ns, ", ".join(r.namespace for r in _scene().rigs) or "none"))


def _ctrl(name):
    """'ns:Control' -> (rig index, control)."""
    s = _scene()
    if isinstance(name, tuple):
        return name
    ns, _, c = name.rpartition(":")
    if ns:
        ri = _rig_index(ns)
        if c not in s.rigs[ri].rig.nodes:
            raise ToolanimError("%r has no control %r" % (ns, c))
        return ri, c
    hits = [i for i, r in enumerate(s.rigs) if c in r.rig.nodes]
    if not hits:
        raise ToolanimError("no control %r in the scene" % c)
    if len(hits) > 1:
        raise ToolanimError("%r exists in several rigs (%s): write 'rig:%s'" % (c, ", ".join(s.rigs[i].namespace for i in hits), c))
    return hits[0], c


def _attr(name):
    """'ns:Control.attr' -> (rig index, channel id)."""
    node, _, a = name.rpartition(".")
    if not node:
        raise ToolanimError("%r is not an attribute (write 'Control.rotateX')" % name)
    ri, c = _ctrl(node)
    cid = "%s.%s" % (c, SHORT.get(a, a))
    if cid not in _scene().rigs[ri].rig.channels:
        raise ToolanimError("%s has no animatable attribute %r" % (_full(ri, c), a))
    return ri, cid


def _full(ri, ctrl):
    return "%s:%s" % (_scene().rigs[ri].namespace, ctrl)


def _is_angle(ri, cid):
    return getattr(_scene().rigs[ri].rig.channels[cid], "kind", "") == "angle"


def _to_internal(ri, cid, v):
    return math.radians(v) if _is_angle(ri, cid) else float(v)


def _to_user(ri, cid, v):
    return math.degrees(v) if _is_angle(ri, cid) else float(v)


def _chans(ri, ctrl):
    rig = _scene().rigs[ri].rig
    return [c for c in ("%s.%s" % (ctrl, a) for a in rig.nodes[ctrl].attrs) if c in rig.channels]


def _targets(targets):
    """-> [(rig index, channel id)] for controls / attributes / lists; None = selected controls."""
    if targets is None:
        a = _app()
        sel = a.selection if a is not None else _STATE.get("selection", [])
        return [(ri, cid) for ri, c in sel for cid in _chans(ri, c)]
    if isinstance(targets, str):
        targets = [targets]
    out = []
    for t in targets:
        if isinstance(t, str) and "." in t.rpartition(":")[2]:
            out.append(_attr(t))
        else:
            ri, c = _ctrl(t)
            out += [(ri, cid) for cid in _chans(ri, c)]
    return out


def _by_rig(pairs):
    by = {}
    for ri, cid in pairs:
        by.setdefault(ri, [])
        if cid not in by[ri]:
            by[ri].append(cid)
    return by


def _frame(frame):
    return _scene().frame if frame is None else frame


# ============================================================================= Scene
@command("Scene")
def open_scene(path):
    """Open a toolanim scene (.toolanim) or a Maya scene (.ma / .mb, needs Maya installed)."""
    a = _app()
    if a is not None:
        a.open_scene(path)
    elif path.lower().endswith((".ma", ".mb")):
        open_maya_scene(path)
    else:
        _scene().load(path)


@command("Scene")
def save_scene(path=None):
    """Save the scene (to `path`, or where it was last saved). Returns the path."""
    s = _scene()
    p = path or s.path
    if not p:
        raise ToolanimError("the scene was never saved: give a path")
    s.save(p)
    return p


@command("Scene")
def scene_path():
    """Path of the current scene file, or None."""
    return _scene().path


@command("Scene")
def open_maya_scene(path):
    """Open a Maya animation scene: its referenced rigs, animation, sets, props and cameras."""
    a = _app()
    if a is not None:
        return a.import_maya_shot(path)
    from . import mayashot
    res = mayashot.open_maya_scene(path, progress=lambda m: None)
    s = _scene()
    for ns, rig in res.get("rig_files", []):
        s.add_rig(rig, ns)
    s.import_animation(res["anim"])
    return [ns for ns, _ in res.get("rig_files", [])]


@command("Scene")
def load_rig(path, namespace=None):
    """Load a rig (.rrig.json exported from Maya). Returns its namespace."""
    a = _app()
    if a is not None:
        a.load_rig(path, namespace=namespace)
        return a.scene.rigs[-1].namespace
    return _scene().add_rig(path, namespace).namespace


@command("Scene")
def reference_set(path):
    """Reference an environment / prop (FBX, Alembic, USD)."""
    a = _app()
    if a is None:
        return _scene().add_set(path)
    a.reference_set(path)


@command("Scene")
def import_animation(path, rig=None):
    """Apply a .ranim.json (from toolanim or Maya) to the rigs it names, or to `rig`. Returns (rigs, channels, missing)."""
    _checkpoint()
    res = _scene().import_animation(path, None if rig is None else _rig_index(rig))
    _changed()
    return res


@command("Scene")
def export_maya_scene(path):
    """Write a Maya scene (.ma / .mb) ready to open: the Maya shot this came from (or a new scene), every rig and
    set referenced with its namespace and the animation applied. Needs Maya. Only `path` is written."""
    from . import mayashot
    return mayashot.build_maya_scene(_scene(), path)


@command("Scene")
def export_animation(path):
    """Export the animation for Maya (.ranim.json; in Maya: ritmo_maya.import_animation())."""
    _scene().export_animation(path)
    return path


# ============================================================================= Rigs and controls
@command("Rigs and controls")
def rigs():
    """Namespaces of the rigs in the scene."""
    return [r.namespace for r in _scene().rigs]


@command("Rigs and controls")
def controls(rig=None, pattern="*"):
    """Controls as 'namespace:Control', of one rig or all, filtered by a wildcard ('*IK*', 'FK*_L')."""
    out = []
    for ri, r in enumerate(_scene().rigs):
        if rig is not None and r.namespace != rig:
            continue
        out += [_full(ri, n.name) for n in r.rig.controls if fnmatch.fnmatchcase(n.name, pattern)]
    return out


@command("Rigs and controls")
def exists(name):
    """True when a control or attribute with that name exists."""
    try:
        (_attr if "." in name.rpartition(":")[2] else _ctrl)(name)
        return True
    except ToolanimError:
        return False


@command("Rigs and controls")
def attributes(control):
    """Animatable attributes of a control (long names: translateX, rotateY, ikFkBlend...)."""
    ri, c = _ctrl(control)
    return [cid.split(".", 1)[1] for cid in _chans(ri, c)]


@command("Rigs and controls")
def attribute_info(attr):
    """{'type', 'min', 'max', 'default', 'enum', 'nice'} of an attribute (angles in degrees)."""
    ri, cid = _attr(attr)
    ch = _scene().rigs[ri].rig.channels[cid]
    conv = (lambda v: None if v is None else _to_user(ri, cid, v))
    return {"type": ch.kind, "min": conv(ch.minv), "max": conv(ch.maxv), "default": conv(ch.default),
            "enum": list(ch.enum) if getattr(ch, "enum", None) else None, "nice": getattr(ch, "nice", cid)}


@command("Rigs and controls")
def parent(control):
    """Parent node of a control (inside its rig), or None."""
    ri, c = _ctrl(control)
    p = _scene().rigs[ri].rig.nodes[c].parent
    return None if p is None else _full(ri, p.name)


@command("Rigs and controls")
def mirror_name(control):
    """The control on the other side ('FKArm_L' -> 'FKArm_R'), or None."""
    from .core.tools import mirror_name as mn
    ri, c = _ctrl(control)
    m = mn(c)
    return _full(ri, m) if m and m in _scene().rigs[ri].rig.nodes else None


@command("Scene")
def references():
    """The Maya files this scene references: {'shot': Maya scene, 'rigs': {namespace: Maya rig file}, 'sets': [...]}"""
    s = _scene()
    return {"shot": (s.maya_reference or {}).get("scene"),
            "rigs": {r.namespace: r.source for r in s.rigs},
            "sets": [st.get("source") or st.get("path") for st in s.sets]}


@command("Scene")
def unload_reference(rig):
    """Unload a rig: hidden and not evaluated (lighter), its animation is kept (Maya: Unload Reference)."""
    _scene().set_rig_loaded(_rig_index(rig), False)
    _refresh_refs()


@command("Scene")
def load_reference(rig):
    """Load an unloaded rig again."""
    _scene().set_rig_loaded(_rig_index(rig), True)
    _refresh_refs()


@command("Scene")
def reload_reference(rig, maya_file=None):
    """Read a rig again from its Maya file (or from `maya_file`, e.g. a new version), keeping the animation."""
    from . import mayashot
    s = _scene()
    ri = _rig_index(rig)
    src = maya_file or s.rigs[ri].source
    path = s.rigs[ri].path
    if src and os.path.exists(src) and not src.endswith(".rrig.json"):
        path, _c = mayashot.export_rig_cached(src)
    elif src and src.endswith(".rrig.json"):
        path = src
    _checkpoint()
    s.reload_rig(ri, path, src)
    a = _app()
    if a is not None:
        a.viewport.rebuild(); a._after_load_light()
    _refresh_refs()


def _refresh_refs():
    a = _app()
    if a is not None:
        a.ref_editor.rebuild(); a.outliner.rebuild(); a.viewport.update()


@command("Tools")
def create_deformer(type, targets=None, name=None):
    """Make a deformer like Maya's Deform menu: bend, twist, flare, sine, squash, wave (nonLinear), cluster or
    deltaMush. targets: ["rig:mesh", ...] (or just "mesh"); None = the selected geometry, else every mesh of the selected
    characters. Returns the name of its handle control ("deformers:bend1"): animate it with set_attr / set_key."""
    s = _scene()
    tg = []
    for t in (targets or []):
        ns, _, mesh = t.rpartition(":")
        hit = s._target(ns, mesh)
        if hit is None:                               # outliner names ("body_geo") or shape names, any character
            import re as _re
            short = lambda n: _re.sub(r"_?Shape(Deformed)?\d*$", "", n or "")
            hit = next(((ri, mi) for ri, r in enumerate(s.rigs) if not ns or r.namespace == ns
                        for mi, m in enumerate(r.rig.meshes) if mesh in (m.get("name"), short(m.get("name")))), None)
        if hit is None:
            raise ToolanimError("no mesh %r" % t)
        tg.append(hit)
    a = _app()
    if not tg:
        if a is None:
            raise ToolanimError("give targets ('rig:mesh')")
        tg = a._deformer_targets()
    _n = s.add_deformer(type, tg, name)
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild()
    return "deformers:" + _n


@command("Keys")
def stepped_preview(on=True):
    """Blocking: show every character with its keys held (no interpolation) without changing tangents."""
    a = _app()
    if a is not None:
        a.set_stepped_preview(bool(on))
    else:
        _scene().set_stepped_preview(bool(on))


@command("Keys")
def smooth_keys(targets=None, strength=0.5, iterations=1):
    """Pull interior keys toward their neighbours (removes jitter). Returns the number of keys changed."""
    from .core import keytools
    _checkpoint()
    s = _scene()
    n = 0
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if c is not None:
            n += keytools.smooth(c, strength, iterations=iterations)
    s.invalidate()
    _changed()
    return n


@command("Keys")
def simplify_curves(targets=None, tolerance=0.01):
    """Remove the keys a curve does not need (stays within tolerance on every frame). Returns keys removed."""
    from .core import keytools
    _checkpoint()
    s = _scene()
    n = 0
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if c is not None:
            n += keytools.simplify(c, tolerance)
    s.invalidate()
    _changed()
    return n


@command("Keys")
def offset_keys_progressive(controls, step=2):
    """Overlap: controls[i] keys move by i * step frames (controls in chain order)."""
    from .core import keytools
    _checkpoint()
    s = _scene()
    items = []
    for name in controls:
        ri, c = _ctrl(name)
        items.append([s.rigs[ri].curves[x] for x in s.rigs[ri].curves if x.startswith(c + ".") and s.rigs[ri].curves[x].keys])
    keytools.offset_progressive(items, step)
    s.invalidate()
    _changed()


@command("Scene")
def export_obj(path, nodes=None, frame=None):
    """Write the characters' deformed meshes and the polygon models of a frame as an OBJ (nodes: namespaces /
    model names to keep; None = everything)."""
    import numpy as np
    s = _scene()
    f = s.frame if frame is None else frame
    snaps = s.snapshot(f)
    want = set(n.split(":")[0] for n in nodes) if nodes else None
    lines = ["# toolanim %s frame %s" % (__import__("ritmo").__version__, f)]
    base = 1
    for ri, inst in enumerate(s.rigs):
        if getattr(inst.rig, "is_model_rig", False) or any(getattr(inst.rig, k, False) for k in ("is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig")):
            continue
        if want is not None and inst.namespace not in want:
            continue
        for mi, m in enumerate(inst.rig.meshes):
            P = np.asarray(snaps[ri]["mesh"][mi])
            if P.ndim != 2 or len(P) != m["n"]:
                continue
            lines.append("o %s:%s" % (inst.namespace, m.get("name", "mesh%d" % mi)))
            lines += ["v %.6f %.6f %.6f" % tuple(p) for p in P]
            T = np.asarray(m["tris"]).reshape(-1, 3) + base
            lines += ["f %d %d %d" % tuple(t) for t in T]
            base += len(P)
    if getattr(s, "models", None):
        from .core import polymesh as pm
        mr = s.model_rig()
        mri = s.rigs.index(mr) if mr is not None else None
        for mdl in s.models:
            if want is not None and mdl["name"] not in want:
                continue
            W = np.asarray(snaps[mri]["ctrl"].get(mdl["name"], np.identity(4))) if mri is not None else np.identity(4)
            mesh = pm.PolyMesh.from_dict(mdl["mesh"])
            P = (np.c_[mesh.points, np.ones(len(mesh.points))] @ W)[:, :3]
            lines.append("o %s" % mdl["name"])
            lines += ["v %.6f %.6f %.6f" % tuple(p) for p in P]
            lines += ["f " + " ".join(str(v + base) for v in fc) for fc in mesh.faces]
            base += len(P)
    from .io import sets as setio, importgeo, setxform
    for si, st in enumerate(getattr(s, "sets", None) or []):      # referenced / imported sets, where they are
        if want is not None and st.get("name") not in want and st.get("node") not in want:
            continue
        try:
            meshes = setio.load(st["path"])[0]
        except Exception:
            continue
        skip = set(st.get("exclude") or ())
        for md in meshes:
            if md.get("path", md.get("name")) in skip or not setxform.visible(s, si, md, f):
                continue
            mm = importgeo.model_mesh(md)
            cv = md.get("corner_vert")
            if cv is None or len(cv) != len(md["points"]):
                _u, cv = np.unique(np.round(np.asarray(md["points"], float), 6), axis=0, return_inverse=True)
            cv = np.asarray(cv, np.int64).reshape(-1)
            V = np.zeros((len(mm["points"]), 3))
            V[cv] = setxform.corner_points(s, md, f)
            W = setxform.object_matrix(s, si, md, f, snaps)
            P = (np.c_[V, np.ones(len(V))] @ W)[:, :3]
            lines.append("o %s:%s" % (st.get("name", "set"), importgeo.base_name(md)))
            lines += ["v %.6f %.6f %.6f" % tuple(p) for p in P]
            lines += ["f " + " ".join(str(v + base) for v in fc) for fc in mm["faces"]]
            base += len(P)
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


@command("Scene")
def export_alembic(path, start=None, end=None, step=1.0, selection=False, uv=True, normals=True,
                   strip_namespaces=False):
    """Write an Alembic cache (.abc) of the characters' deformed meshes and the polygon models, without Maya
    (Cache > Alembic Cache > Export All / Selection). start / end: frames (None = the playback range).
    Returns {"file", "frames", "meshes", "samples"}."""
    from .io import alembic_write
    s = _scene()
    roots = None
    if selection:
        a = _app()
        from .ui.alembic_export import selection_roots
        roots = selection_roots(a) if a is not None else None
    o = {"range": 3, "start": s.start if start is None else start, "end": s.end if end is None else end,
         "step": step, "uvWrite": uv, "noNormals": not normals, "stripNamespaces": strip_namespaces}
    return alembic_write.export_scene(s, path, o, roots)


@command("Scene")
def export_crowd_c4d(path, max_steps=12):
    """Write the crowd for Cinema 4D (Crowd > Export Crowd for Cinema 4D): `path` is the .py script to run there,
    the Alembic caches go to an "abc" folder next to it. max_steps: time offsets kept per variant and clip (0 = all).
    Returns {"file", "agents", "characters", "caches", "exact"}."""
    from .io import crowd_c4d
    return crowd_c4d.export(_scene(), path, max_steps)


@command("Tools")
def create_nurbs(kind="sphere", size=1.0, position=None, **params):
    """Maya Create > NURBS Primitives: "sphere", "cylinder", "cone", "plane", "torus", "circle" (Maya defaults
    times size; params: sections / spans / r / hr / w / lr / pu / pv). Returns "models:NAME"."""
    s = _scene()
    name = s.add_nurbs(kind, size=size, t=position, **params)
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild()
    return "models:" + name


@command("Tools")
def create_curve(points, degree=3, ep=False):
    """Maya CV Curve Tool (points are the CVs) or EP Curve Tool (ep=True: the curve passes through them).
    Returns "models:NAME"."""
    s = _scene()
    name = s.add_curve(points, degree=degree, ep=ep)
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild()
    return "models:" + name


@command("Tools")
def create_polygon(kind="cube", size=1.0, position=None, **params):
    """Maya Create > Polygon Primitives: "cube", "sphere", "cylinder", "cone", "plane", "torus" (Maya default
    proportions times size; params such as sx / sa / sh subdivide). Returns "models:NAME"."""
    s = _scene()
    name = s.add_model(kind, size=size, t=position, **params)
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild()
    return "models:" + name


@command("Tools")
def edit_mesh(model, operation, components=None, **options):
    """Modelling on a model: operation = "extrude" (faces, offset=), "inset" (faces, amount=), "bevel" (edges as
    (a, b), width=), "loop" (an edge), "delete" (faces), "mirror" (axis=), "smooth" (levels=), "merge" (tol=).
    Returns the number of faces."""
    from .core import polymesh as pm
    s = _scene()
    name = model.split(":")[-1]
    m = s.model(name)
    if m is None:
        raise ToolanimError("no model %r" % model)
    mesh = pm.PolyMesh.from_dict(m["mesh"])
    comps = list(components or [])
    if operation == "extrude":
        mesh, _ = pm.extrude(mesh, comps, options.get("offset", 0.0), options.get("keep_together", True))
    elif operation == "inset":
        mesh, _ = pm.inset(mesh, comps, options.get("amount", 0.2))
    elif operation == "bevel":
        mesh = pm.bevel(mesh, [tuple(e) for e in comps], options.get("width", 0.1))
    elif operation == "loop":
        mesh = pm.insert_edge_loop(mesh, tuple(comps[0]), options.get("t", 0.5))
    elif operation == "delete":
        mesh = pm.delete_faces(mesh, comps)
    elif operation == "mirror":
        mesh = pm.mirror(mesh, options.get("axis", 0))
    elif operation == "smooth":
        mesh = pm.smooth(mesh, options.get("levels", 1))
    elif operation == "merge":
        mesh = pm.merge_vertices(mesh, options.get("tol", 1e-4))
    else:
        raise ToolanimError("operations: extrude, inset, bevel, loop, delete, mirror, smooth, merge")
    s.set_model_mesh(name, mesh)
    _changed()
    return len(mesh.faces)


@command("Tools")
def create_light(type="directional", position=None, rotation=None, intensity=1.0, color=(1.0, 1.0, 1.0)):
    """Maya Create > Lights: "ambient", "directional", "point" or "spot" (shines down its -Z). Returns
    "lights:NAME": move / key it with set_attr / set_key (intensity, colorR/G/B, coneAngle, emitShadows...)."""
    s = _scene()
    name = s.add_light(type, t=position, r=rotation, params={"intensity": float(intensity), "colorR": color[0],
                                                               "colorG": color[1], "colorB": color[2]})
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild(); a.set_use_all_lights(True)
    return "lights:" + name


@command("Tools")
def lights():
    """Lights in the scene: [{"name", "type"}]."""
    return [{"name": "lights:" + L["name"], "type": L["type"]} for L in _scene().lights]


@command("Tools")
def delete_light(name):
    """Remove a light."""
    _scene().delete_light(name.split(":")[-1])
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.viewport.rebuild(); a.outliner.rebuild()


@command("Viewport and UI")
def use_all_lights(on=True):
    """Maya Lighting > Use All Lights (7): shade with the scene's lights (and their shadows)."""
    a = _app()
    if a is not None:
        a.set_use_all_lights(on)


@command("Constraints")
def create_constraint(type, targets, driven, maintain_offset=True):
    """Maya-style constraint (parent, point, orient, scale): `driven` ("rig:control") follows `targets`
    (["rig:control_or_joint", ...]). Returns the constraint node ("constraints:NAME") with keyable weights
    w0, w1... and blend."""
    s = _scene()
    if isinstance(targets, str):
        targets = [targets]
    dr = _ctrl(driven)
    tg = [_ctrl(t) for t in targets]
    _n = s.add_constraint(type, dr, tg, maintain_offset=maintain_offset)
    a = _app()
    if a is not None:
        a._after_constraints()
    return "constraints:" + _n


@command("Constraints")
def constraints():
    """Constraints in the scene: [{"name", "type", "driven", "targets"}]."""
    return [{"name": "constraints:" + c["name"], "type": c["type"], "driven": "%s:%s" % tuple(c["driven"]),
             "targets": ["%s:%s" % tuple(t) for t in c["targets"]]} for c in _scene().constraints]


@command("Constraints")
def delete_constraint(name):
    """Remove a constraint (the control goes back to its own animation)."""
    _scene().delete_constraint(name.split(":")[-1])
    a = _app()
    if a is not None:
        a._after_constraints()


@command("Constraints")
def bake_constraint(name, start=None, end=None):
    """Key the constrained channels on every frame (default: playback range) and remove the constraint."""
    keys = _scene().bake_constraint(name.split(":")[-1], start, end)
    a = _app()
    if a is not None:
        a._after_constraints()
    return keys


@command("Tools")
def deformers():
    """Deformers made in toolanim: [{'name', 'type', 'targets'}]."""
    return [{"name": "deformers:" + d["name"], "type": d["type"], "targets": ["%s:%s" % (a, b) for a, b in d["targets"]]}
            for d in _scene().deformers]


@command("Tools")
def delete_deformer(name):
    """Delete a deformer made in toolanim (its handle name, e.g. 'deformers:bend1')."""
    _scene().delete_deformer(name.rpartition(":")[2])
    a = _app()
    if a is not None:
        a._chan_cache = {}
        a.selection = []
        a.viewport.rebuild(); a.outliner.rebuild(); a.refresh_panels()


@command("Rigs and controls")
def set_rig_visible(rig, visible=True):
    """Show / hide a whole rig (Outliner eye)."""
    _scene().rigs[_rig_index(rig)].visible = bool(visible)
    refresh()


# ============================================================================= Selection
@command("Selection")
def selected():
    """Selected controls, the last one is the lead (like Maya)."""
    a = _app()
    sel = a.selection if a is not None else _STATE.get("selection", [])
    return [_full(ri, c) for ri, c in sel]


@command("Selection")
def select_mask(curves=None, joints=None, geometry=None, sets=None):
    """Maya selection mask (status line): which object types a click or box selects. Each argument True / False
    turns that type on or off (None leaves it). curves = controls, joints = joint controls, geometry = meshes,
    sets = set objects and props (set dressing). Returns the mask, e.g. {"curves": True, "joints": True, ...}."""
    a = _app()
    if a is None:
        raise RuntimeError("select_mask needs the toolanim window")
    return a.set_select_mask(curves, joints, geometry, sets)


@command("Viewport and UI")
def run_menu(path):
    """Run a menu item by its path "Menu/Item" (what Script Editor > Echo All Commands writes for menus), e.g.
    ta.run_menu("Display/Frame All")."""
    a = _app()
    if a is None:
        raise ToolanimError("run_menu needs the toolanim window")
    from .ui.extras import all_actions
    for m, act in all_actions(a):
        if "%s/%s" % (m, act.text()) == path:
            act.trigger()
            return True
    raise ToolanimError("no menu item %r" % path)


@command("Viewport and UI")
def press_button(label):
    """Press a button of the toolanim window by its tooltip or text (what Echo All Commands writes for buttons)."""
    a = _app()
    if a is None:
        raise ToolanimError("press_button needs the toolanim window")
    from .ui.script_editor import find_button
    b = find_button(a, label)
    if b is None:
        raise ToolanimError("no button %r" % label)
    b.click()
    return True


@command("Selection")
def select(names, add=False):
    """Select controls (a name or a list). add=True keeps the current selection."""
    if isinstance(names, str):
        names = [names]
    new = [_ctrl(n) for n in names]
    a = _app()
    cur = (a.selection if a is not None else _STATE.get("selection", [])) if add else []
    sel = list(dict.fromkeys(list(cur) + new))
    if a is not None:
        a.set_selection(sel)
    else:
        _STATE["selection"] = sel


@command("Selection")
def deselect(names):
    """Remove controls from the selection."""
    if isinstance(names, str):
        names = [names]
    drop = {_ctrl(n) for n in names}
    a = _app()
    sel = [x for x in (a.selection if a is not None else _STATE.get("selection", [])) if tuple(x) not in drop]
    if a is not None:
        a.set_selection(sel)
    else:
        _STATE["selection"] = sel


@command("Selection")
def clear_selection():
    """Select nothing."""
    a = _app()
    if a is not None:
        a.set_selection([])
    else:
        _STATE["selection"] = []


@command("Selection")
def select_all(rig=None):
    """Select every control (of one rig, or of the scene)."""
    select(controls(rig))


# ============================================================================= Time
@command("Time")
def current_frame():
    """The current frame."""
    return _scene().frame


@command("Time")
def set_frame(frame):
    """Go to a frame (like clicking the time slider). 12.5 goes between frames."""
    a = _app()
    if a is not None:
        a.goto(frame)
    else:
        _scene().set_frame(int(frame) if frame == int(frame) else float(frame))


@command("Time")
def playback_range():
    """(start, end) of the playback range."""
    s = _scene()
    return s.start, s.end


@command("Time")
def set_playback_range(start, end):
    """Set the playback range (range slider)."""
    a = _app()
    if a is not None:
        a.start_spin.setValue(int(start)); a.end_spin.setValue(int(end))
    else:
        s = _scene(); s.start, s.end = int(start), int(end)


@command("Time")
def fps():
    """Frames per second of the scene."""
    return _scene().fps


@command("Time")
def set_fps(value):
    """Set the frames per second."""
    a = _app()
    if a is not None:
        a.fps_spin.setValue(float(value))
    _scene().fps = float(value)


@command("Time")
def play():
    """Start playback."""
    a = _app()
    if a is not None and not a.playing:
        a.toggle_play()


@command("Time")
def stop():
    """Stop playback."""
    a = _app()
    if a is not None and a.playing:
        a.toggle_play()


@command("Time")
def is_playing():
    """True while playing."""
    a = _app()
    return bool(a is not None and a.playing)


@command("Time")
def next_key(targets=None):
    """Go to the next key of the targets (default: selection) and return its frame (None when there is none)."""
    ts = [t for t in key_times(targets) if t > _scene().frame + 1e-6]
    if ts:
        set_frame(ts[0])
        return ts[0]
    return None


@command("Time")
def previous_key(targets=None):
    """Go to the previous key of the targets and return its frame (None when there is none)."""
    ts = [t for t in key_times(targets) if t < _scene().frame - 1e-6]
    if ts:
        set_frame(ts[-1])
        return ts[-1]
    return None


# ============================================================================= Attributes
@command("Attributes")
def get_attr(attr, frame=None):
    """Value of an attribute (degrees for rotations) at the current frame or `frame`."""
    ri, cid = _attr(attr)
    s = _scene()
    v = s.current_value(ri, cid) if frame is None or frame == s.frame else s.rigs[ri].channel_value(cid, frame)
    return _to_user(ri, cid, v)


@command("Attributes")
def set_attr(attr, value, key=None):
    """Set an attribute at the current frame. key=True keys it, key=False never keys, None follows Auto key."""
    ri, cid = _attr(attr)
    s = _scene()
    a = _app()
    auto = (a.autokey if a is not None else False) if key is None else bool(key)
    _checkpoint()
    s.set_value(ri, cid, _to_internal(ri, cid, value), autokey=auto)
    if key and (ri, cid) in s.pending:
        s.set_key(ri, [cid])
    _changed()


@command("Attributes")
def get_pose(targets=None, frame=None):
    """{attribute: value} of controls / attributes (default: selection)."""
    return {"%s:%s" % (_scene().rigs[ri].namespace, cid): get_attr("%s:%s" % (_scene().rigs[ri].namespace, cid), frame)
            for ri, cid in _targets(targets)}


@command("Attributes")
def set_pose(pose, key=None):
    """Apply a {attribute: value} dict (as returned by get_pose) — one undo step."""
    with undo_chunk():
        for k, v in pose.items():
            set_attr(k, v, key=key)


@command("Attributes")
def reset(targets=None):
    """Put controls back to their rest (bind) values."""
    _checkpoint()
    s = _scene()
    for ri, cids in _by_rig(_targets(targets)).items():
        s.reset_channels(ri, cids)
    _changed()


# ============================================================================= Keys
@command("Keys")
def set_key(targets=None, frame=None, value=None, tangent=None):
    """Key controls / attributes (default: selection) at the current frame or `frame`.
    value: the value to key (degrees for rotations; with several attributes, the same value for all).
    tangent: one of auto, spline, clamped, linear, flat, step."""
    if tangent is not None and tangent not in TANGENTS:
        raise ToolanimError("tangent must be one of %s" % ", ".join(TANGENTS))
    s = _scene()
    f = _frame(frame)
    _checkpoint()
    for ri, cids in _by_rig(_targets(targets)).items():
        inst = s.rigs[ri]
        if value is not None:
            from .core.animation import AnimCurve
            for cid in cids:
                c = inst.curves.get(cid)
                if c is None:
                    c = inst.curves[cid] = AnimCurve()
                c.set_key(f, inst.to_layer_value(cid, f, _to_internal(ri, cid, value)), tangent)
                s.pending.pop((ri, cid), None)
            s.invalidate()
        else:
            s.set_key(ri, cids, f, tangent)
    _changed()


@command("Keys")
def delete_key(targets=None, frame=None):
    """Delete the keys at the current frame (or `frame`)."""
    _checkpoint()
    s = _scene()
    for ri, cids in _by_rig(_targets(targets)).items():
        s.delete_keys(ri, cids, _frame(frame))
    _changed()


@command("Keys")
def cut_keys(targets=None, start=None, end=None):
    """Delete every key between start and end (inclusive; default: all keys)."""
    _checkpoint()
    s = _scene()
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if not c:
            continue
        for t in [k.t for k in c.keys if (start is None or k.t >= start) and (end is None or k.t <= end)]:
            c.remove_key(t)
    s.invalidate()
    _changed()


@command("Keys")
def key_times(targets=None):
    """Sorted frames that have a key on any of the targets (default: selection)."""
    s = _scene()
    ts = set()
    for ri, cids in _by_rig(_targets(targets)).items():
        ts.update(s.key_times(ri, cids))
    return sorted(ts)


@command("Keys")
def keyframes(attr):
    """[(frame, value, in tangent, out tangent)] of an attribute on the active layer."""
    ri, cid = _attr(attr)
    c = _scene().rigs[ri].curves.get(cid)
    if not c:
        return []
    return [(k.t, _to_user(ri, cid, k.v), k.itype, k.otype) for k in c.keys]


@command("Keys")
def set_keyframes(attr, keys, replace=True):
    """Write keys [(frame, value), ...] (or (frame, value, tangent)) on an attribute; replace=True clears it first."""
    from .core.animation import AnimCurve
    ri, cid = _attr(attr)
    s = _scene()
    inst = s.rigs[ri]
    _checkpoint()
    c = inst.curves.get(cid)
    if c is None or replace:
        c = inst.curves[cid] = AnimCurve()
    for k in keys:
        c.set_key(k[0], _to_internal(ri, cid, k[1]), k[2] if len(k) > 2 else None)
    s.invalidate()
    _changed()


@command("Keys")
def is_keyed(attr):
    """True when the attribute has keys on the active layer."""
    ri, cid = _attr(attr)
    c = _scene().rigs[ri].curves.get(cid)
    return bool(c and c.keys)


@command("Keys")
def set_tangents(targets=None, tangent="auto", start=None, end=None):
    """Set the tangent type of the keys between start and end (default: all)."""
    if tangent not in TANGENTS:
        raise ToolanimError("tangent must be one of %s" % ", ".join(TANGENTS))
    _checkpoint()
    s = _scene()
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if not c:
            continue
        for k in c.keys:
            if (start is None or k.t >= start) and (end is None or k.t <= end):
                k.itype = k.otype = tangent
        c.recompute()
    s.invalidate()
    _changed()


@command("Keys")
def shift_keys(targets=None, offset=1, start=None, end=None):
    """Move keys in time by `offset` frames (only those between start and end when given)."""
    _checkpoint()
    s = _scene()
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if not c:
            continue
        for k in c.keys:
            if (start is None or k.t >= start) and (end is None or k.t <= end):
                k.t += offset
        c._sync(); c.recompute()
    s.invalidate()
    _changed()


@command("Keys")
def scale_keys(targets=None, factor=1.0, pivot=None, value_factor=1.0, value_pivot=0.0):
    """Scale keys in time around `pivot` (default: current frame) and optionally in value."""
    _checkpoint()
    s = _scene()
    p = s.frame if pivot is None else pivot
    for ri, cid in _targets(targets):
        c = s.rigs[ri].curves.get(cid)
        if not c:
            continue
        vp = _to_internal(ri, cid, value_pivot)
        for k in c.keys:
            k.t = p + (k.t - p) * factor
            k.v = vp + (k.v - vp) * value_factor
        c._sync(); c.recompute()
    s.invalidate()
    _changed()


@command("Keys")
def bake(targets=None, start=None, end=None, step=1):
    """Key every `step` frames between start and end (default: playback range) with the current result."""
    s = _scene()
    a0 = s.start if start is None else start
    a1 = s.end if end is None else end
    pairs = _targets(targets)
    vals = {}
    for f in range(int(a0), int(a1) + 1, max(1, int(step))):
        for ri, cid in pairs:
            vals[(ri, cid, f)] = s.rigs[ri].channel_value(cid, f)
    _checkpoint()
    from .core.animation import AnimCurve
    for (ri, cid, f), v in vals.items():
        inst = s.rigs[ri]
        c = inst.curves.get(cid)
        if c is None:
            c = inst.curves[cid] = AnimCurve()
        c.set_key(f, inst.to_layer_value(cid, f, v))
    s.invalidate()
    _changed()


@command("Keys")
def copy_keys(source, destination, offset=0):
    """Copy every key of one attribute onto another (optionally shifted by `offset` frames)."""
    keys = [(t + offset, v, it) for t, v, it, ot in keyframes(source)]
    set_keyframes(destination, keys)


# ============================================================================= Animation layers
def _layer_index(name):
    if name in (None, "Base", "BaseAnimation", 0):
        return 0
    for i, l in enumerate(_scene().layers):
        if l["name"] == name:
            return i + 1
    raise ToolanimError("no animation layer %r (layers: %s)" % (name, ", ".join(layers())))


@command("Animation layers")
def layers():
    """Animation layer names, 'Base' first."""
    return ["Base"] + [l["name"] for l in _scene().layers]


@command("Animation layers")
def add_layer(name=None):
    """Add an additive animation layer, make it active and return its name."""
    s = _scene()
    s.add_layer(name)
    _rebuild_layers()
    return s.layers[-1]["name"]


@command("Animation layers")
def delete_layer(name):
    """Delete an animation layer."""
    _scene().delete_layer(_layer_index(name))
    _rebuild_layers()


@command("Animation layers")
def active_layer():
    """Name of the layer keys go to."""
    return layers()[_scene().active_layer]


@command("Animation layers")
def set_active_layer(name):
    """Choose the layer keys go to."""
    _scene().set_active_layer(_layer_index(name))
    _rebuild_layers()


@command("Animation layers")
def set_layer_weight(name, weight):
    """Weight of an animation layer (0..1)."""
    li = _layer_index(name)
    if li == 0:
        raise ToolanimError("the Base layer has no weight")
    _checkpoint()
    _scene().layers[li - 1]["weight"] = float(weight)
    _scene().invalidate()
    _rebuild_layers()


@command("Animation layers")
def mute_layer(name, mute=True):
    """Mute / unmute an animation layer."""
    li = _layer_index(name)
    if li == 0:
        raise ToolanimError("the Base layer cannot be muted")
    _checkpoint()
    _scene().layers[li - 1]["mute"] = bool(mute)
    _scene().invalidate()
    _rebuild_layers()


@command("Animation layers")
def merge_layer(name, bake=False):
    """Merge a layer into Base (bake=True keys every frame, exact)."""
    _scene().merge_layer(_layer_index(name), "bake" if bake else "union")
    _rebuild_layers()


def _rebuild_layers():
    a = _app()
    if a is not None:
        a.layers_panel.rebuild()
        a.refresh_panels()


# ============================================================================= World space
@command("World space")
def world_matrix(control, frame=None):
    """4x4 world matrix of a control (rows; translation in the last row, like Maya's xform -q -m)."""
    ri, c = _ctrl(control)
    s = _scene()
    snaps = s.snapshot(_frame(frame))
    m = snaps[ri]["ctrl"].get(c)
    if m is None:
        m = (snaps[ri].get("joints") or {}).get(c)
    if m is None:
        m = s.rigs[ri].node_world(c) if hasattr(s.rigs[ri], "node_world") else None
    if m is None:
        raise ToolanimError("%s has no world matrix" % control)
    return [[float(x) for x in row] for row in m]


@command("World space")
def world_position(control, frame=None):
    """(x, y, z) world position of a control."""
    return tuple(world_matrix(control, frame)[3][:3])


@command("World space")
def distance(a, b, frame=None):
    """World distance between two controls."""
    pa, pb = world_position(a, frame), world_position(b, frame)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(pa, pb)))


@command("World space")
def trajectory(control, start=None, end=None):
    """[(frame, (x, y, z))] world positions over a range (default: playback range)."""
    s = _scene()
    a0 = s.start if start is None else start
    a1 = s.end if end is None else end
    return [(f, world_position(control, f)) for f in range(int(a0), int(a1) + 1)]


# ============================================================================= Tools
@command("Tools")
def mirror(targets=None, mode="mirror"):
    """Mirror the pose of controls to the other side (mode='mirror') or swap both sides (mode='flip')."""
    from .core import tools
    a = _app()
    sel = [_ctrl(t) for t in ([targets] if isinstance(targets, str) else targets)] if targets else \
        (a.selection if a is not None else _STATE.get("selection", []))
    by = {}
    for ri, c in sel:
        by.setdefault(ri, []).append(c)
    _checkpoint()
    n = 0
    a_key = a.autokey if a is not None else False
    for ri, cs in by.items():
        for cid, v in tools.mirror_pose(_scene(), ri, cs, mode).items():
            _scene().set_value(ri, cid, v, autokey=a_key)
            n += 1
    _changed()
    return n


@command("Tools")
def euler_filter(targets=None):
    """Fix rotation flips (±180°/360° jumps) on the keys of the controls."""
    from .core import tools
    _checkpoint()
    for ri, cids in _by_rig(_targets(targets)).items():
        ctrls = sorted({cid.split(".")[0] for cid in cids})
        tools.euler_filter(_scene(), ri, ctrls)
    _changed()


@command("Tools")
def tween(amount=0.5, targets=None):
    """Breakdown between the previous and next key (0 = previous, 1 = next) at the current frame."""
    _checkpoint()
    s = _scene()
    for ri, cids in _by_rig(_targets(targets)).items():
        s.tween(ri, cids, float(amount))
    _changed()


@command("Tools")
def space_switch(attr, value, frames=None, key=True):
    """Change a space / follow attribute keeping the control where it is in the world."""
    from .core import tools
    ri, cid = _attr(attr)
    _checkpoint()
    tools.space_switch(_scene(), ri, cid.split(".")[0], cid, float(value), frames=frames, key=key)
    _changed()


@command("Tools")
def rotate_order(control):
    """Rotate order of a control ('xyz', 'zxy'...)."""
    ri, c = _ctrl(control)
    return ROTATE_ORDERS[int(_scene().rigs[ri].rig.nodes[c].values.get("rotateOrder", 0) or 0)]


@command("Tools")
def set_rotate_order(control, order):
    """Change a control's rotate order converting its keys so the pose does not change."""
    from .core import tools
    ri, c = _ctrl(control)
    if order not in ROTATE_ORDERS:
        raise ToolanimError("order must be one of %s" % ", ".join(ROTATE_ORDERS))
    _checkpoint()
    tools.rotate_order_switch(_scene(), ri, c, ROTATE_ORDERS.index(order))
    _changed()


@command("Tools")
def insert_time(frames=1, at=None):
    """Insert (positive) or remove (negative) frames at a frame, shifting every later key of every rig."""
    a = _app()
    s = _scene()
    f0 = s.frame if at is None else at
    _checkpoint()
    for inst in s.rigs:
        for lc in inst.layer_curves:
            for c in lc.values():
                for k in c.keys:
                    if k.t >= f0:
                        k.t += frames
                c._sync(); c.recompute()
    s.invalidate()
    if a is not None:
        a.end_spin.setValue(s.end + frames)
    _changed()


# ============================================================================= Poses
@command("Poses")
def list_poses(folder=None):
    """Poses of the pose library (paths)."""
    from .core import tools
    return [p["path"] for p in tools.list_poses(folder)]


@command("Poses")
def save_pose(name, targets=None, folder=None):
    """Save the pose of controls (default: selection) to the pose library. Returns the file."""
    from .core import tools
    a = _app()
    sel = [_ctrl(t) for t in ([targets] if isinstance(targets, str) else targets)] if targets else \
        (a.selection if a is not None else _STATE.get("selection", []))
    if not sel:
        raise ToolanimError("select controls or pass targets")
    ri = sel[0][0]
    return tools.save_pose(_scene(), ri, [c for r, c in sel if r == ri], name, folder)


@command("Poses")
def apply_pose(path, amount=1.0, mirror=False, rig=None, key=None):
    """Apply a pose file to a rig (default: the rig of the selection) — amount blends it, mirror flips sides."""
    from .core import tools
    s = _scene()
    if rig is not None:
        ri = _rig_index(rig)
    else:
        a = _app()
        sel = a.selection if a is not None else _STATE.get("selection", [])
        ri = sel[0][0] if sel else 0
    vals = tools.pose_values(s, ri, path, amount=amount, mirror=mirror)
    ns = s.rigs[ri].namespace
    with undo_chunk():
        for cid, v in vals.items():
            set_attr("%s:%s" % (ns, cid), _to_user(ri, cid, v), key=key)
    _changed()


# ============================================================================= Viewport and UI
@command("Viewport and UI")
def refresh():
    """Redraw every panel (after many low-level changes)."""
    a = _app()
    if a is not None:
        a.refresh_panels()


@command("Viewport and UI")
def message(text, seconds=4):
    """Show a message in the help line (and print it)."""
    print(text)
    a = _app()
    if a is not None:
        a.status.showMessage(str(text), int(seconds * 1000))


@command("Viewport and UI")
def set_tool(name):
    """Active manipulator: select, translate, rotate, scale or sculpt (Q W E R)."""
    a = _app()
    if a is not None:
        a.set_tool(name)


@command("Viewport and UI")
def cameras():
    """Cameras of the scene (names), the first is the perspective view."""
    return ["persp"] + _scene().camera_names()


@command("Tools")
def create_camera(type="camera", position=None, rotation=None, name=None, aim=None, **attrs):
    """Maya Create > Cameras: "camera", "aim" (camera and aim) or "up" (camera, aim and up). attrs: any attribute of
    Maya's camera (focalLength=50, fStop=2.8...). Returns "cameras:NAME": move / key it with set_attr / set_key."""
    from .core import cameramodel as cm
    bad = [a for a in attrs if a not in cm.CATALOG or a in cm.STRINGS]
    if bad:
        raise ToolanimError("not a camera attribute: %s" % ", ".join(bad))
    s = _scene()
    nm = s.add_camera(type, t=position, r=rotation, name=name, params={a: float(v) for a, v in attrs.items()}, aim=aim)
    a = _app()
    if a is not None:
        a._after_cameras(nm)
    return "cameras:" + nm


@command("Tools")
def delete_camera(name):
    """Remove a camera made in toolanim."""
    nm = name.split(":")[-1]
    a = _app()
    if a is not None:
        a.delete_camera(nm)
    else:
        _scene().delete_camera(nm)


@command("Viewport and UI")
def look_through(camera):
    """Look through a camera by name ('persp' for the free view)."""
    a = _app()
    if a is None:
        return
    names = cameras()
    if camera not in names:
        raise ToolanimError("no camera %r (cameras: %s)" % (camera, ", ".join(names)))
    a.look_through(names.index(camera) - 1)


@command("Viewport and UI")
def playblast(folder, start=None, end=None, width=1280, height=720):
    """Render the viewport to images (and an MP4 when ffmpeg is installed). Returns (image folder, mp4 or None)."""
    a = _app()
    if a is None:
        raise ToolanimError("playblast needs the toolanim window")
    from .ui import extras
    s = _scene()
    return extras.playblast(a, folder, s.start if start is None else start, s.end if end is None else end, width, height)


@command("Viewport and UI")
def current_camera():
    """Name of the camera the viewport looks through ('persp' for the free view)."""
    a = _app()
    return a.viewport.cam.name if a is not None else "persp"


def _camera_obj(camera):
    a = _app()
    if a is None:
        raise ToolanimError("cameras need the toolanim window")
    if camera is None or camera == current_camera():
        return a.viewport.cam
    if camera == "persp":
        return a.viewport.persp
    names = cameras()
    if camera not in names:
        raise ToolanimError("no camera %r (cameras: %s)" % (camera, ", ".join(names)))
    return a._scene_camera(names.index(camera) - 1)


@command("Viewport and UI")
def camera_attr(attr, camera=None):
    """A Maya camera attribute at the current frame (focalLength, horizontalFilmAperture, filmFit, overscan,
    panZoomEnabled, horizontalPan, verticalPan, zoom, depthOfField, focusDistance, fStop, nearClipPlane...)."""
    from .core import cameramodel as cm
    if attr not in cm.DEFAULTS:
        raise ToolanimError("camera attributes: %s" % ", ".join(cm.DEFAULTS))
    return _camera_obj(camera).params()[attr]


@command("Viewport and UI")
def set_camera_attr(attr, value, camera=None):
    """Change a camera attribute (overrides the animation from Maya, saved with the scene). value=None removes the edit."""
    from .core import cameramodel as cm
    if attr not in cm.DEFAULTS:
        raise ToolanimError("camera attributes: %s" % ", ".join(cm.DEFAULTS))
    ov = _camera_obj(camera).overrides()
    if value is None:
        ov.pop(attr, None)
    else:
        ov[attr] = value
    a = _app()
    a.viewport.update(); a._cam_changed()


@command("Viewport and UI")
def set_panel_layout(layout="four"):
    """Maya panel layout: single, side, stacked, three_top, three_left, four, persp_graph, persp_dope."""
    a = _app()
    if a is not None:
        a.panes.set_layout(layout)


@command("Viewport and UI")
def set_panel_view(pane, view):
    """What a pane shows: "persp", "top", "front", "side" or an editor ("Graph Editor", "Dope Sheet",
    "Outliner", "Node Editor"). pane: 0 = main perspective, 1-3 = the other panes of the layout."""
    a = _app()
    if a is not None:
        a.panes.set_content(int(pane), view)


@command("Viewport and UI")
def add_image_plane(path, camera=None, depth="back", opacity=1.0, offset=0):
    """Reference image / sequence on a camera (None: the current one, "*": every camera), "back" or "front",
    fitted to the resolution gate. A file name ending in a number is a sequence (frame + offset)."""
    from .ui import imageplane
    a = _app()
    cam = camera or (a.viewport.cam.name if a is not None else "*")
    _checkpoint()
    i = imageplane.add(_scene(), path, cam, depth, opacity, offset)
    if a is not None:
        a.viewport.update()
    return i


@command("Viewport and UI")
def remove_image_planes():
    """Remove every image plane."""
    _checkpoint()
    _scene().image_planes = []
    a = _app()
    if a is not None:
        a.viewport.update()


@command("Viewport and UI")
def set_frustum_culling(on=True):
    """Skip drawing the objects the camera does not see (Display > Frustum Culling). Returns (drawn, visible)
    objects of the last frame drawn."""
    a = _app()
    if a is None:
        return None
    a.set_frustum_culling(bool(on))
    return a.viewport.cull_stats


@command("Viewport and UI")
def set_gates(film_gate=None, resolution_gate=None, gate_mask=None, mask_opacity=None):
    """Show / hide the film gate, the resolution gate and the gate mask (None leaves it as it is)."""
    a = _app()
    if a is None:
        return
    vp = a.viewport
    for attr, v in (("show_film_gate", film_gate), ("show_res_gate", resolution_gate), ("gate_mask", gate_mask)):
        if v is not None:
            vp.set_camera_display(attr, bool(v))
    if mask_opacity is not None:
        vp.gate_mask_opacity = float(mask_opacity)
    a._cam_changed(); vp.update()


@command("Viewport and UI")
def depth_of_field(on=True, focus_distance=None, f_stop=None, camera=None):
    """Depth of field in the viewport for the camera (focus distance in scene units, f-stop like Maya)."""
    cam = _camera_obj(camera)
    ov = cam.overrides()
    ov["depthOfField"] = 1 if on else 0
    if focus_distance is not None:
        ov["focusDistance"] = float(focus_distance)
    if f_stop is not None:
        ov["fStop"] = float(f_stop)
    a = _app()
    a.viewport.show_dof = bool(on)
    a.viewport.update(); a._cam_changed()


@command("Viewport and UI")
def resolution():
    """(width, height) of the render resolution (the resolution gate)."""
    r = _scene().render_resolution
    return int(r[0]), int(r[1])


@command("Viewport and UI")
def set_resolution(width, height):
    """Render resolution used by the resolution gate."""
    _scene().render_resolution = [int(width), int(height), int(width) / float(height), 1.0]
    refresh()


@command("Viewport and UI")
def show_panel(name, visible=True):
    """Show / hide a panel: 'Outliner', 'Channel Box', 'Attribute Editor', 'Graph Editor', 'Pose Library'..."""
    a = _app()
    if a is not None:
        a.toggle_dock(name, bool(visible))


@command("Viewport and UI")
def add_shelf_button(label, code, tooltip="", shelf="Custom"):
    """Add a button to a shelf tab (created if needed) that runs Python `code` (a string or a function)."""
    a = _app()
    if a is None:
        raise ToolanimError("shelf buttons need the toolanim window")
    from .ui import mayalayout
    return mayalayout.add_shelf_button(a, shelf, label, code, tooltip)


@command("Viewport and UI")
def isolate_select():
    """Toggle isolate select: only the characters of the selection visible (Maya Ctrl+1)."""
    a = _app()
    if a is not None:
        a.isolate_select()


@command("Selection")
def pickwalk(direction="up"):
    """Walk the control hierarchy like Maya's arrow keys: 'up', 'down', 'left' or 'right'."""
    a = _app()
    if a is not None:
        a.pickwalk(direction)
        return selected()
    raise ToolanimError("pickwalk needs the toolanim window")


@command("Time")
def bookmarks():
    """Time slider bookmarks: [{'name', 'start', 'end', 'color'}]."""
    return [dict(b) for b in _scene().bookmarks]


@command("Time")
def add_bookmark(name, start=None, end=None, color=(90, 140, 220)):
    """Add a time slider bookmark (a coloured, named range) — default: the current frame."""
    s = _scene()
    st = s.frame if start is None else start
    s.bookmarks.append({"name": str(name), "start": int(st), "end": int(st if end is None else end),
                        "color": [int(c) for c in color]})
    refresh()


@command("Time")
def remove_bookmark(name):
    """Remove the bookmarks with this name."""
    s = _scene()
    s.bookmarks = [b for b in s.bookmarks if b["name"] != name]
    refresh()


@command("Viewport and UI")
def grease_tool(on=True):
    """Turn the grease pencil tool on / off (left drag draws, right drag erases)."""
    a = _app()
    if a is not None:
        a.set_tool("pencil" if on else "rotate")


@command("Viewport and UI")
def grease_mode(mode=None):
    """Grease pencil mode, like Blender: "draw", "erase", "fill" or "edit". Returns the mode."""
    from .ui import grease
    a = _app()
    if mode is not None:
        if a is not None:
            grease.set_mode(a, mode)
        else:
            grease.data(_scene())["mode"] = mode
    return grease.data(_scene())["mode"]


@command("Viewport and UI")
def grease_placement(placement=None, plane=None):
    """Where new grease pencil strokes go, like Blender: placement "origin", "cursor" (the orbit pivot), "surface"
    (on the meshes) or "view" (2D notes on the camera's film); plane "view", "front" (X-Y), "side" (Y-Z) or "top"
    (X-Z). Returns (placement, plane)."""
    from .ui import grease
    g = grease.data(_scene())
    if placement is not None:
        if placement not in grease.PLACEMENTS:
            raise ValueError("placement: %s" % ", ".join(grease.PLACEMENTS))
        g["placement"] = placement
    if plane is not None:
        if plane not in grease.PLANES:
            raise ValueError("plane: %s" % ", ".join(grease.PLANES))
        g["plane"] = plane
    a = _app()
    if a is not None and hasattr(a, "grease_panel"):
        a.grease_panel.refresh()
    return g["placement"], g["plane"]


@command("Viewport and UI")
def grease_interpolate(frame=None, easing="linear", all_layers=False):
    """Grease pencil Interpolate Sequence: in-betweens from the drawing held at `frame` (default: current) to the
    next one, stroke by stroke. easing: linear, ease in, ease out, ease in out. Returns the frames made."""
    from .ui import grease
    s = _scene()
    _checkpoint()
    g = grease.data(s)
    made = grease.interpolate_sequence(s, s.frame if frame is None else frame, easing,
                                       layers=None if all_layers else [g["active"]])
    refresh()
    return made


@command("Viewport and UI")
def grease_frames(layer=None):
    """Frames with a grease pencil drawing (of one layer, by name, or of all)."""
    g = getattr(_scene(), "grease", None) or {}
    out = set()
    for l in g.get("layers", []):
        if layer is None or l["name"] == layer:
            out.update(int(float(k)) for k in l.get("frames", {}))
    return sorted(out)


@command("Viewport and UI")
def clear_grease(frame=None, layer=None):
    """Delete the grease pencil drawing at `frame` (default: every frame) of a layer (default: all layers)."""
    s = _scene()
    g = getattr(s, "grease", None)
    if not g:
        return
    _checkpoint()
    for l in g["layers"]:
        if layer is not None and l["name"] != layer:
            continue
        if frame is None:
            l["frames"] = {}
        else:
            for k in [k for k in l["frames"] if int(float(k)) == int(frame)]:
                del l["frames"][k]
    refresh()


@command("Viewport and UI")
def set_onion_skin(before=None, after=None, opacity=None, on=None):
    """Grease pencil onion skin: drawings shown before / after the current one and their opacity."""
    from .ui import grease
    s = _scene()
    if _app() is None:
        if not getattr(s, "grease", None):
            s.grease = {"layers": [], "active": 0, "onion": {}}
        o = s.grease.setdefault("onion", {})
    else:
        o = grease.data(s)["onion"]
    for k, v in (("before", before), ("after", after), ("opacity", opacity), ("on", on)):
        if v is not None:
            o[k] = v
    refresh()


# ============================================================================= Undo
@command("Undo")
def undo():
    """Undo the last edit."""
    a = _app()
    if a is not None:
        a.undo()
    else:
        _scene().undo()


@command("Undo")
def redo():
    """Redo."""
    a = _app()
    if a is not None:
        a.redo()
    else:
        _scene().redo()


@command("Undo")
@contextlib.contextmanager
def undo_chunk():
    """`with ta.undo_chunk():` — every edit inside is one undo step and the panels refresh once at the end."""
    if _STATE["chunk"] == 0:
        _scene().checkpoint()
    _STATE["chunk"] += 1
    try:
        yield
    finally:
        _STATE["chunk"] -= 1
        if _STATE["chunk"] == 0:
            _changed()


def examples_dir():
    """Folder of the example scripts (examples/scripts in the repository / next to the installed program)."""
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", "examples", "scripts"),
                 os.path.join(getattr(sys, "_MEIPASS", here), "examples", "scripts")):
        if os.path.isdir(cand):
            return os.path.abspath(cand)
    return None


def startup_dir():
    """Scripts in this folder run when toolanim opens (%LOCALAPPDATA%/toolanim/scripts/startup)."""
    from .app_paths import data_dir
    d = os.path.join(data_dir(), "scripts", "startup")
    os.makedirs(d, exist_ok=True)
    return d


# ============================================================================= Help
@command("Help")
def commands(category=None):
    """Names of every command (of one category)."""
    return [n for n, (c, f) in sorted(_REGISTRY.items(), key=lambda x: (CATEGORIES.index(x[1][0]), x[0]))
            if category is None or c == category]


@command("Help")
def help(name=None):
    """Print the documentation of a command, or the list of commands by category."""
    import inspect
    if name is None:
        for cat in CATEGORIES:
            print("%s: %s" % (cat, ", ".join(commands(cat))))
        return
    if name not in _REGISTRY:
        raise ToolanimError("no command %r" % name)
    cat, fn = _REGISTRY[name]
    print("ta.%s%s   [%s]\n    %s" % (name, _signature(fn), cat, (inspect.getdoc(fn) or "").replace("\n", "\n    ")))


def _signature(fn):
    import inspect
    try:
        return str(inspect.signature(getattr(fn, "__wrapped__", fn)))
    except (TypeError, ValueError):
        return "()"


def reference_markdown():
    """The API reference (docs/API.md) generated from the commands' docstrings."""
    import inspect
    from . import __version__
    lines = ["# toolanim scripting API", "",
             "Generated from `ritmo/api.py` (toolanim %s). Inside toolanim: *Windows > General Editors > Script Editor*, the *Command Line*, "
             "or any `.py` run from the script editor; `ta` and `toolanim` are already imported." % __version__, "",
             "```python", "import toolanim as ta", "ta.help()                 # every command by category",
             "ta.help(\"set_key\")        # one command", "```", ""]
    lines += [l for l in (inspect.getdoc(__import__(__name__, fromlist=["x"])) or "").splitlines()[1:]]
    lines += ["", "## Contents", ""]
    for cat in CATEGORIES:
        lines.append("- [%s](#%s)" % (cat, cat.lower().replace(" ", "-")))
    for cat in CATEGORIES:
        lines += ["", "## %s" % cat, ""]
        for n in commands(cat):
            fn = _REGISTRY[n][1]
            lines += ["### `ta.%s%s`" % (n, _signature(fn)), "", inspect.getdoc(fn) or "", ""]
    lines += ["## Errors", "", "Commands raise `ta.ToolanimError` with a readable message for a name that does not exist, "
              "an ambiguous name (write `rig:Control`) or a bad argument.", ""]
    return "\n".join(lines)


def reference_json():
    """Machine-readable list of commands (for editors and assistants): name, category, signature, doc."""
    import inspect
    return [{"name": n, "category": _REGISTRY[n][0], "signature": "ta.%s%s" % (n, _signature(_REGISTRY[n][1])),
             "doc": inspect.getdoc(_REGISTRY[n][1]) or ""} for n in commands()]


# ---------------------------------------------------------------------- skin weights (Paint Skin Weights Tool)
def _skin_target(rig, mesh):
    ri = _rig_index(rig)
    inst = _scene().rigs[ri]
    names = [m["name"] for m in inst.rig.meshes]
    disp = getattr(getattr(inst.rig, "prog", None), "data", {}).get("display", [])
    tr = {i: (d.get("transform") or "").split("|")[-1] for i, d in enumerate(disp)}
    short = lambda n: n.split("|")[-1].split(":")[-1]
    hits = [i for i, n in enumerate(names) if mesh in (n, short(n), tr.get(i)) or
            (short(n).endswith("Shape") and short(n)[:-5] == short(mesh))]
    if not hits:
        raise ToolanimError("%r has no mesh %r" % (rig, mesh))
    sk = inst.skin_for_mesh(hits[0])
    if sk is None:
        raise ToolanimError("mesh %r of %r has no skinCluster" % (mesh, rig))
    return ri, inst, hits[0], sk


def _influence(sk, influence):
    for j, n in enumerate(sk["influences"]):
        if n == influence or n.split("|")[-1] == influence:
            return j
    raise ToolanimError("%s has no influence %r" % (sk["name"], influence))


@command("Deform")
def skin_info(rig, mesh):
    """The skinCluster of a rig mesh: {"skinCluster", "influences": [...], "vertices": n, "painted": vertices edited}."""
    ri, inst, mi, sk = _skin_target(rig, mesh)
    return {"skinCluster": sk["name"], "influences": [n.split("|")[-1] for n in sk["influences"]], "vertices": sk["nv"],
            "painted": len(inst.skin_edits.get((sk["name"], sk["gi"]), {}))}


@command("Deform")
def get_skin_weights(rig, mesh, vertices):
    """Weights of some vertices of a rig mesh: {vertex: {influence: weight}}."""
    ri, inst, mi, sk = _skin_target(rig, mesh)
    rows = inst.skin_rows(sk, [int(v) for v in vertices])
    return {v: {sk["influences"][j].split("|")[-1]: w for j, w in r.items()} for v, r in rows.items()}


@command("Deform")
def paint_skin_weights(rig, mesh, influence, vertices, value=1.0, mode="replace", strength=1.0, locked=()):
    """Maya Paint Skin Weights on some vertices of a rig mesh. mode: replace / add / scale / smooth; strength 0..1
    (opacity); locked: influences whose weights stay. The other influences are normalized like Maya's interactive
    normalization. One undo step; saved with the scene and exported to Maya."""
    from .core import skinpaint as sp
    ri, inst, mi, sk = _skin_target(rig, mesh)
    j = _influence(sk, influence)
    lk = {_influence(sk, n) for n in locked}
    verts = [int(v) for v in vertices]
    _checkpoint()
    topo = inst.topo(mi)
    new = sp.paint(inst.skin_rows(sk, verts), j, mode, float(value), {v: float(strength) for v in verts}, lk,
                   neighbors=lambda v: topo.ring_dst[topo.ring_ptr[v]:topo.ring_ptr[v + 1]],
                   all_rows=lambda ids: inst.skin_rows(sk, ids))
    inst.set_skin_rows(sk, new)
    _scene().invalidate(rigs=[ri])
    _changed()
    return len(new)


@command("Deform")
def reset_skin_weights(rig, mesh=None):
    """Back to the rig's own skin weights (one mesh, or every painted mesh of the rig)."""
    ri = _rig_index(rig)
    inst = _scene().rigs[ri]
    _checkpoint()
    if mesh is None:
        inst.apply_skin_edits({})
    else:
        _ri, _inst, _mi, sk = _skin_target(rig, mesh)
        inst.apply_skin_edits({k: v for k, v in inst.skin_edits.items() if k != (sk["name"], sk["gi"])})
    _scene().invalidate(rigs=[ri])
    _changed()


if __name__ == "__main__":          # python -m ritmo.api docs/   -> writes API.md and api.json
    import json
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "docs"
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "API.md"), "w", encoding="utf-8") as fh:
        fh.write(reference_markdown())
    with open(os.path.join(out, "api.json"), "w", encoding="utf-8") as fh:
        json.dump(reference_json(), fh, indent=1)
    print("wrote", out)
