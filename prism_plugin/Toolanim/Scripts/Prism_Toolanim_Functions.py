# -*- coding: utf-8 -*-
#
# Prism app plugin for toolanim: Project Browser (open / save versions), State Manager (Import rigs, sets,
# cameras, animation, audio · Playblast · Export animation / meshes), states saved in the scene.
# Based on Prism's PluginEmpty template (Copyright (C) 2023 Prism Software GmbH, LGPL-3.0-or-later).

import logging
import os

from qtpy.QtCore import *
from qtpy.QtGui import *
from qtpy.QtWidgets import *

from PrismUtils.Decorators import err_catcher as err_catcher

logger = logging.getLogger(__name__)

RIG_EXT = (".ma", ".mb")
SET_EXT = (".abc", ".fbx", ".usd", ".usda", ".usdc", ".usdz")


def _win():
    """The toolanim main window (object name toolanimMainWindow)."""
    app = QApplication.instance()
    if app is None:
        return None
    for w in app.topLevelWidgets():
        if w.objectName() == "toolanimMainWindow":
            return w
    return None


class Prism_Toolanim_Functions(object):
    def __init__(self, core, plugin):
        self.core = core
        self.plugin = plugin
        self.core.registerCallback("openPBFileContextMenu", self.openPBFileContextMenu, plugin=self.plugin)

    # ------------------------------------------------------------------ startup / scene
    @err_catcher(name=__name__)
    def startup(self, origin):
        win = _win()
        if win is None:
            return False                                   # Prism tries again until the window exists
        origin.timer.stop()
        origin.messageParent = win
        if hasattr(win, "prism_started"):
            win.prism_started(self.core)                   # toolanim adds its Prism menu / shelf
        origin.startAutosaveTimer()

    @err_catcher(name=__name__)
    def autosaveEnabled(self, origin):
        return False                                       # toolanim has its own autosave

    @err_catcher(name=__name__)
    def sceneOpen(self, origin):
        if self.core.shouldAutosaveTimerRun():
            origin.startAutosaveTimer()

    @err_catcher(name=__name__)
    def getCurrentFileName(self, origin, path=True):
        win = _win()
        p = (win.scene.path if win is not None else None) or ""
        return p if path else os.path.basename(p)

    @err_catcher(name=__name__)
    def getSceneExtension(self, origin):
        return self.sceneFormats[0]

    @err_catcher(name=__name__)
    def saveScene(self, origin, filepath, details={}):
        win = _win()
        if win is None:
            return False
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        win.scene.save(filepath)
        win.scene.path = filepath
        if hasattr(win, "_title"):
            win._title()
        return True

    @err_catcher(name=__name__)
    def openScene(self, origin, filepath, force=False):
        win = _win()
        if win is None:
            return False
        if os.path.splitext(filepath)[1].lower() in RIG_EXT:
            win.import_maya_shot(filepath)                 # a Maya shot: its rigs stay references
        else:
            win.open_scene(filepath)
        return True

    @err_catcher(name=__name__)
    def newScene(self, force=False):
        win = _win()
        if win is not None and hasattr(win, "new_scene"):
            win.new_scene()
        return True

    @err_catcher(name=__name__)
    def getImportPaths(self, origin):
        win = _win()
        if win is None:
            return []
        out = []                                      # Prism wants [[path, node], ...] (like Maya's)
        for i in getattr(win.scene, "prism_imports", []) or []:
            if isinstance(i, dict) and i.get("path"):
                out.append([i["path"], (i.get("nodes") or [""])[0]])
        return out

    @err_catcher(name=__name__)
    def getFrameRange(self, origin=None):
        win = _win()
        return [win.scene.start, win.scene.end] if win is not None else [1, 100]

    @err_catcher(name=__name__)
    def getCurrentFrame(self):
        win = _win()
        return int(win.scene.frame) if win is not None else 1

    @err_catcher(name=__name__)
    def setFrameRange(self, origin, startFrame, endFrame):
        win = _win()
        if win is None:
            return
        win.scene.start, win.scene.end = int(startFrame), int(endFrame)
        for name, v in (("start_spin", startFrame), ("end_spin", endFrame), ("anim_start", startFrame), ("anim_end", endFrame)):
            w = getattr(win, name, None)
            if w is not None:
                w.setValue(int(v))
        win.scene.invalidate()

    @err_catcher(name=__name__)
    def getFPS(self, origin):
        win = _win()
        return float(win.scene.fps) if win is not None else 24.0

    @err_catcher(name=__name__)
    def setFPS(self, origin, fps):
        win = _win()
        if win is not None:
            win.scene.fps = float(fps)
            if hasattr(win, "fps_spin"):
                win.fps_spin.setValue(float(fps))

    @err_catcher(name=__name__)
    def getResolution(self):
        win = _win()
        r = getattr(win.scene, "render_resolution", None) if win is not None else None
        return list(r or [1920, 1080])

    @err_catcher(name=__name__)
    def setResolution(self, width=None, height=None):
        win = _win()
        if win is not None:
            r = list(getattr(win.scene, "render_resolution", None) or [1920, 1080])
            win.scene.render_resolution = [int(width or r[0]), int(height or r[1])]

    @err_catcher(name=__name__)
    def getAppVersion(self, origin):
        try:
            from ritmo import __version__
            return __version__
        except Exception:
            return "1.0"

    @err_catcher(name=__name__)
    def getProgramVersion(self, origin=None):
        return self.getAppVersion(origin)

    @err_catcher(name=__name__)
    def onProjectBrowserStartup(self, origin):
        pass

    @err_catcher(name=__name__)
    def captureViewportThumbnail(self):
        win = _win()
        if win is None:
            return None
        img = win.viewport.grabFramebuffer()
        return QPixmap.fromImage(img)

    # ------------------------------------------------------------------ cameras / nodes
    @err_catcher(name=__name__)
    def getCamNodes(self, origin, cur=False):
        win = _win()
        cams = ["persp"] + ([c["name"] for c in win.scene.cameras] if win is not None else [])
        return (["Current View"] + cams) if cur else cams

    @err_catcher(name=__name__)
    def getCamName(self, origin, handle):
        return str(handle)

    @err_catcher(name=__name__)
    def selectCam(self, origin):
        pass

    @err_catcher(name=__name__)
    def isNodeValid(self, origin, handle, isSet=False):
        return handle is not None

    @err_catcher(name=__name__)
    def getNodeName(self, origin, node):
        return str(node)

    @err_catcher(name=__name__)
    def getSelectedNodes(self):
        win = _win()
        if win is None:
            return []
        return ["%s:%s" % (win.scene.rigs[ri].namespace, n) for ri, n in win.selection]

    @err_catcher(name=__name__)
    def selectNodes(self, origin):
        pass

    @err_catcher(name=__name__)
    def deleteNodes(self, origin, handles, num=0):
        pass

    # ------------------------------------------------------------------ Export state
    @err_catcher(name=__name__)
    def sm_export_startup(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_export_addObjects(self, origin, objects=None):
        if not objects:
            objects = self.getSelectedNodes()
        win = _win()
        if win is not None and not objects:                # whole characters when nothing is selected
            objects = [r.namespace for r in win.scene.rigs]
        for i in objects:
            if i not in origin.nodes:
                origin.nodes.append(i)
        origin.updateUi()
        origin.stateManager.saveStatesToScene()

    @err_catcher(name=__name__)
    def sm_export_removeSetItem(self, origin, node):
        pass

    @err_catcher(name=__name__)
    def sm_export_clearSet(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_export_updateObjects(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_export_exportShotcam(self, origin, startFrame, endFrame, outputName):
        return "camera export is not available in toolanim yet (export the camera from Maya)"

    @err_catcher(name=__name__)
    def sm_export_exportAppObjects(self, origin, startFrame, endFrame, outputName, scaledExport=False, nodes=None, expType=None):
        win = _win()
        if win is None:
            return False
        expType = expType or os.path.splitext(outputName)[1]
        os.makedirs(os.path.dirname(outputName), exist_ok=True)
        s = win.scene
        if outputName.endswith(".ranim.json") or expType == ".ranim.json":
            keep = (s.start, s.end)
            s.start, s.end = int(startFrame), int(endFrame)
            try:
                s.export_animation(outputName)
            finally:
                s.start, s.end = keep
            return outputName
        if expType == ".obj":
            from ritmo import api as ta
            ta.export_obj(outputName, nodes=nodes or None, frame=startFrame)
            return outputName
        return False

    @err_catcher(name=__name__)
    def sm_export_preDelete(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_export_unColorObjList(self, origin):
        origin.lw_objects.setStyleSheet("QListWidget { border: 3px solid rgb(50,50,50); }")

    @err_catcher(name=__name__)
    def sm_export_typeChanged(self, origin, idx):
        pass

    @err_catcher(name=__name__)
    def sm_export_preExecute(self, origin, startFrame, endFrame):
        return []

    @err_catcher(name=__name__)
    def sm_export_loadData(self, origin, data):
        pass

    @err_catcher(name=__name__)
    def sm_export_getStateProps(self, origin, stateProps):
        return stateProps

    # ------------------------------------------------------------------ Import state
    @err_catcher(name=__name__)
    def sm_import_disableObjectTracking(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_import_importToApp(self, origin, doImport, update, impFileName, settings=None):
        """Rigs (.ma / .mb) as references (a new version swaps the file and keeps the animation), sets and props
        (.abc / .fbx / .usd), cameras, toolanim animation (.ranim.json) and audio (.wav)."""
        win = _win()
        if win is None:
            return {"result": False, "doImport": doImport}
        ext = os.path.splitext(impFileName)[1].lower()
        if impFileName.lower().endswith(".ranim.json"):
            ext = ".ranim.json"
        nodes = []
        prev = list(getattr(origin, "nodes", []) or [])
        if ext in RIG_EXT:
            ns = self._namespace(origin, impFileName)
            old = next((n for n in prev if n.startswith("rig:")), None) if update else None
            ri = win.prism_import_rig(impFileName, ns, replace=old[4:] if old else None)
            nodes = ["rig:%s" % win.scene.rigs[ri].namespace]
        elif ext in SET_EXT:
            old = next((n for n in prev if n.startswith("set:")), None) if update else None
            kind, name = win.prism_import_file(impFileName, replace=old[4:] if old else None)
            nodes = ["%s:%s" % (kind, name)]
        elif ext == ".ranim.json":
            win.scene.import_animation(impFileName)
            win.pose_changed(True)
            nodes = ["anim:%s" % os.path.basename(impFileName)]
        elif ext == ".wav":
            win.import_audio(impFileName)
            nodes = ["audio:%s" % os.path.basename(impFileName)]
        else:
            QMessageBox.warning(self.core.messageParent, "Import", "toolanim cannot import %s files" % ext)
            return {"result": False, "doImport": doImport}
        origin.nodes = nodes
        imps = list(getattr(win.scene, "prism_imports", []) or [])
        if impFileName not in [i.get("path") for i in imps if isinstance(i, dict)]:
            imps.append({"path": impFileName, "nodes": nodes})
        win.scene.prism_imports = imps
        return {"result": True, "doImport": doImport}

    def _namespace(self, origin, path):
        """Namespace like Maya / Prism: the asset (or product) name."""
        try:
            data = self.core.paths.getCachePathData(path)
            name = data.get("asset_path", "").split("/")[-1] or data.get("product") or data.get("asset")
            if name:
                return name
        except Exception:
            pass
        return os.path.splitext(os.path.basename(path))[0].split("_v")[0]

    @err_catcher(name=__name__)
    def sm_import_updateObjects(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_import_removeNameSpaces(self, origin):
        pass

    # ------------------------------------------------------------------ Playblast state
    @err_catcher(name=__name__)
    def sm_playblast_startup(self, origin):
        frange = self.getFrameRange(origin)
        origin.sp_rangeStart.setValue(frange[0])
        origin.sp_rangeEnd.setValue(frange[1])

    @err_catcher(name=__name__)
    def sm_playblast_createPlayblast(self, origin, jobFrames, outputName):
        """Prism names the images <name>.####.jpg: toolanim renders the frames through the chosen camera."""
        win = _win()
        if win is None:
            return
        cam = getattr(origin, "curCam", None)
        cam = None if cam in (None, "Current View") else str(cam)
        res = None
        if getattr(origin, "chb_resOverride", None) is not None and origin.chb_resOverride.isChecked():
            res = (origin.sp_resWidth.value(), origin.sp_resHeight.value())
        win.prism_playblast(outputName, int(jobFrames[0]), int(jobFrames[1]), camera=cam, resolution=res,
                            padding=int(getattr(self.core, "framePadding", 4)))

    @err_catcher(name=__name__)
    def sm_playblast_preExecute(self, origin):
        return []

    @err_catcher(name=__name__)
    def sm_playblast_execute(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_playblast_postExecute(self, origin):
        pass

    # ------------------------------------------------------------------ states kept in the scene
    @err_catcher(name=__name__)
    def sm_saveStates(self, origin, buf):
        win = _win()
        if win is not None:
            win.scene.prism_states = buf

    @err_catcher(name=__name__)
    def sm_saveImports(self, origin, importPaths):
        win = _win()
        if win is not None:
            win.scene.prism_import_paths = importPaths

    @err_catcher(name=__name__)
    def sm_readStates(self, origin):
        win = _win()
        return getattr(win.scene, "prism_states", None) if win is not None else None

    @err_catcher(name=__name__)
    def sm_deleteStates(self, origin):
        win = _win()
        if win is not None:
            win.scene.prism_states = None

    @err_catcher(name=__name__)
    def sm_getExternalFiles(self, origin):
        win = _win()
        ext = []
        if win is not None:
            ext += [r.source or r.path for r in win.scene.rigs if (r.source or r.path)]
            ext += [st.get("path") for st in win.scene.sets if st.get("path")]
        return [ext, []]

    # ------------------------------------------------------------------ render (toolanim renders playblasts only)
    @err_catcher(name=__name__)
    def sm_render_startup(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_render_getRenderLayer(self, origin):
        return []

    @err_catcher(name=__name__)
    def sm_render_refreshPasses(self, origin):
        pass

    @err_catcher(name=__name__)
    def sm_render_openPasses(self, origin, item=None):
        pass

    @err_catcher(name=__name__)
    def sm_render_preSubmit(self, origin, rSettings):
        pass

    @err_catcher(name=__name__)
    def sm_render_startLocalRender(self, origin, outputName, rSettings):
        return "toolanim renders playblasts (State Manager > Playblast)"

    @err_catcher(name=__name__)
    def sm_render_undoRenderSettings(self, origin, rSettings):
        pass

    @err_catcher(name=__name__)
    def sm_render_getDeadlineParams(self, origin, dlParams, homeDir):
        pass

    @err_catcher(name=__name__)
    def getCurrentRenderer(self, origin):
        return "toolanim viewport"

    @err_catcher(name=__name__)
    def getCurrentSceneFiles(self, origin):
        return [self.core.getCurrentFileName()]

    @err_catcher(name=__name__)
    def sm_render_getRenderPasses(self, origin):
        return []

    @err_catcher(name=__name__)
    def sm_render_addRenderPass(self, origin, passName, steps):
        pass

    @err_catcher(name=__name__)
    def sm_render_preExecute(self, origin):
        return []

    @err_catcher(name=__name__)
    def sm_createRenderPressed(self, origin):
        origin.createPressed("Render")

    # ------------------------------------------------------------------ Project Browser: open Maya shots here
    @err_catcher(name=__name__)
    def openPBFileContextMenu(self, origin, rcmenu, filepath):
        if os.path.splitext(filepath)[1].lower() in RIG_EXT and _win() is not None:
            act = QAction("Open in toolanim (rigs stay references)", origin)
            act.triggered.connect(lambda: _win().import_maya_shot(filepath))
            rcmenu.insertAction(rcmenu.actions()[0] if rcmenu.actions() else None, act)
