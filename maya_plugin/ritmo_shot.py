"""Export a Maya animation shot for toolanim: control animation (.ranim.json) + cameras (.rcam.json).

In Maya:      import ritmo_shot; ritmo_shot.export_shot("C:/shots/sh010_ritmo")
From mayapy:  mayapy ritmo_shot.py scene.ma out_dir
Curves keep Maya's exact tangent slopes; un-keyed control channels are written as statics.
"""
import json
import os
import sys
import time

import maya.cmds as cmds
import maya.api.OpenMaya as om

try:
    from ritmo_maya import anim_curve_dict
except ImportError:            # running next to ritmo_maya.py
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ritmo_maya import anim_curve_dict

DEFAULT_CAMS = {"persp", "top", "front", "side", "bottom", "back", "left"}
FPS = {"game": 15, "film": 24, "pal": 25, "ntsc": 30, "show": 48, "palf": 50, "ntscf": 60}


def _fps():
    u = cmds.currentUnit(q=True, time=True)
    if u in FPS:
        return float(FPS[u])
    try:
        return float(u.replace("fps", ""))
    except ValueError:
        return 24.0


def _split(node):
    short = node.split("|")[-1]
    ns, _, name = short.rpartition(":")
    return ns, name


def _plug_value(node, attr):
    try:
        sl = om.MSelectionList(); sl.add(node + "." + attr)
        p = sl.getPlug(0)
        return p.asDouble()            # internal units (radians for angles), like toolanim
    except Exception:
        return None


def controls():
    """Transforms that are animation controls: they have a NURBS curve shape or keyable animation."""
    out = set()
    for c in cmds.ls(type="nurbsCurve", long=True) or []:
        if cmds.getAttr(c + ".intermediateObject"):
            continue
        p = cmds.listRelatives(c, parent=True, fullPath=True)
        if p:
            out.add(p[0])
    for crv in cmds.ls(type=("animCurveTL", "animCurveTA", "animCurveTU", "animCurveTT")) or []:
        for d in cmds.listConnections(crv + ".output", s=False, d=True, plugs=False, skipConversionNodes=True) or []:
            # animated transforms count as controls only inside a referenced rig: animated scene props
            # (and cameras) are exported as geometry / cameras instead
            if cmds.objectType(d, isAType="constraint") or cmds.nodeType(d) in ("ikHandle", "ikEffector"):
                continue          # constraints are transforms with keyed weights, not controls
            if cmds.objectType(d, isAType="transform") and cmds.referenceQuery(d, isNodeReferenced=True):
                if not cmds.listRelatives(d, shapes=True, type=("mesh", "camera")):
                    out.add(cmds.ls(d, long=True)[0])
    return sorted(out)


_NS_REF = None


def _ns_ref_map():
    """namespace -> reference node (for nodes Maya does not report as referenced but that live in a
    reference's namespace, e.g. brought in through another file)."""
    global _NS_REF
    if _NS_REF is None:
        _NS_REF = {}
        for rn in cmds.ls(type="reference") or []:
            try:
                if cmds.referenceQuery(rn, isLoaded=True):
                    _NS_REF[cmds.referenceQuery(rn, namespace=True).lstrip(":")] = rn
            except RuntimeError:
                pass
    return _NS_REF


def _owner_ref(shape):
    """Reference a shape belongs to. Shapes deformed in the shot are local copies ('...ShapeDeformed',
    no namespace): their transform still belongs to the reference."""
    r = _ref_node(shape)
    if r is None:
        par = cmds.listRelatives(shape, parent=True, fullPath=True)
        if par:
            r = _ref_node(par[0])
    return r


def _ref_node(node):
    try:
        if cmds.referenceQuery(node, isNodeReferenced=True):
            return cmds.referenceQuery(node, referenceNode=True)     # the closest reference (nested references count)
    except RuntimeError:
        pass
    ns = node.split("|")[-1].rpartition(":")[0]
    m = _ns_ref_map()
    while ns:
        if ns in m:
            return m[ns]
        ns = ns.rpartition(":")[0]
    return None


def references():
    """Loaded file references: [{path, namespace, refNode, isRig}] (rig = it contains control curves)."""
    rig_refs = set()
    for c in cmds.ls(type="nurbsCurve", long=True) or []:
        rn = _owner_ref(c)
        if rn:
            rig_refs.add(rn)
    out = []
    for rn in cmds.ls(type="reference") or []:
        if rn.startswith("sharedReferenceNode") or rn.startswith("_UNKNOWN_REF_NODE_"):
            continue
        try:
            if not cmds.referenceQuery(rn, isLoaded=True):
                continue
            path = cmds.referenceQuery(rn, filename=True, withoutCopyNumber=True)
            ns = cmds.referenceQuery(rn, namespace=True).lstrip(":")
        except RuntimeError:        # reference node left over from a removed reference
            continue
        out.append({"path": path, "namespace": ns, "refNode": rn, "isRig": rn in rig_refs})
    # a reference inside a rig (its model file) is part of that rig, not a set
    by = {r["refNode"]: r for r in out}
    for r in out:
        p = r["refNode"]
        while True:
            try:
                p = cmds.referenceQuery(p, referenceNode=True, parent=True)
            except Exception:
                p = None
            if not p:
                break
            if p in by and by[p]["isRig"]:
                r["inRig"] = p
                break
    return out


