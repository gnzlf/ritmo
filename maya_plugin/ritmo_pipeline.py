"""Export a toolanim shot with a studio's own Maya exporter, in batch Maya (mayapy), without opening Maya.

The Maya scene is rebuilt from the toolanim scene (ritmo_shot.build_scene: the Maya shot, its rigs and sets, the
animation of toolanim), then the exporter runs on it exactly as its EXPORT button does. The Alembics therefore
are written by Maya itself, with the exporter's own options and attributes.

Nothing of the studio's tool is stored here: the tool's folder and module come from the user's settings.

spec (JSON):
    build        ritmo_shot.build_scene spec (out = a scratch .ma; the shot is never saved)
    shot         the Maya shot the scene came from: the exporter reads the shot, sequence and publish folders
                 from the scene's name, so the rebuilt scene takes that name (it is not saved under it)
    tool_dir     folder of the exporter's module
    module       module name (the exporter)
    sets         names of the export sets to export, or [] for every export set of the shot
    slack        let the exporter send its notifications (False for tests)
    export_root  optional: write the exports under this folder instead of the shot's publish folders (tests)
    comment      comment saved with the export
"""
import os
import sys
import time
import traceback

import maya.cmds as cmds

PLUGINS = ("AbcExport", "AbcImport", "fbxmaya", "mayaUsdPlugin")


def log(*args):
    print("[toolanim export %s]" % time.strftime("%H:%M:%S"), *args, flush=True)


def _set_names(mod):
    """Every export set of the scene, by the exporter's own listing."""
    sets = mod.ExportSet.get_all_export_sets()
    names = []
    for s in sets or []:
        n = s.name() if hasattr(s, "name") else str(s)
        names.append(n)
    return names


def studio_export(spec):
    import ritmo_shot
    for p in PLUGINS:
        try:
            cmds.loadPlugin(p, quiet=True)
        except Exception as ex:
            log("plug-in %s not loaded: %s" % (p, ex))
    tool_dir, module = spec["tool_dir"], spec["module"]
    if not os.path.isdir(tool_dir):
        raise RuntimeError("exporter folder not found: %s" % tool_dir)
    sys.path.insert(0, tool_dir)
    # import before opening: in batch Maya, loading pymel applies the user preferences and can change the
    # time unit; opening the scene afterwards sets the scene's own unit (same order as the studio's export farm)
    mod = __import__(module)
    log("exporter", getattr(mod, "__file__", module))

    if spec.get("build"):
        built = ritmo_shot.build_scene(spec["build"])
    else:                                     # the shot as it is (reference export, for comparisons)
        cmds.file(spec["shot"], open=True, force=True, prompt=False, ignoreVersion=True)
        built = {}
    for w in built.get("warnings", []):
        log("build:", w)
    shot = spec.get("shot")
    if shot:
        cmds.file(rename=shot)            # only the name: the exporter reads the shot from it; never saved
    root = spec.get("export_root")
    exporter = mod.GUI.__new__(mod.GUI)
    if root:
        os.makedirs(root, exist_ok=True)
        mod.AssetInfo.update_root_path = lambda self: root
        exporter._shot_export_folder_from_scene = lambda: root

    names = list(spec.get("sets") or []) or _set_names(mod)
    if not names:
        raise RuntimeError("the shot has no export sets")
    start = cmds.playbackOptions(query=True, min=True)
    end = cmds.playbackOptions(query=True, max=True)
    log("time unit", cmds.currentUnit(query=True, time=True), "frames", start, end, "sets", names)
    results = []
    for name in names:
        r = {"set": name}
        try:
            if not mod.ExportSet.exists_set(name):
                raise RuntimeError("export set '%s' is not in the shot" % name)
            info = mod.AssetInfo(name)
            before = info.get_last_version()
            exporter.export_items([name], start, end, spec.get("comment") or "Exported from toolanim",
                                  is_slack=bool(spec.get("slack")), is_shot_json=True)
            after = info.get_last_version()
            info.set_version(after)
            path = os.path.join(info.publish_path, info.publish_fileName).replace("\\", "/")
            if after <= before or not os.path.exists(path):
                raise RuntimeError("no new Alembic for %s (last version v%04d)" % (name, after))
            r.update(ok=True, version=after, path=path)
            log("done", name, "v%04d" % after, path)
        except Exception as ex:
            r.update(ok=False, error="%s\n%s" % (ex, traceback.format_exc()[-1500:]))
            log("FAILED", name, ex)
        results.append(r)
    if spec.get("slack") and hasattr(mod, "_flush_slack_batch"):
        try:
            mod._flush_slack_batch()                  # batch Maya is never idle: send now
        except Exception as ex:
            log("notification:", ex)
    return {"sets": results, "frames": [start, end], "build": {k: built.get(k) for k in ("rigs", "sets", "curves", "warnings")}}


