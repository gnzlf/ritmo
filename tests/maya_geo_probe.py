"""mayapy tests/maya_geo_probe.py scene poses pi out.json node.plug ...  : points of geometry plugs"""
import json, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
import maya.api.OpenMaya as om
scene, poses, pi, out = sys.argv[1:5]
plugs = sys.argv[5:]
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    try: cmds.setAttr(k, v)
    except Exception: pass
res = {}
for p in plugs:
    try:
        sl = om.MSelectionList(); sl.add(p); pl = sl.getPlug(0)
        o = pl.asMObject()
        t = o.apiType()
        if t == om.MFn.kMeshData:
            pts = om.MFnMesh(o).getPoints(om.MSpace.kObject)
        elif t == om.MFn.kNurbsCurveData:
            pts = om.MFnNurbsCurve(o).cvPositions(om.MSpace.kObject)
        elif t == om.MFn.kNurbsSurfaceData:
            pts = om.MFnNurbsSurface(o).cvPositions(om.MSpace.kObject)
        elif t == om.MFn.kLatticeData:
            import maya.OpenMaya as om1, maya.OpenMayaAnim as oma1
            sl1 = om1.MSelectionList(); sl1.add(p); pl1 = om1.MPlug(); sl1.getPlug(0, pl1)
            lat = oma1.MFnLattice(oma1.MFnLatticeData(pl1.asMObject()).lattice())
            s_, t_, u_ = om1.MScriptUtil(), om1.MScriptUtil(), om1.MScriptUtil()
            ps, pt, pu = s_.asUintPtr(), t_.asUintPtr(), u_.asUintPtr()
            lat.getDivisions(ps, pt, pu)
            S, T, U = s_.getUint(ps), t_.getUint(pt), u_.getUint(pu)
            pts = []
            for k in range(U):
                for j in range(T):
                    for i in range(S):
                        q = lat.point(i, j, k)
                        pts.append(om.MPoint(q.x, q.y, q.z))
        elif t == om.MFn.kMatrixData:
            m = om.MFnMatrixData(o).matrix()
            res[p] = [[m.getElement(r, 0), m.getElement(r, 1), m.getElement(r, 2)] for r in range(4)]; continue
        else:
            res[p] = "type %s" % o.apiTypeStr; continue
        res[p] = [[q.x, q.y, q.z] for q in pts]
    except Exception as e:
        res[p] = "ERR %s" % e
json.dump(res, open(out, "w"))
print("DONE")
