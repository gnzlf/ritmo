# -*- coding: utf-8 -*-
#
####################################################
#
# PRISM - Pipeline for animation and VFX projects
#
# www.prism-pipeline.com
#
# contact: contact@prism-pipeline.com
#
####################################################
#
#
# Copyright (C) 2016-2023 Richard Frangenberg
# Copyright (C) 2023 Prism Software GmbH
#
# Licensed under GNU LGPL-3.0-or-later
#
# This file is part of Prism.
#
# Prism is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Prism is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with Prism.  If not, see <https://www.gnu.org/licenses/>.


from Prism_Toolanim_Variables import Prism_Toolanim_Variables
from Prism_Toolanim_externalAccess_Functions import (
    Prism_Toolanim_externalAccess_Functions,
)
from Prism_Toolanim_Functions import Prism_Toolanim_Functions
from Prism_Toolanim_Integration import Prism_Toolanim_Integration


class Prism_Plugin_Toolanim(
    Prism_Toolanim_Variables,
    Prism_Toolanim_externalAccess_Functions,
    Prism_Toolanim_Functions,
    Prism_Toolanim_Integration,
):
    def __init__(self, core):
        Prism_Toolanim_Variables.__init__(self, core, self)
        Prism_Toolanim_externalAccess_Functions.__init__(self, core, self)
        Prism_Toolanim_Functions.__init__(self, core, self)
        Prism_Toolanim_Integration.__init__(self, core, self)
