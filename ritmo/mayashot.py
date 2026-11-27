"""Bridge to a local Maya: export a shot (animation + cameras) with mayapy, and Maya playblasts for comparison."""
import glob
import json
import os
import subprocess
import sys


def _plugin_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", "maya_plugin"), os.path.join(getattr(sys, "_MEIPASS", here), "maya_plugin")):
        if os.path.exists(os.path.join(cand, "ritmo_shot.py")):
            return os.path.abspath(cand)
    return os.path.join(here, "..", "maya_plugin")


def find_maya(exe="mayapy.exe"):
    env = os.environ.get("RITMO_MAYA_BIN")
    if env and os.path.exists(os.path.join(env, exe)):
        return os.path.join(env, exe)
    pats = [r"C:\Program Files\Autodesk\Maya20*\bin\%s" % exe, r"C:\Program Files\Autodesk\Maya*\bin\%s" % exe]
    found = sorted({p for pat in pats for p in glob.glob(pat)}, reverse=True)
    return found[0] if found else None


def find_mayapy():
    return find_maya("mayapy.exe")


def export_shot(scene, out_dir=None, mayapy=None, timeout=1800):
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("mayapy not found")
    out_dir = out_dir or os.path.splitext(scene)[0] + "_ritmo"
    script = os.path.join(_plugin_dir(), "ritmo_shot.py")
    r = subprocess.run([mayapy, script, scene, out_dir], capture_output=True, text=True, timeout=timeout,
                       creationflags=0x08000000)
    for line in r.stdout.splitlines():
        if line.startswith("RITMO_SHOT "):
            return json.loads(line[len("RITMO_SHOT "):])
    raise RuntimeError((r.stderr or r.stdout)[-2000:])


MAYA_PLAYBLAST = r'''
import maya.cmds as cmds, maya.utils, os, sys, json
args = json.loads(os.environ["RITMO_PB_ARGS"])
def go():
    try:
        cmds.file(args["scene"], open=True, force=True, prompt=False, ignoreVersion=True)
        cam = args.get("camera")
        panels = cmds.getPanel(type="modelPanel") or []
        panel = "modelPanel4" if "modelPanel4" in panels else (panels[0] if panels else None)
        if panel:
            cmds.setFocus(panel)
        if cam and panel:
            cams = [c for c in cmds.ls(type="camera", long=True) if cmds.listRelatives(c, p=True)[0].split(":")[-1] == cam]
            if cams:
                cmds.lookThru(panel, cams[0])
        if panel:
            cmds.modelEditor(panel, e=True, allObjects=False, polymeshes=True, displayTextures=True,
                             displayAppearance="smoothShaded", grid=False, hud=False, headsUpDisplay=False,
                             cameras=False, selectionHiliteDisplay=False)
        cmds.setAttr("defaultResolution.width", args["w"]); cmds.setAttr("defaultResolution.height", args["h"])
        cmds.select(clear=True)
        cmds.displayPref(displayGradient=False)
        cmds.displayRGBColor("background", 0.0, 0.0, 0.0)
        def pb(name):
            cmds.playblast(filename=os.path.join(args["out"], name), format="image", compression="png",
                           editorPanelName=panel,
                           startTime=args["start"], endTime=args["end"], widthHeight=(args["w"], args["h"]), percent=100,
                           viewer=False, showOrnaments=False, offScreen=True, forceOverwrite=True, framePadding=4, quality=100)
        pb("maya")
        if args.get("mask") and panel:
            # silhouette pass: default material, flat lighting -> every mesh pixel is clearly non-black
            cmds.modelEditor(panel, e=True, useDefaultMaterial=True, displayLights="flat", displayTextures=False)
            pb("maya_mask")
    except Exception as e:
        open(os.path.join(args["out"], "maya_error.txt"), "w").write(str(e))
    cmds.quit(force=True)
maya.utils.executeDeferred(go)
'''


def maya_playblast(scene, out_dir, start, end, w=1280, h=720, camera=None, timeout=3600, mask=True):
    """Playblast a scene with the Maya GUI (batch Maya cannot playblast). Frames: out_dir/maya.####.png"""
    maya = find_maya("maya.exe")
    if not maya:
        raise RuntimeError("maya.exe not found")
    os.makedirs(out_dir, exist_ok=True)
    script = os.path.join(out_dir, "_ritmo_playblast.py")
    with open(script, "w") as f:
        f.write(MAYA_PLAYBLAST)
    env = dict(os.environ, RITMO_PB_ARGS=json.dumps({"scene": scene, "out": out_dir, "start": start, "end": end,
                                                     "w": w, "h": h, "camera": camera, "mask": mask}))
    cmd = [maya, "-command", 'python("exec(open(r\'%s\').read())")' % script.replace("\\", "/")]
    subprocess.run(cmd, env=env, timeout=timeout)
    err = os.path.join(out_dir, "maya_error.txt")
    if os.path.exists(err):
        raise RuntimeError(open(err).read())
    return sorted(glob.glob(os.path.join(out_dir, "maya.*.png")))