def _abc_export(roots, path, start, end):
    if not cmds.pluginInfo("AbcExport", q=True, loaded=True):
        cmds.loadPlugin("AbcExport", quiet=True)
    job = "-frameRange %d %d -worldSpace -uvWrite -writeFaceSets -writeVisibility -dataFormat ogawa %s -file \"%s\"" % (
        start, end, " ".join("-root %s" % r for r in sorted(roots)), path.replace("\\", "/"))
    cmds.AbcExport(j=job)


def _hidden_faces(mesh):
    """Faces hidden with Maya's Hide > Faces (kept in a <shape>HiddenFacesSet): Maya never draws them."""
    import re
    out = []
    for s in cmds.listConnections(mesh, type="objectSet") or []:
        if not s.endswith("HiddenFacesSet"):
            continue
        for c in cmds.sets(s, q=True) or []:
            for a, b in re.findall(r"\.f\[(\d+)(?::(\d+))?\]", c):
                out.extend(range(int(a), int(b or a) + 1))
    return sorted(set(out))


def _foreign(roots, keep):
    """Mesh transforms under roots whose reference fails keep(refNode): an Alembic root takes everything below
    it, so a rig parented under a set's group would be drawn twice (as the rig and as a frozen set copy)."""
    out = []
    for r in roots:
        for m in cmds.listRelatives(r, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(m + ".intermediateObject") or keep(_owner_ref(m)):
                continue
            out.append(cmds.listRelatives(m, parent=True, fullPath=True)[0].replace("|", "/"))
    return sorted(set(out))


def _materials(roots, path, exclude=()):
    """Colours and textures per shading group and per mesh, next to an Alembic (which carries neither)."""
    try:
        from ritmo_export import _material_info
    except ImportError:
        return
    out = {"sets": {}, "meshes": {}, "hiddenFaces": {}, "exclude": list(exclude)}
    for r in roots:
        for m in cmds.listRelatives(r, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(m + ".intermediateObject"):
                continue
            sgs = cmds.listConnections(m, type="shadingEngine") or []
            for sg in dict.fromkeys(sgs):
                info = _material_info(sg)
                out["sets"][sg.split(":")[-1]] = info
            xf = cmds.listRelatives(m, parent=True)[0]
            if sgs:
                out["meshes"][xf.split(":")[-1]] = _material_info(sgs[0])
            hf = _hidden_faces(m)
            if hf:
                out["hiddenFaces"][xf.split(":")[-1]] = hf
    with open(path, "w") as f:
        json.dump(out, f)


def display_layers(path):
    """Maya display layers: visibility and members (short names, no namespace; members hide their children)."""
    out = {}
    for l in cmds.ls(type="displayLayer") or []:
        if l.split(":")[-1] == "defaultLayer":
            continue
        try:
            mem = cmds.editDisplayLayerMembers(l, q=True, fullNames=True) or []
        except Exception:
            mem = []
        e = {"visible": bool(cmds.getAttr(l + ".visibility")),
             "members": sorted({m.split("|")[-1].split(":")[-1] for m in mem})}
        try:
            e["display"] = int(cmds.getAttr(l + ".displayType"))
            e["playback"] = not bool(cmds.getAttr(l + ".hideOnPlayback"))
        except Exception:
            pass
        out[l.split(":")[-1] if ":" not in l else l] = e
    with open(path, "w") as f:
        json.dump(out, f)
    return out


def export_sets(out_dir, start, end):
    """Each referenced set (a reference without rig controls) -> its own Alembic + materials, taken from the
    shot so the animator's edits to it are kept. [{namespace, path, abc}]"""
    res = []
    for r in references():
        if r["isRig"] or r.get("inRig"):
            continue
        roots = set()
        for m in cmds.ls(type="mesh", long=True, noIntermediate=True) or []:
            if _owner_ref(m) != r["refNode"]:
                continue
            xf = cmds.listRelatives(m, parent=True, fullPath=True)[0]
            roots.add(xf.split("|")[1] if xf.count("|") >= 1 else xf)
        roots = ["|" + x for x in roots]
        if not roots:
            continue
        safe = (r["namespace"] or os.path.splitext(os.path.basename(r["path"]))[0]).replace(":", "_")
        abc = os.path.join(out_dir, "set_%s.abc" % safe)
        _abc_export(roots, abc, start, end)
        _materials(roots, abc + ".materials.json", _foreign(roots, lambda ref, rn=r["refNode"]: ref == rn))
        res.append({"namespace": r["namespace"], "path": r["path"], "abc": abc})
    return res


def export_props(path, start, end):
    """Scene geometry that is not in any reference (local props) -> Alembic with its animation baked in
    world space. Returns the root count (0: nothing written)."""
    rig_refs = {r["refNode"] for r in references()}
    roots = set()
    for m in cmds.ls(type="mesh", long=True, noIntermediate=True) or []:
        if _owner_ref(m) in rig_refs:
            continue
        xf = cmds.listRelatives(m, parent=True, fullPath=True)[0]
        # highest ancestor that is still outside the rigs (a prop parented to a rig control stops at the prop)
        top = xf
        while True:
            par = cmds.listRelatives(top, parent=True, fullPath=True)
            if not par or _ref_node(par[0]) in rig_refs:
                break
            top = par[0]
        roots.add(top)
    roots = [r for r in roots if not any(r != o and r.startswith(o + "|") for o in roots)]
    if not roots:
        return 0
    _abc_export(roots, path, start, end)
    _materials(roots, path + ".materials.json", _foreign(roots, lambda ref: ref not in rig_refs))
    return len(roots)


_VIS_ATTRS = ("visibility", "lodVisibility", "overrideEnabled", "overrideVisibility")


def _mesh_vis_tracks(start, end, namespaces=None):
    """Per referenced rig: visibility of each display mesh on every frame of the shot (keyed visibility,
    parents, display layers), so the engine shows exactly the meshes Maya shows.
    Only the meshes of the rigs (`namespaces`), and only the nodes whose visibility is connected (keys,
    drivers, display layers with driven visibility) are evaluated per frame (getAttr -time, no scene
    evaluation); the rest are read once. Same answer as asking ritmo_export._mesh_visible every frame."""
    shapes = []
    for m in cmds.ls(type="mesh", long=True, noIntermediate=True) or []:
        ns, name = _split(m)
        if namespaces is not None and ns not in namespaces:
            continue
        if cmds.referenceQuery(m, isNodeReferenced=True):
            shapes.append((ns, name, m))
    if not shapes:
        return {}
    frames = list(range(start, end + 1))
    n = len(frames)
    node_state = {}            # dag node -> list of 0 / 1 per frame (None = always visible)

    def connected(plug):
        try:
            return bool(cmds.listConnections(plug, s=True, d=False))
        except Exception:
            return False

    def value(plug, dyn, i):
        return cmds.getAttr(plug, time=frames[i]) if dyn else cmds.getAttr(plug)

    def state(q):
        st = node_state.get(q)
        if st is not None or q in node_state:
            return st
        try:
            dyn = {a: connected(q + "." + a) for a in _VIS_ATTRS}
            layers = []
            for lay in cmds.listConnections(q + ".drawOverride", type="displayLayer") or []:
                layers.append((lay, connected(lay + ".visibility")))
            moving = any(dyn.values()) or any(d for _, d in layers)
            out = []
            first = None
            for i in range(n):
                if not moving and first is not None:
                    out.append(first); continue
                vis = 1
                if not value(q + ".visibility", dyn["visibility"], i) or not value(q + ".lodVisibility", dyn["lodVisibility"], i):
                    vis = 0
                elif value(q + ".overrideEnabled", dyn["overrideEnabled"], i) and not value(q + ".overrideVisibility", dyn["overrideVisibility"], i):
                    vis = 0
                else:
                    for lay, ld in layers:
                        if not (cmds.getAttr(lay + ".visibility", time=frames[i]) if ld else cmds.getAttr(lay + ".visibility")):
                            vis = 0
                            break
                out.append(vis)
                first = vis
            st = None if all(out) else out
        except Exception:
            st = None              # as _mesh_visible: an attribute that cannot be read does not hide
        node_state[q] = st
        return st

    out = {}
    for ns, name, m in shapes:
        parts = m.split("|")
        tr = [1] * n
        for i in range(2, len(parts) + 1):
            st = state("|".join(parts[:i]))
            if st is not None:
                tr = [a & b for a, b in zip(tr, st)]
        out.setdefault(ns, {})[name] = tr
    return out


def _shot_driven(namespaces):
    """Rig transforms the shot itself drives (constraints, pairBlends... created in the animation file, e.g. a
    character parented to a prop or a moving platform). They are not in the rig file, so their local
    translate / rotate / scale are baked per frame. -> {namespace: [transform, ...]}"""
    out = {}
    _DRIVEN_CB.clear()
    for node in cmds.ls(type="transform", long=True) or []:
        try:
            if not cmds.referenceQuery(node, isNodeReferenced=True):
                continue
        except RuntimeError:
            continue
        ns, name = _split(node)
        if ns not in namespaces:
            continue
        srcs = cmds.listConnections(node, s=True, d=False, c=True, plugs=True, skipConversionNodes=True) or []
        for dst, src in zip(srcs[::2], srcs[1::2]):
            attr = dst.rpartition(".")[2]
            if not attr.startswith(("translate", "rotate", "scale")) or attr.startswith(("rotatePivot", "scalePivot", "rotateAxis", "rotateOrder")):
                continue
            sn = src.split(".")[0]
            try:
                if cmds.referenceQuery(sn, isNodeReferenced=True) or cmds.nodeType(sn).startswith("animCurve"):
                    continue
                st = cmds.nodeType(sn)
            except RuntimeError:
                continue
            if st.startswith("animBlendNode") or st in ("animLayer",):     # animation layers: keys, not a driver
                if node not in out.get(ns, ()):
                    out.setdefault(ns, []).append(node)
                continue
            state = ("blend" if st == "pairBlend" else "constraint" if st.endswith("Constraint") else
                     "expression" if st == "expression" else "connected")
            info = _DRIVEN_CB.setdefault(node, {})
            if attr in ("translate", "rotate", "scale"):
                for ax in "XYZ":
                    info[attr + ax] = [state, sn.split(":")[-1]]
            else:
                info[attr] = [state, sn.split(":")[-1]]
            if node not in out.get(ns, ()):
                out.setdefault(ns, []).append(node)
    return out


_DRIVEN_CB = {}     # node -> {attr: [state, source node]}: the Channel Box colours of what the shot drives


def _root_parents(namespaces, start, end):
    """A referenced rig placed inside a group of the shot (moved, rotated, scaled or animated): the world matrix of
    that group per frame, so toolanim puts the rig where Maya shows it. {ns: {"top", "start", "m": [[16]...]}}
    (one matrix when the group does not move); rigs at the world origin are left out."""
    tops = {}
    for ns in namespaces:
        if not ns:
            continue
        for n in cmds.ls(ns + ":*", long=True, type="transform") or []:
            parts = n.split("|")
            for k in range(1, len(parts)):
                if parts[k].rpartition(":")[0] == ns:
                    if k > 1:
                        tops.setdefault(ns, set()).add(("|".join(parts[:k + 1]), "|".join(parts[:k])))
                    break
    out = {}
    if not tops:
        return out
    keep = cmds.currentTime(q=True)
    samples = {}
    for f in range(start, end + 1):
        cmds.currentTime(f, update=True)
        for ns, ts in tops.items():
            for top, par in ts:
                samples.setdefault((ns, top), []).append([round(x, 9) for x in cmds.xform(par, q=True, ws=True, matrix=True)])
    cmds.currentTime(keep, update=True)
    ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    for (ns, top), ms in samples.items():
        if all(max(abs(a - b) for a, b in zip(m, ident)) < 1e-9 for m in ms):
            continue
        static = all(m == ms[0] for m in ms)
        out.setdefault(ns, {"tops": {}})["tops"][top.split("|")[-1].rpartition(":")[2]] = {
            "start": start, "m": [ms[0]] if static else ms}
    return out


def _pair_blends(node):
    """{attr (translateX...): (pairBlend, axis)} for the channels a pairBlend (blendParent) drives."""
    out = {}
    for pb in set(cmds.listConnections(node, s=True, d=False, type="pairBlend") or []):
        conns = cmds.listConnections(pb, s=False, d=True, plugs=True, connections=True) or []
        for src, dst in zip(conns[::2], conns[1::2]):
            if dst.split(".")[0] != node.split("|")[-1] and cmds.ls(dst.split(".")[0], long=True) != cmds.ls(node, long=True):
                continue
            o, a = src.split(".")[-1], dst.split(".")[-1]
            for kind in ("Translate", "Rotate"):
                if o == "out" + kind:
                    for ax in "XYZ":
                        out[kind.lower() + ax] = (pb, ax)
                elif o.startswith("out" + kind) and len(o) == len("out" + kind) + 1:
                    out[a if a[-1] in "XYZ" else kind.lower() + o[-1]] = (pb, o[-1])
    return out


def _pair_blend_input(node, attr):
    """The pairBlend input that holds a blendParent channel's own keys (inTranslateX1...), or None."""
    pbs = _pair_blends(node)
    if attr not in pbs:
        return None
    pb, ax = pbs[attr]
    return "%s.in%s%s1" % (pb, "Translate" if attr.startswith("translate") else "Rotate", ax)


def _bake_driven(driven, start, end):
    """{namespace: {short name: {"start", "t": [[x,y,z]...], "r": radians, "s"}}} sampled on every frame."""
    import math
    res = {ns: {_split(n)[1]: {"start": start, "t": [], "r": [], "s": [], "w": [], "cb": _DRIVEN_CB.get(n, {})} for n in nodes}
           for ns, nodes in driven.items()}
    pbs = {n: _pair_blends(n) for nodes in driven.values() for n in nodes}
    for ns, nodes in driven.items():
        for n in nodes:
            if pbs[n]:      # blendParent: the constraint side and the weight per frame; the keys stay editable
                res[ns][_split(n)[1]]["pb"] = {a: {"w": [], "v2": []} for a in pbs[n]}
    cur = cmds.currentTime(q=True)
    for f in range(start, end + 1):
        cmds.currentTime(f, update=True)
        for ns, nodes in driven.items():
            for n in nodes:
                d = res[ns][_split(n)[1]]
                for a, (pb, ax) in pbs[n].items():
                    rot = a.startswith("rotate")
                    v2 = cmds.getAttr("%s.in%s%s2" % (pb, "Rotate" if rot else "Translate", ax))
                    d["pb"][a]["w"].append(cmds.getAttr(pb + ".weight"))
                    d["pb"][a]["v2"].append(math.radians(v2) if rot else v2)
                d["t"].append(list(cmds.getAttr(n + ".translate")[0]))
                d["r"].append([math.radians(x) for x in cmds.getAttr(n + ".rotate")[0]])
                d["s"].append(list(cmds.getAttr(n + ".scale")[0]))
                # world matrix too: a node the rig export folded into its children's constants is moved through them
                d["w"].append([round(x, 9) for x in cmds.xform(n, q=True, ws=True, matrix=True)])
    cmds.currentTime(cur, update=True)
    return res


def export_animation(path):
    rigs = {}
    for node in controls():
        ns, name = _split(node)
        r = rigs.setdefault(ns, {"namespace": ns, "rigName": None, "curves": {}, "static": {}, "rotateOrders": {}})
        if r["rigName"] is None:
            top = cmds.ls(node, long=True)[0].split("|")[1]
            r["rigName"] = _split(top)[1]
        for attr in cmds.listAttr(node, keyable=True, scalar=True) or []:
            plug = node + "." + attr
            cid = "%s.%s" % (name, attr)
            try:
                crvs = cmds.listConnections(plug, s=True, d=False, type="animCurve", skipConversionNodes=True) or []
                pin = _pair_blend_input(node, attr)
                if pin is not None:                 # blendParent: its keys are on the pairBlend's first input
                    crvs = cmds.listConnections(pin, s=True, d=False, type="animCurve", skipConversionNodes=True) or []
                    if crvs and cmds.objectType(crvs[0]).startswith("animCurveT"):
                        r["curves"][cid] = anim_curve_dict(crvs[0], True)
                    elif not cmds.listConnections(pin, s=True, d=False):
                        v = _plug_value(pin.split(".")[0], pin.split(".", 1)[1])
                        if v is not None:
                            r["static"][cid] = v
                    continue
                if crvs and cmds.objectType(crvs[0]).startswith("animCurveT"):
                    r["curves"][cid] = anim_curve_dict(crvs[0], True)
                elif not cmds.listConnections(plug, s=True, d=False):
                    v = _plug_value(node, attr)
                    if v is not None:
                        r["static"][cid] = v
            except Exception as e:        # multi / odd attributes: skip them, never lose the shot
                print("skip", plug, e)
        if cmds.attributeQuery("rotateOrder", node=node, exists=True):
            ro = cmds.getAttr(node + ".rotateOrder")
            if ro:
                r["rotateOrders"][name] = ro
    tick("  control curves")
    start = int(cmds.playbackOptions(q=True, minTime=True)); end = int(cmds.playbackOptions(q=True, maxTime=True))
    try:
        vis = _mesh_vis_tracks(start, end, set(rigs))
    except Exception as e:
        print("mesh visibility export failed:", e)
        vis = {}
    for ns, r in rigs.items():
        if ns in vis:
            r["meshVisibility"] = {"start": start, "tracks": vis[ns]}
    tick("  mesh visibility")
    try:
        for ns, rp in _root_parents(set(rigs), start, end).items():
            rigs[ns]["rootParent"] = rp
    except Exception as e:
        print("rig placement export failed:", e)
    tick("  rig placement")
    try:
        driven = _shot_driven(set(rigs))
        if driven:
            print("shot-driven rig nodes:", {k: len(v) for k, v in driven.items()})
            for ns, d in _bake_driven(driven, start, end).items():
                rigs[ns]["driven"] = d
    except Exception as e:
        print("shot-driven export failed:", e)
    tick("  shot-driven bake")
    data = {"format": "ritmo-anim", "version": 1, "fps": _fps(),
            "start": int(cmds.playbackOptions(q=True, minTime=True)), "end": int(cmds.playbackOptions(q=True, maxTime=True)),
            "source": os.path.basename(cmds.file(q=True, sceneName=True) or ""), "rigs": list(rigs.values())}
    with open(path, "w") as f:
        json.dump(data, f)
    return data


CAMERA_ATTRS = ["filmFit", "horizontalFilmOffset", "verticalFilmOffset", "overscan", "lensSqueezeRatio", "cameraScale",
                "panZoomEnabled", "horizontalPan", "verticalPan", "zoom", "depthOfField", "focusDistance", "fStop",
                "focusRegionScale"]


def export_cameras(path, start=None, end=None):
    start = int(cmds.playbackOptions(q=True, minTime=True)) if start is None else start
    end = int(cmds.playbackOptions(q=True, maxTime=True)) if end is None else end
    cams = []
    for shape in cmds.ls(type="camera", long=True) or []:
        xf = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
        if _split(xf)[1] in DEFAULT_CAMS or cmds.camera(shape, q=True, startupCamera=True):
            continue
        cams.append((xf, shape, {}))
    if not cams:
        return None
    keep = cmds.currentTime(q=True)
    for f in range(start, end + 1):
        cmds.currentTime(f, edit=True, update=True)
        for xf, shape, samples in cams:
            d = {"m": cmds.xform(xf, q=True, ws=True, m=True), "fl": cmds.getAttr(shape + ".focalLength"),
                 "hfa": cmds.getAttr(shape + ".horizontalFilmAperture"),
                 "vfa": cmds.getAttr(shape + ".verticalFilmAperture"),
                 "near": cmds.getAttr(shape + ".nearClipPlane"), "far": cmds.getAttr(shape + ".farClipPlane")}
            for a in CAMERA_ATTRS:            # every optical / display attribute (film fit, offsets, pan/zoom, DoF...)
                try:
                    d[a] = float(cmds.getAttr(shape + "." + a))
                except Exception:
                    pass
            samples[str(f)] = d
    cmds.currentTime(keep, edit=True)
    try:
        res = [cmds.getAttr("defaultResolution.width"), cmds.getAttr("defaultResolution.height"),
               cmds.getAttr("defaultResolution.deviceAspectRatio"), cmds.getAttr("defaultResolution.pixelAspect")]
    except Exception:
        res = [1920, 1080, 16 / 9.0, 1.0]
    data = {"format": "ritmo-cameras", "version": 2, "fps": _fps(), "resolution": res,
            "cameras": [{"name": _split(xf)[1], "samples": s} for xf, shape, s in cams]}
    with open(path, "w") as f:
        json.dump(data, f)
    return data


_T0 = [time.time()]


def tick(what):
    """Time of each step (in the mayapy log): where opening a shot spends its time."""
    t = time.time()
    print("RITMO_TIME %-22s %7.1fs" % (what, t - _T0[0]))
    sys.stdout.flush()
    _T0[0] = t


def export_shot(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    anim = os.path.join(out_dir, "shot.ranim.json")
    cams = os.path.join(out_dir, "shot.rcam.json")
    a = export_animation(anim)
    tick("animation")
    c = export_cameras(cams)
    tick("cameras")
    props = os.path.join(out_dir, "props.abc")
    try:
        nprops = export_props(props, a["start"], a["end"])
    except Exception as e:            # props are a bonus: never lose the animation because of them
        print("props export failed:", e)
        nprops = 0
    tick("props")
    try:
        sets = export_sets(out_dir, a["start"], a["end"])
    except Exception as e:
        print("sets export failed:", e)
        sets = []
    tick("sets")
    layers = os.path.join(out_dir, "layers.json")
    try:
        display_layers(layers)
    except Exception as e:
        print("layers export failed:", e)
        layers = None
    res = {"anim": anim, "cameras": cams if c else None, "start": a["start"], "end": a["end"], "fps": a["fps"],
           "rigs": [(r["namespace"], r["rigName"], len(r["curves"])) for r in a["rigs"]],
           "references": references(), "props": props if nprops else None, "sets": sets, "layers": layers,
           "scene": cmds.file(q=True, sceneName=True)}
    with open(os.path.join(out_dir, "shot.json"), "w") as f:
        json.dump(res, f)
    return res


def export_rig_file(rig_file, out):
    """Open a rig file and export everything in it (minus default cameras) with ritmo_export."""
    import ritmo_export
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cmds.file(rig_file, open=True, force=True, prompt=False, ignoreVersion=True)
    # nodes from references inside this file (a layout referencing characters) are exported on their own
    roots = [r for r in cmds.ls(assemblies=True) if r not in DEFAULT_CAMS
             and not cmds.referenceQuery(r, isNodeReferenced=True)]
    if not roots:
        raise RuntimeError("nothing of its own to export in %s" % rig_file)
    data = ritmo_export.export_rig(roots, out)
    return {"rig": out, "name": data.get("name"), "controls": sum(1 for n in data["nodes"] if n.get("isControl"))}


# ----------------------------------------------------------------------------- toolanim scene -> Maya scene
UNIT_OF_FPS = {v: k for k, v in FPS.items()}
REF_TYPES = {".ma": ("mayaAscii", None), ".mb": ("mayaBinary", None), ".abc": ("Alembic", "AbcImport"),
             ".fbx": ("FBX", "fbxmaya"), ".usd": ("USD Import", "mayaUsdPlugin"), ".usda": ("USD Import", "mayaUsdPlugin"),
             ".usdc": ("USD Import", "mayaUsdPlugin"), ".usdz": ("USD Import", "mayaUsdPlugin")}


def _norm(p):
    return os.path.normcase(os.path.normpath(p or ""))


def _ns_name(text):
    import re
    t = re.sub(r"[^A-Za-z0-9_]", "_", text or "set")
    return ("_" + t) if t[:1].isdigit() else t


def build_scene(spec):
    """A Maya scene for what was animated in toolanim: the Maya shot it came from (or a new scene), every rig
    and set referenced with the namespace it has in toolanim, and the animation applied. Saved to spec["out"]
    only (the shot and the referenced files are never written). {"out", "rigs", "sets", "curves", "warnings"}"""
    import ritmo_maya
    out, warnings = spec["out"], []
    protected = {_norm(spec.get("shot"))} | {_norm(r.get("source")) for r in spec["rigs"]} | \
                {_norm(st.get("path")) for st in spec["sets"]}
    if _norm(out) in protected:
        raise RuntimeError("the Maya scene must be saved to a new file, not over a referenced one")
    if spec.get("shot") and os.path.exists(spec["shot"]):
        cmds.file(spec["shot"], open=True, force=True, prompt=False, ignoreVersion=True)
    else:
        cmds.file(new=True, force=True)
        fps = float(spec.get("fps") or 24)
        unit = UNIT_OF_FPS.get(int(fps)) if fps == int(fps) else None
        try:
            cmds.currentUnit(time=unit or "%gfps" % fps)
        except Exception:
            warnings.append("frame rate %g fps could not be set" % fps)
    have = {_norm(cmds.referenceQuery(r, filename=True, withoutCopyNumber=True))
            for r in cmds.ls(type="reference") or [] if _safe_ref(r)}
    rigs_done = []
    for r in spec["rigs"]:
        ns = r["namespace"]
        if cmds.namespace(exists=":" + ns):
            rigs_done.append(ns); continue                 # already in the shot
        src = r.get("source")
        if not src or not os.path.exists(src):
            warnings.append("rig %s: Maya file not found (%s)" % (ns, src or "none")); continue
        cmds.file(src, reference=True, namespace=ns, prompt=False, ignoreVersion=True)
        rigs_done.append(ns)
    skin_vtx = 0
    for r in spec["rigs"]:
        if r.get("skinWeights") and r["namespace"] in rigs_done:
            skin_vtx += apply_skin_weights(r["namespace"], r["skinWeights"], warnings)
    sets_done = []
    edits = 0
    for st in spec["sets"]:
        if st.get("local"):                       # the shot's own props: already in the shot, only its edits
            edits += apply_set_edits(st, None, warnings); continue
        src = st.get("path")
        if not src or not os.path.exists(src):
            warnings.append("set %s: file not found (%s)" % (st.get("name"), src)); continue
        if _norm(src) in have:                          # the shot already references it
            ns0 = next((cmds.referenceQuery(r, namespace=True).lstrip(":") for r in cmds.ls(type="reference") or []
                        if _safe_ref(r) and _norm(cmds.referenceQuery(r, filename=True, withoutCopyNumber=True)) == _norm(src)), None)
            edits += apply_set_edits(st, ns0, warnings)
            sets_done.append(st.get("name")); continue
        ext = os.path.splitext(src)[1].lower()
        rtype, plugin = REF_TYPES.get(ext, (None, None))
        if rtype is None:
            warnings.append("set %s: %s files cannot be referenced in Maya" % (st.get("name"), ext)); continue
        if plugin and not cmds.pluginInfo(plugin, q=True, loaded=True):
            try:
                cmds.loadPlugin(plugin, quiet=True)
            except Exception:
                warnings.append("set %s: Maya plug-in %s is not available" % (st.get("name"), plugin)); continue
        ns = _ns_name(st.get("name") or os.path.splitext(os.path.basename(src))[0])
        nodes = cmds.file(src, reference=True, type=rtype, namespace=ns, prompt=False, returnNewNodes=True) or []
        if st.get("visible") is False:
            for t in cmds.ls(nodes, assemblies=True) or []:
                cmds.setAttr(t + ".visibility", 0)
        edits += apply_set_edits(st, ns, warnings)
        sets_done.append(st.get("name"))
    curves = ritmo_maya.import_animation(spec["anim"]) if spec.get("anim") else 0
    last = getattr(ritmo_maya, "LAST_IMPORT", {})
    if last.get("driven"):
        warnings.append("%d channels are driven in Maya (constraint, blendParent, animation layer...) and were left "
                        "as they are: %s" % (len(last["driven"]), ", ".join(last["driven"][:6])))
    if last.get("missing"):
        warnings.append("%d channels were not found in Maya: %s" % (len(last["missing"]), ", ".join(last["missing"][:6])))
    cmds.file(rename=out)
    cmds.file(save=True, force=True, type="mayaBinary" if out.lower().endswith(".mb") else "mayaAscii")
    return {"out": out, "rigs": rigs_done, "sets": sets_done, "curves": curves, "setEdits": edits,
            "skinVertices": skin_vtx, "warnings": warnings}


def _ns_node(ns, name):
    """Node `name` (exported without namespaces, maybe a partial DAG path) inside namespace ns."""
    parts = [p for p in name.split("|") if p]
    cand = "|".join("%s:%s" % (ns, p) for p in parts) if ns else "|".join(parts)
    found = cmds.ls(cand, long=True) or cmds.ls("*" + cand, long=True) or []
    if not found and parts:
        found = cmds.ls(("%s:%s" % (ns, parts[-1])) if ns else parts[-1], long=True) or []
    return found[0] if len(found) == 1 else (found[0] if found else None)


SKIN_SCRIPT = r'''
import json
import maya.cmds as cmds
import maya.api.OpenMaya as om
import maya.api.OpenMayaAnim as oma
def _toolanim_skin(data):
    for node, (infl_names, rows) in data.items():
        if not cmds.objExists(node):
            continue
        sel = om.MSelectionList(); sel.add(node)
        fn = oma.MFnSkinCluster(sel.getDependNode(0))
        paths = fn.influenceObjects()
        idx = dict((p.partialPathName().split("|")[-1].split(":")[-1], k) for k, p in enumerate(paths))
        cols = [idx.get(n) for n in infl_names]
        verts = sorted(int(v) for v in rows)
        comp = om.MFnSingleIndexedComponent(); cobj = comp.create(om.MFn.kMeshVertComponent); comp.addElements(verts)
        flat = om.MDoubleArray(len(verts) * len(paths), 0.0)
        for i, v in enumerate(verts):
            for j, w in rows[str(v)]:
                if cols[j] is not None:
                    flat[i * len(paths) + cols[j]] = w
        fn.setWeights(fn.getPathAtIndex(0), cobj, om.MIntArray(list(range(len(paths)))), flat, False)
_toolanim_skin(json.loads(%r))
'''


def apply_skin_weights(ns, skins, warnings):
    """Weights painted in toolanim on the rig's skinClusters. Maya cannot re-apply weightList edits of a referenced
    skinCluster when the scene opens (the reference edit fails), so a script node of the saved scene sets them
    (through the API: no reference edits) every time it is opened. skins: {skinCluster: {geometry index:
    {vertex: [[influence, weight], ...]}}}. Returns the vertices set."""
    data = {}
    done = 0
    for name, per_gi in skins.items():
        node = _ns_node(ns, name)
        if not node or cmds.nodeType(node) != "skinCluster":
            warnings.append("skin weights: %s:%s not found" % (ns, name)); continue
        for gi, rows in per_gi.items():
            if int(gi) != 0:
                warnings.append("skin weights: %s geometry %s skipped (only the first geometry of a skinCluster)" % (node, gi))
                continue
            names = sorted({n.split("|")[-1].split(":")[-1] for pairs in rows.values() for n, _w in pairs})
            col = {n: k for k, n in enumerate(names)}
            data[node] = [names, {v: [[col[n.split("|")[-1].split(":")[-1]], round(float(w), 7)] for n, w in pairs]
                                  for v, pairs in rows.items()}]
            done += len(rows)
    if data:
        code = SKIN_SCRIPT % json.dumps(data)
        sn = cmds.scriptNode(name="toolanim_skinWeights_%s" % ns.replace(":", "_"), scriptType=1, sourceType="python",
                             beforeScript=code)
        exec(compile(code, sn, "exec"), {})          # this session too (the scene is saved right after)
    return done


def _strip_ns(path):
    return "|".join(p.split(":")[-1] for p in path.replace("/", "|").split("|") if p)


def _set_nodes(ns):
    """{path without namespaces: [long names]} of the transforms in the scene, those in namespace ns first."""
    idx = {}
    for t in cmds.ls(type="transform", long=True) or []:
        idx.setdefault(_strip_ns(t), []).append(t)
    if ns:
        for k, v in idx.items():
            v.sort(key=lambda n: 0 if ("|" + ns + ":") in n else 1)
    return idx


def _euler_xyz(r):
    import math
    e = om.MEulerRotation(*[math.radians(a) for a in r])
    return e.asMatrix()


def apply_set_edits(st, ns, warnings):
    """Objects of a set hidden or moved in toolanim (outliner eye, move/rotate/scale of a set object)."""
    hidden, ovs = st.get("hidden") or [], st.get("overrides") or {}
    if not hidden and not ovs:
        return 0
    idx, n = _set_nodes(ns), 0

    def find(path):
        c = idx.get(_strip_ns(path))
        return c[0] if c else None
    for h in hidden:
        node = find(h)
        if node is None:
            warnings.append("set %s: %s not found" % (st.get("name"), h.split("/")[-1])); continue
        try:
            cmds.setAttr(node + ".visibility", 0); n += 1
        except Exception:
            warnings.append("set %s: visibility of %s is locked or driven" % (st.get("name"), node.split("|")[-1]))
    for path, ov in ovs.items():
        node = find(path)
        if node is None:
            warnings.append("set %s: %s not found" % (st.get("name"), path.split("/")[-1])); continue
        if cmds.keyframe(node, q=True, keyframeCount=True):
            warnings.append("set %s: %s is animated, its move was not applied" % (st.get("name"), node.split("|")[-1]))
            continue
        bb = cmds.exactWorldBoundingBox(node)
        piv = om.MVector((bb[0] + bb[3]) * 0.5, bb[1], (bb[2] + bb[5]) * 0.5)
        t = ov.get("t", [0, 0, 0]); s = ov.get("s", [1, 1, 1])
        S = om.MMatrix([s[0], 0, 0, 0, 0, s[1], 0, 0, 0, 0, s[2], 0, 0, 0, 0, 1])
        A = om.MMatrix([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -piv.x, -piv.y, -piv.z, 1])
        B = om.MMatrix([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, piv.x + t[0], piv.y + t[1], piv.z + t[2], 1])
        D = A * (S * _euler_xyz(ov.get("r", [0, 0, 0]))) * B          # same as toolanim's override_matrix
        W = om.MMatrix(cmds.xform(node, q=True, ws=True, matrix=True))
        try:
            cmds.xform(node, ws=True, matrix=list(W * D)); n += 1
        except Exception:
            warnings.append("set %s: %s has locked or driven transforms" % (st.get("name"), node.split("|")[-1]))
    return n


def _safe_ref(r):
    try:
        return cmds.referenceQuery(r, filename=True)
    except Exception:
        return None


if __name__ == "__main__":
    import maya.standalone
    maya.standalone.initialize(name="python")
    if sys.argv[1] == "--rig":
        print("RITMO_SHOT", json.dumps(export_rig_file(sys.argv[2], sys.argv[3])))
        sys.exit(0)
    if sys.argv[1] == "--build":
        with open(sys.argv[2], encoding="utf-8") as fh:
            print("RITMO_SHOT", json.dumps(build_scene(json.load(fh))))
        sys.exit(0)
    scene, out = sys.argv[1], sys.argv[2]
    tick("maya start")
    cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
    tick("open scene")
    print("RITMO_SHOT", json.dumps(export_shot(out)))
