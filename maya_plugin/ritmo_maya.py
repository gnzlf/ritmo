"""toolanim <-> Maya bridge.

Install: copy this file to your Maya scripts folder (or add maya_plugin to PYTHONPATH),
then in Maya's Script Editor (Python):

    import ritmo_maya
    ritmo_maya.export_selected_rig("C:/rigs/hero.rrig.json")   # select the rig top group first
    ritmo_maya.import_animation("C:/shots/sh010.ranim.json")    # bring animation back to Maya
    ritmo_maya.show_ui()                                         # small window with buttons

The exporter converts the Maya rig into a toolanim graph: DAG transforms/joints, math and
matrix utility nodes, constraints, IK handles, driven keys, nurbs-curve control shapes
and skinned meshes (skinCluster). All values are written in Maya *internal* units
(radians / cm) so the toolanim evaluation matches Maya's DG.
"""
import json
import math
import os
import struct

import maya.cmds as cmds
import maya.api.OpenMaya as om
import maya.api.OpenMayaAnim as oma

FORMAT_VERSION = 1

DAG_TYPES = {"transform", "joint", "ikHandle", "ikEffector"}
CONSTRAINTS = {"parentConstraint", "pointConstraint", "orientConstraint", "scaleConstraint",
               "aimConstraint", "poleVectorConstraint"}
SUPPORTED_DG = {
    "multiplyDivide", "plusMinusAverage", "reverse", "condition", "blendColors", "blendTwoAttr",
    "clamp", "setRange", "remapValue", "unitConversion", "addDoubleLinear", "multDoubleLinear",
    "distanceBetween", "vectorProduct", "choice", "pairBlend", "multMatrix", "wtAddMatrix",
    "inverseMatrix", "decomposeMatrix", "composeMatrix", "pickMatrix", "blendMatrix",
    "quatToEuler", "eulerToQuat", "animCurveUA", "animCurveUL", "animCurveUU", "animCurveUT",
}
SKIP_TYPES = {"time", "shadingEngine", "objectSet", "groupId", "groupParts", "tweak", "dagPose",
              "hyperLayout", "nodeGraphEditorInfo", "character", "displayLayer", "renderLayer",
              "skinCluster", "mesh", "nurbsCurve", "lambert", "blinn", "phong", "file",
              "place2dTexture", "materialInfo", "ikRPsolver", "ikSCsolver", "ikSystem",
              "locator", "camera", "defaultRenderUtilityList", "network", "script"}
TRANSFORM_ATTRS = ["translate", "rotate", "scale", "rotateOrder", "rotateAxis", "shear",
                   "rotatePivot", "rotatePivotTranslate", "scalePivot", "scalePivotTranslate",
                   "inheritsTransform", "offsetParentMatrix", "visibility"]
JOINT_ATTRS = ["jointOrient", "segmentScaleCompensate", "inverseScale"]
SKIP_ATTRS = {"message", "caching", "frozen", "nodeState", "isHistoricallyInteresting",
              "binMembership", "isCollapsed", "blackBox", "borderConnections", "publishedNodeInfo",
              "rmbCommand", "templateName", "templatePath", "viewName", "iconName", "viewMode",
              "templateVersion", "uiTreatment", "customTreatment", "creator", "creationDate",
              "containerType", "hyperLayout", "isHierarchicalConnection", "ghostDriver"}
MAX_INFLUENCES = 4


# ----------------------------------------------------------------------------- helpers

def _mobj(name):
    sl = om.MSelectionList()
    sl.add(name)
    return sl.getDependNode(0)


def _short(name):
    """Unique short name (Maya's ls -shortNames gives unique partial paths)."""
    s = cmds.ls(name)
    return s[0] if s else name


def _matrix_list(m):
    return [m[i] for i in range(16)]


def _simple_numeric(attr_obj):
    t = attr_obj.apiType()
    return t in (om.MFn.kNumericAttribute, om.MFn.kUnitAttribute, om.MFn.kDoubleAngleAttribute,
                 om.MFn.kDoubleLinearAttribute, om.MFn.kFloatAngleAttribute, om.MFn.kFloatLinearAttribute,
                 om.MFn.kEnumAttribute, om.MFn.kTimeAttribute)


def _is_vector_compound(plug):
    if not plug.isCompound:
        return False
    n = plug.numChildren()
    if n < 2 or n > 4:
        return False
    for i in range(n):
        c = plug.child(i)
        if c.isArray or c.isCompound or not _simple_numeric(c.attribute()):
            return False
    return True


def _plug_name(plug):
    return plug.partialName(includeNodeName=False, includeNonMandatoryIndices=True,
                            includeInstancedIndices=True, useAlias=False,
                            useFullAttributePath=True, useLongNames=True)


def plug_key(plug):
    """(key, comp) using toolanim's convention: vector compounds are one key."""
    if plug.isChild:
        parent = plug.parent()
        if _is_vector_compound(parent):
            for i in range(parent.numChildren()):
                if parent.child(i).attribute() == plug.attribute():
                    return _plug_name(parent), i
    return _plug_name(plug), -1


def _simple_value(plug):
    attr = plug.attribute()
    t = attr.apiType()
    if t == om.MFn.kNumericAttribute:
        nt = om.MFnNumericAttribute(attr).numericType()
        if nt == om.MFnNumericData.kBoolean:
            return 1.0 if plug.asBool() else 0.0
        if nt in (om.MFnNumericData.kInt, om.MFnNumericData.kShort, om.MFnNumericData.kLong,
                  om.MFnNumericData.kByte, om.MFnNumericData.kChar):
            return float(plug.asInt())
        return plug.asDouble()
    if t in (om.MFn.kUnitAttribute, om.MFn.kDoubleAngleAttribute, om.MFn.kDoubleLinearAttribute,
             om.MFn.kFloatAngleAttribute, om.MFn.kFloatLinearAttribute):
        return plug.asDouble()
    if t == om.MFn.kTimeAttribute:
        return plug.asMTime().asUnits(om.MTime.uiUnit())
    if t == om.MFn.kEnumAttribute:
        return float(plug.asInt())
    if t in (om.MFn.kMatrixAttribute, om.MFn.kFloatMatrixAttribute):
        try:
            return _matrix_list(om.MFnMatrixData(plug.asMObject()).matrix())
        except Exception:
            return None
    if t == om.MFn.kTypedAttribute:
        try:
            ta = om.MFnTypedAttribute(attr)
            if ta.attrType() == om.MFnData.kMatrix:
                return _matrix_list(om.MFnMatrixData(plug.asMObject()).matrix())
        except Exception:
            return None
    return None


def export_plug(plug, out, depth=0):
    if depth > 6:
        return
    try:
        if plug.isArray:
            for idx in plug.getExistingArrayAttributeIndices()[:256]:
                export_plug(plug.elementByLogicalIndex(idx), out, depth + 1)
            return
        if plug.isCompound:
            if _is_vector_compound(plug):
                out[_plug_name(plug)] = [_simple_value(plug.child(i)) or 0.0 for i in range(plug.numChildren())]
            else:
                for i in range(plug.numChildren()):
                    export_plug(plug.child(i), out, depth + 1)
            return
        v = _simple_value(plug)
        if v is not None:
            out[_plug_name(plug)] = v
    except Exception:
        pass


def node_values(name, attrs=None):
    obj = _mobj(name)
    fn = om.MFnDependencyNode(obj)
    out = {}
    if attrs is None:
        for i in range(fn.attributeCount()):
            a = fn.attribute(i)
            p = om.MPlug(obj, a)
            if p.isChild or p.isElement:
                continue
            an = om.MFnAttribute(a).name
            if an in SKIP_ATTRS:
                continue
            export_plug(p, out)
    else:
        for an in attrs:
            if fn.hasAttribute(an):
                export_plug(fn.findPlug(an, False), out)
    return out


def incoming(name):
    """List of (srcPlug, dstPlug) MPlug pairs feeding this node."""
    fn = om.MFnDependencyNode(_mobj(name))
    res = []
    try:
        plugs = fn.getConnections()
    except Exception:
        return res
    for p in plugs:
        if p.isDestination:
            src = p.sourceWithConversion()
            if not src.isNull:
                res.append((src, p))
    return res


def _node_name(mplug):
    n = mplug.node()
    if n.hasFn(om.MFn.kDagNode):
        return _short(om.MFnDagNode(n).fullPathName())
    return om.MFnDependencyNode(n).name()


def _ntype(name):
    return cmds.nodeType(name)


# ----------------------------------------------------------------------------- curves

