"""mayapy tests/maya_inspect.py <scene> <out.txt> : deep inspection of deformers / special nodes."""
import sys
from collections import Counter, defaultdict
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds

path, out = sys.argv[1], sys.argv[2]
cmds.file(path, open=True, force=True, ignoreVersion=True, prompt=False)
L = []
def p(*a):
    L.append(" ".join(str(x) for x in a))

def ga(n, a):
    try:
        return cmds.getAttr(n + "." + a)
    except Exception as e:
        return "ERR"

p("== skinCluster")
for s in cmds.ls(type="skinCluster"):
    geo = cmds.skinCluster(s, q=True, geometry=True) or []
    gt = [cmds.nodeType(g) for g in geo]
    p(s, gt, "method", ga(s, "skinningMethod"), "norm", ga(s, "normalizeWeights"), "infl", len(cmds.skinCluster(s, q=True, influence=True) or []),
      "maxInf", ga(s, "maxInfluences"), "dqBlend", "weightBlended" if cmds.listConnections(s + ".blendWeights") else "")
p("== blendShape")
for b in cmds.ls(type="blendShape"):
    w = cmds.listAttr(b + ".w", multi=True) or []
    live = cmds.listConnections(b + ".inputTarget", source=True, destination=False) or []
    drv = cmds.listConnections(b + ".weight", source=True, destination=False) or []
    ib = 0
    for i in cmds.getAttr(b + ".inputTarget[0].inputTargetGroup", multiIndices=True) or []:
        items = cmds.getAttr(b + ".inputTarget[0].inputTargetGroup[%d].inputTargetItem" % i, multiIndices=True) or []
        if len(items) > 1 or (items and items[0] != 6000):
            ib += 1
    p(b, "targets", len(w), "liveTargets", len(set(live)), "drivenWeights", len(drv), "inbetween/odd", ib, "geo", cmds.listConnections(b + ".outputGeometry"), "origin", ga(b, "origin"))
p("== ffd")
for f in cmds.ls(type="ffd"):
    lat = cmds.listConnections(f + ".deformedLatticeMatrix") or cmds.listConnections(f + ".deformedLatticePoints")
    p(f, "local", ga(f, "local"), "lInf", ga(f, "localInfluenceS"), ga(f, "localInfluenceT"), ga(f, "localInfluenceU"), "outside", ga(f, "outsideLattice"),
      "freezeGeom", ga(f, "freezeGeometry"), "lattice", lat, "geo", len(cmds.listConnections(f + ".outputGeometry") or []))
for l in cmds.ls(type="lattice"):
    hist = [h for h in (cmds.listHistory(l, pruneDagObjects=True) or []) if "geometryFilter" in (cmds.nodeType(h, inherited=True) or [])]
    p("  lattice", l, ga(l, "sDivisions"), ga(l, "tDivisions"), ga(l, "uDivisions"), "deformedBy", [cmds.nodeType(h) for h in hist])
p("== cluster")
for c in cmds.ls(type="cluster")[:30]:
    p(c, "relative", ga(c, "relative"), "angleInterp", ga(c, "angleInterpolation"), "handle", cmds.listConnections(c + ".matrix"), "bindPre", cmds.listConnections(c + ".bindPreMatrix"), "wpm", cmds.listConnections(c + ".weightedMatrix"))
p("== softMod")
for c in cmds.ls(type="softMod"):
    p(c, "falloffMode", ga(c, "falloffMode"), "radius", ga(c, "falloffRadius"), "aroundSel", ga(c, "falloffAroundSelection"), "masking", ga(c, "falloffMasking"),
      "relative", ga(c, "relative"), "center conn", cmds.listConnections(c + ".falloffCenter"), "curve", cmds.getAttr(c + ".falloffCurve", multiIndices=True))
p("== deltaMush")
for d in cmds.ls(type="deltaMush"):
    p(d, "iter", ga(d, "smoothingIterations"), "step", ga(d, "smoothingStep"), "inwardC", ga(d, "inwardConstraint"), "outwardC", ga(d, "outwardConstraint"),
      "pinBorder", ga(d, "pinBorderVertices"), "displacement", ga(d, "displacement"), "env", ga(d, "envelope"), "geo", cmds.listConnections(d + ".outputGeometry"))
p("== proximityWrap")
for d in cmds.ls(type="proximityWrap"):
    p(d, "mode", ga(d, "wrapMode"), "falloffScale", ga(d, "falloffScale"), "maxDrivers", ga(d, "maxDrivers"), "smooth", ga(d, "smoothInfluences"), ga(d, "smoothNormals"),
      "drivers", cmds.listConnections(d + ".drivers", source=True, destination=False), "geo", cmds.listConnections(d + ".outputGeometry"))