# --------------------------------------------------------------------------- Maya's own Alembic export
# Cache > Alembic Cache > Export All / Export Selection to Alembic, with the options of Maya's dialog. The job is
# built in the same order and with the same flags as Maya's doAlembicExportArgList.mel, and run by AbcExport.
DEFAULTS = {                       # Maya's factory settings (performAlembicExport.mel, setOptionVars)
    "range": 2,                    # 1 render settings, 2 time slider, 3 start / end
    "start": 1.0, "end": 24.0, "step": 1.0,
    "frameRelativeSample": False, "lowSample": -0.2, "highSample": 0.2,
    "preRoll": False, "preRollStart": 0.0, "preRollStep": 1.0,
    "attr": "", "attrPrefix": "",
    "verbose": False, "noNormals": False, "renderableOnly": False, "stripNamespaces": False,
    "uvWrite": False, "writeColorSets": False, "writeFaceSets": False, "wholeFrameGeo": False,
    "worldSpace": False, "writeVisibility": False, "eulerFilter": False, "writeCreases": False,
    "writeUVSets": False, "dataFormat": "ogawa",
}
FLAGS = [("noNormals", "-noNormals"), ("renderableOnly", "-ro"), ("stripNamespaces", "-stripNamespaces"),
         ("uvWrite", "-uvWrite"), ("writeColorSets", "-writeColorSets"), ("writeFaceSets", "-writeFaceSets"),
         ("wholeFrameGeo", "-wholeFrameGeo"), ("worldSpace", "-worldSpace"), ("writeVisibility", "-writeVisibility"),
         ("eulerFilter", "-eulerFilter"), ("writeCreases", "-autoSubd"), ("writeUVSets", "-writeUVSets")]


def _fmt(v):
    v = float(v)
    return str(int(v)) if v == int(v) else repr(v)


def frame_range(o):
    if o.get("range") == 1:
        g = "defaultRenderGlobals"
        return cmds.getAttr(g + ".startFrame"), cmds.getAttr(g + ".endFrame")
    if o.get("range") == 3:
        return float(o["start"]), float(o["end"])
    return cmds.playbackOptions(query=True, min=True), cmds.playbackOptions(query=True, max=True)


def maya_job(options, roots, path, start, end):
    """The -j string of AbcExport, as Maya's Alembic Export dialog writes it."""
    o = dict(DEFAULTS, **(options or {}))
    job = "-frameRange %s %s " % (_fmt(start), _fmt(end))
    if float(o["step"]) != 1.0:
        job += "-step %s " % _fmt(o["step"])
    if o["frameRelativeSample"]:
        job += "-frameRelativeSample %s -frameRelativeSample 0 -frameRelativeSample %s " % (
            _fmt(o["lowSample"]), _fmt(o["highSample"]))
    if o["preRoll"]:
        step = float(o["preRollStep"])
        if step <= 0 or float(o["preRollStart"]) >= float(start):
            raise RuntimeError("pre roll: the start frame must be before the cache range and the step above 0")
        n = int((float(start) - float(o["preRollStart"])) / step)
        pre_end = float(o["preRollStart"]) + n * step
        if pre_end >= float(start):
            pre_end -= step
        job = "-frameRange %s %s -step %s -preRoll " % (_fmt(o["preRollStart"]), _fmt(pre_end), _fmt(step)) + job
    for a in o["attr"].split():
        job += "-attr %s " % a
    for a in o["attrPrefix"].split():
        job += "-attrPrefix %s " % a
    for k, flag in FLAGS:
        if o[k]:
            job += flag + " "
    job += "-dataFormat %s " % ("hdf" if o["dataFormat"] == "hdf" else "ogawa")
    for r in roots or ():
        job += "-root %s " % r
    return job + "-file %s" % (('"%s"' % path) if " " in path else path)


def _root_nodes(roots):
    """toolanim's selection ([namespace, name, kind]) -> Maya DAG paths: controls, and mesh transforms."""
    import ritmo_maya
    import ritmo_shot
    out, missing = [], []
    for ns, name, kind in roots:
        if kind == "mesh":
            shp = ritmo_maya._find_mesh(ns, name)
            node = (cmds.listRelatives(shp, parent=True, fullPath=True) or [None])[0] if shp else None
        else:
            node = ritmo_shot._ns_node(ns, name)
            node = (cmds.ls(node, long=True) or [None])[0] if node else None
        if node and node not in out:
            out.append(node)
        elif not node:
            missing.append("%s:%s" % (ns, name) if ns else name)
    return out, missing


def native_export(spec):
    """spec: build (ritmo_shot.build_scene spec) | shot, file, options, roots (None = Export All)."""
    import ritmo_shot
    cmds.loadPlugin("AbcExport", quiet=True)
    if spec.get("build"):
        built = ritmo_shot.build_scene(spec["build"])
    else:
        cmds.file(spec["shot"], open=True, force=True, prompt=False, ignoreVersion=True)
        built = {}
    roots, missing = (None, [])
    if spec.get("roots") is not None:
        roots, missing = _root_nodes(spec["roots"])
        if not roots:
            raise RuntimeError("nothing of the selection was found in Maya: %s" % ", ".join(missing[:8]))
    opts = spec.get("options") or {}
    start, end = frame_range(dict(DEFAULTS, **opts))
    path = spec["file"].replace("\\", "/")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    job = maya_job(opts, roots, path, start, end)
    log("AbcExport -j", job)
    if dict(DEFAULTS, **opts)["verbose"]:
        cmds.AbcExport(j=job, verbose=True)          # Maya puts -verbose on the command, not in the job
    else:
        cmds.AbcExport(j=job)
    if not os.path.exists(path):
        raise RuntimeError("AbcExport wrote no file")
    return {"file": path, "job": job, "frames": [start, end], "missing": missing,
            "warnings": built.get("warnings", [])}
