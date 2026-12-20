"""Maya nodes added on a referenced rig, kept as reference edits of the shot (Maya does the same: a cluster made on
a referenced mesh is a node of the shot connected into the reference).

The nodes use the rig file format (see engine/compiler.py): they compile with the rig, so toolanim evaluates them
with the same code as the rig's own Maya nodes, and they go back to Maya as the same node types, attributes and
connections. Values are Maya internal units (cm, radians). Scene.edit_graph applies what these helpers build.
"""
import math

import numpy as np

IDENT = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
_CB = [("visibility", "Visibility", "bool", "visibility", -1)] + \
      [("translate" + a, "Translate " + a, "distance", "translate", i) for i, a in enumerate("XYZ")] + \
      [("rotate" + a, "Rotate " + a, "angle", "rotate", i) for i, a in enumerate("XYZ")] + \
      [("scale" + a, "Scale " + a, "double", "scale", i) for i, a in enumerate("XYZ")]


def array(values, dtype="f8", shape=None):
    """Inline array of a node (weights, members, points): stored with the edit, put in the rig blob at compile."""
    d = {"array": np.asarray(values).reshape(-1).tolist(), "dtype": dtype}
    if shape:
        d["shape"] = list(shape)
    return d


def circle_points(radius=1.0, normal=(0.0, 1.0, 0.0), n=24):
    """Points of a closed circle curve (Maya: circle -normal), for a control shape."""
    nrm = np.asarray(normal, float)
    nrm = nrm / (np.linalg.norm(nrm) or 1.0)
    a = np.cross(nrm, [0.0, 0.0, 1.0] if abs(nrm[2]) < 0.9 else [1.0, 0.0, 0.0])
    a /= np.linalg.norm(a)
    b = np.cross(nrm, a)
    t = np.linspace(0.0, 2.0 * math.pi, n + 1)
    return (radius * (np.cos(t)[:, None] * a + np.sin(t)[:, None] * b)).tolist()


def transform_node(name, parent=None, translate=(0.0, 0.0, 0.0), rotate=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0),
                   control=False, shape_points=None, shape_name=None, parent_world=None, offset_parent=None,
                   pivot=None):
    """A transform (rotate in degrees, like the channel box). control=True makes it animatable: its translate /
    rotate / scale / visibility become channels, with a curve shape (shape_points, a circle by default, around
    the pivot). pivot: rotate / scale pivot, like a control made at a vertex and frozen (makeIdentity)."""
    vals = {"translate": [float(x) for x in translate], "rotate": [math.radians(float(x)) for x in rotate],
            "scale": [float(x) for x in scale], "rotateOrder": 0.0, "rotateAxis": [0.0] * 3, "shear": [0.0] * 3,
            "rotatePivot": [float(x) for x in (pivot or (0.0, 0.0, 0.0))], "rotatePivotTranslate": [0.0] * 3,
            "scalePivot": [float(x) for x in (pivot or (0.0, 0.0, 0.0))],
            "scalePivotTranslate": [0.0] * 3, "inheritsTransform": 1.0,
            "offsetParentMatrix": list(offset_parent or IDENT), "visibility": 1.0}
    if parent is None:
        vals["parentWorld"] = list(parent_world or IDENT)
    n = {"name": name, "type": "transform", "values": vals, "data": {}}
    if parent:
        n["parent"] = parent
    if control:
        cur = {"translate": translate, "rotate": rotate, "scale": scale}
        n["isControl"] = True
        n["attrs"] = {}
        n["channelBox"] = []
        for attr, nice, typ, plug, comp in _CB:
            v = 1.0 if plug == "visibility" else float(cur[plug][comp])
            meta = {"plug": plug, "comp": comp, "nice": nice, "type": typ,
                    "default": 1.0 if plug in ("visibility", "scale") else 0.0}
            if typ == "bool":
                meta.update(min=0.0, max=1.0)
            n["attrs"][attr] = meta
            n["channelBox"].append([attr, nice, "free", False, v, typ, "", plug, comp, None])
        pts = shape_points if shape_points is not None else (np.asarray(circle_points()) + (pivot or 0.0)).tolist()
        n["shapes"] = [{"type": "curve", "node": shape_name or name + "Shape", "points": [list(map(float, p)) for p in pts]}]
    return n


