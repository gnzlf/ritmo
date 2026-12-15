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


SHOT_EXPORT_VERSION = 11     # bump when the shot exporter changes
RIG_EXPORT_VERSION = 24      # bump when the rig exporter changes, so cached rigs are exported again


def cache_dir(*parts):
    from .app_paths import data_dir
    d = os.path.join(data_dir(), "maya_cache", *parts)
    os.makedirs(d, exist_ok=True)
    return d


def _key(path, extra=""):
    import hashlib
    st = os.stat(path)
    h = hashlib.sha1(("%s|%d|%d|%s" % (os.path.normcase(os.path.abspath(path)), st.st_size, int(st.st_mtime), extra)).encode())
    return "%s_%s" % (os.path.splitext(os.path.basename(path))[0].replace(" ", "_"), h.hexdigest()[:10])


def _run(mayapy, args, timeout):
    script = os.path.join(_plugin_dir(), "ritmo_shot.py")
    r = subprocess.run([mayapy, script] + args, capture_output=True, text=True, timeout=timeout,
                       creationflags=0x08000000)
    try:                       # keep Maya's output for troubleshooting
        with open(os.path.join(cache_dir(), "last_mayapy.log"), "w", encoding="utf-8", errors="replace") as fh:
            nl = chr(10)
            fh.write(" ".join([mayapy, script] + list(args)) + nl + r.stdout + nl + "--- stderr ---" + nl + r.stderr)
    except OSError:
        pass
    for line in r.stdout.splitlines():
        if line.startswith("RITMO_SHOT "):
            return json.loads(line[len("RITMO_SHOT "):])
    err = [l for l in (r.stderr + r.stdout).splitlines() if "rror" in l or "Traceback" in l]
    raise RuntimeError(chr(10).join(err[-12:]) or (r.stderr or r.stdout)[-2000:])


def export_shot(scene, out_dir=None, mayapy=None, timeout=1800):
    """Animation, cameras, references and props of a Maya scene. Output goes to the per-user cache
    (never next to the scene: production folders stay untouched)."""
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("mayapy not found")
    cached = out_dir is None
    out_dir = out_dir or cache_dir("shots", _key(scene, "s%d" % SHOT_EXPORT_VERSION))
    done = os.path.join(out_dir, "result.json")
    if cached and os.path.exists(done):           # the scene did not change since the last time: reuse it
        try:
            with open(done, encoding="utf-8") as fh:
                res = json.load(fh)
            if os.path.exists(res.get("anim", "")):
                return res
        except (OSError, ValueError):
            pass
    res = _run(mayapy, [scene, out_dir], timeout)
    if cached:
        try:
            with open(done, "w", encoding="utf-8") as fh:
                json.dump(res, fh)
        except OSError:
            pass
    return res


def export_rig_cached(rig_file, mayapy=None, timeout=3600, force=False):
    """rig_file (.ma/.mb) -> cached .rrig.json; exported with mayapy only when the file changed."""
    mayapy = mayapy or find_mayapy()
    out = os.path.join(cache_dir("rigs"), _key(rig_file, "v%d" % RIG_EXPORT_VERSION) + ".rrig.json")
    if os.path.exists(out) and not force:
        return out, True
    if not mayapy:
        raise RuntimeError("mayapy not found")
    # the exporter writes the .rgeo first and the .rrig.json last: the json only exists after a full export
    _run(mayapy, ["--rig", rig_file, out], timeout)
    return out, False


def build_maya_scene(scene, out, mayapy=None, timeout=3600):
    """Write a Maya scene (out: .ma / .mb) for a toolanim scene: the Maya shot it came from or a new scene,
    every rig and set referenced with its toolanim namespace, and the animation applied. Only `out` is written."""
    import tempfile
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
    if not out.lower().endswith((".ma", ".mb")):
        out += ".ma"
    out = os.path.abspath(out)
    tmp = tempfile.mkdtemp(prefix="toolanim_maya_")
    anim = os.path.join(tmp, "anim.ranim.json")
    rigs = []
    for r in scene.rigs:
        if r.rig.name and any(getattr(r.rig, k, False) for k in
                              ("is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_model_rig")):
            continue
        src = r.source
        if not src:
            data_src = (getattr(getattr(r.rig, "prog", None), "data", None) or {}).get("source")
            src = data_src if data_src and str(data_src).lower().endswith((".ma", ".mb")) else None
        e = {"namespace": r.namespace, "source": src}
        if getattr(r, "skin_edits", None):
            e["skinWeights"] = r.serialize_skin()        # painted in toolanim: set on the referenced skinClusters
        rigs.append(e)
    sets = []
    for st in scene.sets:
        e = {"name": st.get("name"), "path": st.get("source") or st.get("path"), "visible": st.get("visible", True),
             "hidden": list(st.get("hidden") or ()), "overrides": dict(st.get("overrides") or {})}
        if st.get("name") == "scene props" and scene.maya_reference:
            e["local"] = True                          # the shot's own props: already there, only their edits
        sets.append(e)
    spec = {"out": out, "anim": anim, "fps": scene.fps, "rigs": rigs, "sets": sets,
            "shot": (scene.maya_reference or {}).get("scene")}
    norm = lambda p: os.path.normcase(os.path.abspath(p))
    if norm(out) in {norm(p) for p in [spec["shot"]] + [r["source"] for r in rigs] + [x["path"] for x in sets] if p}:
        raise RuntimeError("the Maya scene must be saved to a new file, not over the shot or a referenced file")
    scene.export_animation(anim)
    spec_path = os.path.join(tmp, "build.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    return _run(mayapy, ["--build", spec_path], timeout)


def open_maya_scene(scene, progress=print, mayapy=None):
    """Everything toolanim needs to open a Maya animation scene: {shot..., rigs: [(namespace, rrig_path)]}."""
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
    progress("Reading the shot in Maya…")
    res = export_shot(scene, mayapy=mayapy)
    rigs = []
    for ref in res.get("references", []):
        if not ref.get("isRig"):
            continue
        if not os.path.exists(ref["path"]):
            progress("Rig file not found: %s" % ref["path"]); continue
        progress("Exporting rig %s (only the first time)…" % os.path.basename(ref["path"]))
        try:
            path, cached = export_rig_cached(ref["path"], mayapy=mayapy)
        except Exception as e:          # one bad reference must not stop the shot from opening
            progress("Skipped %s: %s" % (ref["namespace"], str(e).splitlines()[-1][:200] if str(e) else e))
            res.setdefault("skipped", []).append(ref["namespace"])
            continue
        rigs.append((ref["namespace"], path))
        res.setdefault("rig_sources", {})[ref["namespace"]] = ref["path"]     # the Maya file it references
    res["rig_files"] = rigs
    return res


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
                             cameras=False, selectionHiliteDisplay=False, wireframeOnShaded=False)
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
