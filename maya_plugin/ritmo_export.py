"""toolanim rig exporter v2 (production rigs).

* Constant folding: only nodes that depend on an animatable control are exported;
  every value they read from static nodes (matrices, numbers, geometry) is baked.
* Exports geometry graph too: shapes (mesh / nurbsCurve / nurbsSurface / lattice),
  deformers (skinCluster LBS+DQ, blendShape, cluster, softMod, ffd, transformGeometry,
  tweak), curve/surface nodes (pointOnCurveInfo, motionPath, curveInfo, follicle,
  curveFromMeshEdge), aimMatrix, blendWeighted, ikSpline...
"""
import json
import math
import os
import struct
import time
from collections import defaultdict, deque

import maya.cmds as cmds
import maya.api.OpenMaya as om
import maya.api.OpenMayaAnim as oma

from ritmo_maya import (_mobj, _short, plug_key, export_plug, _simple_value, _matrix_list,
                        _curve_shape_points, _color_of, anim_curve_dict, CONSTRAINTS, _target_object)

FORMAT_VERSION = 2
SKIP_TYPES = {"time", "shadingEngine", "objectSet", "groupId", "dagPose", "hyperLayout", "nodeGraphEditorInfo",
              "character", "displayLayer", "renderLayer", "lambert", "blinn", "phong", "file", "place2dTexture",
              "materialInfo", "ikRPsolver", "ikSCsolver", "ikSplineSolver", "ikSystem", "camera",
              "defaultRenderUtilityList", "network", "script", "partition", "standardSurface",
              "displayLayerManager", "renderLayerManager", "lightLinker", "aiOptions", "aiAOVDriver", "aiAOVFilter",
              "sequenceManager", "polyExtrudeFace", "proximityWrap", "annotationShape"}
# NURBS construction history the engine does not rebuild: its output geometry is exported as a value (it is static in
# rigs: rebuilt ribbon surfaces / curves made once from an Orig shape). Without it the deformer after it had no input.
SKIP_TYPES |= {"rebuildSurface", "rebuildCurve", "makeNurbPlane", "makeNurbCylinder", "makeNurbSphere", "loft",
               "extrude", "offsetCurve", "detachCurve", "attachCurve", "fitBspline", "insertKnotSurface",
               "insertKnotCurve", "curveFromSurfaceIso", "reverseSurface", "reverseCurve", "nurbsTessellate"}
GEO_PASS = {"groupParts", "createColorSet"}
DAG_XFORMS = {"transform", "joint", "ikHandle", "ikEffector", "clusterHandle", "baseLattice", "follicle", "locator"}
TRANSFORM_ATTRS = ["translate", "rotate", "scale", "rotateOrder", "rotateAxis", "shear", "rotatePivot",
                   "rotatePivotTranslate", "scalePivot", "scalePivotTranslate", "inheritsTransform",
                   "offsetParentMatrix", "visibility", "lodVisibility", "overrideEnabled", "overrideVisibility"]
# what hides a shape in Maya's viewport: rigs hide controls through their curve shapes (Advanced Skeleton's
# IK / hybrid spine controls), with the shape's visibility or its drawing overrides
SHAPE_VIS_ATTRS = ["visibility", "lodVisibility", "overrideEnabled", "overrideVisibility"]
JOINT_ATTRS = ["jointOrient", "segmentScaleCompensate", "inverseScale"]
HEAVY_ATTRS = {"weightList", "inputTarget", "input", "outputGeometry", "originalGeometry", "cachedInputs",
               "bindPreMatrix", "matrix", "lockWeights", "paintWeights", "ptw", "influenceColor", "dropoff",
               "smoothness", "nurbsSamples", "driverPoints", "basePoints", "baseDirty", "vlist", "plist",
               "deformedLatticePoints", "inputTargetGroup", "attributeAliasList", "weightedMatrix",
               "geomMatrix", "valueCurve", "colorRamp", "falloffCurve", "edgeIndex", "inputMesh",
               "inputCurve", "inputSurface", "geometryPath", "inCurve", "outputCurve"}


class Blob:
    def __init__(self):
        self.data = bytearray()
        self.index = {}
        self.n = 0

    def add(self, values, dtype="f8", shape=None):
        fmt = {"f8": "d", "f4": "f", "i4": "i"}[dtype]
        vals = list(values)
        key = "b%d" % self.n
        self.n += 1
        off = len(self.data)
        self.data += struct.pack("<%d%s" % (len(vals), fmt), *vals)
        while len(self.data) % 8:
            self.data += b"\0"
        self.index[key] = {"offset": off, "dtype": dtype, "shape": shape or [len(vals)]}
        return key


# ----------------------------------------------------------------------------- geometry data

