# -*- coding: utf-8 -*-
#
# Prism app plugin for toolanim: integration (Prism Settings > DCC apps > Toolanim) and executable lookup.
# Based on Prism's PluginEmpty template (Copyright (C) 2023 Prism Software GmbH, LGPL-3.0-or-later).

import json
import os
import platform
import sys

from qtpy.QtCore import *
from qtpy.QtGui import *
from qtpy.QtWidgets import *

from PrismUtils.Decorators import err_catcher_plugin as err_catcher


def _toolanim_config_dir():
    """toolanim's per-user settings folder (it reads prism.json there at startup)."""
    return os.path.join(os.path.expanduser("~"), ".ritmo")


class Prism_Toolanim_Integration(object):
    def __init__(self, core, plugin):
        self.core = core
        self.plugin = plugin
        self.examplePath = _toolanim_config_dir()

    @err_catcher(name=__name__)
    def getExecutable(self):
        """toolanim.exe of the installer (per user), or the one on the PATH."""
        cands = []
        if platform.system() == "Windows":
            base = os.environ.get("LOCALAPPDATA", "")
            cands += [os.path.join(base, "Programs", "toolanim", "toolanim.exe"),
                      os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "toolanim", "toolanim.exe")]
        else:
            cands += ["/usr/local/bin/toolanim", os.path.expanduser("~/.local/bin/toolanim")]
        for c in cands:
            if os.path.exists(c):
                return c
        import shutil
        return shutil.which("toolanim") or ""

    def addIntegration(self, installPath):
        """toolanim starts Prism by itself when it finds ~/.ritmo/prism.json (written here)."""
        try:
            os.makedirs(installPath, exist_ok=True)
            with open(os.path.join(installPath, "prism.json"), "w") as fh:
                json.dump({"prismRoot": self.core.prismRoot, "enabled": True}, fh)
            return True
        except Exception as e:
            QMessageBox.warning(self.core.messageParent, "Prism Integration",
                                "Could not add the toolanim integration:\n%s" % e)
            return False

    def removeIntegration(self, installPath):
        try:
            p = os.path.join(installPath, "prism.json")
            if os.path.exists(p):
                os.remove(p)
            return True
        except Exception as e:
            QMessageBox.warning(self.core.messageParent, "Prism Integration",
                                "Could not remove the toolanim integration:\n%s" % e)
            return False

    def updateInstallerUI(self, userFolders, pItem):
        try:
            pluginItem = QTreeWidgetItem([self.plugin.pluginName])
            pItem.addChild(pluginItem)
            pluginItem.setCheckState(0, Qt.Checked)
            pluginItem.setText(1, self.examplePath)
            pluginItem.setToolTip(0, self.examplePath)
        except Exception:
            return False

    def installerExecute(self, pluginItem, result):
        installLocs = []
        if pluginItem.checkState(0) != Qt.Checked:
            return installLocs
        path = pluginItem.text(1) or self.examplePath
        result["Toolanim integration"] = self.core.integration.addIntegration(self.plugin.pluginName, path=path, quiet=True)
        if result["Toolanim integration"]:
            installLocs.append(path)
        return installLocs