p("== deformer order per mesh (input -> output)")
def chain(shape):
    res = []
    plug = shape + ".inMesh" if cmds.nodeType(shape) == "mesh" else (shape + ".create" if cmds.nodeType(shape) in ("nurbsCurve", "nurbsSurface") else shape + ".latticeInput")
    for _ in range(60):
        try:
            src = cmds.listConnections(plug, source=True, destination=False, plugs=True, skipConversionNodes=True)
        except Exception:
            res.append("?" + plug)
            break
        if not src:
            break
        n, a = src[0].split(".", 1)
        t = cmds.nodeType(n)
        res.append("%s(%s).%s" % (n, t, a))
        if "geometryFilter" in (cmds.nodeType(n, inherited=True) or []):
            idx = a[a.index("[") + 1:a.index("]")] if "[" in a else "0"
            plug = "%s.input[%s].inputGeometry" % (n, idx)
        elif t in ("groupParts", "transformGeometry", "polyExtrudeFace", "polyTweak", "polyTweakUV", "createColorSet", "deleteComponent", "polySoftEdge", "polyNormal", "polyMergeVert"):
            plug = n + (".inputGeometry" if t == "groupParts" or t == "transformGeometry" else (".inputGeometry" if t == "createColorSet" else ".inputPolymesh"))
        elif t in ("mesh", "nurbsCurve", "nurbsSurface", "lattice"):
            res.append("  <- %s.%s" % (n, a))
            break
        else:
            break
    return list(reversed(res))
for m in cmds.ls(type=["mesh", "nurbsSurface", "nurbsCurve", "lattice"], noIntermediate=True):
    c = chain(m)
    if any("geometryFilter" in (cmds.nodeType(x.split("(")[0], inherited=True) or []) for x in c if "(" in x) or len(c) > 1:
        p(cmds.nodeType(m), m, " -> ".join(c))
p("== nurbsSurface / follicles / curves")
for s in cmds.ls(type="nurbsSurface", noIntermediate=True)[:10]:
    p(s, "deg", ga(s, "degreeU"), ga(s, "degreeV"), "spans", ga(s, "spansU"), ga(s, "spansV"), "create", cmds.listConnections(s + ".create", plugs=True))
fol = Counter()
for f in cmds.ls(type="follicle"):
    fol[(bool(cmds.listConnections(f + ".inputSurface")), bool(cmds.listConnections(f + ".inputMesh")))] += 1
p("follicles (surface,mesh):", fol)
for t in ("motionPath", "pointOnCurveInfo", "curveFromMeshEdge", "aimMatrix", "blendWeighted", "transformGeometry", "polyExtrudeFace", "curveInfo", "ikHandle", "blendMatrix", "pickMatrix"):
    ns = cmds.ls(type=t)
    if not ns:
        continue
    n = ns[0]
    ins = cmds.listConnections(n, source=True, destination=False, connections=True, plugs=True) or []
    outs = cmds.listConnections(n, source=False, destination=True, connections=True, plugs=True) or []
    p("--", t, len(ns), "example", n, "\n     in:", ins[:12], "\n     out:", outs[:8])
for h in cmds.ls(type="ikHandle"):
    p("ik", h, cmds.ikHandle(h, q=True, solver=True), len(cmds.ikHandle(h, q=True, jointList=True) or []), "curve", cmds.ikHandle(h, q=True, curve=True) if cmds.ikHandle(h, q=True, solver=True) == "ikSplineSolver" else "")
for t in ("motionPath",):
    c = Counter()
    for n in cmds.ls(type=t):
        c[(ga(n, "fractionMode"), ga(n, "follow"), ga(n, "worldUpType"))] += 1
    p("motionPath (fractionMode, follow, worldUpType):", c)
c = Counter()
for n in cmds.ls(type="pointOnCurveInfo"):
    c[(ga(n, "turnOnPercentage"), cmds.nodeType((cmds.listConnections(n + ".inputCurve") or ["none"])[0]))] += 1
p("pointOnCurveInfo (percentage, curve source type):", c)
c = Counter()
for n in cmds.ls(type="aimMatrix"):
    c[(ga(n, "primaryMode"), ga(n, "secondaryMode"))] += 1
p("aimMatrix modes (primary, secondary):", c)
nc = Counter()
for cv in cmds.ls(type="nurbsCurve", noIntermediate=True):
    src = cmds.listConnections(cv + ".create", source=True, destination=False)
    cp = cmds.listConnections(cv + ".controlPoints", source=True, destination=False)
    nc[(cmds.nodeType(src[0]) if src else None, bool(cp))] += 1
p("nurbsCurve inputs (create src type, controlPoints connected):", nc)
ns = Counter()
for s in cmds.ls(type="nurbsSurface", noIntermediate=True):
    src = cmds.listConnections(s + ".create", source=True, destination=False)
    ns[cmds.nodeType(src[0]) if src else None] += 1
p("nurbsSurface create sources:", ns)
uc = Counter()
for t in ("expression", "pythonNode", "script", "unknown", "unknownDag"):
    uc[t] = len(cmds.ls(type=t))
p("scripted:", uc)
open(out, "w").write("\n".join(L))
print("DONE")