def geo_from_mobj(obj, blob, want_topology=True):
    t = obj.apiType()
    if t in (om.MFn.kMeshData, om.MFn.kMesh):
        fn = om.MFnMesh(obj)
        pts = fn.getPoints(om.MSpace.kObject)
        g = {"kind": "mesh", "n": len(pts), "points": blob.add([c for p in pts for c in (p.x, p.y, p.z)], "f8", [len(pts), 3])}
        if want_topology:
            _, tv = fn.getTriangles()
            g["tris"] = blob.add(list(tv), "i4", [len(tv) // 3, 3])
            counts, verts = fn.getVertices()
            g["polyCounts"] = blob.add(list(counts), "i4")
            g["polyVerts"] = blob.add(list(verts), "i4")
        return g
    if t in (om.MFn.kNurbsCurveData, om.MFn.kNurbsCurve):
        fn = om.MFnNurbsCurve(obj)
        cvs = fn.cvPositions(om.MSpace.kObject)
        return {"kind": "curve", "n": len(cvs), "degree": fn.degree, "form": fn.form, "knots": list(fn.knots()),
                "points": blob.add([c for p in cvs for c in (p.x, p.y, p.z)], "f8", [len(cvs), 3])}
    if t in (om.MFn.kNurbsSurfaceData, om.MFn.kNurbsSurface):
        fn = om.MFnNurbsSurface(obj)
        cvs = fn.cvPositions(om.MSpace.kObject)
        return {"kind": "surface", "n": len(cvs), "degreeU": fn.degreeInU, "degreeV": fn.degreeInV,
                "nu": fn.numCVsInU, "nv": fn.numCVsInV, "formU": fn.formInU, "formV": fn.formInV,
                "knotsU": list(fn.knotsInU()), "knotsV": list(fn.knotsInV()),
                "points": blob.add([c for p in cvs for c in (p.x, p.y, p.z)], "f8", [len(cvs), 3])}
    if t == om.MFn.kLattice:
        return lattice_geo(om.MFnDagNode(obj).fullPathName(), blob)
    return None


def _material_info(sg):
    """(name, color, texture path) of a shading group's surface shader."""
    mats = cmds.listConnections(sg + ".surfaceShader", s=True, d=False) or []
    if not mats:
        return {"name": sg, "color": [0.6, 0.6, 0.6], "texture": None}
    m = mats[0]
    color = [0.6, 0.6, 0.6]
    tex = None
    procedural = None
    for attr in ("baseColor", "color", "diffuseColor", "base_color"):
        if not cmds.attributeQuery(attr, node=m, exists=True):
            continue
        try:
            v = cmds.getAttr(m + "." + attr)[0]
            color = [float(v[0]), float(v[1]), float(v[2])]
        except Exception:
            pass
        if cmds.listConnections(m + "." + attr, s=True, d=False):
            procedural = m + "." + attr
        # follow the colour input upstream to a file texture (through ramps / layered / colorCorrect...)
        for h in (cmds.listHistory(m + "." + attr, pruneDagObjects=True) or []):
            if cmds.objectType(h) in ("file", "aiImage"):
                attrn = "fileTextureName" if cmds.objectType(h) == "file" else "filename"
                try:
                    tex = cmds.getAttr(h + "." + attrn)
                    if cmds.objectType(h) == "file" and cmds.getAttr(h + ".uvTilingMode") != 0:
                        pat = cmds.getAttr(h + ".computedFileTextureNamePattern")   # e.g. name_<UDIM>.png
                        if pat:
                            tex = pat
                except Exception:
                    tex = None
                if tex:
                    break
        break
    # Maya's viewport multiplies the colour by the shader's weight: base (standardSurface) / diffuse (lambert...)
    w = 1.0
    for wa in ("base", "diffuse", "Kd"):
        if cmds.attributeQuery(wa, node=m, exists=True) and not cmds.listConnections(m + "." + wa, s=True, d=False):
            try:
                w = float(cmds.getAttr(m + "." + wa))
            except Exception:
                w = 1.0
            break
    color = [c_ * w for c_ in color]
    out = {"name": m, "color": color, "texture": tex, "weight": w,
           "pbr": cmds.nodeType(m) in ("standardSurface", "aiStandardSurface", "openPBRSurface", "StingrayPBS")}
    a = _see_through(m)
    if a < 1.0:
        out["alpha"] = a                        # toolanim's viewport draws it blended, as Maya's
    return _finish_material(out, tex, procedural)


def _see_through(m):
    """Viewport alpha of a shader: opacity / transparency and transmission (as ritmo.core.shadeeval.see_through)."""
    def num(attr):
        if not cmds.attributeQuery(attr, node=m, exists=True):
            return None
        try:
            v = cmds.getAttr(m + "." + attr)
            v = v[0] if isinstance(v, (list, tuple)) else v
            return sum(v) / float(len(v)) if isinstance(v, (list, tuple)) else float(v)
        except Exception:
            return None
    op = 1.0
    t = num("transparency")
    if t is not None:
        op = 1.0 - t
    else:
        o = num("opacity")
        if o is None:
            o = num("geometryOpacity")
        op = 1.0 if o is None else o
    tr = num("transmission")
    if tr is None:
        tr = num("transmissionWeight") or 0.0
    return max(0.0, min(1.0, op)) * (1.0 - 0.85 * max(0.0, min(1.0, tr)))


def _finish_material(out, tex, procedural):
    if tex is None and procedural:
        out["procedural"] = procedural          # baked per mesh by mesh_shading (needs the mesh's UVs)
    return out


BAKE_DIR = None        # set by export_rig: procedural colours are baked to images there
BAKE_RES = 1024


def _bake_procedural(attr, mesh, name):
    """Maya draws procedural textures (ramps, noise, layered...) by baking them; do the same for the engine."""
    if BAKE_DIR is None:
        return None
    try:
        os.makedirs(BAKE_DIR, exist_ok=True)
        xf = cmds.listRelatives(mesh, parent=True, fullPath=True)[0]
        out = os.path.join(BAKE_DIR, "%s.png" % name.replace(":", "_").replace("|", "_"))
        if not os.path.exists(out):
            made = cmds.convertSolidTx(attr, xf, fileImageName=out, fileFormat="png", resolutionX=BAKE_RES,
                                       resolutionY=BAKE_RES, antiAlias=True, backgroundMode="extend",
                                       fillTextureSeams=True, force=True) or []
            for n_ in made:          # the file nodes convertSolidTx leaves in the scene are not needed
                try:
                    cmds.delete(n_)
                except Exception:
                    pass
        return out if os.path.exists(out) else None
    except Exception as e:
        print("bake failed", attr, mesh, e)
        return None


def mesh_shading(mesh, blob):
    """UVs, per-triangle-corner UV ids, per-triangle material and the material table of a display mesh."""
    try:
        dp = om.MSelectionList().add(mesh).getDagPath(0)
        fn = om.MFnMesh(dp)
        us, vs = fn.getUVs()
        if len(us) == 0:                 # no UVs: keep the materials (flat colours) anyway
            us, vs = [0.0], [0.0]
        counts, verts = fn.getVertices()
        uv_counts, uv_ids = fn.getAssignedUVs()
        tri_counts, tri_verts = fn.getTriangles()
        sgs, face_sg = fn.getConnectedShaders(dp.instanceNumber())
        mats = [_material_info(om.MFnDependencyNode(sg).name()) for sg in sgs] or [{"name": "default", "color": [0.6, 0.6, 0.6], "texture": None}]
        for mt in mats:
            src = mt.pop("procedural", None)
            if src and len(us) > 1:
                baked = _bake_procedural(src, dp.fullPathName(), "%s__%s" % (mt["name"], _short(dp.fullPathName())))
                if baked:
                    mt["texture"] = baked
        tri_uv = []
        tri_mat = []
        fo = 0; uo = 0; to = 0
        nf = len(counts)
        for f in range(nf):
            c = counts[f]
            face_v = verts[fo:fo + c]
            has_uv = uv_counts[f] == c
            face_uv = uv_ids[uo:uo + uv_counts[f]]
            mi = face_sg[f] if f < len(face_sg) and face_sg[f] >= 0 else 0
            for t in range(tri_counts[f]):
                for k in range(3):
                    v = tri_verts[(to + t) * 3 + k]
                    if has_uv:
                        try:
                            tri_uv.append(face_uv[list(face_v).index(v)])
                        except ValueError:
                            tri_uv.append(0)
                    else:
                        tri_uv.append(0)
                tri_mat.append(mi)
            fo += c; uo += uv_counts[f]; to += tri_counts[f]
        return {"uv": blob.add([x for pair in zip(us, vs) for x in pair], "f4", [len(us), 2]),
                "triUV": blob.add(tri_uv, "i4", [len(tri_uv) // 3, 3]),
                "triMat": blob.add(tri_mat, "i4"), "materials": mats}
    except Exception as e:
        print("shading export failed for", mesh, e)
        return None


def lattice_geo(name, blob):
    """Lattice points via API 1 (no lattice function set in API 2). name = shape path or 'node.plug'."""
    import maya.OpenMaya as om1
    import maya.OpenMayaAnim as oma1
    sl = om1.MSelectionList()
    sl.add(name)
    if "." in name.split("|")[-1]:
        p1 = om1.MPlug()
        sl.getPlug(0, p1)
        lo = oma1.MFnLatticeData(p1.asMObject()).lattice()
        fnl = oma1.MFnLattice(lo)
    else:
        dp = om1.MDagPath()
        sl.getDagPath(0, dp)
        fnl = oma1.MFnLattice(dp)
    su = om1.MScriptUtil(); su.createFromInt(0, 0, 0)
    ps = om1.MScriptUtil(); ps.createFromInt(0); pt = om1.MScriptUtil(); pt.createFromInt(0); pu = om1.MScriptUtil(); pu.createFromInt(0)
    sp, tp, up = ps.asUintPtr(), pt.asUintPtr(), pu.asUintPtr()
    fnl.getDivisions(sp, tp, up)
    S, T, U = om1.MScriptUtil.getUint(sp), om1.MScriptUtil.getUint(tp), om1.MScriptUtil.getUint(up)
    pts = []
    for k in range(U):
        for j in range(T):
            for i in range(S):
                p = fnl.point(i, j, k)
                pts += [p.x, p.y, p.z]
    return {"kind": "lattice", "n": S * T * U, "div": [S, T, U], "points": blob.add(pts, "f8", [S * T * U, 3])}


def plug_geo(plug, blob, want_topology=True):
    try:
        obj = plug.asMObject()
    except Exception:
        return None
    if obj.isNull():
        return None
    if obj.apiType() == om.MFn.kLatticeData:
        try:
            src = plug.sourceWithConversion() if plug.isDestination else plug
            n = src.node()
            while not n.hasFn(om.MFn.kLattice):
                fnd = om.MFnDependencyNode(n)
                # walk through deformers back to a lattice shape (static inputs)
                nxt = None
                for c in fnd.getConnections():
                    if c.isDestination and om.MFnAttribute(c.attribute()).name in ("inputGeometry", "latticeInput"):
                        nxt = c.sourceWithConversion().node()
                        break
                if nxt is None:
                    return None
                n = nxt
            return lattice_geo(om.MFnDagNode(n).fullPathName(), blob)
        except Exception as e:
            print("lattice plug read failed", plug.name(), e)
            return None
    g = geo_from_mobj(obj, blob, want_topology)
    try:
        src = plug.sourceWithConversion() if plug.isDestination else plug
        an = om.MFnAttribute(src.attribute()).name
        if g is not None and an in ("worldMesh", "worldSpace") and src.node().hasFn(om.MFn.kDagNode):
            # points stay local; the world matrix travels with the data (like Maya)
            g = dict(g)
            g["world"] = _matrix_list(om.MFnDagNode(src.node()).getPath().inclusiveMatrix())
    except Exception as e:
        print("world matrix failed", e)
    return g


def mplug(name):
    sl = om.MSelectionList()
    sl.add(name)
    return sl.getPlug(0)


def node_name(obj_or_plug):
    n = obj_or_plug.node() if isinstance(obj_or_plug, om.MPlug) else obj_or_plug
    if n.hasFn(om.MFn.kDagNode):
        return _short(om.MFnDagNode(n).fullPathName())
    return om.MFnDependencyNode(n).name()


def ntype(n):
    return cmds.nodeType(n)


def is_geometry_plug(plug):
    a = plug.attribute()
    if a.apiType() == om.MFn.kTypedAttribute:
        try:
            dt = om.MFnTypedAttribute(a).attrType()
            return dt in (om.MFnData.kMesh, om.MFnData.kNurbsCurve, om.MFnData.kNurbsSurface, om.MFnData.kLattice, om.MFnData.kAny)
        except Exception:
            return False
    if a.apiType() == om.MFn.kGenericAttribute:
        return True
    return False


def bake_plug_value(plug, blob):
    """Value of a (static) plug: number/vector/matrix, or geometry dict."""
    if is_geometry_plug(plug):
        g = plug_geo(plug, blob)
        return {"geo": g} if g else None
    if plug.isCompound and not plug.isArray:
        out = {}
        export_plug(plug, out)
        k = plug_key(plug)[0]
        return out.get(k)
    v = _simple_value(plug)
    return v


def _mesh_visible(shape):
    """Shown in Maya's viewport: the shape and every parent visible, and no hidden display layer on the way."""
    try:
        p = cmds.ls(shape, long=True)[0]
    except Exception:
        return True
    parts = p.split("|")
    for i in range(2, len(parts) + 1):
        q = "|".join(parts[:i])
        try:
            if not cmds.getAttr(q + ".visibility") or not cmds.getAttr(q + ".lodVisibility"):
                return False
            if cmds.getAttr(q + ".overrideEnabled") and not cmds.getAttr(q + ".overrideVisibility"):
                return False
            for lay in cmds.listConnections(q + ".drawOverride", type="displayLayer") or []:
                if not cmds.getAttr(lay + ".visibility"):
                    return False
        except Exception:
            pass
    return True


def _visible(n):
    """False only if the node or a parent is hidden by hand. Visibility the rig drives (FK/IK switches
    hiding the IK controls, face-UI toggles...) does not count: those controls are still animatable."""
    p = cmds.ls(n, long=True)[0]
    parts = p.split("|")
    for i in range(2, len(parts) + 1):
        q = "|".join(parts[:i])
        try:
            for a in ("visibility", "lodVisibility"):
                if not cmds.attributeQuery(a, node=q, exists=True) or cmds.getAttr(q + "." + a):
                    continue
                if not cmds.listConnections(q + "." + a, s=True, d=False):
                    return False
        except Exception:
            pass
    return True


# ----------------------------------------------------------------------------- graph walk

def connections_of(name):
    """(srcPlug, dstPlug) incoming pairs with conversion nodes kept."""
    fn = om.MFnDependencyNode(_mobj(name))
    res = []
    try:
        plugs = fn.getConnections()
    except Exception:
        return res
    for p in plugs:
        if p.isDestination:
            s = p.sourceWithConversion()
            if not s.isNull:
                res.append((s, p))
    return res


def export_rig(roots, path, log=print):
    global BAKE_DIR
    t0 = time.time()
    BAKE_DIR = (path[:-10] if path.endswith(".rrig.json") else os.path.splitext(path)[0]) + "_textures"
    roots = [cmds.ls(r, long=True)[0] for r in roots if cmds.objExists(r)]
    name = roots[0].split("|")[-1].split(":")[-1]
    warnings = []
    blob = Blob()

    dag = []
    for r in roots:
        dag.append(_short(r))
        dag += [_short(d) for d in (cmds.listRelatives(r, allDescendents=True, fullPath=True) or [])]
    dag = list(dict.fromkeys(dag))
    dag_set = set(dag)

    # ---- controls
    controls = {}
    for d in dag:
        if ntype(d) != "nurbsCurve" or cmds.getAttr(d + ".intermediateObject"):
            continue
        x = _short(cmds.listRelatives(d, parent=True, fullPath=True)[0])
        if x in controls:
            continue
        free = free_channels(x)
        if _visible(x):
            # curves with every channel locked (frames, labels like a face ctrlBox) are still drawn and selectable
            controls[x] = free
    log("toolanim: %d controls" % len(controls))

    # ---- adjacency (downstream) over the whole scene graph reachable from the rig
    down = defaultdict(set)
    up = defaultdict(set)
    seen = set()
    q = deque(dag)
    while q:
        n = q.popleft()
        if n in seen:
            continue
        seen.add(n)
        try:
            t = ntype(n)
        except Exception:
            continue
        if t in SKIP_TYPES:
            continue
        for s, d in connections_of(n):
            sn = node_name(s)
            if ntype(sn) in SKIP_TYPES:
                continue
            down[sn].add(n)
            up[n].add(sn)
            if sn not in seen:
                q.append(sn)
        fn = om.MFnDependencyNode(_mobj(n))
        try:
            for p in fn.getConnections():
                if p.isSource:
                    for d in p.destinationsWithConversions():
                        dn = node_name(d)
                        if dn not in seen:
                            q.append(dn)
        except Exception:
            pass
        if t == "ikHandle":
            # implicit dependency: the IK system drives the chain joints without DG connections
            try:
                chain = [_short(cmds.ls(j, long=True)[0]) for j in (cmds.ikHandle(n, q=True, jointList=True) or [])]
                eff = cmds.ikHandle(n, q=True, endEffector=True)
                src = cmds.listConnections(eff + ".translateX", source=True, destination=False) or [] if eff else []
                if src:
                    chain.append(_short(cmds.ls(src[0], long=True)[0]))
                for j in chain:
                    down[n].add(j)
                    up[j].add(n)
                    if j not in seen:
                        q.append(j)
            except Exception:
                pass
        if n in dag_set or cmds.objectType(n, isAType="dagNode"):
            for c in cmds.listRelatives(n, children=True, fullPath=True) or []:
                cs = _short(c)
                down[n].add(cs)
                up[cs].add(n)
                if cs not in seen:
                    q.append(cs)
    # time-driven animCurves count as sources
    dynamic = set()
    q = deque(list(controls))
    while q:
        n = q.popleft()
        if n in dynamic:
            continue
        dynamic.add(n)
        for d in down.get(n, ()):
            if d not in dynamic:
                q.append(d)

    # ---- needed outputs
    meshes_out = [m for m in cmds.ls(type="mesh", noIntermediate=True, long=True)
                  if any(m.startswith(r + "|") for r in roots) and _visible(m)]
    meshes_out = [_short(m) for m in meshes_out]
    ctrl_shapes = [s for c in controls for s in (cmds.listRelatives(c, shapes=True, fullPath=True, type="nurbsCurve") or [])
                   if not cmds.getAttr(s + ".intermediateObject")]
    ctrl_shapes = [_short(s) for s in ctrl_shapes]
    needed = set(controls) | set(meshes_out) | set(ctrl_shapes)
    for m in meshes_out:
        needed.add(_short(cmds.listRelatives(m, parent=True, fullPath=True)[0]))
    E = set()
    q = deque([n for n in needed if n in dynamic])
    while q:
        n = q.popleft()
        if n in E:
            continue
        E.add(n)
        for s in up.get(n, ()):
            if s in dynamic and s not in E:
                q.append(s)
    log("toolanim: %d nodes reachable, %d dynamic, %d exported (constant folding)" % (len(seen), len(dynamic), len(E)))

    # ---- export nodes
    nodes = {}
    order = []
    conns = []

    def add(n, typ):
        d = {"name": n, "type": typ, "values": {}, "data": {}}
        nodes[n] = d
        order.append(n)
        return d

    for n in E:
        t = ntype(n)
        if t in GEO_PASS:
            t = "geoPass"
        if t == "ikEffector":
            t = "transform"
        d = add(n, t)

    del _EXTRA[:]
    for n in list(order):
        d = nodes[n]
        t = d["type"]
        try:
            _export_node(n, d, nodes, E, conns, blob, warnings)
        except Exception as e:
            import traceback
            warnings.append("export %s (%s) failed: %s" % (n, t, e))
            traceback.print_exc()

    order += list(_EXTRA)

    # ---- channels / shapes for controls
    for c, free in controls.items():
        d = nodes.get(c)
        if d is None:
            continue
        control_meta(c, free, d, nodes)

    # ---- display meshes
    display = []
    for m in meshes_out:
        x = _short(cmds.listRelatives(m, parent=True, fullPath=True)[0])
        g = geo_from_mobj(_mobj(m), blob, True)
        display.append({"name": m, "node": m if m in nodes else None, "transform": x if x in nodes else None,
                        "visible": _mesh_visible(m),
                        "staticWorld": _matrix_list(om.MFnDagNode(_mobj(x)).getPath().inclusiveMatrix()),
                        "geo": g, "shading": mesh_shading(m, blob)})

    # ---- outliner: the whole DAG under the rig roots as Maya shows it (type icon, outliner text colour)
    outl = []
    for r in roots:
        for full in [r] + (cmds.listRelatives(r, allDescendents=True, fullPath=True, type="transform") or [])[::-1]:
            try:
                nm = _short(full)
                par = cmds.listRelatives(full, parent=True, fullPath=True)
                shapes = cmds.listRelatives(full, shapes=True, fullPath=True, noIntermediate=True) or []
                st = {cmds.nodeType(x) for x in shapes}
                t = cmds.nodeType(full)
                kind = ("joint" if t == "joint" else "control" if nm in controls else "mesh" if "mesh" in st
                        else "curve" if "nurbsCurve" in st else "ik" if t in ("ikHandle", "ikEffector")
                        else "constraint" if t.endswith("Constraint") else "locator" if "locator" in st
                        else "surface" if "nurbsSurface" in st else "group")
                col = None
                if cmds.getAttr(full + ".useOutlinerColor"):
                    col = [round(float(x), 4) for x in cmds.getAttr(full + ".outlinerColor")[0]]
                shp = [[_short(x), cmds.nodeType(x)] for x in shapes]          # Maya: Display > Shapes
                outl.append([nm, _short(par[0]) if par and full != r else None, kind, col,
                             0 if cmds.getAttr(full + ".visibility") else 1, shp])
            except Exception:
                pass
    base = path[:-10] if path.endswith(".rrig.json") else os.path.splitext(path)[0]
    with open(base + ".rgeo", "wb") as f:
        f.write(bytes(blob.data))
    data = {"format": "ritmo-rig", "version": FORMAT_VERSION, "name": name,
            "source": cmds.file(q=True, sceneName=True),
            "nodes": [nodes[n] for n in order], "connections": conns, "display": display,
            "geometry": os.path.basename(base) + ".rgeo", "geometryIndex": blob.index,
            "stats": {"reachable": len(seen), "dynamic": len(dynamic), "exported": len(E), "controls": len(controls)},
            "outliner": outl, "warnings": warnings}
    try:
        import ritmo_shading
        data["shading"] = ritmo_shading.networks()      # the Hypershade: every material with its nodes
    except Exception as e:
        print("shading networks export failed:", e)
    with open(path, "w") as f:
        json.dump(data, f)
    log("toolanim: exported %d nodes / %d connections / %d meshes in %.1fs -> %s" % (
        len(order), len(conns), len(display), time.time() - t0, path))
    for w in warnings[:60]:
        log("  warning: " + w)
    return data


def free_channels(x):
    """Keyable unlocked channels of a control that nothing but animation drives."""
    free = []
    for a in cmds.listAttr(x, keyable=True, unlocked=True, scalar=True) or []:
        try:
            p = om.MFnDependencyNode(_mobj(x)).findPlug(a, False)
        except Exception:
            continue
        src = p.sourceWithConversion() if p.isDestination else om.MPlug()
        if src.isNull or ntype(node_name(src)).startswith("animCurveT"):
            free.append(a)
    return free


def control_meta(c, free, d, nodes):
    """Channels (Channel Box rows, attribute metadata) and curve shapes of control c into its node dict d."""
    attrs = {}
    for an in free:
        p = om.MFnDependencyNode(_mobj(c)).findPlug(an, False)
        key, comp = plug_key(p)
        meta = {"plug": key, "comp": comp, "nice": cmds.attributeQuery(an, node=c, niceName=True)}
        at = cmds.getAttr(c + "." + an, type=True)
        meta["type"] = {"doubleAngle": "angle", "doubleLinear": "distance", "bool": "bool", "enum": "enum"}.get(at, "double")
        if meta["type"] == "enum":
            meta["enum"] = (cmds.attributeQuery(an, node=c, listEnum=True) or [""])[0].split(":")
        for k, fl in (("min", "minExists"), ("max", "maxExists")):
            if cmds.attributeQuery(an, node=c, **{fl: True}):
                v = cmds.attributeQuery(an, node=c, **{("minimum" if k == "min" else "maximum"): True})[0]
                meta[k] = math.radians(v) if meta["type"] == "angle" else v
        meta["default"] = _simple_value(p)
        # transform limits (Attribute Editor > Limit Information)
        lim = {"translateX": "translationX", "translateY": "translationY", "translateZ": "translationZ",
               "rotateX": "rotationX", "rotateY": "rotationY", "rotateZ": "rotationZ",
               "scaleX": "scaleX", "scaleY": "scaleY", "scaleZ": "scaleZ"}.get(an)
        if lim:
            try:
                en = cmds.transformLimits(c, q=True, **{"enable" + lim[0].upper() + lim[1:]: True})
                vals = cmds.transformLimits(c, q=True, **{lim: True})
                conv = math.radians if an.startswith("rotate") else (lambda x: x)
                if en[0]:
                    meta["min"] = max(meta.get("min", -1e30), conv(vals[0]))
                if en[1]:
                    meta["max"] = min(meta.get("max", 1e30), conv(vals[1]))
            except Exception:
                pass
        attrs[an] = meta
    d["attrs"] = attrs
    d["isControl"] = True
    d["channelBox"] = _channel_box_rows(c)
    shapes = []
    for s in cmds.listRelatives(c, shapes=True, fullPath=True, type="nurbsCurve") or []:
        if cmds.getAttr(s + ".intermediateObject"):
            continue
        sn = _short(s)
        shapes.append({"type": "curve", "node": sn if sn in nodes else None,
                       "points": _curve_shape_points(s), "color": _color_of(s)})
    d["shapes"] = shapes


# ----------------------------------------------------------------------------- per node

def _connect_or_bake(n, d, src, dst, E, conns, blob):
    sn = node_name(src)
    dk, dc = plug_key(dst)
    if sn in E:
        sk, sc = plug_key(src)
        conns.append([sn, sk, sc, n, dk, dc])
    else:
        v = bake_plug_value(src, blob)
        if v is None:
            return
        if dc >= 0:
            cur = d["values"].get(dk)
            if not isinstance(cur, list):
                cur = [0.0, 0.0, 0.0]
            while len(cur) <= dc:
                cur.append(0.0)
            cur[dc] = v if not isinstance(v, list) else v[0]
            d["values"][dk] = cur
        else:
            d["values"][dk] = v


def _dag_parent(n, E, d, blob):
    p = cmds.listRelatives(n, parent=True, fullPath=True)
    if p:
        ps = _short(p[0])
        if ps in E:
            d["parent"] = ps
        else:
            d["values"]["parentWorld"] = _matrix_list(om.MFnDagNode(_mobj(ps)).getPath().inclusiveMatrix())


def _weights(dnode, gi, nverts):
    """Sparse deformer weights for geometry index gi -> (indices, values) or None (=all 1)."""
    fn = om.MFnDependencyNode(_mobj(dnode))
    if not fn.hasAttribute("weightList"):
        return None
    wl = fn.findPlug("weightList", False).elementByLogicalIndex(gi).child(0)
    idx = wl.getExistingArrayAttributeIndices()
    if not idx:
        return None
    vals = [wl.elementByLogicalIndex(i).asDouble() for i in idx]
    full = [1.0] * nverts
    for i, v in zip(idx, vals):
        if i < nverts:
            full[i] = v
    return full


def _members(dnode, gi, nverts):
    """Component membership of a deformer for geometry gi (via its groupParts/groupId)."""
    try:
        objs = cmds.deformer(dnode, q=True, geometry=True) or []
    except Exception:
        objs = []
    try:
        sets = cmds.listConnections(dnode + ".message", type="objectSet") or []
    except Exception:
        sets = []
    return None


def _export_node(n, d, nodes, E, conns, blob, warnings):
    t = d["type"]
    obj = _mobj(n)
    fn = om.MFnDependencyNode(obj)
    inc = connections_of(n)

    if t in ("transform", "joint", "ikHandle", "clusterHandle", "baseLattice"):
        attrs = TRANSFORM_ATTRS + (JOINT_ATTRS if t == "joint" else [])
        if t == "ikHandle":
            attrs = attrs + ["poleVector", "twist", "ikBlend", "roll", "offset", "dTwistControlEnable", "dWorldUpType",
                             "dForwardAxis", "dWorldUpAxis", "dTwistStart", "dTwistEnd", "rootOnCurve", "twistType",
                             "dWorldUpVector", "dWorldUpVectorEnd", "dTwistValueType", "dTwistRampMult"]
        for a in attrs:
            if fn.hasAttribute(a):
                export_plug(fn.findPlug(a, False), d["values"])
        for a in cmds.listAttr(n, userDefined=True) or []:
            try:
                p_ = fn.findPlug(a, False)
                if not p_.isChild:
                    export_plug(p_, d["values"])
            except Exception:
                pass
        d["type"] = "joint" if t == "joint" else "transform"
        _dag_parent(n, E, d, blob)
        for s, p in inc:
            pk = plug_key(p)[0]
            if pk.split("[")[0] in ("message", "startJoint", "endEffector", "ikSolver", "handlePath", "inCurve",
                                    "dWorldUpMatrix", "dWorldUpMatrixEnd", "dTwistRamp", "instObjGroups", "drawOverride"):
                continue
            _connect_or_bake(n, d, s, p, E, conns, blob)
        if t == "ikHandle":
            _export_ik(n, d, nodes, E, conns, blob, warnings)
        return

    if t in ("mesh", "nurbsCurve", "nurbsSurface", "lattice", "locator", "follicle", "clusterHandleShape"):
        _dag_parent(n, E, d, blob)
        inp = {"mesh": "inMesh", "nurbsCurve": "create", "nurbsSurface": "create", "lattice": "latticeInput"}.get(t)
        if inp:
            p = fn.findPlug(inp, False)
            src = p.sourceWithConversion() if p.isDestination else om.MPlug()
            if not src.isNull and node_name(src) in E:
                conns.append([node_name(src), plug_key(src)[0], -1, n, inp, -1])
            else:
                # static input: bake the shape's own local geometry
                d["values"][inp] = {"geo": geo_from_mobj(obj, blob, t == "mesh")}
            d["data"]["geo"] = geo_from_mobj(obj, blob, t == "mesh")
        # per-point driven components (spine curves driven by locators, mesh pnts, ...)
        for s_, p_ in inc:
            pk = plug_key(p_)[0]
            if pk.startswith(("controlPoints[", "pnts[")) or (t == "nurbsCurve" and pk in SHAPE_VIS_ATTRS):
                _connect_or_bake(n, d, s_, p_, E, conns, blob)
        if inp and t in ("nurbsCurve", "nurbsSurface", "mesh") and p.isDestination:
            # tweaks kept on a shape that has history (Maya adds them after the deformers): controlPoints / pnts
            tw = []
            try:
                cp = fn.findPlug("pnts" if t == "mesh" else "controlPoints", False)
                for i in cp.getExistingArrayAttributeIndices():
                    el = cp.elementByLogicalIndex(i)
                    if el.isDestination:
                        continue                 # driven: exported as a connection
                    v = [el.child(k).asDouble() for k in range(3)]
                    if abs(v[0]) + abs(v[1]) + abs(v[2]) > 1e-9:
                        tw.append([int(i)] + v)
            except Exception:
                tw = []
            if tw:
                d["data"]["tweaks"] = tw
        if t == "nurbsCurve":                    # its own visibility values (the driven ones are connected above)
            for a in SHAPE_VIS_ATTRS:
                if fn.hasAttribute(a):
                    export_plug(fn.findPlug(a, False), d["values"])
        if t == "locator":
            export_plug(fn.findPlug("localPosition", False), d["values"])
        if t == "follicle":
            for a in ("parameterU", "parameterV"):
                export_plug(fn.findPlug(a, False), d["values"])
            for s, p in inc:
                pk = plug_key(p)[0]
                if pk in ("inputSurface", "inputWorldMatrix", "parameterU", "parameterV", "inputMesh"):
                    _connect_or_bake(n, d, s, p, E, conns, blob)
            # follicle on a mesh: bind its UV to a triangle (the engine has no UVs of rig meshes)
            if fn.findPlug("inputMesh", False).isDestination:
                try:
                    _uvpin_bind(n, d, fn, warnings, plug="inputMesh", uvset_attr="mapSetName",
                                coords={0: (fn.findPlug("parameterU", False).asDouble(),
                                            fn.findPlug("parameterV", False).asDouble())})
                except Exception as e:
                    warnings.append("follicle %s: mesh UV bind failed (%s)" % (n, e))
        return

    if t.startswith("animCurveU"):
        d["data"]["curve"] = anim_curve_dict(n, False)
        d["values"]["input"] = 0.0
        for s, p in inc:
            if plug_key(p)[0] == "input":
                _connect_or_bake(n, d, s, p, E, conns, blob)
        d["type"] = "animCurveU"
        return

    if t.startswith("animCurveT"):
        d["data"]["curve"] = anim_curve_dict(n, True)
        d["type"] = "animCurveT"
        return

    if t in CONSTRAINTS:
        for i in range(fn.attributeCount()):
            a = fn.attribute(i)
            pl = om.MPlug(obj, a)
            if pl.isChild or pl.isElement:
                continue
            an = om.MFnAttribute(a).name
            if an in ("target", "message") or an in HEAVY_ATTRS:
                continue
            export_plug(pl, d["values"])
        targets = []
        tplug = fn.findPlug("target", False)
        for idx in tplug.getExistingArrayAttributeIndices():
            pre = "target[%d]." % idx
            if t == "normalConstraint":        # the target is geometry: its connection is exported like any other
                el = tplug.elementByLogicalIndex(idx)
                v = {}
                for ci in range(el.numChildren()):
                    if om.MFnAttribute(el.child(ci).attribute()).name == "targetWeight":
                        export_plug(el.child(ci), v)
                d["values"].update(v)
                targets.append({"index": idx})
                continue
            to = _target_object(n, idx)
            if to is None:
                continue
            tgt = {"index": idx}
            el = tplug.elementByLogicalIndex(idx)
            for ci in range(el.numChildren()):
                c = el.child(ci)
                cn = om.MFnAttribute(c.attribute()).name
                if cn in ("targetOffsetTranslate", "targetOffsetRotate", "targetWeight"):
                    v = {}
                    export_plug(c, v)
                    d["values"].update(v)
            if t == "pointConstraint":
                tgt["pivot"] = list(cmds.getAttr(to + ".rotatePivot")[0]) if cmds.attributeQuery("rotatePivot", node=to, exists=True) else [0, 0, 0]
            targets.append(tgt)
            wp = om.MFnDependencyNode(_mobj(to)).findPlug("worldMatrix", False).elementByLogicalIndex(0)
            if to in E:
                conns.append([to, "worldMatrix", -1, n, pre + "tw", -1])
            else:
                d["values"][pre + "tw"] = _matrix_list(om.MFnMatrixData(wp.asMObject()).matrix())
        d["data"]["targets"] = targets
        for s, p in inc:
            _connect_or_bake(n, d, s, p, E, conns, blob)
        if t == "poleVectorConstraint":
            warnings.append("poleVectorConstraint %s exported generically" % n)
        return

    exporter = SPECIAL.get(t)
    if exporter:
        exporter(n, d, fn, obj, inc, nodes, E, conns, blob, warnings)
        return

    # generic DG node: light attributes + connections
    for i in range(fn.attributeCount()):
        a = fn.attribute(i)
        pl = om.MPlug(obj, a)
        if pl.isChild or pl.isElement:
            continue
        an = om.MFnAttribute(a).name
        if an == "message":
            continue
        if an in HEAVY_ATTRS and not (an == "input" and not pl.isCompound and
                                      not om.MFnAttribute(a).accepts(om.MFnData.kMesh)):
            continue
        export_plug(pl, d["values"])
    if t == "uvPin":
        _uvpin_bind(n, d, fn, warnings)
    if t == "remapValue":
        vc = []
        p = fn.findPlug("value", False)
        for i in p.getExistingArrayAttributeIndices():
            e = p.elementByLogicalIndex(i)
            vc.append([e.child(0).asDouble(), e.child(1).asDouble(), e.child(2).asInt()])
        d["data"]["valueCurve"] = vc
    for s, p in inc:
        _connect_or_bake(n, d, s, p, E, conns, blob)


def _uvpin_bind(n, d, fn, warnings, plug="deformedGeometry", coords=None, uvset_attr="uvSetName"):
    """uvPin (or follicle) on a mesh: for every coordinate, the Maya triangle (mesh.getTriangles) whose UVs contain it,
    with its UV barycentrics and corner UVs. Barycentrics in UV space do not depend on the pose, so the engine rebuilds
    the pin on the same triangle of the deformed mesh (position, vertex normal, dP/du tangent).
    coords: {index: (u, v)}; None reads the uvPin's coordinate array."""
    p = fn.findPlug(plug, False)
    if not p.isDestination:
        return
    src = p.source()
    if not src.node().hasFn(om.MFn.kMesh):
        return
    sel = om.MSelectionList(); sel.add(om.MFnDagNode(src.node()).fullPathName())
    mesh = om.MFnMesh(sel.getDagPath(0))
    try:
        uvset = fn.findPlug(uvset_attr, False).asString() or mesh.currentUVSetName()
    except Exception:
        uvset = mesh.currentUVSetName()
    if uvset not in mesh.getUVSetNames():
        uvset = mesh.currentUVSetName()
    us, vs = mesh.getUVs(uvset)
    tc, tv = mesh.getTriangles()
    tris = []   # (v0 v1 v2, uv0 uv1 uv2)
    it = om.MItMeshPolygon(sel.getDagPath(0))
    k = 0
    while not it.isDone():
        f = it.index()
        verts = list(it.getVertices())
        try:
            uvi = [it.getUVIndex(j, uvset) for j in range(len(verts))]
        except Exception:
            uvi = None
        m = dict(zip(verts, uvi)) if uvi else None
        if m:
            fu = [us[m[x]] for x in verts]; fv = [vs[m[x]] for x in verts]
            box = (min(fu), max(fu), min(fv), max(fv))
        for _ in range(tc[f]):
            tri = tv[k:k + 3]; k += 3
            if m:
                tris.append((tri, [m[x] for x in tri], verts[:2], box))
        it.next()
    if coords is None:
        cp = fn.findPlug("coordinate", False)
        coords = {}
        for i in cp.getExistingArrayAttributeIndices():
            e = cp.elementByLogicalIndex(i)
            coords[i] = (e.child(0).asDouble(), e.child(1).asDouble())
    out = {}
    for i, (u, v) in sorted(coords.items()):
        best = None
        for tri, uv, edge, box in tris:
            ax, ay = us[uv[0]], vs[uv[0]]; bx, by = us[uv[1]], vs[uv[1]]; cx, cy = us[uv[2]], vs[uv[2]]
            det = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
            if abs(det) < 1e-14:
                continue
            l1 = ((u - ax) * (cy - ay) - (cx - ax) * (v - ay)) / det
            l2 = ((bx - ax) * (v - ay) - (u - ax) * (by - ay)) / det
            out_by = max(-min(l1, l2, 1.0 - l1 - l2), 0.0)
            # on a shared edge / corner Maya keeps the face on the low-u / high-v side
            side = (abs(u - box[1]) < 1e-6) + (abs(v - box[2]) < 1e-6)
            key = (out_by > 1e-5, side, out_by)
            if best is None or key < best[0]:
                best = (key, tri, (1.0 - l1 - l2, l1, l2), (ax, ay, bx, by, cx, cy), edge)
        if best is None:
            continue
        if best[0][1] > 1e-6:
            warnings.append("%s %s: coordinate[%d] (%.3f, %.3f) is outside the UVs, using the closest triangle" % (d.get("type", "uvPin"), n, i, u, v))
        out[str(i)] = [list(best[1]) + list(best[4]), list(best[2]) + list(best[3])]
    d["data"]["meshPins"] = out


def _geo_input(n, d, fn, gi, E, conns, blob, inplug="input[%d].inputGeometry"):
    key = inplug % gi if "%" in inplug else inplug
    p = mplug(n + "." + key)
    src = p.sourceWithConversion() if p.isDestination else om.MPlug()
    if not src.isNull and node_name(src) in E:
        conns.append([node_name(src), plug_key(src)[0], -1, n, key, -1])
        g = plug_geo(p, blob, False)
    else:
        g = plug_geo(p, blob, False)
        d["values"][key] = {"geo": g}
    return g


def _deformer_common(n, d, fn, inc, E, conns, blob, skip_prefix=()):
    """Geometry indices, envelope; returns list of (gi, geo)."""
    outp = fn.findPlug("outputGeometry", False)
    gis = [i for i in outp.getExistingArrayAttributeIndices()]
    used = []
    for gi in gis:
        o = outp.elementByLogicalIndex(gi)
        if not any(node_name(x) in E for x in o.destinationsWithConversions()):
            continue
        used.append((gi, _geo_input(n, d, fn, gi, E, conns, blob)))
        gm = fn.findPlug("geomMatrix", False) if fn.hasAttribute("geomMatrix") else None
        if gm is not None:
            gp = gm.elementByLogicalIndex(gi) if gm.isArray else gm
            src = gp.sourceWithConversion() if gp.isDestination else om.MPlug()
            if not src.isNull and node_name(src) in E:
                conns.append([node_name(src), plug_key(src)[0], -1, n, "geomMatrix[%d]" % gi, -1])
            d["values"]["geomMatrix[%d]" % gi] = _matrix_list(om.MFnMatrixData(gp.asMObject()).matrix()) if not gp.asMObject().isNull() else _matrix_list(om.MMatrix())
    d["values"]["envelope"] = fn.findPlug("envelope", False).asDouble()
    for s, p in inc:
        pk = plug_key(p)[0]
        if pk == "envelope":
            _connect_or_bake(n, d, s, p, E, conns, blob)
    d["data"]["geoIndices"] = [gi for gi, _ in used]
    return used


def _exp_skin(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    used = _deformer_common(n, d, fn, inc, E, conns, blob)
    sk = oma.MFnSkinCluster(obj)
    infs = sk.influenceObjects()
    mp = fn.findPlug("matrix", False)
    bp = fn.findPlug("bindPreMatrix", False)
    inf_data = []
    for k, ip in enumerate(infs):
        li = sk.indexForInfluenceObject(ip)
        e = mp.elementByLogicalIndex(li)
        src = e.sourceWithConversion() if e.isDestination else om.MPlug()
        key = "matrix[%d]" % k
        if not src.isNull and node_name(src) in E:
            conns.append([node_name(src), plug_key(src)[0], -1, n, key, -1])
        d["values"][key] = _matrix_list(om.MFnMatrixData(e.asMObject()).matrix())
        b = bp.elementByLogicalIndex(li)
        bsrc = b.sourceWithConversion() if b.isDestination else om.MPlug()
        bkey = "bindPreMatrix[%d]" % k
        if not bsrc.isNull and node_name(bsrc) in E:
            conns.append([node_name(bsrc), plug_key(bsrc)[0], -1, n, bkey, -1])
        d["values"][bkey] = _matrix_list(om.MFnMatrixData(b.asMObject()).matrix())
        inf_data.append(_short(ip.fullPathName()))
    d["data"]["influences"] = inf_data
    d["data"]["method"] = fn.findPlug("skinningMethod", False).asInt()
    if fn.hasAttribute("dqsSupportNonRigid"):
        d["data"]["dqsNonRigid"] = int(fn.findPlug("dqsSupportNonRigid", False).asBool())
    wl = fn.findPlug("weightList", False)
    for gi, g in used:
        nv = g["n"] if g else 0
        rows, cols, vals = [], [], []
        idx_map = {sk.indexForInfluenceObject(ip): k for k, ip in enumerate(infs)}
        for v in range(nv):
            wv = wl.elementByLogicalIndex(v).child(0)
            tot = 0.0
            for li in wv.getExistingArrayAttributeIndices():
                w = wv.elementByLogicalIndex(li).asDouble()
                if w != 0.0 and li in idx_map:
                    rows.append(v); cols.append(idx_map[li]); vals.append(w)
        d["data"]["w%d" % gi] = {"rows": blob.add(rows, "i4"), "cols": blob.add(cols, "i4"), "vals": blob.add(vals, "f8"), "nnz": len(vals)}
    d["data"]["normalize"] = fn.findPlug("normalizeWeights", False).asInt()


def _sample_bs_target(n, gi, ti, nv):
    """Object-space displacement of one blendShape target (0 -> 1, other weights as they are, envelope 1).
    Temporarily disconnects/sets the weights and restores them afterwards."""
    widx = cmds.getAttr(n + ".weight", multiIndices=True) or []
    saved = []
    try:
        for i in widx:
            pl = "%s.weight[%d]" % (n, i)
            src = cmds.listConnections(pl, s=True, d=False, p=True) or []
            saved.append((pl, src[0] if src else None, cmds.getAttr(pl)))
            if src:
                cmds.disconnectAttr(src[0], pl)
            # the other targets keep their bind values: tangent-space frames depend on them
            cmds.setAttr(pl, cmds.getAttr(pl) if i != ti else 0.0)
        env_src = cmds.listConnections(n + ".envelope", s=True, d=False, p=True) or []
        env = cmds.getAttr(n + ".envelope")
        if env_src:
            cmds.disconnectAttr(env_src[0], n + ".envelope")
        cmds.setAttr(n + ".envelope", 1.0)

        def pts():
            o = mplug("%s.outputGeometry[%d]" % (n, gi)).asMObject()
            return om.MFnMesh(o).getPoints()
        p0 = pts()
        cmds.setAttr("%s.weight[%d]" % (n, ti), 1.0)
        p1 = pts()
        cmds.setAttr(n + ".envelope", env)
        if env_src:
            cmds.connectAttr(env_src[0], n + ".envelope")
        if len(p0) != nv or len(p1) != nv:
            return None
        return [(p1[i].x - p0[i].x, p1[i].y - p0[i].y, p1[i].z - p0[i].z) for i in range(nv)]
    except Exception as e:
        print("bs sample failed", n, ti, e)
        return None
    finally:
        for pl, src, v in saved:
            try:
                if src:
                    cmds.connectAttr(src, pl, force=True)
                else:
                    cmds.setAttr(pl, v)
            except Exception:
                pass



CB_COLOR_STATES = ("free", "locked", "blend", "constraint", "expression", "driven", "connected", "nonkeyable")


def _channel_box_rows(node):
    """Every attribute Maya's Channel Box shows for a node, in its order: keyable ones (locked included) and the
    non-keyable ones shown in the channel box. [attr, nice, state, locked, value (UI units), type, source node,
    plug key, component, enum]. state: free (or keyed) / blend (pairBlend: blendParent) / constraint / expression /
    driven (set driven key) / connected / nonkeyable."""
    rows = []
    names = list(cmds.listAttr(node, keyable=True, scalar=True) or [])
    names += [a for a in (cmds.listAttr(node, channelBox=True, scalar=True) or []) if a not in names]
    fn = om.MFnDependencyNode(_mobj(node))
    keyable = set(cmds.listAttr(node, keyable=True, scalar=True) or [])
    for a in names:
        try:
            p = fn.findPlug(a, False)
            key, comp = plug_key(p)
            at = cmds.getAttr(node + "." + a, type=True)
            typ = {"doubleAngle": "angle", "doubleLinear": "distance", "bool": "bool", "enum": "enum"}.get(at, "double")
            val = cmds.getAttr(node + "." + a)
            if isinstance(val, (list, tuple)):
                val = val[0] if not isinstance(val[0], (list, tuple)) else val[0][0]
            locked = bool(cmds.getAttr(node + "." + a, lock=True))
            src = p.sourceWithConversion() if p.isDestination else om.MPlug()
            sn = node_name(src) if not src.isNull else ""
            st = ntype(sn) if sn else ""
            if not sn or st.startswith("animCurveT"):
                state = "free" if a in keyable else "nonkeyable"
            elif st == "pairBlend":
                state = "blend"
            elif st.endswith("Constraint"):
                state = "constraint"
            elif st == "expression":
                state = "expression"
            elif st.startswith("animCurveU") or st == "blendWeighted":
                state = "driven"
            else:
                state = "connected"
            enum = None
            if typ == "enum":
                enum = (cmds.attributeQuery(a, node=node, listEnum=True) or [""])[0].split(":")
            rows.append([a, cmds.attributeQuery(a, node=node, niceName=True), state, locked,
                         float(val) if not isinstance(val, str) else 0.0, typ, sn, key, comp, enum])
        except Exception:
            continue
    return rows


def _sample_live_table(live, blob, warnings, label, nsamp=73, max_drivers=4):
    """A live geometry the engine cannot evaluate (procedural surfaces, wrap, deltaMush...) is baked as
    base + per-driver tables: the controls upstream of it are sampled one at a time over their range.
    Returns {"drivers": [[ctrl, attr, lo, hi, n, blobkey]], "additiveError": e} or None."""
    import math
    src = live.sourceWithConversion()
    if src.isNull:
        return None
    src_node = node_name(src)
    hist = set(cmds.listHistory(src_node) or [])
    ctrls = set()
    for c in cmds.ls(type="nurbsCurve") or []:
        par = cmds.listRelatives(c, parent=True) or []
        if par and par[0] in hist:
            ctrls.add(par[0])
    cand = []
    for c in sorted(ctrls):
        for a in cmds.listAttr(c, keyable=True, unlocked=True, scalar=True) or []:
            if a == "visibility" or cmds.listConnections(c + "." + a, s=True, d=False):
                continue
            cand.append((c, a))
    if not cand:
        return None

    def read():
        o = src.asMObject()
        return [(p.x, p.y, p.z) for p in om.MFnMesh(o).getPoints(om.MSpace.kObject)]

    def plug(c, a):
        return mplug(c + "." + a)

    def rng(c, a, pl):
        attr = pl.attribute()
        ang = attr.hasFn(om.MFn.kUnitAttribute) and om.MFnUnitAttribute(attr).unitType() == om.MFnUnitAttribute.kAngle
        lo, hi = (-math.radians(100), math.radians(100)) if ang else (-10.0, 10.0)
        try:
            fa = om.MFnNumericAttribute(attr)
            if fa.hasMin():
                lo = max(lo, float(fa.getMin()))
            if fa.hasMax():
                hi = min(hi, float(fa.getMax()))
        except Exception:
            pass
        lim = {"translateX": "etx", "translateY": "ety", "translateZ": "etz", "rotateX": "erx", "rotateY": "ery", "rotateZ": "erz"}.get(a)
        if lim:
            try:
                en = cmds.transformLimits(c, q=True, **{lim: True})
                vals = cmds.transformLimits(c, q=True, **{lim[1:]: True}) if False else None
                q = {"etx": "tx", "ety": "ty", "etz": "tz", "erx": "rx", "ery": "ry", "erz": "rz"}[lim]
                vals = cmds.transformLimits(c, q=True, **{q: True})
                k = math.radians(1) if q.startswith("r") else 1.0
                if en and en[0]:
                    lo = vals[0] * k
                if en and en[1]:
                    hi = vals[1] * k
            except Exception:
                pass
        return lo, hi

    base = read()
    nv = len(base)
    drivers = []
    rest = {}
    for c, a in cand:
        pl = plug(c, a)
        v0 = pl.asDouble(); rest[(c, a)] = v0
        lo, hi = rng(c, a, pl)
        moved = 0.0
        for v in (lo, hi):
            pl.setDouble(v)
            q = read()
            moved = max(moved, max(abs(q[i][k] - base[i][k]) for i in range(nv) for k in range(3)))
        pl.setDouble(v0)
        if moved > 1e-6:
            drivers.append((c, a, lo, hi))
    if not drivers or len(drivers) > max_drivers:
        if drivers:
            warnings.append("%s: live geometry depends on %d controls, baked static" % (label, len(drivers)))
        return None
    out = []
    tables = {}
    for c, a, lo, hi in drivers:
        pl = plug(c, a)
        tab = []
        for k in range(nsamp):
            pl.setDouble(lo + (hi - lo) * k / (nsamp - 1))
            q = read()
            tab += [q[i][j] - base[i][j] for i in range(nv) for j in range(3)]
        pl.setDouble(rest[(c, a)])
        tables[(c, a)] = tab
        out.append([c, a, lo, hi, nsamp, blob.add(tab, "f4", [nsamp, nv, 3])])
    # check that the drivers add up (one combined pose vs sum of single-driver deltas)
    err = 0.0
    if len(drivers) > 1:
        import random
        rnd = random.Random(7)
        for _ in range(3):
            pick = []
            for c, a, lo, hi in drivers:
                k = rnd.randrange(nsamp)
                plug(c, a).setDouble(lo + (hi - lo) * k / (nsamp - 1)); pick.append(k)
            q = read()
            for (c, a, lo, hi), k in zip(drivers, pick):
                plug(c, a).setDouble(rest[(c, a)])
            for i in range(nv):
                for j in range(3):
                    s_ = base[i][j] + sum(tables[(dr[0], dr[1])][(k * nv + i) * 3 + j] for dr, k in zip(drivers, pick))
                    err = max(err, abs(q[i][j] - s_))
        if err > 1e-3 and len(drivers) == 2:
            # the two controls interact (e.g. both eyelids closing onto each other): full 2D grid instead
            ng = 31
            (c1, a1, lo1, hi1), (c2, a2, lo2, hi2) = drivers
            p1, p2 = plug(c1, a1), plug(c2, a2)
            grid = []
            for i in range(ng):
                p1.setDouble(lo1 + (hi1 - lo1) * i / (ng - 1))
                for j in range(ng):
                    p2.setDouble(lo2 + (hi2 - lo2) * j / (ng - 1))
                    q = read()
                    grid += [q[v][k] - base[v][k] for v in range(nv) for k in range(3)]
            p1.setDouble(rest[(c1, a1)]); p2.setDouble(rest[(c2, a2)])
            return {"grid": [c1, a1, lo1, hi1, c2, a2, lo2, hi2, ng, blob.add(grid, "f4", [ng, ng, nv, 3])],
                    "additiveError": err}
        if err > 1e-3:
            warnings.append("%s: live geometry drivers are not additive (error %.4f)" % (label, err))
    return {"drivers": out, "additiveError": err}


def _exp_blendshape(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    used = _deformer_common(n, d, fn, inc, E, conns, blob)
    wplug = fn.findPlug("weight", False)
    widx = wplug.getExistingArrayAttributeIndices()
    for i in widx:
        d["values"]["weight[%d]" % i] = wplug.elementByLogicalIndex(i).asDouble()
    for s, p in inc:
        pk = plug_key(p)[0]
        if pk.startswith("weight["):
            _connect_or_bake(n, d, s, p, E, conns, blob)
    it = fn.findPlug("inputTarget", False)
    for gi, g in used:
        nv = g["n"] if g else 0
        ite = it.elementByLogicalIndex(gi)
        base_w = [1.0] * nv
        bw = ite.child(1) if False else None
        targets = []
        grp = None
        for ci in range(ite.numChildren()):
            c = ite.child(ci)
            cn = om.MFnAttribute(c.attribute()).name
            if cn == "inputTargetGroup":
                grp = c
            if cn == "baseWeights":
                for k in c.getExistingArrayAttributeIndices():
                    if k < nv:
                        base_w[k] = c.elementByLogicalIndex(k).asDouble()
        if grp is None:
            continue
        for ti in grp.getExistingArrayAttributeIndices():
            tg = grp.elementByLogicalIndex(ti)
            items = tg.child(0)
            tw = [1.0] * nv
            for ci in range(tg.numChildren()):
                c = tg.child(ci)
                if om.MFnAttribute(c.attribute()).name == "targetWeights":
                    for k in c.getExistingArrayAttributeIndices():
                        if k < nv:
                            tw[k] = c.elementByLogicalIndex(k).asDouble()
            iidx = items.getExistingArrayAttributeIndices()
            if not iidx:
                continue
            if len(iidx) > 1 or iidx[0] != 6000:
                warnings.append("%s target %d has in-betweens (only 6000 used)" % (n, ti))
            ii = 6000 if 6000 in iidx else iidx[len(iidx) - 1]
            base = "%s.inputTarget[%d].inputTargetGroup[%d].inputTargetItem[%d]" % (n, gi, ti, ii)
            item = mplug(base)
            pts = comps = None
            try:
                # copy the points while their data object is alive: MFnPointArrayData.array() points into it, and
                # reusing the variable freed it (the export kept garbage deltas: exploded vertices in toolanim)
                o_pts = mplug(base + ".inputPointsTarget").asMObject()
                if not o_pts.isNull():
                    pts = [om.MPoint(p_.x, p_.y, p_.z) for p_ in om.MFnPointArrayData(o_pts).array()]
                o_cmp = mplug(base + ".inputComponentsTarget").asMObject()
                if not o_cmp.isNull():
                    comps = om.MFnComponentListData(o_cmp)
            except Exception as e:
                warnings.append("%s target %d read failed: %s" % (n, ti, e))
            if pts is None or len(pts) == 0:
                raw = cmds.getAttr(base + ".inputPointsTarget") or []
                pts = [om.MPoint(p_[0], p_[1], p_[2]) for p_ in raw]
            has_live = mplug(base + ".inputGeomTarget").isDestination
            if pts is None or comps is None or has_live:
                # live target: geometry connected to inputGeomTarget (overrides stored deltas)
                live = mplug(base + ".inputGeomTarget") if has_live else None
                if live is None:
                    warnings.append("%s target %d: no stored deltas and no live target" % (n, ti))
                    continue
                key = "liveTarget%d_%d" % (gi, ti)
                src = live.sourceWithConversion()
                if node_name(src) in E:
                    conns.append([node_name(src), plug_key(src)[0], -1, n, key, -1])
                else:
                    d["values"][key] = {"geo": plug_geo(live, blob, False)}
                    try:
                        tab = _sample_live_table(live, blob, warnings, "%s target %d" % (n, ti))
                    except Exception as e:
                        tab = None
                        warnings.append("%s target %d: live table failed: %s" % (n, ti, e))
                    if tab:
                        d["data"]["table_" + key] = tab
                targets.append({"weight": "weight[%d]" % ti, "live": key, "n": 0})
                continue
            ids = []
            for k in range(comps.length()):
                fc = om.MFnSingleIndexedComponent(comps.get(k))
                if fc.isComplete:
                    ids += list(range(fc.elementCount if fc.elementCount else len(pts)))
                else:
                    ids += list(fc.getElements())
            if not ids and len(pts):
                ids = list(range(len(pts)))
            pdm = mplug(n + ".inputTarget[%d].inputTargetGroup[%d].postDeformersMode" % (gi, ti))                 if cmds.attributeQuery("postDeformersMode", node=n, exists=True) else None
            if pdm is not None and pdm.asInt() == 1:
                # tangent-space deltas: sample the real object-space displacement in Maya
                sd = _sample_bs_target(n, gi, ti, nv)
                if sd is not None:
                    rows, deltas = [], []
                    for vi in range(nv):
                        dx, dy, dz = sd[vi]
                        if abs(dx) + abs(dy) + abs(dz) > 1e-9:
                            rows.append(vi); deltas += [dx, dy, dz]
                    targets.append({"weight": "weight[%d]" % ti, "rows": blob.add(rows, "i4"),
                                    "deltas": blob.add(deltas, "f8"), "n": len(rows)})
                    continue
                warnings.append("%s target %d: tangent-space deltas could not be sampled" % (n, ti))
            rows, deltas = [], []
            if os.environ.get("RITMO_DEBUG_BS"):
                print("DBGBS", n, ti, "pts", None if pts is None else len(pts), "ids", len(ids), "nv", nv, "tw0", tw[:2] if tw else None)
            for k, vi in enumerate(ids):
                if k >= len(pts) or vi >= nv:
                    continue
                s = tw[vi] * base_w[vi]
                if s == 0:
                    continue
                p = pts[k]
                rows.append(vi); deltas += [p.x * s, p.y * s, p.z * s]
            targets.append({"weight": "weight[%d]" % ti, "rows": blob.add(rows, "i4"), "deltas": blob.add(deltas, "f8"), "n": len(rows)})
        d["data"]["t%d" % gi] = targets


def _wrap_bind(n, fn, gi, warnings):
    """Maya wrap: every wrapped point bound to its closest triangle of the base mesh (world space, bind pose):
    three driver vertex ids + (u, v) on the triangle + offset along the triangle's frame (edge, side, normal).
    The engine rebuilds the point on the same triangle of the deformed driver."""
    import math
    drv = fn.findPlug("driverPoints", False)
    base = fn.findPlug("basePoints", False)
    if drv.numConnectedElements() == 0 or base.numConnectedElements() == 0:
        warnings.append("wrap %s: no driver / base mesh" % n)
        return None
    if drv.numConnectedElements() > 1:
        warnings.append("wrap %s: %d drivers, only the first one is used" % (n, drv.numConnectedElements()))
    bsrc = base.connectionByPhysicalIndex(0).source()
    bnode = bsrc.node()
    sel = om.MSelectionList(); sel.add(om.MFnDependencyNode(bnode).name() if not bnode.hasFn(om.MFn.kDagNode)
                                       else om.MFnDagNode(bnode).fullPathName())
    bpath = sel.getDagPath(0)
    bmesh = om.MFnMesh(bpath)
    BP = bmesh.getPoints(om.MSpace.kWorld)
    inter = om.MMeshIntersector()
    inter.create(bpath.node(), bpath.inclusiveMatrix())
    ip = fn.findPlug("input", False).elementByLogicalIndex(gi).child(0)
    gobj = ip.asMObject()
    if gobj.isNull() or not gobj.hasFn(om.MFn.kMesh):
        return None
    pts = om.MFnMesh(gobj).getPoints(om.MSpace.kObject)
    try:
        gm = om.MFnMatrixData(fn.findPlug("geomMatrix", False).elementByLogicalIndex(gi).asMObject()).matrix()
    except Exception:
        gm = om.MMatrix()
    ids, coef = [], []
    for p in pts:
        w = om.MPoint(p) * gm
        pom = inter.getClosestPoint(w)
        tv = bmesh.getPolygonTriangleVertices(pom.face, pom.triangle)
        P0, P1, P2 = om.MVector(BP[tv[0]]), om.MVector(BP[tv[1]]), om.MVector(BP[tv[2]])
        e1, e2 = P1 - P0, P2 - P0
        c = om.MVector(w)
        # barycentric of the point projected on the closest triangle's plane (exact at the bind pose)
        d00, d01, d11 = e1 * e1, e1 * e2, e2 * e2
        r = c - P0
        d20, d21 = r * e1, r * e2
        den = d00 * d11 - d01 * d01
        u = (d11 * d20 - d01 * d21) / den if abs(den) > 1e-20 else 0.0
        v = (d00 * d21 - d01 * d20) / den if abs(den) > 1e-20 else 0.0
        X = e1.normal(); N = (e1 ^ e2).normal(); Y = N ^ X
        off = om.MVector(w) - (P0 + e1 * u + e2 * v)
        ids += [tv[0], tv[1], tv[2]]
        coef += [u, v, off * X, off * Y, off * N]
    return ids, coef


def _exp_weightgeo(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    """cluster / softMod / ffd / tweak / transformGeometry common part."""
    t = d["type"]
    if t == "transformGeometry":
        g = _geo_input(n, d, fn, 0, E, conns, blob, "inputGeometry")
        d["values"]["transform"] = _matrix_list(om.MFnMatrixData(fn.findPlug("transform", False).asMObject()).matrix())
        d["values"]["invertTransform"] = float(fn.findPlug("invertTransform", False).asBool())
        for s, p in inc:
            if plug_key(p)[0] == "transform":
                _connect_or_bake(n, d, s, p, E, conns, blob)
        return
    used = _deformer_common(n, d, fn, inc, E, conns, blob)
    if t == "nonLinear":
        # the kind (bend, twist...) is the type of the handle shape feeding deformerData
        src = cmds.listConnections(n + ".deformerData", s=True, d=False, shapes=True) or []
        d["data"]["kind"] = ntype(src[0]) if src else None
        if not src:
            warnings.append("nonLinear %s: no handle, kind unknown" % n)
    for gi, g in used:
        nv = g["n"] if g else 0
        if t == "wrap" and g:
            b = _wrap_bind(n, fn, gi, warnings)
            if b is not None and len(b[0]) == 3 * nv:
                d["data"]["wi%d" % gi] = blob.add(b[0], "i4")
                d["data"]["wc%d" % gi] = blob.add(b[1], "f8")
        w = _weights(n, gi, nv)
        if w is not None:
            d["data"]["w%d" % gi] = blob.add(w, "f8")
        # membership: vertices actually affected (deformer set); groupParts restrict via the components
        mem = _membership(n, gi, nv)
        if mem is not None:
            d["data"]["m%d" % gi] = blob.add(mem, "i4")
    skip = {"input", "outputGeometry", "weightList", "originalGeometry", "envelope", "geomMatrix", "message", "deformedLatticePoints"}
    for i in range(fn.attributeCount()):
        a = fn.attribute(i)
        pl = om.MPlug(obj, a)
        if pl.isChild or pl.isElement:
            continue
        an = om.MFnAttribute(a).name
        if an in skip or an in ("cachedInputs", "attributeAliasList", "vlist", "plist", "ptw", "nurbsSamples"):
            continue
        if an in ("dropoff", "smoothness") and t != "nonLinear":       # sine / wave dropoff is a plain value
            continue
        if an in ("falloffCurve",):
            fc = []
            for k in pl.getExistingArrayAttributeIndices():
                e = pl.elementByLogicalIndex(k)
                fc.append([e.child(0).asDouble(), e.child(1).asDouble(), e.child(2).asInt()])
            d["data"]["falloffCurve"] = fc
            continue
        export_plug(pl, d["values"])
    for s, p in inc:
        pk = plug_key(p)[0]
        if pk.startswith("input[") or pk.startswith("geomMatrix") or pk == "envelope" or pk.startswith("originalGeometry"):
            continue
        if t == "nonLinear" and pk == "deformerData":
            continue
        if t == "wrap" and (pk.startswith("basePoints") or pk.startswith("driverWindow")):
            continue                     # the binding is computed above; the base mesh is not needed after it
        if pk == "deformedLatticePoints":
            src_n = node_name(s)
            if src_n in E:
                conns.append([src_n, plug_key(s)[0], -1, n, "deformedLatticePoints", -1])
            else:
                d["values"]["deformedLatticePoints"] = {"geo": plug_geo(s, blob, False)}
            continue
        _connect_or_bake(n, d, s, p, E, conns, blob)
    if t == "ffd":
        lat = cmds.listConnections(n + ".deformedLatticePoints", shapes=True) or []
        if lat:
            d["data"]["div"] = [cmds.getAttr(lat[0] + ".sDivisions"), cmds.getAttr(lat[0] + ".tDivisions"), cmds.getAttr(lat[0] + ".uDivisions")]
        if "deformedLatticePoints" not in d["values"] and not any(c[3] == n and c[4] == "deformedLatticePoints" for c in conns):
            p = fn.findPlug("deformedLatticePoints", False)
            d["values"]["deformedLatticePoints"] = {"geo": plug_geo(p, blob, False)}
        # base lattice shape geometry: base lattice is a unit cube (-0.5..0.5) in its space
    if t == "shrinkWrap" and fn.findPlug("projection", False).asInt() == 3:
        # vertex-normal projection uses the mesh normals as Maya sees them (often locked by the artist):
        # store them with the bind points, the engine carries them along with the deformation
        for gi, g in used:
            bp = None
            try:
                o = mplug("%s.input[%d].inputGeometry" % (n, gi)).asMObject()
                fm = om.MFnMesh(o)
                vn = fm.getVertexNormals(False, om.MSpace.kObject)
                og = mplug("%s.originalGeometry[%d]" % (n, gi))
                if og.isDestination:        # Maya projects along the normals of the original (undeformed) shape
                    oo = og.asMObject()
                    if not oo.isNull() and om.MFnMesh(oo).numVertices == fm.numVertices:
                        vn = om.MFnMesh(oo).getVertexNormals(False, om.MSpace.kObject)
                        fm_bind = om.MFnMesh(oo)
                        bp = fm_bind.getPoints(om.MSpace.kObject)
                if bp is None:
                    bp = fm.getPoints(om.MSpace.kObject)
                d["data"]["vn%d" % gi] = blob.add([c for v in vn for c in (v.x, v.y, v.z)], "f8")
                d["data"]["bp%d" % gi] = blob.add([c for v in bp for c in (v.x, v.y, v.z)], "f8")
                _, tv = fm.getTriangles()
                d["data"]["tri%d" % gi] = blob.add(list(tv), "i4")
            except Exception as e:
                warnings.append("%s: normals not exported (%s)" % (n, e))
    if t == "tweak":
        vl = fn.findPlug("vlist", False)
        for gi, g in used:
            offs = [0.0] * (3 * (g["n"] if g else 0))
            e = vl.elementByLogicalIndex(gi).child(0)
            for k in e.getExistingArrayAttributeIndices():
                v = e.elementByLogicalIndex(k)
                if 3 * k + 2 < len(offs):
                    offs[3 * k:3 * k + 3] = [v.child(0).asDouble(), v.child(1).asDouble(), v.child(2).asDouble()]
            d["data"]["off%d" % gi] = blob.add(offs, "f8")


def _membership(dnode, gi, nverts):
    """Indices of vertices in the deformer set for geometry gi; None = all."""
    try:
        gf = oma.MFnGeometryFilter(_mobj(dnode))
        comp = gf.getComponentAtIndex(gi)
        if comp.isNull():
            return None
        if comp.hasFn(om.MFn.kSingleIndexedComponent):
            fc = om.MFnSingleIndexedComponent(comp)
            if fc.isComplete:
                return None
            ids = sorted(i for i in fc.getElements() if i < nverts)
            return None if len(ids) == nverts else ids
        if comp.hasFn(om.MFn.kTripleIndexedComponent):
            # lattice points (s, t, u) -> flat index (u * T + t) * S + s, the order lattice_geo() writes
            shape = om.MFnDependencyNode(gf.inputShapeAtIndex(gi)).name()
            S = cmds.getAttr(shape + ".sDivisions"); T = cmds.getAttr(shape + ".tDivisions")
            fc = om.MFnTripleIndexedComponent(comp)
            if fc.isComplete:
                return None
            ids = sorted({(u * T + t) * S + s_ for s_, t, u in fc.getElements()})
            ids = [i for i in ids if i < nverts]
            return None if len(ids) == nverts else ids
        if comp.hasFn(om.MFn.kDoubleIndexedComponent):
            return None
    except Exception as e:
        print("membership failed", dnode, gi, e)
        return None
    return None


def _exp_cfme(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    inp = fn.findPlug("inputMesh", False)
    src = inp.sourceWithConversion()
    if not src.isNull and node_name(src) in E:
        conns.append([node_name(src), plug_key(src)[0], -1, n, "inputMesh", -1])
    else:
        d["values"]["inputMesh"] = {"geo": plug_geo(inp, blob, False)}
    mesh = om.MFnMesh(inp.asMObject())
    pts = mesh.getPoints(om.MSpace.kObject)
    dst = [x for x in fn.findPlug("outputCurve", False).destinationsWithConversions()]
    curve = om.MFnNurbsCurve(dst[0].node()) if dst else om.MFnNurbsCurve(fn.findPlug("outputCurve", False).asMObject())
    cvs = curve.cvPositions(om.MSpace.kObject)
    idx = []
    for c in cvs:
        best, bd = 0, 1e30
        for i, p in enumerate(pts):
            dd = (p.x - c.x) ** 2 + (p.y - c.y) ** 2 + (p.z - c.z) ** 2
            if dd < bd:
                best, bd = i, dd
        if bd > 1e-6:
            warnings.append("curveFromMeshEdge %s: CV not on a vertex (%.4f)" % (n, bd))
        idx.append(best)
    d["data"]["vertexIds"] = idx
    d["data"]["curve"] = {"kind": "curve", "n": len(cvs), "degree": curve.degree, "form": curve.form, "knots": list(curve.knots())}


def _exp_curvenode(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    """pointOnCurveInfo / motionPath / curveInfo / follicle-like readers of geometry."""
    for i in range(fn.attributeCount()):
        a = fn.attribute(i)
        pl = om.MPlug(obj, a)
        if pl.isChild or pl.isElement:
            continue
        an = om.MFnAttribute(a).name
        if an in HEAVY_ATTRS or an == "message":
            continue
        export_plug(pl, d["values"])
    for s, p in inc:
        pk = plug_key(p)[0]
        if pk in ("inputCurve", "geometryPath", "inputSurface"):
            sn = node_name(s)
            if sn in E:
                conns.append([sn, plug_key(s)[0], -1, n, pk, -1])
            else:
                d["values"][pk] = {"geo": plug_geo(s, blob, False)}
            continue
        _connect_or_bake(n, d, s, p, E, conns, blob)


def _export_ik(n, d, nodes, E, conns, blob, warnings):
    solver = cmds.ikHandle(n, q=True, solver=True) or "ikRPsolver"
    joints = [_short(cmds.ls(j, long=True)[0]) for j in (cmds.ikHandle(n, q=True, jointList=True) or [])]
    eff = cmds.ikHandle(n, q=True, endEffector=True)
    end = None
    if eff:
        src = cmds.listConnections(eff + ".translateX", source=True, destination=False) or []
        if src:
            end = _short(cmds.ls(src[0], long=True)[0])
    if not joints or end is None:
        warnings.append("ik %s: could not resolve chain" % n)
        return
    chain = joints + [end]
    sname = n + "__ik"
    s = {"name": sname, "type": "ikSpline" if solver == "ikSplineSolver" else "ikSolver", "values": {}, "data": {}}
    s["data"]["chainNames"] = chain
    s["data"]["solver"] = solver
    s["data"]["restRotate"] = [[math.radians(a) for a in cmds.getAttr(j + ".rotate")[0]] for j in chain]
    for j in chain:
        if j not in E:
            warnings.append("ik %s: joint %s static (skipped)" % (n, j))
            return
    for a in ("twist", "ikBlend", "roll", "offset", "dTwistControlEnable", "dWorldUpType", "dForwardAxis", "dWorldUpAxis",
              "dTwistStart", "dTwistEnd", "rootOnCurve", "twistType", "dTwistValueType", "dTwistRampMult"):
        if cmds.attributeQuery(a, node=n, exists=True):
            v = cmds.getAttr(n + "." + a)
            s["values"][a] = math.radians(v) if a in ("twist", "roll", "dTwistStart", "dTwistEnd") else float(v)
            conns.append([n, a, -1, sname, a, -1])
    for a in ("poleVector", "dWorldUpVector", "dWorldUpVectorEnd"):
        if cmds.attributeQuery(a, node=n, exists=True):
            s["values"][a] = list(cmds.getAttr(n + "." + a)[0])
            conns.append([n, a, -1, sname, a, -1])
    for a in ("dWorldUpMatrix", "dWorldUpMatrixEnd"):
        if cmds.attributeQuery(a, node=n, exists=True):
            p = mplug(n + "." + a)
            src = p.sourceWithConversion() if p.isDestination else om.MPlug()
            if not src.isNull and node_name(src) in E:
                conns.append([node_name(src), plug_key(src)[0], -1, sname, a, -1])
            s["values"][a] = _matrix_list(om.MFnMatrixData(p.asMObject()).matrix())
    if solver == "ikSplineSolver":
        # twist ramp (dTwistValueType = Ramp): entries (position, value in degrees), values may be driven
        rsrc = cmds.listConnections(n + ".dTwistRamp", s=True, d=False) or []
        if rsrc and cmds.objectType(rsrc[0]) == "ramp":
            r = rsrc[0]
            ramp = []
            for k in cmds.getAttr(r + ".colorEntryList", multiIndices=True) or []:
                base = "%s.colorEntryList[%d]" % (r, k)
                key = "rampV%d" % k
                s["values"][key] = float(cmds.getAttr(base + ".colorR"))
                src = None
                for pl in (base + ".colorR", base + ".color"):
                    c_ = cmds.listConnections(pl, s=True, d=False, p=True) or []
                    if c_:
                        src = mplug(pl).sourceWithConversion()
                        break
                if src is not None and node_name(src) in E:
                    sk, sc = plug_key(src)
                    conns.append([node_name(src), sk, sc, sname, key, -1])
                ramp.append([float(cmds.getAttr(base + ".position")), key])
            s["data"]["twistRamp"] = sorted(ramp)
            s["data"]["rampInterp"] = int(cmds.getAttr(r + ".interpolation"))
        cp = mplug(n + ".inCurve")
        src = cp.sourceWithConversion()
        if not src.isNull and node_name(src) in E:
            conns.append([node_name(src), plug_key(src)[0], -1, sname, "inCurve", -1])
        else:
            s["values"]["inCurve"] = {"geo": plug_geo(cp, blob, False)}
        s["data"]["restWorld"] = [_matrix_list(om.MFnDagNode(_mobj(j)).getPath().inclusiveMatrix()) for j in chain]
    conns.append([n, "worldMatrix", -1, sname, "handleWorld", -1])
    hp = d.get("parent")
    if hp:
        conns.append([hp, "worldMatrix", -1, sname, "handleParentWorld", -1])
    else:
        s["values"]["handleParentWorld"] = d["values"].get("parentWorld", _matrix_list(om.MMatrix()))
    sp = nodes.get(chain[0], {}).get("parent")
    if sp:
        conns.append([sp, "worldMatrix", -1, sname, "rootParentWorld", -1])
    else:
        p = cmds.listRelatives(chain[0], parent=True, fullPath=True)
        s["values"]["rootParentWorld"] = _matrix_list(om.MFnDagNode(_mobj(p[0])).getPath().inclusiveMatrix()) if p else _matrix_list(om.MMatrix())
    for i, j in enumerate(chain):
        conns.append([j, "translate", -1, sname, "jt%d" % i, -1])
        conns.append([j, "scale", -1, sname, "js%d" % i, -1])
    for i, j in enumerate(chain[:-1]):
        conns.append([sname, "outRotate%d" % i, -1, j, "rotate", -1])
    nodes[sname] = s
    # appended at the end of export order by caller via nodes dict
    _EXTRA.append(sname)


_EXTRA = []

POSE_STEP = 10.0          # degrees between samples of a poseInterpolator's table (each rotate axis, -180..180)


def _exp_poseinterp(n, d, fn, obj, inc, nodes, E, conns, blob, warnings):
    """Maya poseInterpolator (Shape Editor pose space): its RBF solve is Autodesk's own, so its outputs are sampled
    here over the driver joint's rotate (a table every POSE_STEP degrees on each axis) and toolanim interpolates it.
    The driver is the joint whose matrix feeds driver[0]; translation-enabled interpolators are approximated by
    their rotation."""
    drv = None
    for s_, p_ in inc:
        if plug_key(p_)[0].startswith("driver[0].driverMatrix"):
            drv = node_name(s_)
    outs = cmds.getAttr(n + ".output", multiIndices=True) or []
    if not drv or not outs or drv not in E:
        warnings.append("poseInterpolator %s: no driver joint, outputs left at their values" % n)
        export_values_generic(n, d, fn)
        return
    try:
        if cmds.getAttr(n + ".enableTranslation"):
            warnings.append("poseInterpolator %s: translation poses approximated by rotation only" % n)
    except Exception:
        pass
    src_plug = cmds.listConnections(n + ".driver[0].driverMatrix", s=True, d=False, p=True) or []
    tmp = cmds.createNode("joint", name="toolanim_pi_tmp#")
    try:
        for a in ("jointOrient", "rotateAxis", "translate", "scale"):
            try:
                cmds.setAttr(tmp + "." + a, *cmds.getAttr(drv + "." + a)[0])
            except Exception:
                pass
        cmds.setAttr(tmp + ".rotateOrder", cmds.getAttr(drv + ".rotateOrder"))
        cmds.connectAttr(tmp + ".matrix", n + ".driver[0].driverMatrix", force=True)
        sel = om.MSelectionList(); sel.add(tmp); sel.add(n)
        jfn = om.MFnDependencyNode(sel.getDependNode(0)); pfn = om.MFnDependencyNode(sel.getDependNode(1))
        rp = [jfn.findPlug("rotate" + a, False) for a in "XYZ"]
        op = pfn.findPlug("output", False)
        oplugs = [op.elementByLogicalIndex(i) for i in outs]
        k = int(round(360.0 / POSE_STEP)) + 1
        angs = [math.radians(-180.0 + POSE_STEP * i) for i in range(k)]
        vals = []
        for ax in angs:
            rp[0].setDouble(ax)
            for ay in angs:
                rp[1].setDouble(ay)
                for az in angs:
                    rp[2].setDouble(az)
                    vals += [o.asDouble() for o in oplugs]
    finally:
        if src_plug:
            cmds.connectAttr(src_plug[0], n + ".driver[0].driverMatrix", force=True)
        cmds.delete(tmp)
    d["data"]["poseTable"] = {"driver": drv, "outputs": [int(i) for i in outs], "start": -180.0, "step": POSE_STEP,
                              "n": k, "values": blob.add(vals, "f4", [k, k, k, len(outs)])}
    for i in outs:
        d["values"]["output[%d]" % i] = cmds.getAttr(n + ".output[%d]" % i)


def export_values_generic(n, d, fn):
    for a in cmds.listAttr(n, scalar=True, multi=True) or []:
        try:
            v = cmds.getAttr(n + "." + a)
            if isinstance(v, (int, float, bool)):
                d["values"][a] = float(v)
        except Exception:
            pass


SPECIAL = {
    "poseInterpolator": _exp_poseinterp,
    "skinCluster": _exp_skin,
    "blendShape": _exp_blendshape,
    "cluster": _exp_weightgeo,
    "softMod": _exp_weightgeo,
    "ffd": _exp_weightgeo,
    "wire": _exp_weightgeo,
    "shrinkWrap": _exp_weightgeo,
    "wrap": _exp_weightgeo,
    "nonLinear": _exp_weightgeo,
    "tweak": _exp_weightgeo,
    "textureDeformer": _exp_weightgeo,
    "deltaMush": _exp_weightgeo,
    "tension": _exp_weightgeo,
    "transformGeometry": _exp_weightgeo,
    "curveFromMeshEdge": _exp_cfme,
    "pointOnCurveInfo": _exp_curvenode,
    "motionPath": _exp_curvenode,
    "curveInfo": _exp_curvenode,
}