def _curve_shape_points(shape):
    fn = om.MFnNurbsCurve(_mobj(shape))
    pts = []
    if fn.degree == 1:
        cvs = fn.cvPositions(om.MSpace.kObject)
        pts = [[p.x, p.y, p.z] for p in cvs]
        if fn.form != om.MFnNurbsCurve.kOpen and pts:
            pts.append(pts[0])
    else:
        a, b = fn.knotDomain
        n = max(8, fn.numSpans * 8)
        for i in range(n + 1):
            p = fn.getPointAtParam(a + (b - a) * i / float(n), om.MSpace.kObject)
            pts.append([p.x, p.y, p.z])
    return pts


# Maya's default index colours (Drawing Overrides > Color). mayapy has no colour palette loaded, so
# cmds.colorIndex returns nothing in batch: use the stock palette.
MAYA_INDEX_COLORS = [
    None, (0.0, 0.0, 0.0), (0.25, 0.25, 0.25), (0.6, 0.6, 0.6), (0.608, 0.0, 0.157), (0.0, 0.016, 0.376),
    (0.0, 0.0, 1.0), (0.0, 0.275, 0.098), (0.149, 0.0, 0.263), (0.784, 0.0, 0.784), (0.541, 0.282, 0.2),
    (0.247, 0.137, 0.122), (0.6, 0.149, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.255, 0.6), (1.0, 1.0, 1.0),
    (1.0, 1.0, 0.0), (0.388, 0.863, 1.0), (0.263, 1.0, 0.639), (1.0, 0.69, 0.69), (0.894, 0.675, 0.475),
    (1.0, 1.0, 0.388), (0.0, 0.6, 0.329), (0.631, 0.416, 0.188), (0.62, 0.631, 0.188), (0.408, 0.631, 0.188),
    (0.188, 0.631, 0.365), (0.188, 0.631, 0.631), (0.188, 0.404, 0.631), (0.435, 0.188, 0.631), (0.631, 0.188, 0.416)]


def _index_color(idx):
    try:
        c = cmds.colorIndex(idx, q=True)
        if c:
            return list(c)
    except Exception:
        pass
    return list(MAYA_INDEX_COLORS[idx]) if 0 < idx < len(MAYA_INDEX_COLORS) else None


def _color_of(node):
    """Wireframe colour Maya draws a shape with: its drawing override, else the closest ancestor's
    (overrides are inherited down the DAG), else its display layer's colour."""
    chain = [node]
    p = node
    while True:
        pp = cmds.listRelatives(p, parent=True, fullPath=True)
        if not pp:
            break
        p = pp[0]
        chain.append(p)
    for n in chain:
        try:
            if not cmds.getAttr(n + ".overrideEnabled"):
                continue
            if cmds.attributeQuery("overrideRGBColors", node=n, exists=True) and cmds.getAttr(n + ".overrideRGBColors"):
                return list(cmds.getAttr(n + ".overrideColorRGB")[0])
            idx = cmds.getAttr(n + ".overrideColor")
            if idx > 0:
                return _index_color(idx)
        except Exception:
            pass
    for n in chain[:2]:
        try:
            for lay in cmds.listConnections(n + ".drawOverride", type="displayLayer") or []:
                if cmds.getAttr(lay + ".overrideRGBColors"):
                    return list(cmds.getAttr(lay + ".overrideColorRGB")[0])
                idx = cmds.getAttr(lay + ".color")
                if idx > 0:
                    return _index_color(idx)
        except Exception:
            pass
    return None


# ----------------------------------------------------------------------------- anim curves

TANGENT_MAP = {
    oma.MFnAnimCurve.kTangentGlobal: "auto", oma.MFnAnimCurve.kTangentFixed: "fixed",
    oma.MFnAnimCurve.kTangentLinear: "linear", oma.MFnAnimCurve.kTangentFlat: "flat",
    oma.MFnAnimCurve.kTangentSmooth: "spline", oma.MFnAnimCurve.kTangentStep: "step",
    oma.MFnAnimCurve.kTangentClamped: "clamped", oma.MFnAnimCurve.kTangentPlateau: "auto",
    oma.MFnAnimCurve.kTangentAuto: "auto",
}


def anim_curve_dict(curve_name, time_based):
    fn = oma.MFnAnimCurve(_mobj(curve_name))
    keys = []
    for i in range(fn.numKeys):
        if time_based:
            x = fn.input(i).asUnits(om.MTime.uiUnit())
        else:
            x = float(fn.input(i))
        v = fn.value(i)
        ix, iy = fn.getTangentXY(i, True)
        ox, oy = fn.getTangentXY(i, False)
        # Tangent XY are in seconds for time curves; convert slope to per-frame
        scale = 1.0
        if time_based:
            scale = om.MTime(1.0, om.MTime.kSeconds).asUnits(om.MTime.uiUnit())
        islope = (iy / ix / scale) if abs(ix) > 1e-12 else 0.0
        oslope = (oy / ox / scale) if abs(ox) > 1e-12 else 0.0
        it = TANGENT_MAP.get(fn.inTangentType(i), "auto")
        ot = TANGENT_MAP.get(fn.outTangentType(i), "auto")
        # keep Maya's exact slopes: mark as fixed unless step
        keys.append([x, v, "fixed" if it != "step" else "step", "fixed" if ot != "step" else "step", islope, oslope,
                     abs(ix) + abs(iy) < 1e-12, abs(ox) + abs(oy) < 1e-12])
    # zero-length tangents: Maya's bezier collapses onto the key, the segment becomes a straight line
    for i, k in enumerate(keys):
        zin, zout = k.pop(), k.pop()
        zin, zout = zout, zin
        if zin and i > 0:
            p_ = keys[i - 1]
            k[4] = (k[1] - p_[1]) / (k[0] - p_[0]) if k[0] != p_[0] else 0.0
        if zout and i + 1 < len(keys):
            n_ = keys[i + 1]
            k[5] = (n_[1] - k[1]) / (n_[0] - k[0]) if n_[0] != k[0] else 0.0
    inf = {0: "constant", 1: "linear", 3: "cycle", 4: "cycleRelative", 5: "oscillate"}
    return {"keys": keys, "pre": inf.get(fn.preInfinityType, "constant"), "post": inf.get(fn.postInfinityType, "constant")}


# ----------------------------------------------------------------------------- export

class _Geo:
    def __init__(self):
        self.blob = bytearray()
        self.index = {}

    def add(self, key, values, fmt, shape):
        off = len(self.blob)
        self.blob += struct.pack("<%d%s" % (len(values), fmt), *values)
        self.index[key] = {"offset": off, "dtype": {"f": "float32", "I": "uint32"}[fmt], "shape": shape}


def _gather(roots):
    dag = []
    for r in roots:
        dag.append(_short(r))
        for d in cmds.listRelatives(r, allDescendents=True, fullPath=True) or []:
            dag.append(_short(d))
    dag_set = set()
    ordered = []
    for d in dag:
        if d in dag_set:
            continue
        dag_set.add(d)
        ordered.append(d)
    return ordered


