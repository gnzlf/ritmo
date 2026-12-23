"""Compile an exported toolanim rig (v2) into a flat VM program."""
import json
import math
import os
from collections import defaultdict

import numpy as np

from .vm import OP

INF = {"constant": 0, "linear": 1, "cycle": 3, "cycleRelative": 4, "oscillate": 5}
DAG = {"transform", "joint"}
SHAPE_OUT = {
    "mesh": ("inMesh", "outMesh", "worldMesh"),
    "nurbsCurve": ("create", "local", "worldSpace"),
    "nurbsSurface": ("create", "local", "worldSpace"),
    "lattice": ("latticeInput", "latticeOutput", "worldLattice"),
}
OUTPUTS = {
    "transform": {"matrix", "inverseMatrix", "worldMatrix", "worldInverseMatrix"},
    "joint": {"matrix", "inverseMatrix", "worldMatrix", "worldInverseMatrix"},
    "multiplyDivide": {"output"}, "plusMinusAverage": {"output1D", "output2D", "output3D"}, "reverse": {"output"},
    "condition": {"outColor"}, "blendColors": {"output"}, "blendTwoAttr": {"output"}, "clamp": {"output"},
    "setRange": {"outValue"}, "remapValue": {"outValue", "outColor"}, "unitConversion": {"output"},
    "addDoubleLinear": {"output"}, "multDoubleLinear": {"output"}, "distanceBetween": {"distance"},
    "addDL": {"output"}, "multDL": {"output"}, "distanceBetweenDL": {"distance"},
    "vectorProduct": {"output"}, "choice": {"output"}, "multMatrix": {"matrixSum"}, "wtAddMatrix": {"matrixSum"},
    "inverseMatrix": {"outputMatrix"}, "decomposeMatrix": {"outputTranslate", "outputRotate", "outputScale", "outputQuat", "outputShear"},
    "composeMatrix": {"outputMatrix"}, "pickMatrix": {"outputMatrix"}, "blendMatrix": {"outputMatrix"}, "aimMatrix": {"outputMatrix"},
    "quatToEuler": {"outputRotate"}, "eulerToQuat": {"outputQuat"}, "blendWeighted": {"output"}, "animCurveU": {"output"},
    "animCurveT": {"output"}, "pairBlend": {"outTranslate", "outRotate"},
    "parentConstraint": {"constraintTranslate", "constraintRotate"}, "pointConstraint": {"constraintTranslate"},
    "orientConstraint": {"constraintRotate"}, "scaleConstraint": {"constraintScale"}, "aimConstraint": {"constraintRotate"},
    "normalConstraint": {"constraintRotate"}, "pointMatrixMult": {"output"},
    "poleVectorConstraint": {"constraintTranslate"},
    "ikSolver": {"outRotate0", "outRotate1", "outRotate2"}, "ikSpline": {"outRotate%d" % i for i in range(64)},
    "skinCluster": {"outputGeometry"}, "blendShape": {"outputGeometry"}, "cluster": {"outputGeometry"},
    "softMod": {"outputGeometry"}, "ffd": {"outputGeometry"}, "tweak": {"outputGeometry"},
    "wire": {"outputGeometry"}, "shrinkWrap": {"outputGeometry"}, "wrap": {"outputGeometry"}, "nonLinear": {"outputGeometry"},
    "transformGeometry": {"outputGeometry"}, "geoPass": {"outputGeometry"}, "curveFromMeshEdge": {"outputCurve"},
    "pointOnCurveInfo": {"position", "tangent", "result"}, "motionPath": {"allCoordinates"}, "curveInfo": {"arcLength"},
    "follicle": {"outTranslate", "outRotate"}, "poseInterpolator": {"output"}, "locator": {"worldPosition"}, "uvPin": {"outputMatrix", "outputTranslate"},
    "mesh": {"outMesh", "worldMesh"}, "nurbsCurve": {"local", "worldSpace"}, "nurbsSurface": {"local", "worldSpace"},
    "lattice": {"latticeOutput", "worldLattice"}, "clusterHandle": {"clusterTransforms"}, "softModHandle": {"softModTransforms"},
}
VEC3 = {"translate", "rotate", "scale", "rotateAxis", "shear", "rotatePivot", "rotatePivotTranslate", "scalePivot",
        "scalePivotTranslate", "jointOrient", "inverseScale", "input1", "input2", "output", "input", "min", "max", "inPoint",
        "outColor", "colorIfTrue", "colorIfFalse", "color1", "color2", "value", "oldMin", "oldMax", "outValue",
        "point1", "point2", "outputTranslate", "outputRotate", "outputScale", "outputShear", "inputTranslate",
        "inputRotate", "inputScale", "inputShear", "constraintTranslate", "constraintRotate", "constraintScale",
        "constraintRotatePivot", "constraintRotateTranslate", "constraintJointOrient", "offset", "restTranslate",
        "restRotate", "restScale", "aimVector", "upVector", "worldUpVector", "poleVector", "position", "tangent",
        "allCoordinates", "outTranslate", "outRotate", "localPosition", "worldPosition", "falloffCenter",
        "primaryInputAxis", "primaryTargetVector", "secondaryInputAxis", "secondaryTargetVector",
        "inTranslate1", "inTranslate2", "inRotate1", "inRotate2", "outTranslate", "outRotate", "dWorldUpVector",
        "dWorldUpVectorEnd"}
MAT = {"matrix", "inverseMatrix", "worldMatrix", "worldInverseMatrix", "offsetParentMatrix", "parentWorld",
       "matrixSum", "inputMatrix", "outputMatrix", "inMatrix1", "inMatrix2", "constraintParentInverseMatrix",
       "worldUpMatrix", "inMatrix", "targetMatrix", "primaryTargetMatrix", "secondaryTargetMatrix", "bindPreMatrix",
       "preMatrix", "postMatrix", "weightedMatrix", "baseLatticeMatrix", "deformedLatticeMatrix", "transform",
       "geomMatrix", "handleWorld", "handleParentWorld", "rootParentWorld", "inputWorldMatrix", "startParentWorld",
       "dWorldUpMatrix", "dWorldUpMatrixEnd", "worldInverseMatrix"}


def norm_plug(p):
    if p.startswith("result."):
        p = p[7:]
    for base in ("worldMatrix", "worldInverseMatrix", "parentMatrix", "parentInverseMatrix", "worldMesh",
                 "worldSpace", "worldPosition", "worldLattice"):
        if p == base + "[0]":
            return base
    return p


def leaf(p):
    """'target[0].targetWeight' -> 'targetWeight'; 'matrixIn[3]' -> 'matrixIn'"""
    p = p.split(".")[-1]
    return p.split("[")[0]


def guess_size(plug, value=None):
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        return None
    l = leaf(plug)
    if l.endswith("3D"):
        return 3
    if l.endswith("2D"):
        return 2
    if l in MAT or l.endswith("Matrix") or l == "tw":
        return 16
    if l in VEC3 or l.startswith("jt") or l.startswith("js") or l.startswith("outRotate"):
        return 3
    if l in ("outputQuat", "inputQuat"):
        return 4
    return 1


class Program:
    def __init__(self):
        self.V = []
        self.G = []
        self.D = []
        self.I = []
        self.P = []
        self.nops = 0
        self.starts = []
        self.owners = []
        self.owner = None

    def valloc(self, size, init=None):
        o = len(self.V)
        if init is None:
            self.V.extend([0.0] * size)
        else:
            a = np.asarray(init, dtype=float).reshape(-1)
            vals = list(a[:size]) + [0.0] * max(0, size - a.size)
            self.V.extend(vals)
        return o

    def galloc(self, n, pts=None):
        o = len(self.G)
        if pts is None:
            self.G.extend([0.0] * (3 * n))
        else:
            self.G.extend(np.asarray(pts, float).reshape(-1)[:3 * n].tolist())
            if len(self.G) < o + 3 * n:
                self.G.extend([0.0] * (o + 3 * n - len(self.G)))
        return o

    def dput(self, vals):
        o = len(self.D)
        self.D.extend(float(x) for x in vals)
        return o

    def iput(self, vals):
        o = len(self.I)
        self.I.extend(int(x) for x in vals)
        return o

    def emit(self, op, args):
        args = [int(x) for x in args]
        self.starts.append(len(self.P))
        self.owners.append(self.owner)
        self.P.extend([OP[op], len(args)] + args)
        self.nops += 1


def _cb_internal(row, v):
    return math.radians(v) if row[5] == "angle" else float(v)


def apply_reference_edits(data, edits):
    """Maya reference edits made in toolanim on the rig data, before it compiles:
    unlock (attributes locked in the rig file), keyable (non-keyable ones made keyable), break (connections into
    an attribute removed: it keeps the value it had and becomes free). Attributes that end up free and unlocked
    become channels (animatable) of their control. edits: {"unlock": [cid], "keyable": [cid], "break": [cid]}."""
    nodes = {n["name"]: n for n in data["nodes"]}
    todo = {}
    for kind in ("unlock", "keyable", "break"):
        for cid in edits.get(kind, ()):
            node, attr = cid.split(".", 1)
            todo.setdefault((node, attr), set()).add(kind)
    broken_plugs = set()
    for (node, attr), kinds in todo.items():
        n = nodes.get(node)
        if n is None:
            continue
        for row in n.get("channelBox") or ():
            if row[0] != attr:
                continue
            if "unlock" in kinds:
                row[3] = False
            if "keyable" in kinds and row[2] == "nonkeyable":
                row[2] = "free"
            if "break" in kinds and row[2] not in ("free", "nonkeyable"):
                broken_plugs.add((node, norm_plug(row[7]), row[8] if row[8] is not None else -1))
                row[2] = "free"
                row[6] = ""
    if broken_plugs:
        keep = []
        for c in data["connections"]:
            sn, sp, sc, dn, dp, dc = c
            hit = False
            for node, plug, comp in broken_plugs:
                if dn == node and norm_plug(dp) == plug and (dc == comp or dc < 0 or comp < 0):
                    hit = True
                    break
            if not hit:
                keep.append(c)
        data["connections"] = keep
    # free, unlocked rows of edited attributes become channels with the value they have
    for (node, attr), kinds in todo.items():
        n = nodes.get(node)
        if n is None:
            continue
        for row in n.get("channelBox") or ():
            if row[0] != attr or row[3] or row[2] != "free":
                continue
            plug, comp = row[7], row[8] if row[8] is not None else -1
            vals = n.setdefault("values", {})
            if "break" in kinds and plug in vals and not isinstance(vals[plug], dict):
                v = _cb_internal(row, row[4])        # Maya: a broken input keeps the value it gave
                if isinstance(vals[plug], list):
                    if comp is not None and 0 <= comp < len(vals[plug]):
                        vals[plug][comp] = v
                    elif len(vals[plug]) == 1:
                        vals[plug] = [v]
                else:
                    vals[plug] = v
            if plug not in vals or isinstance(vals[plug], dict):
                if comp is None or comp < 0:
                    vals[plug] = [_cb_internal(row, row[4])]
                else:
                    comps = {r[8]: _cb_internal(r, r[4]) for r in n["channelBox"] if r[7] == plug and r[8] is not None and r[8] >= 0}
                    vals[plug] = [comps.get(i, 0.0) for i in range(max(comps) + 1 if comps else 3)]
            meta = {"plug": plug, "comp": comp, "type": row[5], "nice": row[1], "keyable": True}
            if row[5] == "enum" and len(row) > 9 and row[9]:
                meta["enum"] = row[9]
            n.setdefault("attrs", {}).setdefault(attr, meta)
            n["attrs"][attr].pop("driven", None)
    return data


LIST_EDITS = ("unlock", "keyable", "break")


def norm_edits(edits):
    """Canonical reference edits that change the compiled rig: the Channel Box ones (sorted lists of channel ids)
    and "graph" (Maya nodes added on the referenced rig, see Compiler._apply_graph). None when there are none."""
    out = {}
    for k, v in (edits or {}).items():
        if k in LIST_EDITS and v:
            out[k] = sorted(v)
        elif k == "graph" and v and (v.get("nodes") or v.get("connect") or v.get("disconnect") or v.get("attrs")):
            out[k] = json.loads(json.dumps(v))
    return out or None




def _sane_deltas(D):
    """Real blendShape deltas: finite, not astronomically large, and no denormal floats (the signature of memory
    read after Maya freed it)."""
    D = np.asarray(D, float)
    if not np.isfinite(D).all():
        return False
    a = np.abs(D)
    return not ((a > 1e7).any() or ((a > 0) & (a < 1e-200)).any())


def _periodic_copies(desc):
    """(source point, destination point, count) copies that make a periodic NURBS curve / surface consistent: Maya
    stores the wrapped CVs (degree of them) again at the end."""
    out = []
    k = desc.get("kind")
    if k == "curve" and int(desc.get("form", 0)) == 3:
        p, n = int(desc.get("degree", 3)), int(desc["n"])
        if n > 2 * p:
            out.append((0, n - p, p))
    elif k == "surface":
        pu, pv = int(desc.get("degreeU", 3)), int(desc.get("degreeV", 3))
        nu, nv = int(desc.get("nu", 0)), int(desc.get("nv", 0))
        if nu * nv != int(desc.get("n", 0)):
            return out
        if int(desc.get("formU", 0)) == 3 and nu > 2 * pu:
            out.append((0, (nu - pu) * nv, pu * nv))             # rows are contiguous (index = u * nv + v)
        if int(desc.get("formV", 0)) == 3 and nv > 2 * pv:
            out += [(iu * nv, iu * nv + nv - pv, pv) for iu in range(nu)]
    return out

def _hybrid_vis_fix(data, nodes):
    """Rigs exported before the exporter kept the visibility of control shapes (rig export v24 and older) lose
    what hides Advanced Skeleton's IK hybrid spine controls: FKIKBlend<Part>HybridVisPMA_<side>.output1D drives the
    visibility of the IKhybrid<Part><n>_<side> curve shapes. Put those connections back."""
    import re
    if any(nodes.get(c[3], {}).get("type") == "nurbsCurve" and c[4] == "visibility" for c in data["connections"]):
        return                                     # a newer export: it has them
    used = {c[0] for c in data["connections"]}
    for name in list(nodes):
        m = re.match(r"^(.*?)FKIKBlend(\w+?)HybridVisPMA_(\w+)$", name)
        if not m or name in used or nodes[name].get("type") != "plusMinusAverage":
            continue
        ns, part, side = m.groups()
        pat = re.compile(r"^%sIKhybrid%s\d+_%sShape$" % (re.escape(ns), re.escape(part), re.escape(side)))
        for sh in nodes:
            if pat.match(sh) and nodes[sh].get("type") == "nurbsCurve":
                data["connections"].append([name, "output1D", -1, sh, "visibility", -1])

