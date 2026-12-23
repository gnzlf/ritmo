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
    if sys.platform != "win32":
        exe = exe[:-4] if exe.endswith(".exe") else exe
    env = os.environ.get("RITMO_MAYA_BIN")
    if env and os.path.exists(os.path.join(env, exe)):
        return os.path.join(env, exe)
    if sys.platform == "win32":
        pats = [r"C:\Program Files\Autodesk\Maya20*\bin\%s" % exe, r"C:\Program Files\Autodesk\Maya*\bin\%s" % exe]
    else:                                   # Linux installs (/usr/autodesk/maya2024/bin), macOS bundles
        pats = ["/usr/autodesk/maya20*/bin/%s" % exe, "/usr/autodesk/maya*/bin/%s" % exe,
                "/Applications/Autodesk/maya20*/Maya.app/Contents/bin/%s" % exe]
    found = sorted({p for pat in pats for p in glob.glob(pat)}, reverse=True)
    return found[0] if found else None


def find_mayapy():
    return find_maya("mayapy.exe")


SHOT_EXPORT_VERSION = 15     # bump when the shot exporter changes
RIG_EXPORT_VERSION = 29      # bump when the rig exporter changes, so cached rigs are exported again
# 25: control shapes' visibility / drawing overrides (controls the rig hides through their curve shape)
# 26: blendShape target deltas copied while Maya keeps them (older exports could hold garbage: exploded vertices)
# 27: NURBS construction history (rebuildSurface...) exported as its geometry: ribbons / follicle rigs work
# 28: tweaks stored on shapes with history (controlPoints / pnts) exported: face control shapes in place
# 29: poseInterpolator outputs sampled in Maya (pose-space correctives)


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
                       creationflags=0x08000000 if sys.platform == "win32" else 0)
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


def export_shading(scene, mayapy=None, timeout=1800):
    """The shading networks of a Maya file (a rig on its own, a shot toolanim read before it kept them)."""
    mayapy = mayapy or find_mayapy()
    out = os.path.join(cache_dir("shading"), _key(scene, "n1") + ".json")
    if not os.path.exists(out):
        if not mayapy:
            raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
        _run(mayapy, ["--shading", scene, out], timeout)
    with open(out, encoding="utf-8") as fh:
        return json.load(fh)


_EXPORT_FAILED = set()      # rig files mayapy could not export again in this session


def _rig_cache_path(rig_file):
    return os.path.join(cache_dir("rigs"), _key(rig_file, "v%d" % RIG_EXPORT_VERSION) + ".rrig.json")


def _rig_cached(rig_file):
    try:
        return os.path.exists(_rig_cache_path(rig_file))
    except OSError:
        return False


def export_rig_cached(rig_file, mayapy=None, timeout=3600, force=False):
    """rig_file (.ma/.mb) -> cached .rrig.json; exported with mayapy only when the file changed."""
    mayapy = mayapy or find_mayapy()
    out = _rig_cache_path(rig_file)
    if os.path.exists(out) and not force:
        return out, True
    older = _older_rig_cache(rig_file)
    if older and not force and rig_file in _EXPORT_FAILED:     # Maya already failed on it in this session
        return older, True
    if not mayapy:
        if older:                       # no Maya here: the rig as an older exporter wrote it, rather than nothing
            return older, True
        raise RuntimeError("mayapy not found")
    # the exporter writes the .rgeo first and the .rrig.json last: the json only exists after a full export
    try:
        _run(mayapy, ["--rig", rig_file, out], timeout)
    except Exception:
        if older and not force:         # Maya failed (broken install, no licence...): keep working with the old export
            _EXPORT_FAILED.add(rig_file)
            print("toolanim: the rig could not be exported again, using the previous export: %s" % older)
            return older, True
        raise
    return out, False