def export_rig(roots, path, name=None, log=print):
    roots = [r for r in roots if cmds.objExists(r)]
    if not roots:
        raise RuntimeError("Nothing to export: select the rig top node(s)")
    name = name or roots[0].split("|")[-1].split(":")[-1]
    warnings = []
    all_dag = _gather(roots)

    nodes = {}       # name -> dict
    order = []
    meshes = []
    curve_shapes = {}
    mesh_shapes = []

    def add_node(n, typ):
        if n in nodes:
            return nodes[n]
        d = {"name": n, "type": typ, "values": {}, "extra": {}}
        nodes[n] = d
        order.append(n)
        return d

    queue = []
    for d in all_dag:
        t = _ntype(d)
        if t == "nurbsCurve":
            if not cmds.getAttr(d + ".intermediateObject"):
                par = _short(cmds.listRelatives(d, parent=True, fullPath=True)[0])
                curve_shapes.setdefault(par, []).append(d)
            continue
        if t == "mesh":
            if not cmds.getAttr(d + ".intermediateObject"):
                mesh_shapes.append(d)
            continue
        if t in DAG_TYPES or t in CONSTRAINTS:
            add_node(d, "transform" if t == "ikEffector" else t)
            queue.append(d)
        elif cmds.objectType(d, isAType="transform"):
            add_node(d, "transform")
            queue.append(d)

    # skin clusters -> make sure influences are part of the graph
    skin_of = {}
    for ms in mesh_shapes:
        hist = cmds.listHistory(ms, pruneDagObjects=True) or []
        sk = cmds.ls(hist, type="skinCluster")
        if sk:
            skin_of[ms] = sk[0]
            for inf in cmds.skinCluster(sk[0], q=True, influence=True) or []:
                inf = _short(cmds.ls(inf, long=True)[0])
                if inf not in nodes:
                    add_node(inf, "joint" if _ntype(inf) == "joint" else "transform")
                    queue.append(inf)
        other = [h for h in hist if _ntype(h) in ("blendShape", "cluster", "deltaMush", "wire", "lattice", "ffd", "nonLinear", "wrap", "proximityWrap")]
        if other:
            warnings.append("%s: deformers not supported yet (ignored): %s" % (ms, other))

    # upstream DG walk
    time_anim = {}   # (node, plugkey, comp) -> curve name
    visited = set()
    while queue:
        n = queue.pop()
        if n in visited:
            continue
        visited.add(n)
        for src, dst in incoming(n):
            sn = _node_name(src)
            st = _ntype(sn)
            if st in SKIP_TYPES:
                continue
            if st.startswith("animCurveT"):
                time_anim[(n,) + plug_key(dst)] = sn
                continue
            if sn not in nodes:
                if st in DAG_TYPES or cmds.objectType(sn, isAType="transform"):
                    # external DAG dependency: bring it with its ancestors
                    chain = [sn]
                    p = cmds.listRelatives(sn, parent=True, fullPath=True)
                    while p:
                        chain.append(_short(p[0]))
                        p = cmds.listRelatives(p[0], parent=True, fullPath=True)
                    for c in chain:
                        if c not in nodes:
                            ct = _ntype(c)
                            add_node(c, ct if ct in DAG_TYPES or ct in CONSTRAINTS else "transform")
                            queue.append(c)
                else:
                    add_node(sn, st)
                    if st not in SUPPORTED_DG and st not in CONSTRAINTS:
                        warnings.append("unsupported node %s (%s): output baked" % (sn, st))
                    queue.append(sn)

    # parents
    for n, d in nodes.items():
        if d["type"] in ("transform", "joint", "ikHandle"):
            p = cmds.listRelatives(n, parent=True, fullPath=True)
            if p:
                ps = _short(p[0])
                if ps in nodes and nodes[ps]["type"] in ("transform", "joint", "ikHandle"):
                    d["parent"] = ps

    connections = []
    extra_nodes = []

    # values + connections
    for n in list(order):
        d = nodes[n]
        t = d["type"]
        if t in ("transform", "joint", "ikHandle"):
            attrs = TRANSFORM_ATTRS + (JOINT_ATTRS if t == "joint" else [])
            if t == "ikHandle":
                attrs = attrs + ["poleVector", "twist", "ikBlend"]
            d["values"] = node_values(n, attrs)
        elif t.startswith("animCurveU"):
            d["extra"]["curve"] = anim_curve_dict(n, False)
            d["values"] = node_values(n, ["input"])
        else:
            d["values"] = node_values(n)
        if t not in SUPPORTED_DG and t not in CONSTRAINTS and t not in ("transform", "joint", "ikHandle"):
            # bake every output
            d["extra"]["staticOut"] = dict(d["values"])

        for src, dst in incoming(n):
            sn = _node_name(src)
            if sn not in nodes:
                continue
            sk, sc = plug_key(src)
            dk, dc = plug_key(dst)
            if t in CONSTRAINTS and dk.startswith("target["):
                if not dk.endswith("targetWeight"):
                    continue
            connections.append([sn, sk, sc, n, dk, dc])

        if t in CONSTRAINTS:
            _export_constraint(n, d, nodes, connections, warnings)

    for n in list(order):
        if nodes[n]["type"] == "ikHandle":
            _export_ik(n, nodes, order, connections, warnings)

    # controls, channels, shapes
    for n in order:
        d = nodes[n]
        if d["type"] not in ("transform", "joint", "ikHandle"):
            continue
        shapes = []
        col = None
        for cs in curve_shapes.get(n, []):
            try:
                shapes.append({"type": "curve", "points": _curve_shape_points(cs), "color": _color_of(cs)})
            except Exception as e:
                warnings.append("curve %s: %s" % (cs, e))
        d["shapes"] = shapes
        attrs = {}
        keyable = cmds.listAttr(n, keyable=True, unlocked=True, scalar=True) or []
        for an in keyable:
            try:
                p = om.MFnDependencyNode(_mobj(n)).findPlug(an, False)
            except Exception:
                continue
            key, comp = plug_key(p)
            meta = {"plug": key, "comp": comp, "nice": cmds.attributeQuery(an, node=n, niceName=True)}
            at = cmds.getAttr(n + "." + an, type=True)
            meta["type"] = {"doubleAngle": "angle", "doubleLinear": "distance", "bool": "bool", "enum": "enum"}.get(at, "double")
            if meta["type"] == "enum":
                meta["enum"] = (cmds.attributeQuery(an, node=n, listEnum=True) or [""])[0].split(":")
            if cmds.attributeQuery(an, node=n, minExists=True):
                meta["min"] = cmds.attributeQuery(an, node=n, minimum=True)[0]
            if cmds.attributeQuery(an, node=n, maxExists=True):
                meta["max"] = cmds.attributeQuery(an, node=n, maximum=True)[0]
            if meta["type"] == "angle":
                for k in ("min", "max"):
                    if k in meta:
                        meta[k] = math.radians(meta[k])
            src = p.source() if p.isDestination else om.MPlug()
            if not src.isNull and not _ntype(_node_name(src)).startswith("animCurveT"):
                meta["driven"] = True
            attrs[an] = meta
        d["attrs"] = attrs
        free = [a for a, m in attrs.items() if not m.get("driven")]
        d["isControl"] = bool(shapes) and bool(free)

    # animation already present on controls
    animation = {}
    for (n, key, comp), cv in time_anim.items():
        d = nodes.get(n)
        if not d:
            continue
        for an, meta in d.get("attrs", {}).items():
            if meta["plug"] == key and meta.get("comp", -1) == comp:
                animation["%s.%s" % (n, an)] = anim_curve_dict(cv, True)

    # meshes
    geo = _Geo()
    for i, ms in enumerate(mesh_shapes):
        try:
            meshes.append(_export_mesh(ms, i, skin_of.get(ms), geo, nodes, warnings))
        except Exception as e:
            warnings.append("mesh %s failed: %s" % (ms, e))

    base = path[:-10] if path.endswith(".rrig.json") else os.path.splitext(path)[0]
    geo_name = os.path.basename(base) + ".rgeo"
    with open(base + ".rgeo", "wb") as f:
        f.write(bytes(geo.blob))

    data = {
        "format": "ritmo-rig", "version": FORMAT_VERSION, "name": name,
        "source": cmds.file(q=True, sceneName=True), "units": cmds.currentUnit(q=True, linear=True),
        "fps": {"film": 24, "pal": 25, "ntsc": 30, "game": 15, "show": 48, "palf": 50, "ntscf": 60}.get(cmds.currentUnit(q=True, time=True), 24),
        "nodes": [nodes[n] for n in order] + extra_nodes,
        "connections": connections,
        "meshes": [m for m in meshes if m],
        "geometry": geo_name, "geometryIndex": geo.index,
        "animation": animation,
        "warnings": warnings,
    }
    with open(path, "w") as f:
        json.dump(data, f)
    log("toolanim: exported %d nodes, %d connections, %d meshes -> %s" % (len(order), len(connections), len(data["meshes"]), path))
    for w in warnings:
        log("  warning: " + w)
    return data


def _target_object(cnode, idx):
    p = om.MFnDependencyNode(_mobj(cnode)).findPlug("target", False).elementByLogicalIndex(idx)
    for i in range(p.numChildren()):
        c = p.child(i)
        if c.isDestination:
            nm = om.MFnAttribute(c.attribute()).name
            if nm in ("targetParentMatrix", "targetTranslate", "targetRotate", "targetScale"):
                return _node_name(c.source())
    return None


