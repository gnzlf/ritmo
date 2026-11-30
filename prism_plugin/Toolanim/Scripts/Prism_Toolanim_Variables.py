# -*- coding: utf-8 -*-
#
# Prism app plugin for toolanim (open-source animation DCC, Maya-like). Based on Prism's PluginEmpty
# template (Copyright (C) 2023 Prism Software GmbH, LGPL-3.0-or-later).

import os


class Prism_Toolanim_Variables(object):
    def __init__(self, core, plugin):
        self.version = "v2.0.0"
        self.pluginName = "Toolanim"
        self.pluginType = "App"
        self.appShortName = "Toolanim"
        self.appType = "3d"
        self.hasQtParent = True
        # toolanim's own scenes; Maya shots (.ma / .mb) open from the Project Browser's context menu
        self.sceneFormats = [".toolanim"]
        self.appSpecificFormats = self.sceneFormats
        # Export state: animation for Maya (ritmo_maya.import_animation), meshes of the frame
        self.outputFormats = [".ranim.json", ".obj"]
        self.appColor = [229, 160, 56]
        self.renderPasses = []
        self.platforms = ["Windows", "Linux"]
        self.pluginDirectory = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
        self.appIcon = os.path.join(self.pluginDirectory, "Resources", "toolanim.png")