def _older_rig_cache(rig_file):
    """The newest cached export of this same rig file (same size and date) by an older exporter version."""
    folder = os.path.dirname(_rig_cache_path(rig_file))
    for v in range(RIG_EXPORT_VERSION - 1, 0, -1):
        p = os.path.join(folder, _key(rig_file, "v%d" % v) + ".rrig.json")
        if os.path.exists(p):
            return p
    return None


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
    spec = _build_spec(scene, out, tmp)
    spec_path = os.path.join(tmp, "build.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    return _run(mayapy, ["--build", spec_path], timeout)


def studio_export(scene, tool_dir, module, sets=(), slack=True, export_root=None, comment="", mayapy=None,
                  timeout=4 * 3600):
    """Export the shot's Alembics with the studio's Maya exporter (tool_dir / module), in batch Maya: the Maya
    shot is rebuilt with toolanim's animation, then the exporter runs as its EXPORT button does. Every export
    set of the shot when `sets` is empty. export_root: write there instead of the shot's publish folders.
    Returns {"sets": [{"set", "ok", "version", "path" | "error"}], "frames", "build"}."""
    import tempfile
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
    shot = (scene.maya_reference or {}).get("scene")
    if not shot:
        raise RuntimeError("this scene was not opened from a Maya shot: the exporter needs the shot's file")
    tmp = tempfile.mkdtemp(prefix="toolanim_export_")
    spec = {"build": _build_spec(scene, os.path.join(tmp, "rebuilt.ma"), tmp), "shot": shot,
            "tool_dir": tool_dir, "module": module, "sets": list(sets or ()), "slack": bool(slack),
            "export_root": export_root, "comment": comment}
    spec_path = os.path.join(tmp, "export.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    return _run(mayapy, ["--studio-export", spec_path], timeout)


def alembic_export(scene, path, options=None, roots=None, mayapy=None, timeout=4 * 3600):
    """Maya's own Alembic export (Cache > Alembic Cache > Export All / Export Selection to Alembic) of the toolanim
    scene: batch Maya rebuilds it (the Maya shot it came from, or a new scene with its rigs referenced) and runs
    AbcExport with the options of Maya's dialog (ritmo_pipeline.DEFAULTS). roots: [[namespace, name, kind]] for
    Export Selection (kind "control" or "mesh"), None for Export All. Returns {"file", "job", "frames", ...}."""
    import tempfile
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
    tmp = tempfile.mkdtemp(prefix="toolanim_abc_")
    spec = {"build": _build_spec(scene, os.path.join(tmp, "rebuilt.ma"), tmp), "file": os.path.abspath(path),
            "options": dict(options or {}), "roots": roots}
    spec_path = os.path.join(tmp, "abc.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    return _run(mayapy, ["--abc-export", spec_path], timeout)


def _build_spec(scene, out, tmp):
    anim = os.path.join(tmp, "anim.ranim.json")
    rigs = []
    for r in scene.rigs:
        if r.rig.name and any(getattr(r.rig, k, False) for k in
                              ("is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig", "is_model_rig")):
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
    return spec


def open_maya_scene(scene, progress=print, mayapy=None):
    """Everything toolanim needs to open a Maya animation scene: {shot..., rigs: [(namespace, rrig_path)]}."""
    mayapy = mayapy or find_mayapy()
    if not mayapy:
        raise RuntimeError("Maya (mayapy.exe) was not found on this computer.")
    progress("Reading the shot in Maya…")
    res = export_shot(scene, mayapy=mayapy)
    refs = []
    for ref in res.get("references", []):
        if not ref.get("isRig"):
            continue
        if not os.path.exists(ref["path"]):
            progress("Rig file not found: %s" % ref["path"]); continue
        refs.append(ref)
    # rigs not exported yet are exported at the same time, one mayapy each (the first time only)
    todo = sorted({r["path"] for r in refs if not _rig_cached(r["path"])})
    if todo:
        progress("Exporting %d rig(s) in Maya (only the first time): %s" % (
            len(todo), ", ".join(os.path.basename(p) for p in todo)))
    done = {}
    from concurrent.futures import ThreadPoolExecutor
    jobs = int(os.environ.get("TOOLANIM_RIG_EXPORT_JOBS", "3") or 3)   # each mayapy needs a few GB of RAM
    with ThreadPoolExecutor(max_workers=max(1, min(len(todo), jobs))) as ex:
        futs = {p: ex.submit(export_rig_cached, p, mayapy) for p in {r["path"] for r in refs}}
        for p, f in futs.items():
            try:
                done[p] = f.result()[0]
            except Exception as e:      # one bad reference must not stop the shot from opening
                done[p] = e
    rigs = []
    for ref in refs:
        r = done.get(ref["path"])
        if isinstance(r, Exception) or r is None:
            e = r
            progress("Skipped %s: %s" % (ref["namespace"], str(e).splitlines()[-1][:200] if str(e) else e))
            res.setdefault("skipped", []).append(ref["namespace"])
            continue
        rigs.append((ref["namespace"], r))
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