class Compiler:
    def __init__(self, path, edits=None):
        with open(path) as f:
            self.data = json.load(f)
        self.edits = edits or {}
        if self.edits:
            apply_reference_edits(self.data, self.edits)
        base = os.path.dirname(os.path.abspath(path))
        raw = open(os.path.join(base, self.data["geometry"]), "rb").read()
        self.blob = {}
        for k, info in self.data["geometryIndex"].items():
            dt = np.dtype({"f8": "<f8", "f4": "<f4", "i4": "<i4"}[info["dtype"]])
            cnt = int(np.prod(info["shape"]))
            self.blob[k] = np.frombuffer(raw, dtype=dt, count=cnt, offset=info["offset"]).reshape(info["shape"])
        self.edit_nodes = []
        if self.edits.get("graph"):
            self._apply_graph(self.edits["graph"])
        self.nodes = {n["name"]: n for n in self.data["nodes"]}
        _hybrid_vis_fix(self.data, self.nodes)
        self.incoming = {}
        self.comp_in = defaultdict(list)
        for sn, sp, sc, dn, dp, dc in self.data["connections"]:
            if sn not in self.nodes or dn not in self.nodes:
                continue
            sp, dp = norm_plug(sp), norm_plug(dp)
            prev = self.incoming.get((dn, dp, dc))
            if prev is not None and prev[0].endswith("__ik") and not sn.endswith("__ik"):
                continue   # IK solver output overrides other connections (Maya solves IK last)
            if sn.endswith("__ik") and dc < 0:
                # drop component connections that would override the IK result
                self.comp_in.pop((dn, dp), None)
                for c_ in (0, 1, 2):
                    self.incoming.pop((dn, dp, c_), None)
            if dc >= 0:
                if (dn, dp, -1) in self.incoming and self.incoming[(dn, dp, -1)][0].endswith("__ik"):
                    continue
                self.comp_in[(dn, dp)].append((dc, sn, sp, sc))
            self.incoming[(dn, dp, dc)] = (sn, sp, sc)
        # deformers toolanim does not compute pass their input through (the mesh keeps its shape instead of
        # collapsing to the origin)
        self.GEO_DEFORMERS = set(type(self).GEO_DEFORMERS)
        self.pass_types = set()
        for (dn, dp, dc) in self.incoming:
            if dp.startswith("input[") and dp.endswith("].inputGeometry"):
                t = self.nodes[dn]["type"]
                if not hasattr(self, "c_" + t):
                    self.pass_types.add(t)
                    self.GEO_DEFORMERS.add(t)
        self._reset_state()

    def _apply_graph(self, g):
        """Maya nodes added on the referenced rig (Maya keeps them in the shot as reference edits: createNode,
        connectAttr, disconnectAttr). g = {"nodes": [node dicts in the rig format], "connect": [[src node, src plug,
        src comp, dst node, dst plug, dst comp]], "disconnect": [[dst node, dst plug]]}. Arrays of a node (deformer
        weights, members, geometry) may be inline: {"array": [...], "dtype": "f8" | "i4", "shape": [...]}."""
        self.graph_warnings = []
        have = {n["name"] for n in self.data["nodes"]}
        k = [0]

        def blobify(v):
            if isinstance(v, dict):
                if "array" in v and set(v) <= {"array", "dtype", "shape"}:
                    a = np.asarray(v["array"], {"i4": np.int32, "f4": np.float32}.get(v.get("dtype"), np.float64))
                    if v.get("shape"):
                        a = a.reshape(v["shape"])
                    key = "edit%d" % k[0]
                    k[0] += 1
                    self.blob[key] = a
                    return key
                return {kk: blobify(vv) for kk, vv in v.items()}
            if isinstance(v, list):
                return [blobify(x) for x in v]
            return v
        for nd in g.get("nodes") or ():
            if nd["name"] in have:
                self.graph_warnings.append("graph edit: node %s already exists in the rig (skipped)" % nd["name"])
                continue
            n = blobify(json.loads(json.dumps(nd)))
            n.setdefault("values", {}); n.setdefault("data", {})
            n["edit"] = True
            self.data["nodes"].append(n)
            have.add(n["name"])
            self.edit_nodes.append(n["name"])
            if n["type"] in DAG or n.get("isControl"):
                shp = [[s.get("node"), {"curve": "nurbsCurve"}.get(s.get("type"), s.get("type"))]
                       for s in n.get("shapes") or () if s.get("node")]
                self.data.setdefault("outliner", []).append(
                    [n["name"], n.get("parent"), "control" if n.get("isControl") else "group", None, 0, shp, True])
        fed = {}                                       # "@in:<mesh>": what fed mesh.inMesh in the rig (Maya shot export)
        for c in self.data["connections"]:
            if norm_plug(c[4]) == "inMesh":
                fed[c[3]] = c[:3]
        cut = {(d[0], norm_plug(d[1])) for d in (g.get("disconnect") or ())}
        if cut:
            self.data["connections"] = [c for c in self.data["connections"] if (c[3], norm_plug(c[4])) not in cut]
        byname = {n["name"]: n for n in self.data["nodes"]}
        # attributes added in the shot on rig nodes (addAttr on a referenced mesh: sculpt sliders...)
        for node, attrs in (g.get("attrs") or {}).items():
            n = byname.get(node)
            if n is None:                      # a transform the rig file does not need (a mesh's)
                n = {"name": node, "type": "transform", "values": {}, "data": {}, "edit": True}
                self.data["nodes"].append(n)
                byname[node] = n
                have.add(node)
            if not n.get("isControl"):
                n["isControl"], n["attrs"], n["attrsOnly"] = True, {}, True
                n["channelBox"], n["shapes"] = [], []
            for a, m in attrs.items():
                typ = {"bool": "bool", "enum": "enum", "doubleAngle": "angle"}.get(m.get("type"), "double")
                src = next((c for c in g.get("connect") or () if c[3] == node and c[4] == a), None)
                n["values"][a] = float(m.get("value", m.get("default", 0.0)))
                if src is None:
                    n["attrs"][a] = {"plug": a, "comp": -1, "nice": m.get("nice") or a, "type": typ,
                                     "default": float(m.get("default", 0.0)),
                                     **{k: m[k] for k in ("min", "max") if m.get(k) is not None}}
                if isinstance(n.get("channelBox"), list):
                    n["channelBox"].append([a, m.get("nice") or a, "free" if src is None else "connected", False, n["values"][a],
                                            typ, None if src is None else "%s.%s" % (src[0], src[1]), a, -1, None])
        # one added attribute driving another of the same node: what it feeds reads the driver
        drive = {(c[3], c[4]): (c[0], c[1]) for c in g.get("connect") or ()
                 if c[3] in (g.get("attrs") or {}) and c[4] in g["attrs"][c[3]]}
        for c in g.get("connect") or ():
            sn, sp, sc, dn, dp, dc = c[:6]
            if (dn, dp) in drive and sn == dn:
                continue
            for _ in range(32):
                if (sn, sp) not in drive or drive[(sn, sp)][0] != sn:
                    break
                sn, sp = drive[(sn, sp)]
            if len(c) > 6 and sn not in have and dn in have:
                # a rig node toolanim folded away (constant in the rig): its value when the shot was exported
                vals = byname[dn].setdefault("values", {})
                if int(dc) >= 0:
                    cur = vals.get(dp)
                    cur = list(cur) if isinstance(cur, list) else [0.0, 0.0, 0.0]
                    while len(cur) <= int(dc):
                        cur.append(0.0)
                    cur[int(dc)] = c[6]
                    vals[dp] = cur
                else:
                    vals[dp] = c[6]
                continue
            if isinstance(sn, str) and sn.startswith("@in:"):
                if sn[4:] not in fed:
                    self.graph_warnings.append("graph edit: %s has no history in the rig" % sn[4:])
                    continue
                sn, sp, sc = fed[sn[4:]]
            if sn not in have or dn not in have:
                self.graph_warnings.append("graph edit: connection %s.%s -> %s.%s skipped (missing node)" % (sn, sp, dn, dp))
                continue
            sp = (byname[sn].get("plugAlias") or {}).get(sp, sp) if sn in byname else sp   # Maya plug -> toolanim's
            dp = (byname[dn].get("plugAlias") or {}).get(dp, dp) if dn in byname else dp
            self.data["connections"].append([sn, sp, int(sc), dn, dp, int(dc)])

    def cfn(self, n):
        fn = getattr(self, "c_" + n["type"], None)
        if fn is None and n["type"] in self.pass_types:
            return self.c__passthrough
        return fn

    def c__passthrough(self, n):
        self._deformer(n, lambda nm, gi, off, out, desc: self.prog.emit("GEOCOPY", [off, out, desc["n"]]))

    def _reset_state(self):
        self.prog = Program()
        self.vslots = {}
        self.oslots = {}
        self.gslots = {}
        self.topo_cache = {}
        self.warnings = list(self.data.get("warnings", [])) + list(getattr(self, "graph_warnings", []))
        self.record = defaultdict(set)
        self.cur = None
        self.part = None
        self.prealloc = set()
        self.gworld = {}
        self.follicle_binds = []     # mesh follicles the runtime binds on the rest pose
        self.ident = self.prog.valloc(16, np.identity(4))
        self.zero3 = self.prog.valloc(3)

    # ------------------------------------------------------------------ resolution
    def outputs(self, typ):
        return OUTPUTS.get(typ, set())

    def is_output(self, node, plug):
        t = self.nodes[node]["type"]
        base = plug.split("[")[0].split(".")[0]
        return base in self.outputs(t) or plug in self.outputs(t)

    def resolve(self, node, plug, comp=-1, depth=0):
        plug = norm_plug(plug)
        n = self.nodes[node]
        if plug in ("parentMatrix", "parentInverseMatrix"):
            p = n.get("parent")
            if p:
                return ("out", p, "worldMatrix" if plug == "parentMatrix" else "worldInverseMatrix", comp)
            pw = n["values"].get("parentWorld")
            m = np.asarray(pw, float).reshape(4, 4) if pw is not None else np.identity(4)
            if plug == "parentInverseMatrix":
                m = np.linalg.inv(m)
            return ("const", m, None, comp)
        if plug in ("worldMatrix", "worldInverseMatrix") and n["type"] not in DAG:
            # shapes have no transform of their own: world matrix of the parent transform
            p = n.get("parent")
            if p:
                return ("out", p, plug, comp)
            pw = n["values"].get("parentWorld")
            m = np.asarray(pw, float).reshape(4, 4) if pw is not None else np.identity(4)
            return ("const", np.linalg.inv(m) if plug == "worldInverseMatrix" else m, None, comp)
        if self.is_output(node, plug):
            return ("out", node, plug, comp)
        if depth < 64:
            src = self.incoming.get((node, plug, comp))
            if src is None and comp >= 0:
                src = self.incoming.get((node, plug, -1))
                if src is not None:
                    return self.resolve(src[0], src[1], comp if src[2] < 0 else src[2], depth + 1)
            if src is not None:
                return self.resolve(src[0], src[1], src[2], depth + 1)
        return ("val", node, plug, comp)

    # ------------------------------------------------------------------ slots
    def vslot(self, node, plug, size=None, default=None):
        key = (node, plug)
        if key in self.vslots:
            return self.vslots[key][0]
        val = self.nodes[node]["values"].get(plug)
        if isinstance(val, dict):
            val = None
        if size is None:
            size = guess_size(plug, val)
        if val is None:
            for meta in self.nodes[node].get("attrs", {}).values():
                if meta.get("plug") == plug and meta.get("comp", -1) < 0 and meta.get("default") is not None:
                    val = [meta["default"]] if size == 1 else None
            if val is None:
                val = default
        if val is None and size == 16:
            val = np.identity(4)
        if val is None and leaf(plug) in ("scale", "inverseScale", "outputScale", "inputScale", "restScale", "input2"):
            val = [1.0] * size
        o = self.prog.valloc(size, val)
        self.vslots[key] = (o, size)
        return o

    def oslot(self, node, plug, size=None):
        if self.cur is not None and node != self.cur[0]:
            self.record[self.cur].add(("out", node, plug))
        key = (node, plug)
        if key in self.oslots:
            return self.oslots[key][0]
        if size is None:
            size = guess_size(plug)
        o = self.prog.valloc(size, np.identity(4) if size == 16 else None)
        self.oslots[key] = (o, size)
        return o

    def const(self, value):
        a = np.asarray(value, float).reshape(-1)
        return self.prog.valloc(a.size, a)

    def slot_of(self, res, size):
        kind, a, b, comp = res
        if kind == "const":
            o = self.const(a)
        elif kind == "out":
            o = self.oslot(a, b, None if comp >= 0 else size)
        else:
            o = self.vslot(a, b, None if comp >= 0 else size)
        return o + (comp if comp >= 0 else 0)

    def inp(self, node, plug, size=None, default=None):
        """Slot that holds the evaluated input plug of node (alias of its source when connected)."""
        if self.cur is not None:
            self.record[self.cur].add(("in", node, plug))
        val = self.nodes[node]["values"].get(plug)
        if size is None:
            size = guess_size(plug, val if not isinstance(val, dict) else None)
        if (node, plug, -1) in self.incoming:
            res = self.resolve(node, plug, -1)
            if res[0] == "val" and res[1] == node and res[2] == plug:
                return self.vslot(node, plug, size, default)
            if res[0] == "val" and res[3] < 0 and self.comp_in.get((res[1], res[2])):
                # source plug is itself driven per component: go through its component copies
                return self.inp(res[1], res[2], size)
            return self.slot_of(res, size)
        comps = self.comp_in.get((node, plug))
        if comps:
            key = ("cmp", node, plug)
            if key in self.vslots:
                return self.vslots[key][0]
            o = self.vslot(node, plug, size, default)
            self.vslots[key] = (o, size)
            for c, sn, sp, sc in comps:
                res = self.resolve(node, plug, c)
                if res[0] == "val" and res[1] == node and res[2] == plug:
                    continue
                s = self.slot_of(res, 1)
                self.prog.emit("COPY", [s, o + c])
            return o
        return self.vslot(node, plug, size, default)

    def _has(self, node, plug):
        return (node, plug, -1) in self.incoming or plug in self.nodes[node]["values"]

    def ival(self, node, plug, default=0.0):
        v = self.nodes[node]["values"].get(plug, default)
        if isinstance(v, list):
            v = v[0]
        return v

    # ------------------------------------------------------------------ geometry
    def geo_topo(self, g):
        """Store curve/surface topology in D; returns offset (or -1)."""
        if g is None:
            return -1
        key = id(g)
        if key in self.topo_cache:
            return self.topo_cache[key]
        if g["kind"] == "curve":
            p = g["degree"]
            kn = list(g["knots"])
            full = [kn[0]] + kn + [kn[-1]]
            o = self.prog.dput([p, g.get("form", 0), g["n"], len(full)] + full)
        elif g["kind"] == "surface":
            ku = list(g["knotsU"]); kv = list(g["knotsV"])
            fu = [ku[0]] + ku + [ku[-1]]; fv = [kv[0]] + kv + [kv[-1]]
            o = self.prog.dput([g["degreeU"], g["degreeV"], g["nu"], g["nv"], len(fu), len(fv)] + fu + fv)
        else:
            o = -1
        self.topo_cache[key] = o
        return o

    def geo_const(self, g):
        pts = self.blob[g["points"]]
        o = self.prog.galloc(g["n"], pts)
        return o, g

    def ginp(self, node, plug, world_space=False):
        """Returns (G offset, descriptor) of a geometry input plug.
        world_space=True: apply the matrix carried by world plugs (worldMesh / worldSpace)."""
        if self.cur is not None:
            self.record[self.cur].add(("in", node, plug))
        key = ("g", node, plug, world_space)
        if key in self.gslots:
            return self.gslots[key]
        if (node, plug, -1) in self.incoming:
            sn, sp, sc = self.incoming[(node, plug, -1)]
            sp = norm_plug(sp)
            res = self.gout_get(sn, sp)
            if res is not None:
                if world_space and sp in ("worldMesh", "worldSpace", "worldLattice") and sn in self.nodes:
                    if sn not in self.gworld:
                        self.gworld[sn] = self.parent_world(self.nodes[sn])
                    wo = self.prog.galloc(res[1]["n"])
                    self.prog.emit("GEOXFORM", [res[0], wo, res[1]["n"], self.gworld[sn], 0])
                    res = (wo, res[1])
                self.gslots[key] = res
                return res
        v = self.nodes[node]["values"].get(plug)
        if isinstance(v, dict) and v.get("geo"):
            gd = v["geo"]
            pts = self.blob[gd["points"]]
            if world_space and gd.get("world"):
                W = np.asarray(gd["world"], float).reshape(4, 4)
                pts = pts @ W[:3, :3] + W[3, :3]
            res = (self.prog.galloc(gd["n"], pts), gd)
            self.gslots[key] = res
            return res
        self.warnings.append("missing geometry %s.%s" % (node, plug))
        return None

    def gmatrix_in(self, node, plug, depth=0):
        """Slot of the world matrix carried by the geometry arriving at node.plug (None = identity)."""
        if depth > 200:
            return None
        if (node, plug, -1) in self.incoming:
            sn, sp, sc = self.incoming[(node, plug, -1)]
            sp = norm_plug(sp)
            n = self.nodes.get(sn)
            if n is None:
                return None
            t = n["type"]
            if t in SHAPE_OUT:
                if sp == SHAPE_OUT[t][2]:
                    if sn not in self.gworld:
                        self.gworld[sn] = self.parent_world(n)
                    return self.gworld[sn]
                return None
            if t in ("geoPass", "transformGeometry"):
                return self.gmatrix_in(sn, "inputGeometry", depth + 1)
            if sp.startswith("outputGeometry["):
                return self.gmatrix_in(sn, "input[%s].inputGeometry" % sp[15:sp.index("]")], depth + 1)
            return None
        v = self.nodes[node]["values"].get(plug)
        if isinstance(v, dict) and v.get("geo") and v["geo"].get("world"):
            k = ("gwc", node, plug)
            if k not in self.vslots:
                self.vslots[k] = (self.const(v["geo"]["world"]), 16)
            return self.vslots[k][0]
        return None

    def gdesc_in(self, node, plug, depth=0):
        if depth > 200:
            return None
        if (node, plug, -1) in self.incoming:
            sn, sp, sc = self.incoming[(node, plug, -1)]
            return self.gdesc(sn, norm_plug(sp), depth + 1)
        v = self.nodes[node]["values"].get(plug)
        if isinstance(v, dict) and v.get("geo"):
            return v["geo"]
        return None

    def gdesc(self, node, plug, depth=0):
        """Infer the descriptor (point count, topology) of a geometry output without compiling."""
        k = ("go", node, plug)
        if k in self.gslots:
            return self.gslots[k][1]
        n = self.nodes.get(node)
        if n is None:
            return None
        t = n["type"]
        if t in SHAPE_OUT:
            return n["data"].get("geo") or self.gdesc_in(node, SHAPE_OUT[t][0], depth)
        if t == "geoPass" or t == "transformGeometry":
            return self.gdesc_in(node, "inputGeometry", depth)
        if t == "curveFromMeshEdge":
            return n["data"]["curve"]
        if plug.startswith("outputGeometry["):
            gi = plug[15:plug.index("]")]
            return self.gdesc_in(node, "input[%s].inputGeometry" % gi, depth)
        return None

    def gout_get(self, node, plug):
        if self.cur is not None and node != self.cur[0]:
            self.record[self.cur].add(("out", node, plug))
        k = ("go", node, plug)
        if k in self.gslots:
            return self.gslots[k]
        desc = self.gdesc(node, plug)
        if desc is None:
            return None
        off = self.prog.galloc(desc["n"])
        self.gslots[k] = (off, desc)
        self.prealloc.add(k)
        return self.gslots[k]

    def gout_set(self, node, plug, off, desc):
        """Producer writes its result: if a consumer already reserved the slot, copy into it."""
        k = ("go", node, plug)
        if k in self.gslots and k in self.prealloc:
            dst = self.gslots[k][0]
            if dst != off:
                self.prog.emit("GEOCOPY", [off, dst, desc["n"]])
            self.prealloc.discard(k)
            return
        self.gslots[k] = (off, desc)

    # ------------------------------------------------------------------ ordering (by node parts)
    GEO_DEFORMERS = {"skinCluster", "blendShape", "cluster", "softMod", "ffd", "tweak", "wire", "shrinkWrap",
                     "tension", "textureDeformer", "deltaMush", "wrap", "nonLinear"}
    LOCAL_PLUGS = {"translate", "rotate", "scale", "rotateOrder", "rotateAxis", "shear", "rotatePivot",
                   "rotatePivotTranslate", "scalePivot", "scalePivotTranslate", "jointOrient",
                   "segmentScaleCompensate", "inverseScale"}

    def parts(self, n):
        t = n["type"]
        if t in DAG or t in SHAPE_OUT:
            return ["local", "world"]
        if t in self.GEO_DEFORMERS:
            return ["g%d" % gi for gi in n["data"].get("geoIndices", [0])] or ["g0"]
        return [None]

    def part_of_output(self, node, plug):
        n = self.nodes[node]
        t = n["type"]
        if t in DAG:
            return "local" if plug in ("matrix", "inverseMatrix") else "world"
        if t in SHAPE_OUT:
            return "local" if plug == SHAPE_OUT[t][1] else "world"
        if t in self.GEO_DEFORMERS:
            if plug.startswith("outputGeometry["):
                return "g" + plug[15:plug.index("]")]
            return self.parts(n)[0]
        return None

    def part_of_input(self, node, plug):
        n = self.nodes[node]
        t = n["type"]
        if t in DAG:
            return "local" if plug in self.LOCAL_PLUGS else "world"
        if t in SHAPE_OUT:
            return "local"
        if t in self.GEO_DEFORMERS:
            if plug.startswith("input[") and plug.endswith("inputGeometry"):
                return "g" + plug[6:plug.index("]")]
            if plug.startswith("liveTarget"):
                return "g" + plug[10:plug.index("_")]
            if plug.startswith("geomMatrix["):
                return "g" + plug[11:plug.index("]")]
        return None

    def deps(self):
        d = defaultdict(set)
        for part, reads in self.reads.items():
            for kind, node, plug in reads:
                if node not in self.nodes:
                    continue
                if kind == "out":
                    srcs = [(node, plug)]
                else:
                    srcs = []
                    if (node, plug, -1) in self.incoming:
                        r = self.resolve(node, plug, -1)
                        if r[0] == "out":
                            srcs.append((r[1], r[2]))
                        elif r[0] == "val" and r[3] < 0:
                            for c2, sn2, sp2, sc2 in self.comp_in.get((r[1], r[2]), ()):
                                r2 = self.resolve(r[1], r[2], c2)
                                if r2[0] == "out":
                                    srcs.append((r2[1], r2[2]))
                    for c_, sn, sp, sc in self.comp_in.get((node, plug), ()):
                        r = self.resolve(node, plug, c_)
                        if r[0] == "out":
                            srcs.append((r[1], r[2]))
                for sn, sp in srcs:
                    sp = norm_plug(sp)
                    if sn not in self.nodes:
                        continue
                    sp_part = self.part_of_output(sn, sp)
                    if (sn, sp_part) != part:
                        d[part].add((sn, sp_part))
        for n in self.nodes.values():
            nm = n["name"]
            if n["type"] in DAG or n["type"] in SHAPE_OUT:
                d[(nm, "world")].add((nm, "local"))
        return d

    def _record_reads(self):
        """Dry compile in arbitrary order, recording which plugs each part reads."""
        self.reads = defaultdict(set)
        for n in self.nodes.values():
            fn = self.cfn(n)
            if fn is None:
                continue
            for part in self.parts(n):
                self.cur = (n["name"], part)
                self.part = part
                try:
                    fn(n)
                except Exception:
                    pass
        self.cur = None
        self.reads = dict(self.record)
        saved = self.reads
        warnings = self.warnings
        self._reset_state()
        self.warnings = [w for w in warnings if not w.startswith("missing geometry")]
        self.reads = saved

    def order(self):
        """Topological order of node parts. Strongly connected components (real cycles, e.g. sticky
        clusters driven by the mesh they deform) are kept contiguous; self.scc_groups lists them so the
        runtime can iterate them to their fixed point inside a single evaluation."""
        deps = self.deps()
        self._deps_last = deps            # reused by the runtime's dirty propagation
        names = [(n["name"], p) for n in self.nodes.values() for p in self.parts(n)]
        nameset = set(names)
        dl = {n: [x for x in deps.get(n, ()) if x[0] in self.nodes and x in nameset and x != n] for n in names}
        # Tarjan (iterative)
        index = {}; low = {}; onst = set(); st = []; comps = []; cnt = 0
        for root in names:
            if root in index:
                continue
            work = [(root, 0)]
            while work:
                v, i = work.pop()
                if i == 0:
                    index[v] = low[v] = cnt; cnt += 1
                    st.append(v); onst.add(v)
                recurse = False
                ds = dl[v]
                while i < len(ds):
                    w = ds[i]; i += 1
                    if w not in index:
                        work.append((v, i)); work.append((w, 0)); recurse = True
                        break
                    elif w in onst:
                        low[v] = min(low[v], index[w])
                if recurse:
                    continue
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = st.pop(); onst.discard(w); comp.append(w)
                        if w == v:
                            break
                    comps.append(comp)
                if work:
                    u = work[-1][0]
                    low[u] = min(low[u], low[v])
        # Tarjan emits components in reverse topological order of the "depends on" graph = deps first
        out = []
        self.scc_groups = []
        for comp in comps:
            if len(comp) == 1:
                out.append(comp[0])
                continue
            # inside a cycle: Kahn on the internal edges, breaking ties by fewest pending inputs
            cs = set(comp)
            indeg = {n: sum(1 for x in dl[n] if x in cs) for n in comp}
            users = defaultdict(list)
            for n in comp:
                for x in dl[n]:
                    if x in cs:
                        users[x].append(n)
            left = set(comp); seq = []
            while left:
                ready = [n for n in left if indeg[n] == 0]
                k = min(ready) if ready else min(left, key=lambda n: (indeg[n], n))
                left.discard(k); seq.append(k)
                for u in users[k]:
                    indeg[u] -= 1
            self.scc_groups.append((len(out), len(out) + len(seq)))
            out.extend(seq)
        self.cycle_parts = [x for a_, b_ in self.scc_groups for x in out[a_:b_]]
        if self.scc_groups:
            self.warnings.append("cycles: %d groups / %d parts iterated to a fixed point" %
                                 (len(self.scc_groups), len(self.cycle_parts)))
        return out

    # ------------------------------------------------------------------ compile
    def compile(self):
        self.point_conns = defaultdict(list)
        for (node, plug, comp) in list(self.incoming):
            for pre, add in (("controlPoints[", 0), ("pnts[", 1)):
                if plug.startswith(pre) and "]" in plug:
                    idx = int(plug[len(pre):plug.index("]")])
                    e = (plug[:plug.index("]") + 1], idx, add)
                    if e not in self.point_conns[node]:
                        self.point_conns[node].append(e)
        self.display_nodes = {d["node"] for d in self.data.get("display", []) if d.get("node")}
        self.world_needed = {d["node"] for d in self.data.get("display", []) if d.get("node")}
        for (dn, dp, dc), (sn, sp, sc) in self.incoming.items():
            if norm_plug(sp) in ("worldMesh", "worldSpace", "worldLattice"):
                self.world_needed.add(sn)
        self._record_reads()
        unsupported = defaultdict(int)
        self._order_cache = self.order()
        gstart = {a_: b_ for a_, b_ in self.scc_groups}
        gend = {}
        self.repeat_ranges = []
        self.part_pc = []          # (node, part, first pc, end pc): the code of every part, in program order
        _pc0 = None
        for k, (name, part) in enumerate(self._order_cache):
            if _pc0 is not None:
                self.part_pc.append(_pc0 + (len(self.prog.P),))
            _pc0 = (name, part, len(self.prog.P))
            if k in gstart:
                gend[gstart[k]] = len(self.prog.P)
            if k in gend:
                self.repeat_ranges.append((gend.pop(k), len(self.prog.P)))
            n = self.nodes[name]
            fn = self.cfn(n)
            if fn is None or fn == self.c__passthrough:
                if fn is not None:
                    self.part = part
                    self.prog.owner = name
                    fn(n)
                if part in (None, "local", "g0"):
                    unsupported[n["type"]] += 1
                continue
            self.part = part
            self.prog.owner = name
            try:
                fn(n)
            except Exception as e:
                import traceback
                traceback.print_exc()
                self.warnings.append("compile %s (%s): %s" % (name, n["type"], e))
        if _pc0 is not None:
            self.part_pc.append(_pc0 + (len(self.prog.P),))
        for k in list(gend):
            self.repeat_ranges.append((gend.pop(k), len(self.prog.P)))
        self.repeat_ranges = [r for r in self.repeat_ranges if r[1] > r[0]]
        if unsupported:
            self.warnings.append("unsupported: %s" % dict(unsupported))
        return self.finish()

    def finish(self):
        p = self.prog
        res = {
            "P": np.asarray(p.P, np.int64), "V": np.asarray(p.V, np.float64), "G": np.asarray(p.G, np.float64),
            "D": np.asarray(p.D if p.D else [0.0], np.float64), "I": np.asarray(p.I if p.I else [0], np.int64),
            "nops": p.nops,
        }
        return res

    # ------------------------------------------------------------------ node compilers
    def parent_world(self, n):
        p = n.get("parent")
        if p:
            return self.oslot(p, "worldMatrix", 16)
        pw = n["values"].get("parentWorld")
        return self.const(pw) if pw is not None else self.ident

    def c_transform(self, n, joint=0):
        nm = n["name"]
        mode = 1 if self.part == "local" else 2
        a = [self.inp(nm, "translate", 3), self.inp(nm, "rotate", 3), self.inp(nm, "scale", 3, [1, 1, 1]),
             self.inp(nm, "rotateOrder", 1), self.inp(nm, "rotateAxis", 3), self.inp(nm, "shear", 3),
             self.inp(nm, "rotatePivot", 3), self.inp(nm, "rotatePivotTranslate", 3), self.inp(nm, "scalePivot", 3),
             self.inp(nm, "scalePivotTranslate", 3), self.inp(nm, "offsetParentMatrix", 16),
             self.inp(nm, "inheritsTransform", 1, 1.0), self.parent_world(n),
             self.oslot(nm, "matrix", 16), self.oslot(nm, "inverseMatrix", 16), self.oslot(nm, "worldMatrix", 16),
             self.oslot(nm, "worldInverseMatrix", 16), joint]
        if joint:
            a += [self.inp(nm, "jointOrient", 3), self.inp(nm, "segmentScaleCompensate", 1, 1.0),
                  self.inp(nm, "inverseScale", 3, [1, 1, 1])]
        else:
            a += [self.zero3, self.zero3, self.zero3]
        self.prog.emit("TRANSFORM", a + [mode])

    def c_joint(self, n):
        self.c_transform(n, 1)

    def c_multiplyDivide(self, n):
        nm = n["name"]
        self.prog.emit("MULTDIV", [self.inp(nm, "input1", 3), self.inp(nm, "input2", 3, [1, 1, 1]),
                                   self.inp(nm, "operation", 1, 1.0), self.oslot(nm, "output", 3)])

    def _array_plugs(self, nm, base):
        keys = set()
        for k in self.nodes[nm]["values"]:
            if k.startswith(base + "["):
                keys.add(k)
        idx_in = getattr(self, "_plugs_by_node", None)
        if idx_in is None:          # destination plugs per node (incoming / component connections), built once
            idx_in = self._plugs_by_node = defaultdict(set)
            for (dn, dp, dc) in self.incoming:
                idx_in[dn].add(dp)
            for (dn, dp) in self.comp_in:
                idx_in[dn].add(dp)
        for dp in idx_in.get(nm, ()):
            if dp.startswith(base + "["):
                keys.add(dp)
        def idx(k):
            try:
                return int(k[len(base) + 1:k.index("]")])
            except ValueError:
                return 0
        return sorted((k for k in keys if "." not in k[len(base):] or k.endswith("]")), key=idx)

    def c_plusMinusAverage(self, n):
        nm = n["name"]
        ins = []
        for base, size in (("input1D", 1), ("input2D", 2), ("input3D", 3)):
            ins.append([self.inp(nm, k, size) for k in self._array_plugs(nm, base)])
        a = [self.inp(nm, "operation", 1, 1.0), self.oslot(nm, "output1D", 1), self.oslot(nm, "output2D", 2),
             self.oslot(nm, "output3D", 3), len(ins[0]), len(ins[1]), len(ins[2])] + ins[0] + ins[1] + ins[2]
        self.prog.emit("PMA", a)

    def c_reverse(self, n):
        nm = n["name"]
        self.prog.emit("REVERSE", [self.inp(nm, "input", 3), self.oslot(nm, "output", 3)])

    def c_condition(self, n):
        nm = n["name"]
        self.prog.emit("CONDITION", [self.inp(nm, "firstTerm", 1), self.inp(nm, "secondTerm", 1), self.inp(nm, "operation", 1),
                                     self.inp(nm, "colorIfTrue", 3), self.inp(nm, "colorIfFalse", 3), self.oslot(nm, "outColor", 3)])

    def c_blendColors(self, n):
        nm = n["name"]
        self.prog.emit("BLENDCOLORS", [self.inp(nm, "color1", 3), self.inp(nm, "color2", 3), self.inp(nm, "blender", 1, 0.5),
                                       self.oslot(nm, "output", 3)])

    def c_blendTwoAttr(self, n):
        nm = n["name"]
        ins = [self.inp(nm, "input[0]", 1, 0.0), self.inp(nm, "input[1]", 1, 0.0)]
        self.prog.emit("BLENDTWO", [self.inp(nm, "attributesBlender", 1), self.oslot(nm, "output", 1), 2] + ins)

    def c_clamp(self, n):
        nm = n["name"]
        self.prog.emit("CLAMP", [self.inp(nm, "input", 3), self.inp(nm, "min", 3), self.inp(nm, "max", 3), self.oslot(nm, "output", 3)])

    def c_setRange(self, n):
        nm = n["name"]
        self.prog.emit("SETRANGE", [self.inp(nm, "value", 3), self.inp(nm, "min", 3), self.inp(nm, "max", 3),
                                    self.inp(nm, "oldMin", 3), self.inp(nm, "oldMax", 3), self.oslot(nm, "outValue", 3)])

    def c_remapValue(self, n):
        nm = n["name"]
        pts = sorted(n["data"].get("valueCurve") or [[0, 0, 1], [1, 1, 1]])
        o = self.prog.dput([x for p in pts for x in p])
        self.prog.emit("REMAP", [self.inp(nm, "inputValue", 1), self.inp(nm, "inputMin", 1), self.inp(nm, "inputMax", 1, 1.0),
                                 self.inp(nm, "outputMin", 1), self.inp(nm, "outputMax", 1, 1.0), self.oslot(nm, "outValue", 1), o, len(pts)])

    def c_unitConversion(self, n):
        nm = n["name"]
        size = 1
        if (nm, "input", -1) in self.incoming:
            res = self.resolve(nm, "input", -1)
            if res[3] < 0 and res[0] in ("out", "val"):
                key = (res[1], res[2])
                if res[0] == "out" and key in self.oslots:
                    size = self.oslots[key][1]
                elif res[0] == "val" and key in self.vslots:
                    size = self.vslots[key][1]
                else:
                    v = self.nodes[res[1]]["values"].get(res[2]) if res[0] == "val" else None
                    size = guess_size(res[2], v if isinstance(v, list) else None)
                if size not in (1, 3):
                    size = 1
        self.prog.emit("UNITCONV", [self.inp(nm, "input", size), self.inp(nm, "conversionFactor", 1, 1.0), self.oslot(nm, "output", size), size])

    def c_addDoubleLinear(self, n):
        nm = n["name"]
        self.prog.emit("ADL", [self.inp(nm, "input1", 1), self.inp(nm, "input2", 1), self.oslot(nm, "output", 1)])

    def c_multDoubleLinear(self, n):
        nm = n["name"]
        self.prog.emit("MDL", [self.inp(nm, "input1", 1), self.inp(nm, "input2", 1, 1.0), self.oslot(nm, "output", 1)])

    def c_distanceBetween(self, n):
        nm = n["name"]
        self.prog.emit("DISTANCE", [self.inp(nm, "point1", 3), self.inp(nm, "inMatrix1", 16), self.inp(nm, "point2", 3),
                                    self.inp(nm, "inMatrix2", 16), self.oslot(nm, "distance", 1)])

    # Maya's "DL" variants (double linear, used by AdvancedSkeleton rigs) compute the same thing
    def c_multDL(self, n):
        self.c_multDoubleLinear(n)

    def c_addDL(self, n):
        self.c_addDoubleLinear(n)

    def c_distanceBetweenDL(self, n):
        self.c_distanceBetween(n)

    def c_vectorProduct(self, n):
        nm = n["name"]
        self.prog.emit("VECPROD", [self.inp(nm, "input1", 3), self.inp(nm, "input2", 3), self.inp(nm, "matrix", 16),
                                   self.inp(nm, "operation", 1, 1.0), self.inp(nm, "normalizeOutput", 1), self.oslot(nm, "output", 3)])

    def c_pointMatrixMult(self, n):
        nm = n["name"]
        if (nm, "vectorMultiply", -1) in self.incoming:
            self.warnings.append("pointMatrixMult %s: animated vectorMultiply read at its exported value" % nm)
        op = 3.0 if self.ival(nm, "vectorMultiply", 0) else 4.0        # vectorProduct: vector / point matrix product
        self.prog.emit("VECPROD", [self.inp(nm, "inPoint", 3), self.zero3, self.inp(nm, "inMatrix", 16),
                                   self.prog.valloc(1, op), self.prog.valloc(1, 0.0), self.oslot(nm, "output", 3)])

    def c_choice(self, n):
        nm = n["name"]
        ins = [self.inp(nm, k, 1) for k in self._array_plugs(nm, "input")]
        self.prog.emit("CHOICE", [self.inp(nm, "selector", 1), self.oslot(nm, "output", 1), 1, len(ins)] + ins)

    def c_multMatrix(self, n):
        nm = n["name"]
        ins = [self.inp(nm, k, 16) for k in self._array_plugs(nm, "matrixIn")]
        self.prog.emit("MULTMATRIX", [self.oslot(nm, "matrixSum", 16), len(ins)] + ins)

    def c_wtAddMatrix(self, n):
        nm = n["name"]
        idx = sorted({int(k[9:k.index("]")]) for k in list(n["values"]) + [d[1] for d in self.incoming if d[0] == nm]
                      if k.startswith("wtMatrix[")})
        a = []
        for i in idx:
            a += [self.inp(nm, "wtMatrix[%d].matrixIn" % i, 16), self.inp(nm, "wtMatrix[%d].weightIn" % i, 1)]
        self.prog.emit("WTADDMATRIX", [self.oslot(nm, "matrixSum", 16), len(idx)] + a)

    def c_inverseMatrix(self, n):
        nm = n["name"]
        self.prog.emit("INVMATRIX", [self.inp(nm, "inputMatrix", 16), self.oslot(nm, "outputMatrix", 16)])

    def c_decomposeMatrix(self, n):
        nm = n["name"]
        self.prog.emit("DECOMPOSE", [self.inp(nm, "inputMatrix", 16), self.inp(nm, "inputRotateOrder", 1),
                                     self.oslot(nm, "outputTranslate", 3), self.oslot(nm, "outputRotate", 3),
                                     self.oslot(nm, "outputScale", 3), self.oslot(nm, "outputQuat", 4), self.oslot(nm, "outputShear", 3)])

    def c_composeMatrix(self, n):
        nm = n["name"]
        self.prog.emit("COMPOSE", [self.inp(nm, "inputTranslate", 3), self.inp(nm, "inputRotate", 3), self.inp(nm, "inputScale", 3, [1, 1, 1]),
                                   self.inp(nm, "inputQuat", 4, [0, 0, 0, 1]), self.inp(nm, "inputRotateOrder", 1),
                                   self.inp(nm, "useEulerRotation", 1, 1.0), self.inp(nm, "inputShear", 3), self.oslot(nm, "outputMatrix", 16)])

    def c_pickMatrix(self, n):
        nm = n["name"]
        self.prog.emit("PICKMATRIX", [self.inp(nm, "inputMatrix", 16), self.inp(nm, "useTranslate", 1, 1.0), self.inp(nm, "useRotate", 1, 1.0),
                                      self.inp(nm, "useScale", 1, 1.0), self.inp(nm, "useShear", 1, 1.0), self.oslot(nm, "outputMatrix", 16)])

    def c_blendMatrix(self, n):
        nm = n["name"]
        idx = sorted({int(k[7:k.index("]")]) for k in list(n["values"]) + [d[1] for d in self.incoming if d[0] == nm]
                      if k.startswith("target[")})
        a = []
        for i in idx:
            p = "target[%d]." % i
            a += [self.inp(nm, p + "targetMatrix", 16), self.inp(nm, p + "weight", 1, 1.0), self.inp(nm, p + "scaleWeight", 1, 1.0),
                  self.inp(nm, p + "translateWeight", 1, 1.0), self.inp(nm, p + "rotateWeight", 1, 1.0), self.inp(nm, p + "shearWeight", 1, 1.0)]
        self.prog.emit("BLENDMATRIX", [self.inp(nm, "inputMatrix", 16), self.oslot(nm, "outputMatrix", 16), len(idx)] + a)

    def c_aimMatrix(self, n):
        nm = n["name"]
        self.prog.emit("AIMMATRIX", [self.inp(nm, "inputMatrix", 16), self.inp(nm, "primary.primaryTargetMatrix", 16) if (nm, "primary.primaryTargetMatrix", -1) in self.incoming else self.inp(nm, "primaryTargetMatrix", 16),
                                     self.inp(nm, "primary.primaryInputAxis", 3, [1, 0, 0]) if "primary.primaryInputAxis" in n["values"] else self.inp(nm, "primaryInputAxis", 3, [1, 0, 0]),
                                     self.inp(nm, "primary.primaryMode", 1, 1.0) if "primary.primaryMode" in n["values"] else self.inp(nm, "primaryMode", 1, 1.0),
                                     self.inp(nm, "primary.primaryTargetVector", 3, [1, 0, 0]) if "primary.primaryTargetVector" in n["values"] else self.inp(nm, "primaryTargetVector", 3, [1, 0, 0]),
                                     self.inp(nm, "secondary.secondaryTargetMatrix", 16) if (nm, "secondary.secondaryTargetMatrix", -1) in self.incoming else self.inp(nm, "secondaryTargetMatrix", 16),
                                     self.inp(nm, "secondary.secondaryInputAxis", 3, [0, 1, 0]) if "secondary.secondaryInputAxis" in n["values"] else self.inp(nm, "secondaryInputAxis", 3, [0, 1, 0]),
                                     self.inp(nm, "secondary.secondaryMode", 1, 0.0) if "secondary.secondaryMode" in n["values"] else self.inp(nm, "secondaryMode", 1, 0.0),
                                     self.inp(nm, "secondary.secondaryTargetVector", 3, [0, 1, 0]) if "secondary.secondaryTargetVector" in n["values"] else self.inp(nm, "secondaryTargetVector", 3, [0, 1, 0]),
                                     self.oslot(nm, "outputMatrix", 16), self.inp(nm, "envelope", 1, 1.0)])

    def c_quatToEuler(self, n):
        nm = n["name"]
        self.prog.emit("QUAT2EULER", [self.inp(nm, "inputQuat", 4, [0, 0, 0, 1]), self.inp(nm, "inputRotateOrder", 1), self.oslot(nm, "outputRotate", 3)])

    def c_eulerToQuat(self, n):
        nm = n["name"]
        self.prog.emit("EULER2QUAT", [self.inp(nm, "inputRotate", 3), self.inp(nm, "inputRotateOrder", 1), self.oslot(nm, "outputQuat", 4)])

    def c_blendWeighted(self, n):
        nm = n["name"]
        keys = self._array_plugs(nm, "input")
        a = []
        for k in keys:
            i = k[6:-1]
            a += [self.inp(nm, k, 1), self.inp(nm, "weight[%s]" % i, 1, 1.0)]
        self.prog.emit("BLENDWEIGHTED", [self.oslot(nm, "output", 1), len(keys)] + a)

    def _curve_data(self, cd):
        rows = []
        for t, v, it, ot, isl, osl in cd["keys"]:
            rows += [t, v, isl, osl, 1.0 if ot == "step" else 0.0]
        return self.prog.dput(rows), len(cd["keys"]), INF.get(cd.get("pre"), 0), INF.get(cd.get("post"), 0)

    def c_animCurveU(self, n):
        nm = n["name"]
        o, k, pre, post = self._curve_data(n["data"]["curve"])
        self.prog.emit("ANIMCURVE", [self.inp(nm, "input", 1), self.oslot(nm, "output", 1), o, k, pre, post])

    def c_pairBlend(self, n):
        nm = n["name"]
        self.prog.emit("PAIRBLEND", [self.inp(nm, "inTranslate1", 3), self.inp(nm, "inTranslate2", 3), self.inp(nm, "inRotate1", 3),
                                     self.inp(nm, "inRotate2", 3), self.inp(nm, "weight", 1, 1.0), self.oslot(nm, "outTranslate", 3),
                                     self.oslot(nm, "outRotate", 3), self.inp(nm, "rotInterpolation", 1)])

    # ---- constraints
    def _targets(self, n, extra=()):
        nm = n["name"]
        out = []
        for t in n["data"].get("targets", []):
            p = "target[%d]." % t["index"]
            row = [self.inp(nm, p + "tw", 16), self.inp(nm, p + "targetWeight", 1, 1.0)]
            for e in extra:
                if e == "offT":
                    row.append(self.inp(nm, p + "targetOffsetTranslate", 3))
                elif e == "offR":
                    row.append(self.inp(nm, p + "targetOffsetRotate", 3))
                elif e == "pivot":
                    row.append(self.prog.dput(t.get("pivot", [0, 0, 0])))
                elif e == "rp":        # live target rotate pivot (cluster handles keep their position there)
                    row.append(self.inp(nm, p + "targetRotatePivot", 3, [0.0, 0.0, 0.0]))
            out.append(row)
        return out

    def c_parentConstraint(self, n):
        nm = n["name"]
        tg = self._targets(n, ("offT", "offR", "rp"))
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "constraintRotatePivot", 3),
             self.inp(nm, "constraintRotateTranslate", 3), self.inp(nm, "constraintJointOrient", 3),
             self.inp(nm, "constraintRotateOrder", 1), self.inp(nm, "restTranslate", 3), self.inp(nm, "restRotate", 3),
             self.oslot(nm, "constraintTranslate", 3), self.oslot(nm, "constraintRotate", 3), len(tg)]
        for r in tg:
            a += r
        self.prog.emit("PARENTCON", a)

    def c_pointConstraint(self, n):
        nm = n["name"]
        tg = self._targets(n, ("pivot",))
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "constraintRotatePivot", 3),
             self.inp(nm, "constraintRotateTranslate", 3), self.inp(nm, "offset", 3), self.inp(nm, "restTranslate", 3),
             self.oslot(nm, "constraintTranslate", 3), len(tg)]
        for r in tg:
            a += r
        self.prog.emit("POINTCON", a)

    def c_orientConstraint(self, n):
        nm = n["name"]
        tg = self._targets(n)
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "constraintJointOrient", 3),
             self.inp(nm, "constraintRotateOrder", 1), self.inp(nm, "offset", 3), self.inp(nm, "restRotate", 3),
             self.oslot(nm, "constraintRotate", 3), len(tg)]
        for r in tg:
            a += r
        self.prog.emit("ORIENTCON", a)

    def c_scaleConstraint(self, n):
        nm = n["name"]
        tg = self._targets(n)
        # constraintScaleCompensate (wired from the joint's segmentScaleCompensate): Maya multiplies the result by
        # the constrained joint's inverseScale so the joint's own SSC does not cancel the target's scale
        owner = next((c[0] for c in self.data["connections"] if c[3] == nm and c[4] == "constraintScaleCompensate"), None)
        isc = self.inp(owner, "inverseScale", 3, [1, 1, 1]) if owner else self.const([1.0, 1.0, 1.0])
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "offset", 3, [1, 1, 1]),
             self.inp(nm, "restScale", 3, [1, 1, 1]), self.oslot(nm, "constraintScale", 3),
             self.inp(nm, "constraintScaleCompensate", 1, 0.0), isc, len(tg)]
        for r in tg:
            a += r
        self.prog.emit("SCALECON", a)

    def _mesh_tris(self, src, desc):
        """(triangles, polygon of each triangle) of a mesh plug: from its geometry or the display mesh it ends in."""
        def read(g):
            tris = self.blob[g["tris"]].astype(np.int64).reshape(-1)
            face = np.arange(len(tris) // 3)
            if isinstance(g.get("polyCounts"), str):
                pc = self.blob[g["polyCounts"]].astype(np.int64).reshape(-1)
                tf = np.repeat(np.arange(len(pc)), np.maximum(pc - 2, 0))      # n-gon = n-2 triangles, in order
                face = tf if len(tf) == len(face) else face
            return tris, face
        if isinstance(desc.get("tris"), str):
            return read(desc)
        for dm in self.data.get("display", []):
            if (dm["name"] == src or dm.get("node") == src) and dm["geo"]["n"] == desc["n"] \
                    and isinstance(dm["geo"].get("tris"), str):
                return read(dm["geo"])
        return None, None

    def c_normalConstraint(self, n):
        """Aims along the normal of the target meshes at their closest point: an aimConstraint whose targets are
        the object's own position plus each normal."""
        nm = n["name"]
        src = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "constraintTranslate", 3),
               self.inp(nm, "constraintRotatePivot", 3), self.inp(nm, "constraintRotateTranslate", 3)]
        tg = []
        for t in n["data"].get("targets", []):
            p = "target[%d]." % t["index"]
            g = self.ginp(nm, p + "targetGeometry")
            tris, face = self._mesh_tris(self.incoming.get((nm, p + "targetGeometry", -1), (None,))[0], g[1]) if g else (None, None)
            if tris is None:
                self.warnings.append("normalConstraint %s: no target mesh" % nm)
                continue
            m = self.prog.valloc(16, np.identity(4))
            self.prog.emit("NEARNORMAL", [g[0], g[1]["n"], self.prog.iput(tris), len(tris) // 3] + src + [
                m, self.prog.iput(face), self.gmatrix_in(nm, p + "targetGeometry") or self.ident])
            tg.append([m, self.inp(nm, p + "targetWeight", 1, 1.0)])
        self._aim(n, tg, self.zero3)

    def c_aimConstraint(self, n):
        self._aim(n, self._targets(n), None)

    def _aim(self, n, tg, offset):
        nm = n["name"]
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), self.inp(nm, "constraintTranslate", 3),
             self.inp(nm, "constraintRotatePivot", 3), self.inp(nm, "constraintRotateTranslate", 3),
             self.inp(nm, "constraintJointOrient", 3), self.inp(nm, "constraintRotateOrder", 1),
             self.inp(nm, "aimVector", 3, [1, 0, 0]), self.inp(nm, "upVector", 3, [0, 1, 0]), self.inp(nm, "worldUpType", 1),
             self.inp(nm, "worldUpVector", 3, [0, 1, 0]), self.inp(nm, "worldUpMatrix", 16),
             self.inp(nm, "offset", 3) if offset is None else offset,
             self.inp(nm, "restRotate", 3), self.oslot(nm, "constraintRotate", 3), len(tg)]
        for r in tg:
            a += r
        if offset is not None:
            a.append(1)
        self.prog.emit("AIMCON", a)

    def c_poleVectorConstraint(self, n):
        nm = n["name"]
        start = None
        for (dn, dp, dc), (sn, sp, sc) in self.incoming.items():
            if sn == nm and dp == "poleVector" and (dn + "__ik") in self.nodes:
                start = self.nodes[dn + "__ik"]["data"]["chainNames"][0]
        if start is None:
            for (dn, dp, dc), (sn, sp, sc) in self.incoming.items():
                if sn == nm and dp.startswith("poleVector") and (dn + "__ik") in self.nodes:
                    start = self.nodes[dn + "__ik"]["data"]["chainNames"][0]
        tg = self._targets(n)
        st = self.inp(start, "translate", 3) if start else self.zero3
        spw = self.parent_world(self.nodes[start]) if start else self.ident
        a = [self.inp(nm, "constraintParentInverseMatrix", 16), st, spw, self.inp(nm, "restTranslate", 3),
             self.oslot(nm, "constraintTranslate", 3), len(tg)]
        for r in tg:
            a += r
        self.prog.emit("POLECON", a)

    # ---- IK
    def _joint_record(self, j, rest):
        v = self.nodes[j]["values"]
        ra = v.get("rotateAxis", [0, 0, 0]); jo = v.get("jointOrient", [0, 0, 0]); ro = v.get("rotateOrder", 0)
        return self.prog.dput(list(ra) + list(jo) + [ro] + list(rest))

    def _ik_root_world(self, n):
        """Live parent world of the chain start (exporter may have baked a rest value)."""
        j0 = n["data"]["chainNames"][0]
        if j0 in self.nodes and self.nodes[j0].get("parent"):
            return self.oslot(self.nodes[j0]["parent"], "worldMatrix", 16)
        return self.inp(n["name"], "rootParentWorld", 16)

    def _ik_handle_parent_world(self, n):
        h = n["name"][:-4] if n["name"].endswith("__ik") else None
        if h and h in self.nodes and self.nodes[h].get("parent"):
            return self.oslot(self.nodes[h]["parent"], "worldMatrix", 16)
        return self.inp(n["name"], "handleParentWorld", 16)

    def c_ikSolver(self, n):
        nm = n["name"]
        chain = n["data"]["chainNames"]
        rest = n["data"]["restRotate"]
        if len(chain) > 3:
            chain = [chain[0], chain[-2], chain[-1]]
            rest = [rest[0], rest[-2], rest[-1]]
        a = [self._ik_root_world(n), self.inp(nm, "handleWorld", 16), self._ik_handle_parent_world(n),
             self.inp(nm, "poleVector", 3), self.inp(nm, "twist", 1), self.inp(nm, "ikBlend", 1, 1.0), len(chain)]
        for i, j in enumerate(chain):
            a += [self.inp(nm, "jt%d" % i, 3), self._joint_record(j, rest[i]), self.oslot(nm, "outRotate%d" % i, 3)]
        a.append(self.oslot(nm, "restPoleWorld", 3))
        a.append(self.oslot(nm, "restHandleRot", 9))
        self.prog.emit("IKRP", a)

    def c_ikSpline(self, n):
        nm = n["name"]
        chain = n["data"]["chainNames"]
        rest = n["data"]["restRotate"]
        g = self.ginp(nm, "inCurve", world_space=True)
        if g is None:
            return
        topo = self.geo_topo(g[1])
        a = [self._ik_root_world(n), g[0], topo, self.inp(nm, "twist", 1), self.inp(nm, "roll", 1), len(chain),
             self.inp(nm, "dWorldUpType", 1), self.inp(nm, "dWorldUpMatrix", 16), self.inp(nm, "dWorldUpMatrixEnd", 16),
             self.inp(nm, "dWorldUpVector", 3, [0, 1, 0]), self.inp(nm, "dWorldUpVectorEnd", 3, [0, 1, 0]),
             self.inp(nm, "dForwardAxis", 1), self.inp(nm, "dWorldUpAxis", 1), self.inp(nm, "dTwistStart", 1),
             self.inp(nm, "dTwistControlEnable", 1)]
        # extra twist: value type (0 total, 1 start/end, 2 ramp), dTwistEnd, ramp table (pos, value slot)
        ramp = n["data"].get("twistRamp", [])
        rt = [len(ramp)]
        for pos, key in ramp:
            rt += [0, 0]
        ro = self.prog.dput([float(len(ramp))] + [0.0] * (2 * len(ramp)))
        rslots = []
        for k, (pos, key) in enumerate(ramp):
            self.prog.D[ro + 1 + 2 * k] = float(pos)
            rslots.append(self.inp(nm, key, 1))
        a_extra = [self.inp(nm, "dTwistValueType", 1), self.inp(nm, "dTwistEnd", 1), ro]
        for i, j in enumerate(chain):
            a += [self.inp(nm, "jt%d" % i, 3), self._joint_record(j, rest[i]), self.oslot(nm, "outRotate%d" % i, 3)]
        # rootOnCurve: the root joint is placed at the curve start (writes the joint translate slot)
        root_slot = self.inp(chain[0], "translate", 3) if self.ival(nm, "rootOnCurve", 1.0) > 0.5 else -1
        a.append(root_slot)
        a += a_extra + [len(rslots)] + rslots
        self.prog.emit("IKSPLINE", a)

    # ---- shapes
    def _shape(self, n):
        nm = n["name"]
        inp, loc, world = SHAPE_OUT[n["type"]]
        if self.part == "local":
            g = self.ginp(nm, inp, world_space=True)
            baked = (nm, inp, -1) not in self.incoming      # a baked input: its tweaks are already in it
            if g is None:
                gd = n["data"].get("geo")
                if gd is None:
                    return
                g = self.geo_const(gd)
                baked = True                          # the shape as Maya had it: its tweaks are already in it
            off, desc = g
            if desc.get("kind") in ("curve", "surface") and n["data"].get("geo"):
                desc = dict(n["data"]["geo"])
            cps = self.point_conns.get(nm)
            wrap = _periodic_copies(desc)
            tweaks = [] if baked else [t_ for t_ in (n["data"].get("tweaks") or ()) if int(t_[0]) < desc["n"]]
            if cps or wrap or tweaks:
                no = self.prog.galloc(desc["n"])
                self.prog.emit("GEOCOPY", [off, no, desc["n"]])
                off = no
                for plug, idx, add in cps or ():
                    if idx < desc["n"]:
                        self.prog.emit("V2G", [self.inp(nm, plug, 3), off + 3 * idx, add])
                # periodic curve / surface: its last degree CVs are the first ones again (Maya keeps them equal;
                # a deformer only moves the unique ones, the copies stayed at rest: follicles at u = 1 fell off)
                for t_ in tweaks:                       # the shape's own tweaks, added after its history (Maya)
                    self.prog.emit("V2G", [self.const([float(t_[1]), float(t_[2]), float(t_[3])]), off + 3 * int(t_[0]), 1])
                for src, dst, cnt in wrap:
                    self.prog.emit("GEOCOPY", [off + 3 * src, off + 3 * dst, cnt])
            self.gout_set(nm, loc, off, desc)
            return
        lg = self.gout_get(nm, loc)
        if lg is None:
            return
        self.gout_set(nm, world, lg[0], lg[1])
        self.gworld[nm] = self.parent_world(n)
        if nm in self.display_nodes:
            wo = self.prog.galloc(lg[1]["n"])
            self.prog.emit("GEOXFORM", [lg[0], wo, lg[1]["n"], self.gworld[nm], 0])
            self.gslots[("disp", nm)] = (wo, lg[1])

    c_mesh = _shape
    c_nurbsCurve = _shape
    c_nurbsSurface = _shape
    c_lattice = _shape

    def c_ramp(self, n):
        """Ramp textures only feed the spline IK twist ramp (read directly by c_ikSpline)."""
        return

    def c_locator(self, n):
        nm = n["name"]
        self.prog.emit("LOCATOR", [self.inp(nm, "localPosition", 3), self.parent_world(n), self.oslot(nm, "worldPosition", 3)])

    def c_clusterHandle(self, n):
        nm = n["name"]
        p = n.get("parent")
        L = self.oslot(p, "matrix", 16) if p else self.ident
        pw = self.parent_world(self.nodes[p]) if p else self.ident
        self.prog.emit("CLUSTERHANDLE", [L, pw, self.oslot(nm, "clusterTransforms[0].preMatrix", 16),
                                         self.oslot(nm, "clusterTransforms[0].weightedMatrix", 16),
                                         self.oslot(nm, "clusterTransforms[0].postMatrix", 16)])

    def c_softModHandle(self, n):
        """Same matrices as a cluster handle, on softModTransforms (not a multi in Maya)."""
        nm = n["name"]
        p = n.get("parent")
        L = self.oslot(p, "matrix", 16) if p else self.ident
        pw = self.parent_world(self.nodes[p]) if p else self.ident
        self.prog.emit("CLUSTERHANDLE", [L, pw, self.oslot(nm, "softModTransforms.preMatrix", 16),
                                         self.oslot(nm, "softModTransforms.weightedMatrix", 16),
                                         self.oslot(nm, "softModTransforms.postMatrix", 16)])

    def c_poseInterpolator(self, n):
        """Maya poseInterpolator: the table the exporter sampled in Maya over the driver joint's rotate."""
        nm = n["name"]
        tab = (n.get("data") or {}).get("poseTable")
        if not tab or tab.get("driver") not in self.nodes:
            return
        vals = np.asarray(self.blob[tab["values"]], float).reshape(-1)
        off = self.prog.dput(vals.tolist())
        rot = self.inp(tab["driver"], "rotate", 3)
        outs = [self.oslot(nm, "output[%d]" % i, 1) for i in tab["outputs"]]
        self.prog.emit("POSETABLE", [rot, off, int(tab["n"]), int(round(tab["start"])), int(round(tab["step"])),
                                     len(outs)] + outs)

    def c_follicle(self, n):
        nm = n["name"]
        if (nm, "inputMesh", -1) in self.incoming or isinstance(n["values"].get("inputMesh"), dict):
            self._follicle_mesh(n)
            return
        g = self.ginp(nm, "inputSurface", world_space=True)   # worldSpace[0] -> surface in world space
        if g is None:
            return
        self.prog.emit("FOLLICLE", [g[0], self.geo_topo(g[1]), self.inp(nm, "parameterU", 1), self.inp(nm, "parameterV", 1),
                                    self.oslot(nm, "outTranslate", 3), self.oslot(nm, "outRotate", 3), 0,
                                    self.inp(nm, "inputWorldMatrix", 16)])

    def _follicle_mesh(self, n):
        """Follicle on a polygon mesh (Maya: UV parameterU/V on inputMesh). A rig exported with data.meshPins carries
        the triangle and its UVs (exact dP/du frame). Older exports have no UVs: the runtime binds the follicle to the
        closest triangle of the rest mesh, at the follicle's exported rest position and orientation."""
        nm = n["name"]
        g = self.ginp(nm, "inputMesh", world_space=True)
        if g is None:
            return
        topo = self._mesh_topology(nm, "inputMesh", g)
        if topo is None:
            self.warnings.append("follicle %s: mesh without polygons" % nm)
            return
        pc, pv = topo
        wm = self.inp(nm, "inputWorldMatrix", 16)
        outT = self.oslot(nm, "outTranslate", 3); outR = self.oslot(nm, "outRotate", 3)
        pins = (n.get("data") or {}).get("meshPins") or {}
        pin = pins.get("0")
        if pin:
            tri, w = pin
            io = self.prog.iput(self._pin_ring([int(x) for x in tri[:3]], [int(x) for x in tri[3:5]], pc, pv))
            do = self.prog.dput([float(x) for x in w[:3]] + [1.0] + [float(x) for x in w[3:9]])
            self.prog.emit("FOLLICLEMESH", [g[0], io, do, outT, outR, wm])
            return
        xf = self.nodes.get(n.get("parent") or "", {})
        vals = xf.get("values") or {}
        if "translate" not in vals:
            self.warnings.append("follicle %s: no rest position to bind on the mesh" % nm)
            return
        self.prog.emit("FOLLICLEMESH", [g[0], -1, -1, outT, outR, wm])
        tris = g[1].get("tris")
        self.follicle_binds.append({
            "node": nm, "pc": self.prog.starts[-1], "g": g[0], "n": g[1]["n"],
            "tris": self.blob[tris].astype(np.int64).reshape(-1, 3) if isinstance(tris, str) else None,
            "pc_": pc, "pv": pv, "xform": xf.get("name"), "parent": xf.get("parent"),
            "translate": list(vals.get("translate", [0.0, 0.0, 0.0])), "rotate": list(vals.get("rotate", [0.0, 0.0, 0.0])),
            "rotateOrder": int(vals.get("rotateOrder", 0) or 0), "inherits": float(vals.get("inheritsTransform", 1.0)),
            "parentWorld": vals.get("parentWorld")})

    @staticmethod
    def _pin_ring(tri, edge, pc, pv):
        """I data of a pin: the triangle, an edge, then per corner its incident polygons (count, verts...)."""
        starts = np.concatenate([[0], np.cumsum(pc)])
        ring = []
        for x in tri[:3]:
            fl = np.nonzero(pv == x)[0]
            faces = sorted(set(int(np.searchsorted(starts, k, side="right") - 1) for k in fl))
            ring.append(len(faces))
            for f in faces:
                vs = [int(y) for y in pv[starts[f]:starts[f + 1]]]
                ring.append(len(vs)); ring.extend(vs)
        return list(tri[:3]) + list(edge[:2]) + ring

    def _mesh_topology(self, nm, plug, g):
        """(polyCounts, polyVerts) of the mesh arriving at nm.plug: walks up the deformer chain to the shape that
        carries the topology."""
        def arr(geo, key):
            v = geo.get(key) if isinstance(geo, dict) else None
            return self.blob[v].astype(np.int64).reshape(-1) if isinstance(v, str) else None
        orig = self.nodes[nm]["values"].get("originalGeometry")
        cands = [g[1], orig.get("geo") if isinstance(orig, dict) else None]
        src, seen = self.incoming.get((nm, plug, -1)), 0
        while src is not None and seen < 64:
            seen += 1
            sn = self.nodes.get(src[0], {})
            cands.append(sn.get("data", {}).get("geo"))
            nxt = None
            for ip in ("inMesh", "input[0].inputGeometry", "originalGeometry[0]"):
                nxt = self.incoming.get((src[0], ip, -1))
                if nxt is not None:
                    break
            src = nxt
        for geo in cands:
            pc, pv = arr(geo, "polyCounts"), arr(geo, "polyVerts")
            if pc is not None and pv is not None:
                return pc, pv
        return None

    # ---- geometry nodes
    def c_geoPass(self, n):
        nm = n["name"]
        g = self.ginp(nm, "inputGeometry")
        if g is not None:
            self.gout_set(nm, "outputGeometry", *g)

    def _deformer(self, n, fn):
        nm = n["name"]
        part = getattr(self, "part", None)
        gis = [int(part[1:])] if isinstance(part, str) and part.startswith("g") else n["data"].get("geoIndices", [0])
        for gi in gis:
            g = self.ginp(nm, "input[%d].inputGeometry" % gi)
            if g is None:
                continue
            off, desc = g
            out = self.prog.galloc(desc["n"])
            if n.get("edit") and self.ival(nm, "nodeState", 0) == 1:          # Has No Effect
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                self.gout_set(nm, "outputGeometry[%d]" % gi, out, desc)
                continue
            fn(nm, gi, off, out, desc)
            self.gout_set(nm, "outputGeometry[%d]" % gi, out, desc)

    def _w(self, n, gi):
        d = n["data"]
        wk = d.get("w%d" % gi)
        wo = self.prog.dput(self.blob[wk]) if isinstance(wk, str) else -1
        if wo >= 0:
            self.__dict__.setdefault("weight_off", {})[(n["name"], gi)] = (wo, len(self.blob[wk]))
        mk = d.get("m%d" % gi)
        if isinstance(mk, str):
            mem = self.blob[mk]
            return wo, self.prog.iput(mem), len(mem)
        return wo, -1, 0

    def c_skinCluster(self, n):
        d = n["data"]
        infl = d["influences"]

        def emit(nm, gi, off, out, desc):
            w = d.get("w%d" % gi) or d.get("w0")
            rows = self.blob[w["rows"]]; cols = self.blob[w["cols"]]; vals = self.blob[w["vals"]].astype(float)
            nv = desc["n"]
            order = np.lexsort((cols, rows))
            rows, cols, vals = rows[order], cols[order], vals[order]
            if d.get("normalize", 1) == 1:
                sums = np.bincount(rows, weights=vals, minlength=nv)
                sums[sums == 0] = 1.0
                vals = vals / sums[rows]
            rowptr = np.zeros(nv + 1, np.int64)
            np.add.at(rowptr, rows + 1, 1)
            rowptr = np.cumsum(rowptr)
            rp = self.prog.iput(rowptr); co = self.prog.iput(cols); vo = self.prog.dput(vals)
            gm = self.inp(nm, "geomMatrix", 16) if "geomMatrix" in n["values"] or (nm, "geomMatrix", -1) in self.incoming else self.inp(nm, "geomMatrix[%d]" % gi, 16)
            a = [off, out, nv, gm, (0 if os.environ.get("RITMO_NO_DQ") else (3 if d.get("method", 0) == 1 and d.get("dqsNonRigid") else d.get("method", 0))), self.inp(nm, "envelope", 1, 1.0), len(infl), rp, co, vo]
            for k in range(len(infl)):
                a += [self.inp(nm, "matrix[%d]" % k, 16), self.inp(nm, "bindPreMatrix[%d]" % k, 16)]
            self.prog.emit("SKIN", a)
        self._deformer(n, emit)

    def _chan_slot(self, node, attr):
        """V slot of a scalar channel; translate/rotate/scale X/Y/Z live inside their vector."""
        vec = {"translate": "translate", "rotate": "rotate", "scale": "scale"}.get(attr[:-1])
        if vec and attr[-1] in "XYZ":
            return self.inp(node, vec, 3) + "XYZ".index(attr[-1])
        return self.inp(node, attr, 1)

    def c_blendShape(self, n):
        d = n["data"]

        def emit(nm, gi, off, out, desc):
            tg = d.get("t%d" % gi, [])
            stored = [t for t in tg if not t.get("live")]
            ok = []
            for t in stored:
                if t["n"] and not _sane_deltas(self.blob[t["deltas"]]):
                    # rigs exported before v26 could keep garbage deltas (memory freed while reading them in
                    # Maya): those vertices went to infinity. The target is left out until the rig is exported again
                    self.warnings.append("%s %s: invalid target deltas, target ignored (export the rig again)"
                                         % (nm, t["weight"]))
                    continue
                ok.append(t)
            stored = ok
            env = self.inp(nm, "envelope", 1, 1.0)
            a = [off, out, desc["n"], env, len(stored)]
            for t in stored:
                a += [self.inp(nm, t["weight"], 1), self.prog.iput(self.blob[t["rows"]]) if t["n"] else 0,
                      self.prog.dput(self.blob[t["deltas"]]) if t["n"] else 0, t["n"]]
            self.prog.emit("BLENDSHAPE", a)
            for t in tg:
                if t.get("live"):
                    gt = self.ginp(nm, t["live"])
                    tab = d.get("table_" + t["live"])
                    if gt is not None and tab and tab.get("grid"):    # two interacting controls: 2D grid
                        c1, a1, lo1, hi1, c2, a2, lo2, hi2, ns, key = tab["grid"]
                        go = self.prog.galloc(gt[1]["n"])
                        self.prog.emit("GEOGRID", [gt[0], go, gt[1]["n"], self._chan_slot(c1, a1), self.prog.dput([lo1]),
                                                   self.prog.dput([hi1]), self._chan_slot(c2, a2), self.prog.dput([lo2]),
                                                   self.prog.dput([hi2]), ns, self.prog.dput(self.blob[key].astype(float).reshape(-1))])
                        gt = (go, gt[1])
                        tab = None
                    if gt is not None and tab:        # sampled live geometry: base + per-control tables
                        go = self.prog.galloc(gt[1]["n"])
                        args = [gt[0], go, gt[1]["n"], len(tab["drivers"])]
                        for ctrl, attr, lo, hi, ns, key in tab["drivers"]:
                            vec = {"translate": "translate", "rotate": "rotate", "scale": "scale"}.get(attr[:-1])
                            vs = (self.inp(ctrl, vec, 3) + "XYZ".index(attr[-1])) if vec and attr[-1] in "XYZ" else self.inp(ctrl, attr, 1)
                            args += [vs, self.prog.dput([lo]), self.prog.dput([hi]), ns,
                                     self.prog.dput(self.blob[key].astype(float).reshape(-1))]
                        self.prog.emit("GEOTABLE", args)
                        gt = (go, gt[1])
                    if gt is not None and gt[1]["n"] == desc["n"]:
                        self.prog.emit("BSLIVE", [off, out, gt[0], desc["n"], self.inp(nm, t["weight"], 1), env])
        self._deformer(n, emit)

    def _mat_mult(self, *slots):
        o = self.prog.valloc(16, np.identity(4))
        self.prog.emit("MULTMATRIX", [o, len(slots)] + list(slots))
        return o

    def _std_handle(self, nm, xplug):
        """The deformer's xforms come from its own cluster / softMod handle (or nothing): Maya's standard setup.
        Rigs that wire pre / weighted / post matrices by hand (AdvancedSkeleton softMods...) use those instead."""
        src = self.incoming.get((nm, xplug + ".weightedMatrix", -1)) or self.incoming.get((nm, xplug, -1))
        return src is None or self.nodes.get(src[0], {}).get("type") in ("clusterHandle", "softModHandle")

    def c_cluster(self, n):
        def emit(nm, gi, off, out, desc):
            if not any(self._has(nm, p) or (nm, p, -1) in self.incoming
                       for p in ("clusterXforms.weightedMatrix", "clusterXforms", "matrix", "weightedMatrix")):
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])     # no handle: Maya leaves the points alone
                return
            hsrc = self.incoming.get((nm, "matrix", -1))
            hn = self.nodes.get(hsrc[0]) if hsrc else None
            if ("angleInterpolation" in n["values"] and hn is not None and hn["type"] in DAG
                    and norm_plug(hsrc[1]) == "worldMatrix" and self._std_handle(nm, "clusterXforms")):
                # Maya interpolates the handle's rotation by weight around its pivot (cluster angleInterpolation)
                h = hn["name"]
                wo, mo, nm_ = self._w(n, gi)
                bpm = self.inp(nm, "bindPreMatrix", 16) if self._has(nm, "bindPreMatrix") else self.ident
                self.prog.emit("CLUSTERAI", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0),
                                             self.inp(nm, "geomMatrix[%d]" % gi, 16), bpm, self.oslot(h, "matrix", 16),
                                             self.parent_world(hn), self.inp(h, "rotatePivot", 3), wo, mo, nm_])
                return
            if self.ival(nm, "relative") > 0.5:
                M = self._mat_mult(self.inp(nm, "clusterXforms.preMatrix", 16), self.inp(nm, "clusterXforms.weightedMatrix", 16),
                                   self.inp(nm, "clusterXforms.postMatrix", 16))
            else:
                M = self._mat_mult(self.inp(nm, "bindPreMatrix", 16), self.inp(nm, "matrix", 16))
            wo, mo, nm_ = self._w(n, gi)
            self.prog.emit("CLUSTER", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), self.inp(nm, "geomMatrix[%d]" % gi, 16), M, wo, mo, nm_])
        self._deformer(n, emit)

    def c_softMod(self, n):
        def emit(nm, gi, off, out, desc):
            hsrc = self.incoming.get((nm, "matrix", -1))
            hn = self.nodes.get(hsrc[0]) if hsrc else None
            pre = n["values"].get("preMatrix")
            if (hn is not None and hn["type"] in DAG and norm_plug(hsrc[1]) == "worldMatrix"
                    and self._std_handle(nm, "softModXforms") and (pre is None or np.allclose(np.asarray(pre, float).ravel(), np.identity(4).ravel()))):
                # Maya: the control's motion by weight (rotation slerped around its pivot), like a cluster
                h = hn["name"]
                wo, mo, nm_ = self._w(n, gi)
                fc = sorted(n["data"].get("falloffCurve") or [[0, 1, 2], [1, 0, 2]])
                co = self.prog.dput([x for p in fc for x in p])
                self.prog.emit("CLUSTERAI", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0),
                                             self.inp(nm, "geomMatrix[%d]" % gi, 16), self.ident, self.oslot(h, "matrix", 16),
                                             self.parent_world(hn), self.inp(h, "rotatePivot", 3), wo, mo, nm_,
                                             self.inp(nm, "falloffCenter", 3), self.inp(nm, "falloffRadius", 1, 5.0), co, len(fc),
                                             1 if self.ival(nm, "falloffMasking", 1) > 0.5 else 0])
                return
            if self._has(nm, "softModXforms.weightedMatrix"):
                # Maya: into base space (post), local offset (weighted), back out (pre)
                M = self._mat_mult(self.inp(nm, "softModXforms.postMatrix", 16), self.inp(nm, "softModXforms.weightedMatrix", 16),
                                   self.inp(nm, "softModXforms.preMatrix", 16))
            else:
                pre = self.inp(nm, "preMatrix", 16)
                inv = self.prog.valloc(16, np.identity(4))
                self.prog.emit("INVMATRIX", [pre, inv])
                M = self._mat_mult(inv, self.inp(nm, "matrix", 16))
            wo, mo, nm_ = self._w(n, gi)
            fc = n["data"].get("falloffCurve") or [[0, 1, 2], [1, 0, 2]]
            fc = sorted(fc)
            co = self.prog.dput([x for p in fc for x in p])
            self.prog.emit("SOFTMOD", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), self.inp(nm, "geomMatrix[%d]" % gi, 16), M,
                                       self.inp(nm, "falloffCenter", 3), self.inp(nm, "falloffRadius", 1, 5.0), self.inp(nm, "falloffMode", 1),
                                       co, len(fc), wo if self.ival(nm, "falloffMasking", 1) > 0.5 else -1, mo, nm_])
        self._deformer(n, emit)

    def c_ffd(self, n):
        nm0 = n["name"]
        lp = "deformedLattice.deformedLatticePoints" if ((nm0, "deformedLattice.deformedLatticePoints", -1) in self.incoming
                                                         or "deformedLattice.deformedLatticePoints" in n["values"]) else "deformedLatticePoints"
        lat = self.ginp(nm0, lp)
        if lat is None:
            return
        div = n["data"].get("div") or lat[1].get("div") or [2, 2, 2]

        def emit(nm, gi, off, out, desc):
            wo, mo, nm_ = self._w(n, gi)
            gm = self.inp(nm, "geomMatrix[%d]" % gi, 16) if self._has(nm, "geomMatrix[%d]" % gi) else self.gmatrix_in(nm, "input[%d].inputGeometry" % gi)
            if gm is None:
                gm = self.ident
            self.prog.emit("FFD", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), gm,
                                   self.inp(nm, "baseLattice.baseLatticeMatrix", 16) if self._has(nm, "baseLattice.baseLatticeMatrix") else self.inp(nm, "baseLatticeMatrix", 16),
                                   self.inp(nm, "deformedLattice.deformedLatticeMatrix", 16) if self._has(nm, "deformedLattice.deformedLatticeMatrix") else self.inp(nm, "deformedLatticeMatrix", 16),
                                   lat[0],
                                   div[0], div[1], div[2], int(self.ival(nm, "local")),
                                   int(self.ival(nm, "localInfluenceS", 2)), int(self.ival(nm, "localInfluenceT", 2)),
                                   int(self.ival(nm, "localInfluenceU", 2)), wo, mo, nm_])
        self._deformer(n, emit)

    def c_wire(self, n):
        """Maya wire: each point follows deformedWire - baseWire at its closest parameter on the base wire,
        times its weight and a dropoff falloff; scale[i] bulges around the wire. Several wires add up."""
        nm0 = n["name"]
        wires = []
        for i in range(8):
            if not (self._has(nm0, "baseWire[%d]" % i) or (nm0, "baseWire[%d]" % i, -1) in self.incoming):
                continue
            b = self.ginp(nm0, "baseWire[%d]" % i, world_space=True)
            dfm = self.ginp(nm0, "deformedWire[%d]" % i, world_space=True)
            if b is None or dfm is None:
                continue
            wires.append((b, dfm, i))
        if not wires:
            self.warnings.append("wire %s: no wire curves" % nm0)

        def emit(nm, gi, off, out, desc):
            wo, mo, nm_ = self._w(n, gi)
            gm = self.gmatrix_in(nm, "input[%d].inputGeometry" % gi) or self.ident
            args = [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), gm, wo, mo, nm_, len(wires)]
            for b, dfm, i in wires:
                args += [b[0], dfm[0], self.geo_topo(b[1]), self.geo_topo(dfm[1]),
                         self.inp(nm, "dropoffDistance[%d]" % i, 1, 1.0), self.inp(nm, "scale[%d]" % i, 1, 1.0)]
            self.prog.emit("WIRE", args)
        self._deformer(n, emit)

    def c_nonLinear(self, n):
        """Maya nonLinear deformers (bend, twist, squash, flare, sine, wave) in the handle's space; every
        parameter stays animatable (it is read from its value slot each frame)."""
        from .vm import NL_KINDS, NL_PARAMS, NL_DEFAULTS
        nm0 = n["name"]
        kind = NL_KINDS.get(n["data"].get("kind"))
        if kind is None:
            self.warnings.append("nonLinear %s: unknown kind %r, geometry passes through" % (nm0, n["data"].get("kind")))
        table = -1
        if kind == 2:
            # once per program segment (each segment has its own data array)
            cache = self.__dict__.setdefault("_squash_tables", {})
            if id(self.prog) not in cache:
                from .vm import squash_table
                cache[id(self.prog)] = (self.prog, self.prog.dput(squash_table()))
            table = cache[id(self.prog)][1]

        def emit(nm, gi, off, out, desc):
            if kind is None:
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            wo, mo, nm_ = self._w(n, gi)
            gm = self.gmatrix_in(nm, "input[%d].inputGeometry" % gi) or self.ident
            names = NL_PARAMS[kind]
            args = [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), gm, self.inp(nm, "matrix", 16), wo, mo, nm_,
                    kind, table, len(names)]
            args += [self.inp(nm, p, 1, NL_DEFAULTS[p]) for p in names]
            self.prog.emit("NONLINEAR", args)
        self._deformer(n, emit)

    def c_deformBend(self, n):
        """nonLinear handle shapes: only feed deformerData (the kind), nothing to evaluate."""
        return
    c_deformTwist = c_deformSquash = c_deformFlare = c_deformSine = c_deformWave = c_deformBend

    def c_wrap(self, n):
        """Maya wrap: each point rides on the triangle of the driver mesh it was bound to (closest triangle of
        the base mesh at bind time, see ritmo_export._wrap_bind). Maya blends several close influences; one
        triangle frame gives the same result at the bind pose and a close, smooth one when the driver bends."""
        nm0 = n["name"]
        drv = None
        for plug in ("driverPoints[0]", "driverPoints"):
            if (nm0, plug, -1) in self.incoming or self._has(nm0, plug):
                drv = self.ginp(nm0, plug, world_space=True)
                if drv is not None:
                    break
        if drv is None:
            self.warnings.append("wrap %s: no driver mesh, geometry passes through" % nm0)

        def emit(nm, gi, off, out, desc):
            d = n["data"]
            ik, ck = d.get("wi%d" % gi), d.get("wc%d" % gi)
            if drv is None or not isinstance(ik, str) or not isinstance(ck, str):
                if drv is not None:
                    self.warnings.append("wrap %s: no binding, geometry passes through" % nm)
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            ids = self.blob[ik].astype(np.int64).reshape(-1)
            if len(ids) != 3 * desc["n"] or (len(ids) and ids.max() >= drv[1]["n"]):
                self.warnings.append("wrap %s: binding does not match the meshes, geometry passes through" % nm)
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            wo, mo, nm_ = self._w(n, gi)
            gm = self.gmatrix_in(nm, "input[%d].inputGeometry" % gi) or self.ident
            self.prog.emit("WRAP", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), gm, wo, mo, nm_,
                                    drv[0], self.prog.iput(ids), self.prog.dput(self.blob[ck].astype(float))])
        self._deformer(n, emit)

    def c_shrinkWrap(self, n):
        """Closest point on the target mesh plus offset along its normal. Maya also smooths the target and
        preserves the shape; here the target cage is used as is."""
        nm0 = n["name"]
        tg = self.ginp(nm0, "targetGeom", world_space=True)
        tris = None
        if tg is not None:
            tk = tg[1].get("tris")
            tris = self.blob[tk].astype(np.int64).reshape(-1) if isinstance(tk, str) else None
            src = self.incoming.get((nm0, "targetGeom", -1), (None,))[0]
            topo = tg[1] if isinstance(tg[1].get("polyCounts"), str) else None
            for dm in self.data.get("display", []):
                if dm["name"] == src or dm.get("node") == src:
                    if dm["geo"]["n"] == tg[1]["n"]:
                        if tris is None and isinstance(dm["geo"].get("tris"), str):
                            tris = self.blob[dm["geo"]["tris"]].astype(np.int64).reshape(-1)
                        if topo is None and isinstance(dm["geo"].get("polyCounts"), str):
                            topo = dm["geo"]
                    break
            lev = int(self.ival(nm0, "targetSmoothLevel", 0)) if os.environ.get("RITMO_SW_SMOOTH", "1") != "0" else 0
            if lev > 0 and topo is not None:
                # Maya smooths the target (Catmull-Clark) before projecting: constant matrix, applied every frame
                from .subdiv import subdivide
                M, tris, ns = subdivide(self.blob[topo["polyCounts"]].tolist(), self.blob[topo["polyVerts"]].tolist(),
                                        tg[1]["n"], min(lev, 3))
                so = self.prog.galloc(ns)
                self.prog.emit("SPMV", [tg[0], so, ns, self.prog.iput(M.indptr), self.prog.iput(M.indices),
                                        self.prog.dput(M.data)])
                tg = (so, dict(tg[1], n=ns))
        if tg is None or tris is None:
            self.warnings.append("shrinkWrap %s: no target mesh, geometry passes through" % nm0)

        def emit(nm, gi, off, out, desc):
            if tg is None or tris is None:
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            wo, mo, nm_ = self._w(n, gi)
            gm = self.gmatrix_in(nm, "input[%d].inputGeometry" % gi) or self.ident
            # topology of the wrapped geometry (vertex-normal projection): from the mesh its output feeds
            itris = None
            dd = n["data"]
            if isinstance(dd.get("tri%d" % gi), str):
                itris = self.blob[dd["tri%d" % gi]]
            elif isinstance(desc.get("tris"), str):
                itris = self.blob[desc["tris"]]
            else:
                dst = [c[3] for c in self.data["connections"] if c[0] == nm and c[1] == "outputGeometry[%d]" % gi]
                for dm in self.data.get("display", []):
                    if (dm["name"] in dst or dm.get("node") in dst) and dm["geo"]["n"] == desc["n"] \
                            and isinstance(dm["geo"].get("tris"), str):
                        itris = self.blob[dm["geo"]["tris"]]
                        break
            itris = np.zeros(0, np.int64) if itris is None else itris.astype(np.int64).reshape(-1)
            self.prog.emit("SHRINKWRAP", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), gm, wo, mo, nm_,
                                          tg[0], tg[1]["n"], self.prog.iput(tris), len(tris) // 3,
                                          self.inp(nm, "offset", 1, 0.0), self.inp(nm, "targetInflation", 1, 0.0),
                                          int(self.ival(nm, "projection", 4)), int(self.ival(nm, "reverse", 0)),
                                          int(self.ival(nm, "bidirectional", 0)), int(self.ival(nm, "closestIfNoIntersection", 1)),
                                          self.prog.iput(itris) if len(itris) else 0, len(itris) // 3,
                                          self.prog.dput(self.blob[dd["vn%d" % gi]]) if isinstance(dd.get("vn%d" % gi), str) else -1,
                                          self.prog.dput(self.blob[dd["bp%d" % gi]]) if isinstance(dd.get("bp%d" % gi), str) else -1,
                                          int(self.ival(nm, "shapePreservationEnable", 0))])
        self._deformer(n, emit)

    def _edges_csr(self, desc):
        """Symmetric vertex adjacency (polygon edges) of a mesh descriptor: rowptr, cols, border flags."""
        pc = self.blob[desc["polyCounts"]].astype(np.int64).reshape(-1)
        pv = self.blob[desc["polyVerts"]].astype(np.int64).reshape(-1)
        nv = desc["n"]
        starts = np.concatenate([[0], np.cumsum(pc)[:-1]])
        a = pv.copy()
        nxt = np.arange(len(pv)) + 1
        ends = starts + pc
        nxt[ends - 1] = starts
        b = pv[nxt]
        lo = np.minimum(a, b); hi = np.maximum(a, b)
        key = lo * nv + hi
        uk, cnt = np.unique(key, return_counts=True)
        e0 = uk // nv; e1 = uk % nv
        border = np.zeros(nv, np.int64)
        border[e0[cnt == 1]] = 1; border[e1[cnt == 1]] = 1
        r = np.concatenate([e0, e1]); c = np.concatenate([e1, e0])
        o = np.lexsort((c, r)); r = r[o]; c = c[o]
        rowptr = np.zeros(nv + 1, np.int64)
        np.add.at(rowptr, r + 1, 1)
        return np.cumsum(rowptr), c, border

    def c_tension(self, n):
        def emit(nm, gi, off, out, desc):
            # Measured against Maya 2024 on production rigs (posed elbows / knees): its output equals its input
            # to 1e-4, so it is passed through unless RITMO_TENSION asks for the edge-length relaxation.
            if not os.environ.get("RITMO_TENSION") or not isinstance(desc.get("polyCounts"), str)                     or not isinstance(desc.get("points"), str):
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            rowptr, cols, border = self._edges_csr(desc)
            P0 = self.blob[desc["points"]].astype(float).reshape(-1, 3)
            rows = np.repeat(np.arange(desc["n"]), np.diff(rowptr))
            rest = np.linalg.norm(P0[cols] - P0[rows], axis=1)
            pin = self.prog.iput(border) if self.ival(nm, "pinBorderVertices", 1.0) > 0.5 else -1
            self.prog.emit("TENSION", [off, out, desc["n"], self.prog.iput(rowptr), self.prog.iput(cols), self.prog.dput(rest),
                                       int(self.ival(nm, "smoothingIterations", 10)), self.inp(nm, "smoothingStep", 1, 0.5),
                                       self.inp(nm, "stretchConstraint", 1, 1.0), self.inp(nm, "squashConstraint", 1, 0.0),
                                       self.inp(nm, "envelope", 1, 1.0), pin])
        self._deformer(n, emit)

    def _ring_csr(self, desc):
        """One-ring of every vertex ordered around it (fan order, for the delta mush frames) + border flags."""
        pc = self.blob[desc["polyCounts"]].astype(np.int64).reshape(-1)
        pv = self.blob[desc["polyVerts"]].astype(np.int64).reshape(-1)
        nv = desc["n"]
        nxt_of = [dict() for _ in range(nv)]       # vertex -> {neighbour: next neighbour around the fan}
        s = 0
        for c in pc:
            f = pv[s:s + c]
            for k in range(c):
                v = f[k]; a = f[(k + 1) % c]; b = f[(k - 1) % c]
                nxt_of[v][int(a)] = int(b)
            s += c
        rowptr = [0]; cols = []; border = np.zeros(nv, np.int64)
        for v in range(nv):
            m = nxt_of[v]
            if not m:
                rowptr.append(len(cols)); continue
            targets = set(m.values())
            starts = [x for x in m if x not in targets]
            if starts:
                border[v] = 1
            cur = starts[0] if starts else next(iter(m))
            ring = [cur]; seen = {cur}
            while True:                      # walk around the fan
                nx = m.get(cur)
                if nx is None or nx in seen:
                    break
                ring.append(nx); seen.add(nx); cur = nx
            for x in list(m.values()) + list(m):     # non-manifold leftovers
                if x not in seen:
                    ring.append(x); seen.add(x)
            cols += ring
            rowptr.append(len(cols))
        return np.asarray(rowptr, np.int64), np.asarray(cols, np.int64), border

    def c_deltaMush(self, n):
        from .vm import dm_smooth, dm_frames

        def emit(nm, gi, off, out, desc):
            topo = desc if isinstance(desc.get("polyCounts"), str) else None
            if topo is None:
                for dm in self.data.get("display", []):
                    g = dm.get("geo") or {}
                    if g.get("n") == desc["n"] and isinstance(g.get("polyCounts"), str):
                        topo = g
                        break
            if topo is None or not isinstance(desc.get("points"), str):
                self.warnings.append("deltaMush %s: no topology, passed through" % nm)
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
                return
            rowptr, cols, border = self._ring_csr(topo)
            iters = int(self.ival(nm, "smoothingIterations", 10))
            step = float(self.ival(nm, "smoothingStep", 0.5))
            pin = border.astype(bool) if self.ival(nm, "pinBorderVertices", 1.0) > 0.5 else np.zeros(desc["n"], bool)
            P0 = self.blob[desc["points"]].astype(float).reshape(-1, 3)
            dw = float(self.ival(nm, "distanceWeight", 0.0))
            S0 = dm_smooth(P0, rowptr, cols, iters, step, pin, dw)
            F0 = dm_frames(S0, rowptr, cols)
            delta = np.einsum("nij,nj->ni", F0, P0 - S0)          # rest detail in the smoothed rest frames
            wo, mo, nm_ = self._w(n, gi)
            self.prog.emit("DELTAMUSH", [off, out, desc["n"], self.prog.iput(rowptr), self.prog.iput(cols), len(cols),
                                         self.prog.dput(delta.reshape(-1)), iters, self.inp(nm, "smoothingStep", 1, 0.5),
                                         self.inp(nm, "envelope", 1, 1.0), self.inp(nm, "displacement", 1, 1.0),
                                         self.prog.iput(pin.astype(np.int64)), wo, mo, nm_,
                                         self.inp(nm, "distanceWeight", 1, 0.0)])
        self._deformer(n, emit)

    def c_textureDeformer(self, n):
        def emit(nm, gi, off, out, desc):
            # vertex normals from the polygons (Maya: average of the face normals); the deformed mesh has the
            # topology of its display mesh
            topo = desc if isinstance(desc.get("polyCounts"), str) else None
            if topo is None:
                for dm in self.data.get("display", []):
                    g = dm.get("geo") or {}
                    if g.get("n") == desc["n"] and isinstance(g.get("polyCounts"), str):
                        topo = g
                        break
            if topo is not None:
                pc = self.blob[topo["polyCounts"]].astype(np.int64).reshape(-1)
                pv = self.blob[topo["polyVerts"]].astype(np.int64).reshape(-1)
                tris = np.concatenate([np.cumsum(np.concatenate([[0], pc])), pv])   # offsets (nf+1) then vertices
                ntri = len(pc)
            else:
                tris = np.zeros(1, np.int64); ntri = 0
            wo, mo, nm_ = self._w(n, gi)
            self.prog.emit("TEXDEFORM", [off, out, desc["n"], self.inp(nm, "envelope", 1, 1.0), self.inp(nm, "strength", 1, 1.0),
                                         self.inp(nm, "offset", 1, 0.0), self.inp(nm, "direction", 1, 0.0),
                                         self.inp(nm, "texture", 3), self.inp(nm, "vectorStrength", 3, [1, 1, 1]),
                                         self.inp(nm, "vectorOffset", 3), self.prog.iput(tris), ntri, wo, mo, nm_])
        self._deformer(n, emit)

    def c_tweak(self, n):
        d = n["data"]

        def emit(nm, gi, off, out, desc):
            k = d.get("off%d" % gi)
            if k is None:
                self.prog.emit("GEOCOPY", [off, out, desc["n"]])
            else:
                self.prog.emit("TWEAK", [off, out, desc["n"], self.prog.dput(self.blob[k])])
        self._deformer(n, emit)

    def c_transformGeometry(self, n):
        nm = n["name"]
        g = self.ginp(nm, "inputGeometry")
        if g is None:
            return
        out = self.prog.galloc(g[1]["n"])
        self.prog.emit("GEOXFORM", [g[0], out, g[1]["n"], self.inp(nm, "transform", 16), int(self.ival(nm, "invertTransform"))])
        self.gout_set(nm, "outputGeometry", out, g[1])

    def c_curveFromMeshEdge(self, n):
        nm = n["name"]
        g = self.ginp(nm, "inputMesh", world_space=True)
        if g is None:
            return
        ids = n["data"]["vertexIds"]
        out = self.prog.galloc(len(ids))
        self.prog.emit("CFME", [g[0], out, len(ids), self.prog.iput(ids)])
        self.gout_set(nm, "outputCurve", out, n["data"]["curve"])

    def c_uvPin(self, n):
        """Maya uvPin: a matrix per coordinate pinned on a NURBS surface (deformedGeometry)."""
        import re
        nm = n["name"]
        g = self.ginp(nm, "deformedGeometry", world_space=True)
        if g is None:
            return
        if g[1].get("kind") == "mesh":
            self._uvpin_mesh(nm, g)
            return
        if g[1].get("kind") != "surface":
            self.warnings.append("uvPin %s: pins on a %s are not supported yet (outputs stay at rest)" % (nm, g[1].get("kind")))
            return
        if self.ival(nm, "relativeSpaceMode") and self.nodes[nm]["values"].get("relativeSpaceMatrix") not in (None, [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]):
            self.warnings.append("uvPin %s: relative space is ignored" % nm)
        idx = set()
        for k in self.nodes[nm]["values"]:
            m = re.match(r"(?:coordinate|outputMatrix|outputTranslate)\[(\d+)\]", k)
            if m:
                idx.add(int(m.group(1)))
        topo = self.geo_topo(g[1])
        for i in sorted(idx):
            self.prog.emit("UVPIN", [g[0], topo, self.inp(nm, "coordinate[%d]" % i, 2, [0.0, 0.0]),
                                     int(self.ival(nm, "normalizedIsoParms", 1.0)), int(self.ival(nm, "normalAxis")),
                                     int(self.ival(nm, "tangentAxis")), self.oslot(nm, "outputMatrix[%d]" % i, 16),
                                     self.oslot(nm, "outputTranslate[%d]" % i, 3)])

    def _uvpin_mesh(self, nm, g):
        """uvPin on a mesh: triangle + UV barycentrics found at export (data.meshPins). The vertex normals of the three
        corners are rebuilt at run time from their incident polygons (Maya: plain average of the face normals)."""
        pins = self.nodes[nm].get("data", {}).get("meshPins")
        if not pins:
            self.warnings.append("uvPin %s: re-export the rig to pin on a mesh" % nm)
            return
        def arr(geo, key):
            v = geo.get(key) if isinstance(geo, dict) else None
            return self.blob[v].astype(np.int64).reshape(-1) if isinstance(v, str) else None
        pc = pv = None
        orig = self.nodes[nm]["values"].get("originalGeometry")
        cands = [g[1], orig.get("geo") if isinstance(orig, dict) else None]
        src, seen = self.incoming.get((nm, "deformedGeometry", -1)), 0
        while src is not None and seen < 64:     # walk up to the mesh shape that carries the topology
            seen += 1
            sn = self.nodes.get(src[0], {})
            cands.append(sn.get("data", {}).get("geo"))
            nxt = None
            for ip in ("inMesh", "input[0].inputGeometry", "originalGeometry[0]"):
                nxt = self.incoming.get((src[0], ip, -1))
                if nxt is not None:
                    break
            src = nxt
        for geo in cands:
            pc, pv = arr(geo, "polyCounts"), arr(geo, "polyVerts")
            if pc is not None and pv is not None:
                break
        if pc is None or pv is None:
            self.warnings.append("uvPin %s: mesh without polygons" % nm)
            return
        starts = np.concatenate([[0], np.cumsum(pc)])
        inc = {}
        for f in range(len(pc)):
            for x in pv[starts[f]:starts[f + 1]]:
                inc.setdefault(int(x), []).append(f)
        for key, (tri, w) in sorted(pins.items(), key=lambda kv: int(kv[0])):
            i = int(key)
            ring = []
            for x in tri[:3]:
                fl = inc.get(int(x), [])
                ring.append(len(fl))
                for f in fl:
                    vs = [int(y) for y in pv[starts[f]:starts[f + 1]]]
                    ring.append(len(vs)); ring.extend(vs)
            io = self.prog.iput([int(x) for x in tri] + ring)
            do = self.prog.dput([float(x) for x in w])
            self.prog.emit("UVPINMESH", [g[0], io, do, int(self.ival(nm, "normalAxis")), int(self.ival(nm, "tangentAxis")),
                                         self.oslot(nm, "outputMatrix[%d]" % i, 16), self.oslot(nm, "outputTranslate[%d]" % i, 3)])

    def c_pointOnCurveInfo(self, n):
        nm = n["name"]
        g = self.ginp(nm, "inputCurve", world_space=True)
        if g is None:
            return
        self.prog.emit("POCI", [g[0], self.geo_topo(g[1]), self.inp(nm, "parameter", 1), self.inp(nm, "turnOnPercentage", 1),
                                self.oslot(nm, "position", 3), self.oslot(nm, "tangent", 3)])

    def c_motionPath(self, n):
        nm = n["name"]
        g = self.ginp(nm, "geometryPath", world_space=True)
        if g is None:
            return
        topo = self.geo_topo(g[1])
        key = ("arc", g[0])
        if key not in self.vslots:
            nseg = max(16, (g[1]["n"] - g[1].get("degree", 3)) * 8)
            o = self.prog.valloc(nseg + 1)
            self.prog.emit("ARCTABLE", [g[0], topo, o, nseg])
            self.vslots[key] = (o, nseg)
        o, nseg = self.vslots[key]
        self.prog.emit("MOTIONPATH", [g[0], topo, self.inp(nm, "uValue", 1), self.inp(nm, "fractionMode", 1),
                                      self.oslot(nm, "allCoordinates", 3), o, nseg])

    def c_curveInfo(self, n):
        nm = n["name"]
        g = self.ginp(nm, "inputCurve", world_space=True)
        if g is None:
            return
        self.prog.emit("CURVEINFO", [g[0], self.geo_topo(g[1]), self.oslot(nm, "arcLength", 1)])


def gout_lookup_patch(self, node, plug):
    k = ("go", node, plug)
    if k in self.gslots:
        return self.gslots[k]
    base = plug.split("[")[0]
    if base == "outputGeometry" and ("go", node, plug) not in self.gslots:
        return None
    return None


def compile_rig(path):
    c = Compiler(path)
    prog = c.compile()
    return c, prog