def world_matrix(inst, node):
    """Current world matrix (4x4, row vectors) of a rig node, or of the transform of a shape."""
    rig = inst.rig
    c = rig.prog.compiler
    for nm in (node, (c.nodes.get(node) or {}).get("parent")):
        if nm and (nm, "worldMatrix") in c.oslots:
            s = c.oslots[(nm, "worldMatrix")][0]
            return np.asarray(rig.prog.V[s:s + 16], float).reshape(4, 4).copy()
    pw = ((c.nodes.get(node) or {}).get("values") or {}).get("parentWorld")
    return np.asarray(pw, float).reshape(4, 4) if pw is not None else np.identity(4)


def mesh_points(inst, mesh):
    """World positions of a rig mesh as toolanim shows it now."""
    rig = inst.rig
    for m in rig.meshes:
        if m["name"] == mesh or m["src"].get("node") == mesh:
            return np.asarray(rig.prog.mesh_points(m["src"]), float)
    raise KeyError(mesh)


def plug_source(inst, node, plug):
    """[src node, src plug, src comp] feeding node.plug in the rig as compiled (graph edits included)."""
    from ..engine.compiler import norm_plug
    want = norm_plug(plug)
    for sn, sp, sc, dn, dp, dc in inst.rig.prog.compiler.data["connections"]:
        if dn == node and norm_plug(dp) == want:
            return [sn, sp, sc]
    return None


def insert_deformer(inst, mesh, deformer, gi=0):
    """(connect, disconnect) that put a deformer last in a mesh's history, like Maya's deformer commands:
    what fed mesh.inMesh now feeds deformer.input[gi].inputGeometry."""
    src = plug_source(inst, mesh, "inMesh")
    if src is None:
        raise ValueError("%s has no history to deform in this rig" % mesh)
    return ([[src[0], src[1], src[2], deformer, "input[%d].inputGeometry" % gi, -1],
             [deformer, "outputGeometry[%d]" % gi, -1, mesh, "inMesh", -1]],
            [[mesh, "inMesh", src[0], src[1]]])           # what fed it: Maya may have tweak / groupParts between


def cluster_node(name, weights, geom_matrix=None, bind_pre_matrix=None, relative=False):
    """Maya cluster on one geometry: per-vertex weights; the handle's worldMatrix goes to .matrix and
    bindPreMatrix is the inverse of the handle's world matrix at creation (Maya)."""
    return {"name": name, "type": "cluster",
            "values": {"envelope": 1.0, "relative": 1.0 if relative else 0.0, "angleInterpolation": 3.0,
                       "geomMatrix[0]": list(geom_matrix if geom_matrix is not None else IDENT),
                       "bindPreMatrix": list(bind_pre_matrix if bind_pre_matrix is not None else IDENT)},
            "data": {"geoIndices": [0], "w0": array(weights)}}


def softmod_node(name, weights, center, radius, geom_matrix=None, pre_matrix=None, mode=0, curve=None):
    """Maya softMod on one geometry (falloffMode 0 = volume, 1 = surface). falloffCurve keys [pos, value, interp]
    (Maya's default: 1 at the centre to 0 at the radius, smooth). The handle's worldMatrix goes to .matrix,
    preMatrix is its world matrix at creation (Maya)."""
    return {"name": name, "type": "softMod",
            "values": {"envelope": 1.0, "falloffRadius": float(radius), "falloffMode": float(mode),
                       "falloffCenter": [float(x) for x in center], "falloffMasking": 1.0,
                       "geomMatrix[0]": list(geom_matrix if geom_matrix is not None else IDENT),
                       "preMatrix": list(pre_matrix if pre_matrix is not None else IDENT)},
            "data": {"geoIndices": [0], "w0": array(weights),
                     "falloffCurve": curve or [[0.0, 1.0, 2], [1.0, 0.0, 2]]}}


def handle_node(name, control, kind="cluster"):
    """The handle shape Maya puts under the control of a cluster / softMod made with -weightedNode: it feeds the
    deformer's clusterXforms / softModXforms (the deformer only acts with its handle connected)."""
    return {"name": name, "type": kind + "Handle", "parent": control, "values": {}, "data": {}}


def handle_connections(handle, control, deformer, kind="cluster"):
    """Connections of a deformer to its control, as cluster -weightedNode makes them."""
    out, into = ("clusterTransforms[0]", "clusterXforms") if kind == "cluster" else ("softModTransforms", "softModXforms")
    return [[control, "worldMatrix[0]", -1, deformer, "matrix", -1]] + \
           [[handle, "%s.%s" % (out, m), -1, deformer, "%s.%s" % (into, m), -1]
            for m in ("preMatrix", "weightedMatrix", "postMatrix")]
