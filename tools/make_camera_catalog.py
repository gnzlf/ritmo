"""Every attribute of Maya's camera (and Arnold's) -> ritmo/core/camera_attrs.json.  mayapy tools/make_camera_catalog.py"""
import json
import os

import maya.standalone
maya.standalone.initialize()
import maya.cmds as cmds  # noqa: E402

cmds.loadPlugin("mtoa", quiet=True)
KINDS = {"double": "double", "float": "double", "doubleLinear": "double", "doubleAngle": "double", "bool": "bool",
         "enum": "enum", "long": "int", "short": "int", "string": "string"}
SKIP = {"visibility", "cameraPrecompTemplate", "imageName", "depthName", "maskName"}
sh = cmds.camera()[1]
dag = set(cmds.listAttr(cmds.createNode("locator")) or [])
rows = []
for a in cmds.listAttr(sh):
    if a in dag or a in SKIP or "." in a:
        continue
    q = lambda **k: cmds.attributeQuery(a, node=sh, **k)
    try:
        t = cmds.getAttr(sh + "." + a, type=True)
        if t not in KINDS or q(hidden=True) or q(multi=True):
            continue
        v = cmds.getAttr(sh + "." + a)
        e = {"attr": a, "type": KINDS[t], "nice": q(niceName=True), "default": v if KINDS[t] != "bool" else int(v)}
        if KINDS[t] == "string":
            e["default"] = v or ""
        elif isinstance(v, float):
            e["default"] = float("%.7g" % v)
        if cmds.getAttr(sh + "." + a, keyable=True):
            e["key"] = 1
        if KINDS[t] in ("double", "int"):
            if q(minExists=True):
                e["min"] = float("%.7g" % q(minimum=True)[0])
            if q(maxExists=True):
                e["max"] = float("%.7g" % q(maximum=True)[0])
        if t == "enum":
            e["enum"] = q(listEnum=True)[0].split(":")
        rows.append(e)
    except Exception as ex:
        print("skip", a, ex)
for e in rows:
    if e["attr"] == "aiTranslator":
        e["default"] = "perspective"
        e["choices"] = ["perspective", "orthographic", "fisheye", "cylindrical", "spherical", "vr_camera", "uv_camera"]
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ritmo", "core", "camera_attrs.json")
with open(out, "w") as f:
    f.write("[\n" + ",\n".join(json.dumps(e) for e in rows) + "\n]\n")
print(len(rows), "attributes")
