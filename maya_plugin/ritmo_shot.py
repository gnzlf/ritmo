"""Export a Maya animation shot for toolanim: control animation (.ranim.json) + cameras (.rcam.json).

In Maya:      import ritmo_shot; ritmo_shot.export_shot("C:/shots/sh010_ritmo")
From mayapy:  mayapy ritmo_shot.py scene.ma out_dir
Curves keep Maya's exact tangent slopes; un-keyed control channels are written as statics.
"""
import json
import os
import sys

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
            if cmds.objectType(d, isAType="transform"):
                out.add(cmds.ls(d, long=True)[0])
    return sorted(out)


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
            crvs = cmds.listConnections(plug, s=True, d=False, type="animCurve", skipConversionNodes=True) or []
            cid = "%s.%s" % (name, attr)
            if crvs and cmds.objectType(crvs[0]).startswith("animCurveT"):
                r["curves"][cid] = anim_curve_dict(crvs[0], True)
            elif not cmds.listConnections(plug, s=True, d=False):
                v = _plug_value(node, attr)
                if v is not None:
                    r["static"][cid] = v
        if cmds.attributeQuery("rotateOrder", node=node, exists=True):
            ro = cmds.getAttr(node + ".rotateOrder")
            if ro:
                r["rotateOrders"][name] = ro
    data = {"format": "ritmo-anim", "version": 1, "fps": _fps(),
            "start": int(cmds.playbackOptions(q=True, minTime=True)), "end": int(cmds.playbackOptions(q=True, maxTime=True)),
            "source": os.path.basename(cmds.file(q=True, sceneName=True) or ""), "rigs": list(rigs.values())}
    with open(path, "w") as f:
        json.dump(data, f)
    return data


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
            samples[str(f)] = {"m": cmds.xform(xf, q=True, ws=True, m=True), "fl": cmds.getAttr(shape + ".focalLength"),
                               "hfa": cmds.getAttr(shape + ".horizontalFilmAperture"),
                               "vfa": cmds.getAttr(shape + ".verticalFilmAperture"),
                               "near": cmds.getAttr(shape + ".nearClipPlane"), "far": cmds.getAttr(shape + ".farClipPlane")}
    cmds.currentTime(keep, edit=True)
    data = {"format": "ritmo-cameras", "version": 1, "fps": _fps(),
            "cameras": [{"name": _split(xf)[1], "samples": s} for xf, shape, s in cams]}
    with open(path, "w") as f:
        json.dump(data, f)
    return data


def export_shot(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    anim = os.path.join(out_dir, "shot.ranim.json")
    cams = os.path.join(out_dir, "shot.rcam.json")
    a = export_animation(anim)
    c = export_cameras(cams)
    res = {"anim": anim, "cameras": cams if c else None, "start": a["start"], "end": a["end"], "fps": a["fps"],
           "rigs": [(r["namespace"], r["rigName"], len(r["curves"])) for r in a["rigs"]]}
    with open(os.path.join(out_dir, "shot.json"), "w") as f:
        json.dump(res, f)
    return res


if __name__ == "__main__":
    import maya.standalone
    maya.standalone.initialize(name="python")
    scene, out = sys.argv[1], sys.argv[2]
    cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
    print("RITMO_SHOT", json.dumps(export_shot(out)))