def _export_constraint(n, d, nodes, connections, warnings):
    fn = om.MFnDependencyNode(_mobj(n))
    tplug = fn.findPlug("target", False)
    targets = []
    for idx in tplug.getExistingArrayAttributeIndices():
        obj = _target_object(n, idx)
        if obj is None:
            continue
        if obj not in nodes:
            warnings.append("constraint %s target %s outside rig" % (n, obj))
            continue
        t = {"index": idx, "node": obj}
        v = d["values"]
        pre = "target[%d]." % idx
        if d["type"] == "parentConstraint":
            t["offT"] = v.get(pre + "targetOffsetTranslate", [0, 0, 0])
            t["offR"] = v.get(pre + "targetOffsetRotate", [0, 0, 0])
        if d["type"] == "pointConstraint":
            rp = cmds.getAttr(obj + ".rotatePivot")[0] if cmds.attributeQuery("rotatePivot", node=obj, exists=True) else (0, 0, 0)
            t["pivot"] = list(rp)
        targets.append(t)
        connections.append([obj, "worldMatrix", -1, n, pre + "tw", -1])
    d["extra"]["targets"] = targets
    if d["type"] == "poleVectorConstraint":
        out = fn.findPlug("constraintTranslate", False)
        handle = None
        for i in range(out.numChildren()):
            for dst in out.child(i).destinations():
                if _ntype(_node_name(dst)) == "ikHandle":
                    handle = _node_name(dst)
        for dst in out.destinations():
            if _ntype(_node_name(dst)) == "ikHandle":
                handle = _node_name(dst)
        if handle:
            start = _short(cmds.ls(cmds.ikHandle(handle, q=True, startJoint=True), long=True)[0])
            connections.append([start, "translate", -1, n, "startTranslate", -1])
            par = nodes.get(start, {}).get("parent")
            if par:
                connections.append([par, "worldMatrix", -1, n, "startParentWorld", -1])


def _export_ik(h, nodes, order, connections, warnings):
    joints = [_short(cmds.ls(j, long=True)[0]) for j in (cmds.ikHandle(h, q=True, jointList=True) or [])]
    eff = cmds.ikHandle(h, q=True, endEffector=True)
    end = None
    if eff:
        src = cmds.listConnections(eff + ".translateX", source=True, destination=False) or []
        if src:
            end = _short(cmds.ls(src[0], long=True)[0])
    if not joints or end is None:
        warnings.append("ik %s: could not resolve chain" % h)
        return
    solver = cmds.ikHandle(h, q=True, solver=True) or "ikRPsolver"
    chain = joints + [end]
    if len(chain) > 3:
        warnings.append("ik %s: %d joints, solving first two bones only" % (h, len(chain)))
        chain = [chain[0], chain[-2], chain[-1]]
    if solver == "ikSplineSolver":
        warnings.append("ik %s: spline IK not supported yet" % h)
        return
    for j in chain:
        if j not in nodes:
            warnings.append("ik %s: joint %s not exported" % (h, j))
            return
    sname = h + "__ik"
    rest = [cmds.getAttr(j + ".rotate")[0] for j in chain]
    d = {"name": sname, "type": "ikSolver", "values": {
        "poleVector": list(cmds.getAttr(h + ".poleVector")[0]),
        "twist": math.radians(cmds.getAttr(h + ".twist")),
        "ikBlend": cmds.getAttr(h + ".ikBlend")},
        "extra": {"chainNames": chain, "solver": solver,
                  "restRotate": [[math.radians(a) for a in r] for r in rest]}}
    nodes[sname] = d
    order.append(sname)
    connections.append([h, "worldMatrix", -1, sname, "handleWorld", -1])
    connections.append([h, "poleVector", -1, sname, "poleVector", -1])
    connections.append([h, "twist", -1, sname, "twist", -1])
    connections.append([h, "ikBlend", -1, sname, "ikBlend", -1])
    hp = nodes[h].get("parent")
    if hp:
        connections.append([hp, "worldMatrix", -1, sname, "handleParentWorld", -1])
    sp = nodes[chain[0]].get("parent")
    if sp:
        connections.append([sp, "worldMatrix", -1, sname, "rootParentWorld", -1])
    for i, j in enumerate(chain):
        connections.append([j, "translate", -1, sname, "jt%d" % i, -1])
    for i, j in enumerate(chain[:-1]):
        connections.append([sname, "outRotate%d" % i, -1, j, "rotate", -1])


