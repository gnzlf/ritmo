"""mayapy tests/maya_nonlinear_probe.py out.json : ground truth for toolanim's nonLinear / cluster deformers.
A subdivided cube deformed by each nonLinear type (handle moved / rotated / scaled) with several parameter sets."""
import json, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds

CASES = [
    ("bend", {"curvature": 1.2, "lowBound": -1.0, "highBound": 1.0}),
    ("bend", {"curvature": -0.7, "lowBound": -0.5, "highBound": 1.5}),
    ("twist", {"startAngle": 30.0, "endAngle": 120.0, "lowBound": -1.0, "highBound": 1.0}),
    ("twist", {"startAngle": -45.0, "endAngle": 10.0, "lowBound": -0.3, "highBound": 0.8}),
    ("flare", {"startFlareX": 1.5, "startFlareZ": 0.7, "endFlareX": 0.5, "endFlareZ": 1.3, "curve": 0.0, "lowBound": -1.0, "highBound": 1.0}),
    ("flare", {"startFlareX": 1.0, "startFlareZ": 1.0, "endFlareX": 1.0, "endFlareZ": 1.0, "curve": 0.8, "lowBound": -1.0, "highBound": 1.0}),
    ("sine", {"amplitude": 0.4, "wavelength": 1.5, "offset": 0.3, "dropoff": 0.0, "lowBound": -1.0, "highBound": 1.0}),
    ("sine", {"amplitude": 0.3, "wavelength": 0.8, "offset": 0.0, "dropoff": 0.6, "lowBound": -1.0, "highBound": 1.0}),
    ("squash", {"factor": -0.4, "expand": 1.0, "maxExpandPos": 0.5, "startSmoothness": 0.0, "endSmoothness": 0.0, "lowBound": -1.0, "highBound": 1.0}),
    ("squash", {"factor": 0.6, "expand": 1.5, "maxExpandPos": 0.3, "startSmoothness": 0.2, "endSmoothness": 0.4, "lowBound": -0.8, "highBound": 1.0}),
    ("wave", {"amplitude": 0.2, "wavelength": 0.7, "offset": 0.1, "dropoff": 0.0, "minRadius": 0.0, "maxRadius": 1.0}),
    ("wave", {"amplitude": 0.15, "wavelength": 1.2, "offset": 0.0, "dropoff": 0.5, "minRadius": 0.2, "maxRadius": 0.9}),
]
HANDLES = [((0, 0, 0), (0, 0, 0), (1, 1, 1)), ((0.3, -0.2, 0.1), (20, 10, -35), (1.4, 1.1, 0.9))]

out = []
for typ, params in CASES:
    for t, r, s in HANDLES:
        cmds.file(new=True, force=True)
        cube = cmds.polyCube(w=1.6, h=2.4, d=1.2, sx=6, sy=10, sz=5)[0]
        cmds.xform(cube, t=(0.1, 0.2, -0.1))
        shape = cmds.listRelatives(cube, shapes=True)[0]
        pts_in = cmds.xform(cube + ".vtx[*]", q=True, ws=True, t=True)
        dfm, handle = cmds.nonLinear(cube, type=typ)
        cmds.xform(handle, ws=True, t=t, ro=r, s=s)
        for k, v in params.items():
            cmds.setAttr(dfm + "." + k, v)
        pts_out = cmds.xform(cube + ".vtx[*]", q=True, ws=True, t=True)
        W = cmds.xform(handle, q=True, ws=True, m=True)
        out.append({"type": typ, "params": params, "handle": W, "in": pts_in, "out": pts_out})
json.dump(out, open(sys.argv[1], "w"))
print("DONE", len(out))