def _export_mesh(shape, i, skin, geo, nodes, warnings):
    xform = _short(cmds.listRelatives(shape, parent=True, fullPath=True)[0])
    prefix = "m%d" % i
    if skin:
        plug = om.MFnDependencyNode(_mobj(skin)).findPlug("input", False).elementByLogicalIndex(0).child(0)
        data = plug.asMObject()
        fnm = om.MFnMesh(data)
    else:
        fnm = om.MFnMesh(_mobj(shape))
    pts = fnm.getPoints(om.MSpace.kObject)
    flat = []
    for p in pts:
        flat += [p.x, p.y, p.z]
    counts, tri_v = fnm.getTriangles()
    nv = len(pts)
    normals = []
    try:
        nrm = fnm.getVertexNormals(False, om.MSpace.kObject)
        for n in nrm:
            normals += [n.x, n.y, n.z]
    except Exception:
        normals = []
    geo.add(prefix + "_points", flat, "f", [nv, 3])
    geo.add(prefix + "_tris", list(tri_v), "I", [len(tri_v) // 3, 3])
    if len(normals) == nv * 3:
        geo.add(prefix + "_normals", normals, "f", [nv, 3])
    color = [0.62, 0.64, 0.68]
    md = {"name": shape, "transform": xform if xform in nodes else None, "prefix": prefix}
    if skin:
        sfn = oma.MFnSkinCluster(_mobj(skin))
        infs = sfn.influenceObjects()
        inf_names = [_short(p.fullPathName()) for p in infs]
        sel = om.MSelectionList(); sel.add(shape)
        dp = sel.getDagPath(0)
        comp = om.MFnSingleIndexedComponent().create(om.MFn.kMeshVertComponent)
        om.MFnSingleIndexedComponent(comp).setCompleteData(nv)
        weights, ninf = sfn.getWeights(dp, comp)
        widx, wval = [], []
        for v in range(nv):
            row = [(weights[v * ninf + k], k) for k in range(ninf)]
            row.sort(reverse=True)
            row = row[:MAX_INFLUENCES]
            tot = sum(w for w, _ in row) or 1.0
            while len(row) < MAX_INFLUENCES:
                row.append((0.0, 0))
            for w, k in row:
                widx.append(float(k)); wval.append(w / tot)
        geo.add(prefix + "_widx", widx, "f", [nv, MAX_INFLUENCES])
        geo.add(prefix + "_wval", wval, "f", [nv, MAX_INFLUENCES])
        bpm_plug = om.MFnDependencyNode(_mobj(skin)).findPlug("bindPreMatrix", False)
        bind = []
        for k, p in enumerate(infs):
            li = sfn.indexForInfluenceObject(p)
            bind += _matrix_list(om.MFnMatrixData(bpm_plug.elementByLogicalIndex(li).asMObject()).matrix())
        gm = om.MFnMatrixData(om.MFnDependencyNode(_mobj(skin)).findPlug("geomMatrix", False).asMObject()).matrix()
        for nme in inf_names:
            if nme not in nodes:
                warnings.append("influence %s missing from graph" % nme)
        md["skin"] = {"influences": inf_names, "bindPre": bind, "geomMatrix": _matrix_list(gm)}
    md["color"] = color
    return md


def export_selected_rig(path=None):
    sel = cmds.ls(selection=True, long=True)
    if not sel:
        cmds.warning("Select the rig top node")
        return
    if path is None:
        res = cmds.fileDialog2(fileFilter="toolanim Rig (*.rrig.json)", dialogStyle=2, fileMode=0)
        if not res:
            return
        path = res[0]
        if not path.endswith(".rrig.json"):
            path = os.path.splitext(path)[0] + ".rrig.json"
    return export_rig(sel, path)


# ----------------------------------------------------------------------------- animation back to Maya

LAST_IMPORT = {"missing": [], "driven": []}


def _write_keys(fn, cd, sec_per_frame):
    """toolanim keys [frame, value, in, out, in slope, out slope] on an MFnAnimCurve, with the exact slopes."""
    for k in cd["keys"]:
        fn.addKey(om.MTime(k[0], om.MTime.uiUnit()), k[1],
                  oma.MFnAnimCurve.kTangentFixed, oma.MFnAnimCurve.kTangentFixed)
    for i, k in enumerate(cd["keys"]):
        t, v, it, ot, isl, osl = k[:6]
        fn.setTangentsLocked(i, False)
        # exact slopes (value per frame) expressed as x in seconds, y in internal units
        fn.setTangent(i, sec_per_frame, isl, True, oma.MAnimCurveChange(), False)
        fn.setTangent(i, sec_per_frame, osl, False, oma.MAnimCurveChange(), False)
        if it == "step" or ot == "step":
            fn.setOutTangentType(i, oma.MFnAnimCurve.kTangentStep)


def _ref_lock_editable():
    """Maya's File References preference "Allow locking and unlocking edits on referenced attributes"."""
    for name in ("refLockEditable", "referenceLockEditable"):
        try:
            if cmds.optionVar(exists=name):
                return bool(cmds.optionVar(q=name))
        except Exception:
            pass
    return None                  # unknown in this Maya version: try, and report what Maya refuses


def _attr_edits(edits, target_of, report, before=True, muted=(), ref_locked=False):
    """toolanim's Channel Box edits on the referenced rig, as reference edits in Maya.
    before (ahead of the keys): unlock, make keyable, break connections. After: lock, hide, nonkeyable, mute,
    lock reference. Locking / unlocking referenced attributes needs the same preference on in Maya that toolanim
    asks for; Maya refuses otherwise (reported, nothing else is touched)."""
    allowed = _ref_lock_editable()

    def each(kind):
        for cid in edits.get(kind, ()):
            node, attr = cid.rsplit(".", 1)
            t = target_of(node, attr)
            if t is None:
                report.append(cid)
                continue
            yield t + "." + attr

    def lock_edit(plug, on):
        if allowed is False and cmds.referenceQuery(plug.split(".")[0], isNodeReferenced=True):
            report.append(plug + " (turn on Preferences > File References > Allow locking and unlocking edits "
                                 "on referenced attributes)")
            return False
        try:
            cmds.setAttr(plug, lock=on)
            return True
        except Exception as e:
            report.append("%s (%s)" % (plug, e))
            return False
    if before:
        for plug in each("unlock"):
            lock_edit(plug, False)
        for plug in each("keyable"):
            try:
                cmds.setAttr(plug, keyable=True)
            except Exception as e:
                report.append("%s (%s)" % (plug, e))
        for plug in each("break"):
            try:
                for src in cmds.listConnections(plug, s=True, d=False, p=True, skipConversionNodes=True) or []:
                    cmds.disconnectAttr(src, plug)
                for src in cmds.listConnections(plug, s=True, d=False, p=True) or []:
                    cmds.disconnectAttr(src, plug)
            except Exception as e:
                report.append("%s (%s)" % (plug, e))
        return
    for plug in each("lock"):
        lock_edit(plug, True)
    for plug in each("nonkeyable"):
        try:
            cmds.setAttr(plug, keyable=False, channelBox=True)
        except Exception as e:
            report.append("%s (%s)" % (plug, e))
    for plug in each("hide"):
        try:
            cmds.setAttr(plug, keyable=False, channelBox=False)
        except Exception as e:
            report.append("%s (%s)" % (plug, e))
    for cid in muted:
        node, attr = cid.rsplit(".", 1)
        t = target_of(node, attr)
        if t is not None:
            try:
                cmds.mute(t + "." + attr)
            except Exception as e:
                report.append("%s mute (%s)" % (cid, e))
    if ref_locked:
        nodes = [target_of(*cid.rsplit(".", 1)) for k in edits for cid in edits[k]] + \
                [target_of(*cid.rsplit(".", 1)) for cid in muted]
        for n in nodes:
            if not n:
                continue
            try:
                rfn = cmds.referenceQuery(n, referenceNode=True)
                cmds.setAttr(rfn + ".locked", True)        # Reference Editor: Lock Reference (applies on reload)
            except Exception as e:
                report.append("lock reference (%s)" % e)
            break


def import_animation(path=None, namespace=None):
    """Apply a toolanim .ranim.json to the matching rig in the open Maya scene.

    namespace: Maya namespace of the referenced rig (e.g. "hero01"); None = no namespace.
    Keys and tangents are written through the API in internal units, so Maya evaluates
    exactly the same curves toolanim shows.
    """
    if path is None:
        res = cmds.fileDialog2(fileFilter="toolanim Animation (*.ranim.json)", dialogStyle=2, fileMode=1)
        if not res:
            return
        path = res[0]
    with open(path) as f:
        data = json.load(f)
    fps = float(data.get("fps", 24))
    sec_per_frame = 1.0 / fps
    tmap = {"auto": oma.MFnAnimCurve.kTangentAuto, "spline": oma.MFnAnimCurve.kTangentSmooth,
            "clamped": oma.MFnAnimCurve.kTangentClamped, "linear": oma.MFnAnimCurve.kTangentLinear,
            "flat": oma.MFnAnimCurve.kTangentFlat, "step": oma.MFnAnimCurve.kTangentStep,
            "fixed": oma.MFnAnimCurve.kTangentFixed}
    count = 0
    missing = []
    driven = []
    blended = []
    rigs = data.get("rigs", [])
    for rig in rigs:
        # each rig goes to its own namespace (the one it has in toolanim); an explicit namespace only
        # overrides it when the file holds a single rig
        nss = [namespace] if (namespace and len(rigs) == 1) else [rig.get("namespace"), namespace]
        nss = [n for n in dict.fromkeys(nss) if n]

        def _target(node, attr, nss=nss):
            short = node.split("|")[-1]
            for c in [n + ":" + short for n in nss] + ([node, short] if not nss else []):
                if cmds.objExists(c + "." + attr):
                    return c
            return None
        for node, ro in rig.get("rotateOrders", {}).items():
            target = _target(node, "rotateOrder")
            if target:
                try:
                    cmds.setAttr(target + ".rotateOrder", int(ro))
                except Exception:
                    missing.append(node + ".rotateOrder")
        edits = rig.get("attrEdits") or {}
        if edits or rig.get("muted") or rig.get("refLocked"):
            _attr_edits(edits, _target, missing, before=True)
        for cid, cd in rig["curves"].items():
            node, attr = cid.rsplit(".", 1)
            target = _target(node, attr)
            if target is None:
                missing.append(((nss[0] + ":") if nss else "") + cid)
                continue
            plug = om.MFnDependencyNode(_mobj(target)).findPlug(attr, False)
            src = plug.source()
            if not src.isNull and src.node().hasFn(om.MFn.kPairBlend):
                # blendParent: the keys live on the pairBlend's first input (the second is the constraint)
                pb = om.MFnDependencyNode(src.node())
                leaf = src.partialName(useLongNames=True).split(".")[-1]           # outTranslateX / outRotateY
                inp = pb.findPlug(leaf.replace("out", "in", 1) + "1", False) if leaf.startswith("out") else None
                if inp is None or (not inp.source().isNull and not inp.source().node().hasFn(om.MFn.kAnimCurve)):
                    driven.append(target + "." + attr)
                    continue
                plug = inp
                blended.append(target + "." + attr)
                if not inp.source().isNull:
                    # reuse its curve: deleting it would make Maya delete the pairBlend (and the blendParent)
                    fn = oma.MFnAnimCurve(inp.source().node())
                    for i in range(fn.numKeys - 1, -1, -1):
                        fn.remove(i)
                    _write_keys(fn, cd, sec_per_frame)
                    count += 1
                    continue
            elif not src.isNull and not src.node().hasFn(om.MFn.kAnimCurve):
                # driven in Maya (constraint, animation layer, expression...): leave it alone
                driven.append(target + "." + attr)
                continue
            elif plug.isLocked:
                driven.append(target + "." + attr)
                continue
            else:
                cmds.cutKey(target, attribute=attr, clear=True)
            fn = oma.MFnAnimCurve()
            fn.create(plug)
            _write_keys(fn, cd, sec_per_frame)
            count += 1
        if edits or rig.get("muted") or rig.get("refLocked"):
            _attr_edits(edits, _target, missing, before=False, muted=rig.get("muted") or (),
                        ref_locked=bool(rig.get("refLocked")))
    cmds.playbackOptions(minTime=data.get("start", 1), maxTime=data.get("end", 100))
    made = import_deformers(data.get("deformers") or [], namespace)
    import_display_layers(data.get("displayLayers") or {}, namespace)
    cons = import_constraints(data.get("constraints") or [], namespace)
    lts = import_lights(data.get("lights") or [])
    mds = import_models(data.get("models") or [])
    if mds:
        print("toolanim: models: %s" % ", ".join(mds))
    if lts:
        print("toolanim: lights: %s" % ", ".join(lts))
    if data.get("crowd"):
        import_crowd(data["crowd"])
    if data.get("grease"):
        try:
            import_grease(data["grease"])
        except Exception as e:
            print("toolanim: grease pencil not imported: %s" % e)
    if cons:
        print("toolanim: constraints: %s" % ", ".join(cons))
    global LAST_IMPORT
    LAST_IMPORT = {"missing": missing, "driven": driven, "blended": blended}
    if driven:
        print("toolanim: %d channels driven in Maya were left as they are: %s" % (len(driven), driven[:10]))
    print("toolanim: applied %d curves%s%s" % (count, (", missing: %s" % missing[:10]) if missing else "",
                                                (", deformers: %s" % ", ".join(made)) if made else ""))
    return count


# ----------------------------------------------------------------------------- polygon models made in toolanim
def import_models(defs):
    """Polygon meshes modelled in toolanim (OpenMaya MFnMesh) with their keyed transform."""
    made = []
    TR = [a + x for a in ("translate", "rotate", "scale") for x in "XYZ"]
    for e in defs:
        if e.get("nurbs"):                      # NURBS made in toolanim: curve / surface with Maya's own lists
            nb = e["nurbs"]
            if "degree" in nb:
                xf = cmds.curve(degree=nb["degree"], point=[tuple(p) for p in nb["cvs"]], knot=nb["knots"],
                                periodic=(nb["form"] == "periodic"), name=e["name"])
            else:
                xf = cmds.surface(degreeU=nb["degreeU"], degreeV=nb["degreeV"], formU=nb["formU"], formV=nb["formV"],
                                  knotU=nb["knotsU"], knotV=nb["knotsV"], point=[tuple(p) for p in nb["cvs"]])
                xf = cmds.listRelatives(xf, parent=True)[0] if cmds.nodeType(xf) == "nurbsSurface" else xf
                xf = cmds.rename(xf, e["name"])
                shp = (cmds.listRelatives(xf, shapes=True) or [None])[0]
                if shp:
                    cmds.sets(shp, edit=True, forceElement="initialShadingGroup")
            for a in TR:
                _set_channel(xf, a, e)
            made.append(xf)
            continue
        pts = [om.MPoint(*p) for p in e["points"]]
        counts = [len(f) for f in e["faces"]]
        conn = [v for f in e["faces"] for v in f]
        fn = om.MFnMesh()
        mobj = fn.create(pts, counts, conn)
        xf = om.MFnDagNode(mobj).fullPathName() if not mobj.hasFn(om.MFn.kTransform) else om.MFnDagNode(mobj).fullPathName()
        xf = cmds.rename(xf, e["name"])
        shp = (cmds.listRelatives(xf, shapes=True) or [None])[0]
        if shp:
            cmds.sets(shp, edit=True, forceElement="initialShadingGroup")
            if e.get("smooth"):
                cmds.setAttr(shp + ".displaySmoothMesh", 2)
                cmds.setAttr(shp + ".smoothLevel", int(e["smooth"]))
        for a in TR:
            _set_channel(xf, a, e)
        made.append(xf)
    return made


# ----------------------------------------------------------------------------- lights made in toolanim
def import_lights(defs):
    """Maya lights from toolanim (ambient / directional / point / spot) with their keyed transform and attributes."""
    makers = {"ambient": cmds.ambientLight, "directional": cmds.directionalLight, "point": cmds.pointLight,
              "spot": cmds.spotLight}
    made = []
    TR = [a + x for a in ("translate", "rotate", "scale") for x in "XYZ"]
    for e in defs:
        if cmds.objExists(e["name"]):
            shape = (cmds.listRelatives(e["name"], shapes=True) or [e["name"]])[0]
            xf = e["name"]
        else:
            shape = makers[e["type"]](name=e["name"] + "Shape")
            xf = cmds.listRelatives(shape, parent=True)[0]
            xf = cmds.rename(xf, e["name"])
            shape = cmds.listRelatives(xf, shapes=True)[0]
        for a in TR:
            _set_channel(xf, a, e)
        for a in ("intensity", "colorR", "colorG", "colorB", "coneAngle", "penumbraAngle"):
            if cmds.attributeQuery(a, node=shape, exists=True):
                _set_channel(shape, a, e)
        if "emitShadows" in e.get("static", {}) or "emitShadows" in e.get("curves", {}):
            if cmds.attributeQuery("useDepthMapShadows", node=shape, exists=True):
                v = e["static"].get("emitShadows", 1.0)
                cmds.setAttr(shape + ".useDepthMapShadows", bool(v > 0.5))
        made.append(xf)
    return made


# ----------------------------------------------------------------------------- crowds made in toolanim
def _bulk_keys(node, attr, times, values):
    """One anim curve with every key at once (OpenMaya: fast for big crowds)."""
    plug = om.MSelectionList().add(node + "." + attr).getPlug(0)
    fn = oma.MFnAnimCurve()
    fn.create(plug)
    if fn.animCurveType == oma.MFnAnimCurve.kAnimCurveTA:      # angles: OpenMaya works in radians
        values = [math.radians(v) for v in values]
    fn.addKeys([om.MTime(t, om.MTime.uiUnit()) for t in times], list(values),
               oma.MFnAnimCurve.kTangentLinear, oma.MFnAnimCurve.kTangentLinear)


def import_crowd(d):
    """Crowd agents made in toolanim: each one a reference of its variant's Maya rig, placed by a group, with the
    clip's values keyed on every frame (time offsets and loops already applied)."""
    made = 0
    for a in d.get("agents", []):
        src = d["sources"][a["source"]]
        path = src.get("maya")
        if not path or not os.path.exists(path):
            print("toolanim: crowd agent %d skipped (no Maya file for %s)" % (a["id"], src["name"]))
            continue
        ns = "crowd_%s_%04d" % (src["name"].replace(":", "_"), a["id"])
        grp = ns + "_grp"
        cmds.file(path, reference=True, namespace=ns, groupReference=True, groupName=grp)
        cmds.xform(grp, matrix=a["matrix"], worldSpace=True)
        for cid, vals in a["keys"].items():
            node, attr = cid.split(".", 1)
            full = "%s:%s" % (ns, node)
            if not cmds.objExists(full + "." + attr):
                continue
            try:
                _bulk_keys(full, attr, a["frames"], vals)
            except Exception:
                for t, v in zip(a["frames"], vals):
                    cmds.setKeyframe(full, attribute=attr, time=t, value=v)
        made += 1
    print("toolanim: %d crowd agents referenced" % made)
    return made


# ----------------------------------------------------------------------------- grease pencil drawings
GREASE_ROOT = "toolanim_greasePencil"
GREASE_REF_PX = 1000.0        # stroke widths are panel pixels: this many pixels span the film back's width


def _find_camera(name):
    """(transform, shape) of a camera by toolanim's name for it (with or without namespace), or (None, None)."""
    short = name.split("|")[-1].split(":")[-1]
    cands = [name] + (cmds.ls("*:" + short, "*:*:" + short, short) or [])
    for c in cands:
        if not cmds.objExists(c):
            continue
        if cmds.nodeType(c) == "camera":
            return (cmds.listRelatives(c, parent=True, fullPath=True) or [c])[0], c
        shp = cmds.listRelatives(c, shapes=True, type="camera", fullPath=True) or []
        if shp:
            return c, shp[0]
    return None, None


def _grease_shader(rgba, cache):
    key = tuple(round(x, 3) for x in rgba)
    if key not in cache:
        sh = cmds.shadingNode("surfaceShader", asShader=True, name="toolanim_gpFill#")
        cmds.setAttr(sh + ".outColor", *rgba[:3], type="double3")
        t = 1.0 - (rgba[3] if len(rgba) > 3 else 1.0)
        cmds.setAttr(sh + ".outTransparency", t, t, t, type="double3")
        sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=sh + "SG")
        cmds.connectAttr(sh + ".outColor", sg + ".surfaceShader")
        cache[key] = sg
    return cache[key]


def _paint_stroke(curve_shape, rgba, width, opacity, parent):
    """A Paint Effects stroke drawn along a curve (what Maya's Attach Brush to Curves makes)."""
    brush = cmds.createNode("brush", name="toolanim_gpBrush#")
    cmds.setAttr(brush + ".brushType", 0)                 # Paint
    cmds.setAttr(brush + ".globalScale", 1.0)
    cmds.setAttr(brush + ".brushWidth", max(width, 1e-4))
    cmds.setAttr(brush + ".color1", *rgba[:3], type="double3")
    cmds.setAttr(brush + ".color2", *rgba[:3], type="double3")
    cmds.setAttr(brush + ".incandescence1", *[c * 0.6 for c in rgba[:3]], type="double3")
    t = 1.0 - (rgba[3] if len(rgba) > 3 else 1.0) * opacity
    cmds.setAttr(brush + ".transparency1", t, t, t, type="double3")
    cmds.setAttr(brush + ".transparency2", t, t, t, type="double3")
    cmds.connectAttr("time1.outTime", brush + ".time")
    xf = cmds.createNode("transform", name="toolanim_gpStroke#", parent=parent)
    st = cmds.createNode("stroke", name=xf.split("|")[-1] + "Shape", parent=xf)
    cmds.setAttr(st + ".displayPercent", 100)
    cmds.connectAttr(curve_shape + ".worldSpace[0]", st + ".pathCurve[0].curve")
    n = cmds.getAttr(curve_shape + ".spans") + cmds.getAttr(curve_shape + ".degree")
    cmds.setAttr(st + ".pathCurve[0].samples", max(8, 4 * n))
    cmds.connectAttr(brush + ".outBrush", st + ".brush")
    return xf


def _grease_keys(fg, frames, i, start):
    k = frames[i]
    nxt = frames[i + 1] if i + 1 < len(frames) else None
    for t, v in [(min(start, k) - 1, 0), (k, 1)] + ([(nxt, 0)] if nxt is not None else []):
        cmds.setKeyframe(fg, attribute="visibility", time=t, value=v)
    cmds.keyTangent(fg, attribute="visibility", outTangentType="step")


def _grease_stroke(s, P, base, fg, sgrp, width, opacity, shaders, paint_effects, fill_pts=None):
    if s.get("fill") and len(P) > 2:
        mesh = cmds.polyCreateFacet(point=fill_pts or P, name=base + "_fill", constructionHistory=False)[0]
        mesh = cmds.parent(mesh, fg, relative=True)[0]
        cmds.sets(mesh, edit=True, forceElement=_grease_shader(s["fill"], shaders))
    if s.get("color"):
        Q = list(P)
        if len(Q) == 1:
            Q = Q * 2
        if s.get("cyclic") and len(Q) > 2:
            Q = Q + [Q[0]]
        crv = cmds.curve(degree=3 if len(Q) > 3 else 1, point=Q, name=base)
        crv = cmds.parent(crv, fg, relative=True)[0]
        cshape = cmds.listRelatives(crv, shapes=True, fullPath=True)[0]
        cmds.setAttr(cshape + ".overrideEnabled", 1)
        cmds.setAttr(cshape + ".overrideRGBColors", 1)
        cmds.setAttr(cshape + ".overrideColorRGB", *s["color"][:3])
        if paint_effects:
            sx = _paint_stroke(cshape, s["color"], width, opacity, sgrp)
            cmds.connectAttr(fg + ".visibility", sx + ".visibility")
            cmds.setAttr(cshape + ".visibility", 0)      # the stroke shows it


def _grease_3d(L, lname, frames, byk, root, strokes_root, start, shaders, paint_effects):
    """3D strokes: curves (and Paint Effects strokes) where they were drawn in the world."""
    grp = cmds.group(empty=True, name="%s_3d" % lname, parent=root)
    cmds.setAttr(grp + ".visibility", bool(L.get("visible", True)))
    sgrp = cmds.group(empty=True, name="%s_3d_strokes" % lname, parent=strokes_root)
    cmds.setAttr(sgrp + ".visibility", bool(L.get("visible", True)))
    made = 0
    for i, k in enumerate(frames):
        strokes = [s for s in byk[k] if s.get("space") == "3d"]
        fg = cmds.group(empty=True, name="%s_3d_f%04d" % (lname, k), parent=grp)
        _grease_keys(fg, frames, i, start)
        for j, s in enumerate(strokes):
            base = "%s_f%04d_s%02d" % (lname, k, j)
            try:
                P = [tuple(p) for p in s["pts"]]
                _grease_stroke(s, P, base, fg, sgrp, float(s.get("width", 0.1)), float(L.get("opacity", 1.0)),
                               shaders, paint_effects)
                made += 1
            except Exception as e:
                print("toolanim: grease stroke %s skipped: %s" % (base, e))
    return made


def import_grease(d, depth=None, paint_effects=True):
    """toolanim grease pencil drawings in Maya: for each layer and camera a group that follows the camera, a group
    per drawing shown from its frame until the next drawing (stepped visibility keys), each stroke a curve on the
    film plane `depth` units in front of the lens with a Paint Effects stroke along it (paint_effects=False: just
    coloured curves), fills as polygons with a surface shader. Re-importing replaces the previous drawings."""
    if cmds.objExists(GREASE_ROOT):
        kids = cmds.listRelatives(GREASE_ROOT, allDescendents=True, fullPath=True) or []
        brushes = set()
        for k in kids:
            if cmds.nodeType(k) == "stroke":
                brushes.update(cmds.listConnections(k + ".brush", source=True, destination=False) or [])
        cmds.delete(GREASE_ROOT)
        for b in brushes:
            if cmds.objExists(b):
                cmds.delete(b)
    root = cmds.group(empty=True, name=GREASE_ROOT)
    strokes_root = cmds.group(empty=True, name="strokes", parent=root)   # Paint Effects strokes read world space
    start, end = d.get("start", 1), d.get("end", 100)
    shaders = {}
    made = 0
    for L in d.get("layers", []):
        lname = "".join(ch if ch.isalnum() else "_" for ch in L["name"]) or "layer"
        frames = sorted(int(float(k)) for k in L.get("frames", {}))
        byk = {int(float(k)): v for k, v in L.get("frames", {}).items()}
        cams = sorted({s.get("cam", "persp") for k in frames for s in byk[k] if s.get("space") != "3d"})
        if any(s.get("space") == "3d" for k in frames for s in byk[k]):
            made += _grease_3d(L, lname, frames, byk, root, strokes_root, start, shaders, paint_effects)
        for cam in cams:
            xf, shape = _find_camera(cam)
            if xf is None:
                print("toolanim: grease pencil camera %r not found; using persp" % cam)
                xf, shape = _find_camera("persp")
            cname = "".join(ch if ch.isalnum() else "_" for ch in cam.split(":")[-1])
            grp = cmds.group(empty=True, name="%s_%s" % (lname, cname), parent=root)
            cmds.parentConstraint(xf, grp, maintainOffset=False)
            cmds.setAttr(grp + ".visibility", bool(L.get("visible", True)))
            sgrp = cmds.group(empty=True, name="%s_%s_strokes" % (lname, cname), parent=strokes_root)
            cmds.setAttr(sgrp + ".visibility", bool(L.get("visible", True)))
            near = cmds.getAttr(shape + ".nearClipPlane")
            dd = float(depth) if depth else max(10.0 * near, 1.0)
            for i, k in enumerate(frames):
                strokes = [s for s in byk[k] if s.get("space") != "3d" and s.get("cam", "persp") == cam]
                fg = cmds.group(empty=True, name="%s_%s_f%04d" % (lname, cname, k), parent=grp)
                nxt = frames[i + 1] if i + 1 < len(frames) else None
                keys = [(min(start, k) - 1, 0), (k, 1)] + ([(nxt, 0)] if nxt is not None else [])
                for t, v in keys:
                    cmds.setKeyframe(fg, attribute="visibility", time=t, value=v)
                cmds.keyTangent(fg, attribute="visibility", outTangentType="step")
                if not strokes:
                    continue
                f = cmds.getAttr(shape + ".focalLength", time=k) / max(cmds.getAttr(shape + ".cameraScale"), 1e-6)
                hfa = cmds.getAttr(shape + ".horizontalFilmAperture", time=k) * 25.4
                for j, s in enumerate(strokes):
                    P = [(x / f * dd, y / f * dd, -dd) for x, y in s["pts"]]
                    if len(P) == 1:
                        P = P * 2
                    if s.get("cyclic") and len(P) > 2:
                        P = P + [P[0]]
                    base = "%s_f%04d_s%02d" % (lname, k, j)
                    try:
                        if s.get("fill") and len(s["pts"]) > 2:
                            fp = [(x / f * dd * 1.0005, y / f * dd * 1.0005, -dd * 1.0005) for x, y in s["pts"]]
                            mesh = cmds.polyCreateFacet(point=fp, name=base + "_fill", constructionHistory=False)[0]
                            mesh = cmds.parent(mesh, fg, relative=True)[0]
                            cmds.sets(mesh, edit=True, forceElement=_grease_shader(s["fill"], shaders))
                        if s.get("color"):
                            crv = cmds.curve(degree=3 if len(P) > 3 else 1, point=P, name=base)
                            crv = cmds.parent(crv, fg, relative=True)[0]
                            cshape = cmds.listRelatives(crv, shapes=True, fullPath=True)[0]
                            cmds.setAttr(cshape + ".overrideEnabled", 1)
                            cmds.setAttr(cshape + ".overrideRGBColors", 1)
                            cmds.setAttr(cshape + ".overrideColorRGB", *s["color"][:3])
                            if paint_effects:
                                w = float(s.get("width", 3.0)) * hfa / GREASE_REF_PX / f * dd
                                sx = _paint_stroke(cshape, s["color"], w, float(L.get("opacity", 1.0)), sgrp)
                                cmds.connectAttr(fg + ".visibility", sx + ".visibility")
                                cmds.setAttr(cshape + ".visibility", 0)      # the stroke shows it
                        made += 1
                    except Exception as e:
                        print("toolanim: grease stroke %s skipped: %s" % (base, e))
    print("toolanim: %d grease pencil strokes" % made)
    return made


# ----------------------------------------------------------------------------- constraints made in toolanim
def _find_node(ns, name, namespace=None):
    for cand in ([namespace + ":" + name] if namespace else []) + ([ns + ":" + name] if ns else []) + [name]:
        if cmds.objExists(cand):
            return cand
    hits = cmds.ls("*:" + name, "*:*:" + name) or []
    return hits[0] if len(hits) == 1 else None


def import_constraints(defs, namespace=None):
    """Maya parent / point / orient / scale constraints made in toolanim, created with maintainOffset on the frame
    they were made (same pose there), with their keyed weights and blend (pairBlend blendParent / blendPoint...)."""
    fns = {"parent": cmds.parentConstraint, "point": cmds.pointConstraint, "orient": cmds.orientConstraint,
           "scale": cmds.scaleConstraint}
    made = []
    now = cmds.currentTime(q=True)
    for e in defs:
        drv = _find_node(e["driven"][0], e["driven"][1], None)
        tgs = [_find_node(ns, n, None) for ns, n in e["targets"]]
        if drv is None or any(t is None for t in tgs):
            print("toolanim: constraint %s skipped (nodes not found)" % e["name"])
            continue
        cmds.currentTime(e.get("frame", now), edit=True)
        before = set(cmds.listAttr(drv) or [])
        try:
            con = fns[e["type"]](tgs + [drv], maintainOffset=bool(e.get("mo", True)), name=e["name"])[0]
        except RuntimeError as err:
            # Maya cannot constrain some keyed channels (scale): key the values toolanim solved instead
            for attr, kv in (e.get("baked") or {}).items():
                for t, v in kv:
                    cmds.setKeyframe(drv, attribute=attr, time=t, value=v)
            print("toolanim: %s baked to keys (%s)" % (e["name"], str(err).splitlines()[0]))
            for junk in cmds.ls(e["name"] + "*", type="constraint") or []:
                cmds.delete(junk)
            continue
        new = [a for a in (cmds.listAttr(drv) or []) if a not in before and a.startswith("blend")]
        aliases = fns[e["type"]](con, q=True, weightAliasList=True) or []
        for i, al in enumerate(aliases):
            _set_channel(con, al, {"curves": {al: e["curves"]["w%d" % i]} if "w%d" % i in e["curves"] else {},
                                   "static": {al: e["static"]["w%d" % i]} if "w%d" % i in e["static"] else {}})
        if new:
            b = new[0]
            _set_channel(drv, b, {"curves": {b: e["curves"]["blend"]} if "blend" in e["curves"] else {},
                                  "static": {b: e["static"]["blend"]} if "blend" in e["static"] else {}})
        made.append(con)
    cmds.currentTime(now, edit=True)
    return made


# ----------------------------------------------------------------------------- display layers
def _layer_node(name):
    if cmds.objExists(name) and cmds.nodeType(name) == "displayLayer":
        return name
    hits = [l for l in cmds.ls(type="displayLayer") or [] if l.split(":")[-1] == name.split(":")[-1]]
    return hits[0] if len(hits) == 1 else None


def import_display_layers(d, namespace=None):
    """Layer states set in toolanim: the shot's layers (V / P / T-R) and the layers made there."""
    for name, st in (d.get("shot") or {}).items():
        l = _layer_node(name)
        if l is None:
            continue
        for attr, v in (("visibility", st.get("visible", True)), ("hideOnPlayback", not st.get("playback", True)),
                        ("displayType", st.get("display", 0))):
            try:
                cmds.setAttr(l + "." + attr, v)
            except Exception:
                pass
    for lay in d.get("own") or []:
        nodes = []
        for ns, nm in lay.get("members", []):
            for cand in ([namespace + ":" + nm] if namespace else []) + ([ns + ":" + nm] if ns else []) + [nm]:
                if cmds.objExists(cand):
                    nodes.append(cand)
                    break
        name = lay["name"]
        l = _layer_node(name) or cmds.createDisplayLayer(name=name, empty=True)
        if nodes:
            cmds.editDisplayLayerMembers(l, nodes, noRecurse=True)
        cmds.setAttr(l + ".visibility", bool(lay.get("visible", True)))
        cmds.setAttr(l + ".hideOnPlayback", not lay.get("playback", True))
        cmds.setAttr(l + ".displayType", int(lay.get("display", 0)))
        c = lay.get("color")
        if c:
            cmds.setAttr(l + ".enabled", True) if cmds.attributeQuery("enabled", node=l, exists=True) else None
            cmds.setAttr(l + ".overrideRGBColors", 1)
            cmds.setAttr(l + ".overrideColorRGB", *c[:3])


# ----------------------------------------------------------------------------- deformers made in toolanim
_TANGENTS = {"auto": "auto", "spline": "spline", "clamped": "clamped", "linear": "linear", "flat": "flat",
             "step": "step", "fixed": "auto"}


def _find_mesh(ns, mesh, namespace=None):
    """The Maya mesh a toolanim target names (namespace + shape, shot copies 'ShapeDeformed', transforms)."""
    import re
    nss = [n for n in (namespace, ns) if n] or [""]
    names = [mesh, re.sub(r"Deformed$", "", mesh)]
    for n in nss:
        for nm in names:
            for cand in ((n + ":" + nm) if n else nm, nm):
                if cmds.objExists(cand):
                    if cmds.nodeType(cand) == "mesh":
                        return cand
                    sh = cmds.listRelatives(cand, shapes=True, noIntermediate=True, fullPath=True) or []
                    if sh:
                        return sh[0]
    hits = cmds.ls("*:" + mesh, "*" + mesh, type="mesh") or []
    return hits[0] if hits else None


def _set_channel(node, attr, e, offset=0.0):
    """Static value or keys (toolanim tangents) on node.attr."""
    if attr in e.get("curves", {}):
        cmds.cutKey(node, attribute=attr, clear=True)
        for t, v, it, ot in e["curves"][attr]:
            cmds.setKeyframe(node, attribute=attr, time=t, value=v - offset,
                             inTangentType=_TANGENTS.get(it, "auto"), outTangentType=_TANGENTS.get(ot, "auto"))
    elif attr in e.get("static", {}):
        try:
            cmds.setAttr(node + "." + attr, e["static"][attr] - offset)
        except Exception:
            pass


def import_deformers(defs, namespace=None):
    """Create the deformers made in toolanim (nonLinear, cluster, deltaMush) with their animation."""
    made = []
    TR = [a + x for a in ("translate", "rotate", "scale") for x in "XYZ"]
    for e in defs:
        meshes = [m for m in (_find_mesh(ns, mesh, namespace) for ns, mesh in e.get("targets", [])) if m]
        if not meshes:
            print("toolanim: no mesh for deformer %s" % e["name"])
            continue
        typ = e["type"]
        if typ == "deltaMush":
            if e.get("restFrame") is not None:
                cmds.currentTime(e["restFrame"], edit=True)
            dm = cmds.deltaMush(meshes, name=e["name"])[0]
            for a in ("smoothingIterations", "smoothingStep", "displacement", "envelope"):
                _set_channel(dm, a, e)
            made.append(dm)
            continue
        if typ == "cluster":
            cl, h = cmds.cluster(meshes, name=e["name"])
            rest = e.get("rest") or [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
            c = rest[12:15]
            for a in ("rotatePivot", "scalePivot"):
                cmds.setAttr(h + "." + a, *c)
            shp = (cmds.listRelatives(h, shapes=True) or [None])[0]
            if shp and cmds.attributeQuery("origin", node=shp, exists=True):
                cmds.setAttr(shp + ".origin", *c)
            for i, a in enumerate(TR):
                _set_channel(h, a, e, c[i] if i < 3 else 0.0)
            _set_channel(cl, "envelope", e)
            made.append(cl)
            continue
        dfm, h = cmds.nonLinear(meshes, type=typ, name=e["name"])
        for a in TR:
            _set_channel(h, a, e)
        for a in set(e.get("curves", {})) | set(e.get("static", {})):
            if a not in TR:
                _set_channel(dfm, a, e)
        made.append(dfm)
    return made


def show_ui():
    if cmds.window("ritmoWin", exists=True):
        cmds.deleteUI("ritmoWin")
    cmds.window("ritmoWin", title="toolanim bridge", widthHeight=(260, 110))
    cmds.columnLayout(adjustableColumn=True, rowSpacing=6)
    cmds.button(label="Export selected rig to toolanim", command=lambda *_: export_selected_rig())
    cmds.button(label="Import toolanim animation", command=lambda *_: import_animation())
    cmds.showWindow("ritmoWin")
