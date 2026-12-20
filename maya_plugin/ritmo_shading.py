"""Shading networks between Maya and toolanim: every shading node of Maya and Arnold with all its attributes.

catalog()            the node types Maya knows (attributes, defaults, ranges): ritmo/core/shading_nodes.json
networks()           the shading networks of the scene: {"nodes": {name: {"type", "attrs", "in"}}}
apply_network(d)     rebuild / edit in Maya what was made or changed in toolanim's Hypershade
"""
import json

import maya.cmds as cmds

# attributes every node has: not part of a shading network
SKIP = {"message", "caching", "frozen", "isHistoricallyInteresting", "nodeState", "binMembership", "renderPassMode",
        "publishedNodeInfo", "isCollapsed", "blackBox", "borderConnections", "containerType", "creationDate", "creator",
        "customTreatment", "iconName", "rmbCommand", "templateName", "templatePath", "uiTreatment", "viewMode",
        "viewName", "objectId", "opacityDepth", "primitiveId", "rayDepth", "refractionLevel", "rayInstance",
        "attributeAliasList", "aiUserOptions", "aiOverride", "infoBits", "rayDirection", "rayOrigin", "triangleNormalCamera",
        "pointCamera", "pointObj", "pointWorld", "lightDataArray", "matrixEyeToWorld", "matrixWorldToEye", "xPixelAngle",
        "uvFilterSize_", "filterSize_", "dagSetMembers", "dnSetMembers", "memberWireframeColor", "isLayer", "annotation",
        "partition", "groupNodes", "usedBy", "defaultShadowMask", "objectType", "normalCameraRaw"}
PLACE3D = ("translate", "rotate", "scale", "shear", "rotateOrder", "worldInverseMatrix", "wim", "localSpace")
KINDS = {"float": "float", "double": "float", "doubleLinear": "float", "floatLinear": "float", "doubleAngle": "float",
         "floatAngle": "float", "time": "float", "half": "float", "bool": "bool", "enum": "enum", "long": "int",
         "short": "int", "byte": "int", "char": "int", "longLong": "int", "int64": "int", "float3": "float3",
         "double3": "float3", "long3": "float3", "short3": "float3", "float2": "float2", "double2": "float2",
         "long2": "float2", "short2": "float2", "matrix": "matrix", "fltMatrix": "matrix", "message": "message"}
SG_IN = ("surfaceShader", "volumeShader", "displacementShader", "aiSurfaceShader", "aiVolumeShader")
_TABLE = {}


def _q(attr, typ, **kw):
    try:
        return cmds.attributeQuery(attr, type=typ, **kw)
    except Exception:
        return None


def _kind(node, a, typ):
    t = _q(a, typ, attributeType=True)
    if t == "typed":
        try:
            t = cmds.getAttr(node + "." + a, type=True) if not _q(a, typ, multi=True) else None
        except Exception:
            t = None
        if t is None:
            s = _q(a, typ, listDefault=True)
            return "string" if not s else "other"
        return "string" if t == "string" else KINDS.get(t, "other")
    if t in ("compound", "spectrumRGB", "reflectanceRGB", "spectrum", "reflectance"):
        ch = _q(a, typ, listChildren=True) or []
        if t != "compound":
            return "float3"
        return "compound" if ch else "other"
    return KINDS.get(t, "other")


def table(typ, node=None):
    """[[attr, kind, default, min, max, enum names, io, multi, parent, children]] of a node type; io: "i" input,
    "o" output. node: any node of that type (made and deleted when there is none)."""
    if typ in _TABLE:
        return _TABLE[typ]
    made = None
    if node is None:
        made = node = cmds.createNode(typ, skipSelect=True)
    out = []
    kinds = {}
    for a in cmds.listAttr(node) or []:
        a = a.split(".")[-1]
        if a in SKIP or a in kinds or a.startswith(("aiEnableMatte_", "ktr", "dccaux")):
            continue
        if typ == "place3dTexture" and not a.startswith(PLACE3D):
            continue
        if _q(a, typ, exists=True) is not True or _q(a, typ, internal=False, hidden=True) and a != "worldInverseMatrix" \
                and not a.startswith("out") and a not in ("uvCoord", "normalCamera", "uvFilterSize", "fileTextureNamePattern"):
            continue
        par = (_q(a, typ, listParent=True) or [None])[0]
        if par in SKIP or (typ == "shadingEngine" and a not in SG_IN):
            continue
        if par and kinds.get(par) in ("float3", "float2"):
            continue                                      # R, G, B of a colour: listed with it
        k = "color" if typ == "shadingEngine" else "matrix" if a.endswith(("Matrix", "matrix")) else _kind(node, a, typ)
        kinds[a] = k
        ch = _q(a, typ, listChildren=True) or []
        if k == "float3" and _q(a, typ, usedAsColor=True):
            k = "color"
        w = _q(a, typ, writable=True)
        io = "i" if w and not (a.startswith("out") and typ not in ("surfaceShader", "volumeShader", "shaderOverride")) else "o"
        if a in ("outColor", "outTransparency", "outGlowColor", "outMatteOpacity") and typ in ("surfaceShader", "volumeShader"):
            io = "io"
        d = None
        if k in ("float", "int", "bool", "enum", "float2", "float3", "color"):
            d = _q(a, typ, listDefault=True)
            if d and k in ("float", "int", "bool", "enum"):
                d = d[0]
            if k in ("int", "enum", "bool") and d is not None and not isinstance(d, list):
                d = int(d)
            if k == "color" and (not d or len(d) != 3):
                d = [0.0, 0.0, 0.0]
        rng = []
        for has, get in (("minExists", "minimum"), ("maxExists", "maximum"), ("softMinExists", "softMin"),
                         ("softMaxExists", "softMax")):
            v = _q(a, typ, **{get: True}) if k in ("float", "int") and _q(a, typ, **{has: True}) else None
            rng.append(v[0] if v else None)
        en = None
        if k == "enum":
            en = (_q(a, typ, listEnum=True) or [""])[0]
        out.append([a, k, d, rng, en, io, 1 if _q(a, typ, multi=True) else 0, par, ch if k in ("float2", "float3", "color") else None])
    if made:
        # what a new node really has (some nodes set values of their own when they are made)
        for r in out:
            if r[5] == "i" and not r[6] and not r[7] and r[1] in ("float", "int", "bool", "enum", "float2", "float3", "color", "string"):
                v = _get(node, r[0])
                if v is not None:
                    r[2] = v
        try:
            cmds.delete(made)
        except Exception:
            pass
    _TABLE[typ] = out
    return out


def _get(node, plug):
    try:
        v = cmds.getAttr(node + "." + plug)
    except Exception:
        return None
    if isinstance(v, (list, tuple)):
        v = v[0] if len(v) == 1 and isinstance(v[0], (list, tuple)) else v
        return [round(float(x), 6) if isinstance(x, (int, float)) else x for x in v]
    if isinstance(v, bool):
        return int(v)
    return round(v, 6) if isinstance(v, float) else v


GROUPS = [   # (Create tree path, classification)
    (("Maya", "Surface"), "shader/surface"), (("Maya", "Volumetric"), "shader/volume"),
    (("Maya", "Displacement"), "shader/displacement"), (("Maya", "2D Textures"), "texture/2d"),
    (("Maya", "3D Textures"), "texture/3d"), (("Maya", "Env Textures"), "texture/environment"),
    (("Maya", "Other Textures"), "texture/other"), (("Maya", "Utilities"), "utility"), (("Maya", "Glow"), "postprocess"),
    (("Arnold", "Surface"), "rendernode/arnold/shader/surface"), (("Arnold", "Volume"), "rendernode/arnold/shader/volume"),
    (("Arnold", "Texture"), "rendernode/arnold/texture"), (("Arnold", "Legacy"), "rendernode/arnold/legacy"),
    (("Arnold", "Utility AOV"), "rendernode/arnold/utility/aov"),
    (("Arnold", "Utility Conversion"), "rendernode/arnold/utility/conversion"),
    (("Arnold", "Utility Math"), "rendernode/arnold/utility/math"),
    (("Arnold", "Utility Shader"), "rendernode/arnold/utility/shader"),
    (("Arnold", "User Data"), "rendernode/arnold/utility/user data"),
    (("Arnold", "Utility Volume"), "rendernode/arnold/utility/volume"),
]


def catalog():
    """Every shading node type of this Maya (with Arnold loaded) and its attributes."""
    types = {}
    for t in sorted(cmds.allNodeTypes() or []):
        cl = [x for c in (cmds.getClassification(t) or []) for x in c.split(":")]
        hit = None
        for path, pre in GROUPS:
            if any(x == pre or x.startswith(pre + "/") for x in cl):
                if path[0] == "Arnold" or (not t.startswith("ai") and t != "cryptomatte"):
                    hit = path
        if hit is None:
            continue
        try:
            types[t] = {"group": list(hit), "attrs": table(t)}
        except Exception as e:
            print("catalog:", t, e)
    for t in ("shadingEngine", "multiplyDivide", "plusMinusAverage", "floatMath", "colorMath", "colorCorrect", "colorLogic",
              "colorCondition", "colorComposite", "colorMask", "colorConstant", "floatComposite", "floatCondition",
              "floatConstant", "floatCorrect", "floatLogic", "floatMask", "vectorProduct", "premultiply", "unpremultiply",
              "channels", "simplexNoise", "addDoubleLinear", "multDoubleLinear", "animBlendNodeAdditive"):
        if t not in types and t in cmds.allNodeTypes():
            try:
                types[t] = {"group": ["Maya", "Utilities"] if t != "shadingEngine" else ["", "shadingEngine"], "attrs": table(t)}
            except Exception as e:
                print("catalog:", t, e)
    return types


# ------------------------------------------------------------------------------------------ scene -> toolanim
def _is_shading(node):
    try:
        t = cmds.nodeType(node)
    except RuntimeError:                                     # two nodes of that name (a fluid texture and its transform)
        return False
    if t == "place3dTexture":
        return True
    if cmds.ls(node, dagObjects=True) or t in ("time", "colorManagementGlobals", "shadingEngine", "objectSet", "expression",
                                               "displayLayer", "renderLayer", "reference"):
        return False
    return not t.startswith("animCurve")


def _values(node, typ):
    """Values that are not the type's defaults, elements of arrays included."""
    out = {}
    rows = table(typ)
    kids = {}
    for r in rows:
        if r[7]:
            kids.setdefault(r[7], []).append(r)
    plain = ("float", "int", "bool", "enum", "float2", "float3", "color", "string")

    def same(a, b):
        if isinstance(a, list) and isinstance(b, list):
            return len(a) == len(b) and all(abs(x - y) < 1e-5 for x, y in zip(a, b))
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) < 1e-5
        return a == b or (not a and not b)

    def walk(r, prefix, inside):
        a, k, d = r[0], r[1], r[2]
        if "i" not in r[5]:
            return
        base = prefix + a
        idx = [None]
        if r[6]:
            idx = (cmds.getAttr(node + "." + base, multiIndices=True) or [])[:200]
        for i in idx:
            p = base if i is None else "%s[%d]" % (base, i)
            if k == "compound":
                for c in kids.get(a, ()):
                    walk(c, p + "." if i is not None or prefix else "", inside or i is not None)
            elif k in plain:
                v = _get(node, p)
                if v is not None and (inside or i is not None or not same(v, d)):
                    out[p] = v
    for r in rows:
        if not r[7]:
            try:
                walk(r, "", False)
            except Exception:
                pass
    return out


def _sources(node):
    """{input plug: "node.plug"} from shading nodes."""
    con = cmds.listConnections(node, source=True, destination=False, plugs=True, connections=True,
                               skipConversionNodes=True) or []
    out = {}
    for d, s in zip(con[::2], con[1::2]):
        dp = d.split(".", 1)[1]
        sn, sp = s.split(".", 1)
        if dp.split("[")[0].split(".")[0] in SKIP or not _is_shading(sn):
            continue
        out[_long(node, dp)] = "%s.%s" % (cmds.ls(sn)[0].split("|")[-1], _long(sn, sp))
    return out


def _long(node, plug):
    try:
        parts = []
        for x in plug.split("."):
            nm, br, idx = x.partition("[")
            parts.append((cmds.attributeQuery(nm, node=node, longName=True) or nm) + br + idx)
        return ".".join(parts)
    except Exception:
        return plug


def networks(materials=None, max_nodes=20000):
    """The shading networks of the scene. Only what differs from each node's defaults is written."""
    nodes = {}
    sgs = [s for s in cmds.ls(type="shadingEngine") or [] if s != "initialParticleSE"]
    for sg in sgs:
        ins = {}
        for a in SG_IN:
            if not cmds.attributeQuery(a, node=sg, exists=True):
                continue
            src = cmds.listConnections(sg + "." + a, source=True, destination=False, plugs=True, skipConversionNodes=True) or []
            if src and _is_shading(src[0].split(".")[0]):
                n, p = src[0].split(".", 1)
                ins[a] = "%s.%s" % (n, _long(n, p))
        if ins:
            nodes[sg] = {"type": "shadingEngine", "attrs": {}, "in": ins}
    todo = [s.split(".")[0] for d in nodes.values() for s in d["in"].values()]
    todo += [m for m in (materials or cmds.ls(materials=True) or []) if m not in todo and _is_shading(m)]
    while todo and len(nodes) < max_nodes:
        n = todo.pop()
        if n in nodes or not cmds.objExists(n):
            continue
        typ = cmds.nodeType(n)
        try:
            e = nodes[n] = {"type": typ, "attrs": _values(n, typ), "in": _sources(n)}
        except Exception as ex:
            print("shading network: %s: %s" % (n, ex))
            continue
        todo += [s.split(".")[0] for s in e["in"].values()]
    return {"version": 1, "nodes": nodes}


# ------------------------------------------------------------------------------------------ toolanim -> scene
def _find(name, namespace=None):
    for pat in (name, "%s:%s" % (namespace, name) if namespace else name, "*:" + name, "*:*:" + name):
        hit = cmds.ls(pat) or []
        if hit:
            return hit[0]
    return None


def _as_flag(typ):
    cl = ":".join(cmds.getClassification(typ) or [])
    if "shader/" in cl and "utility/shader" not in cl.replace("rendernode/arnold/utility/shader", "utility/shader"):
        return {"asShader": True}
    return {"asTexture": True} if "texture/" in cl else {"asUtility": True}


def _set(node, plug, v):
    p = node + "." + plug
    if cmds.getAttr(p, lock=True):
        return
    if isinstance(v, str):
        cmds.setAttr(p, v, type="string")
    elif isinstance(v, (list, tuple)):
        t = cmds.getAttr(p, type=True)
        cmds.setAttr(p, *v, **({"type": t} if t in ("float3", "double3", "float2", "double2", "long2", "long3", "short2", "short3") else {}))
    else:
        cmds.setAttr(p, v)


def _disconnect(p):
    for s in cmds.listConnections(p, source=True, destination=False, plugs=True) or []:
        try:
            cmds.disconnectAttr(s, p)
        except Exception as e:
            print("toolanim: disconnect %s: %s" % (p, e))


def apply_network(d, namespace=None):
    """d: {"nodes": {name: {"type", "attrs", "in", "new"}}}: new nodes are made, the others are edited in place
    (reference edits); "in" values of None are disconnections. Returns {toolanim name: Maya node}."""
    todo = d.get("nodes") or {}
    known = set(cmds.allNodeTypes() or [])
    if any(e.get("type", "").startswith("ai") and e["type"] not in known for e in todo.values()):
        try:
            cmds.loadPlugin("mtoa", quiet=True)
        except Exception:
            print("toolanim: Arnold (mtoa) is not available: its nodes are not made")
        known = set(cmds.allNodeTypes() or [])
    if any(e.get("type") not in known and not e.get("type", "").startswith("ai") for e in todo.values()):
        for plug in ("lookdevKit", "shaderFXPlugin"):          # colorCorrect, floatMath...; StingrayPBS
            try:
                cmds.loadPlugin(plug, quiet=True)
            except Exception:
                print("toolanim: plug-in %s is not available" % plug)
        known = set(cmds.allNodeTypes() or [])
    defaults = set(cmds.ls(defaultNodes=True) or []) | {"lambert1", "standardSurface1"}
    names = {}
    for name, e in todo.items():
        typ = e.get("type")
        if not e.get("new"):
            hit = _find(name, namespace)
            if hit is None:
                print("toolanim: shading node %s not found" % name)
            else:
                names[name] = hit
            continue
        if typ not in known:
            alt = {"aiStandardSurface": "standardSurface", "aiLambert": "lambert", "aiImage": "file"}.get(typ)
            if alt is None:
                print("toolanim: node type %s is not available in this Maya (%s)" % (typ, name))
                continue
            typ = alt
        if cmds.objExists(name) and cmds.nodeType(name) == typ and name not in defaults:
            names[name] = name                              # imported before: updated
            for p in list(_sources(name)):
                if p not in (e.get("in") or {}):
                    _disconnect(name + "." + p)
            continue
        nm = "toolanim_" + name if name in defaults else name
        if typ == "shadingEngine":
            names[name] = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=nm)
        else:
            n = cmds.shadingNode(typ, name=nm, **_as_flag(typ))
            shp = [x for x in cmds.ls(n, long=True, dag=True, shapes=True) or [] if cmds.nodeType(x) == typ]
            names[name] = shp[0] if shp else n               # fluid textures are shapes under a transform
    # uvTilingMode / colour space rules react to the file name: the name goes first
    for name, e in todo.items():
        n = names.get(name)
        if n is None:
            continue
        for p, v in sorted((e.get("attrs") or {}).items(), key=lambda x: (x[0] not in ("fileTextureName", "filename"), x[0])):
            if v is None:
                continue
            try:
                if cmds.listConnections(n + "." + p, source=True, destination=False) and p not in (e.get("in") or {}):
                    continue                                # something drives it
                _set(n, p, v)
            except Exception as ex:
                print("toolanim: %s.%s: %s" % (n, p, ex))
    for name, e in todo.items():
        n = names.get(name)
        if n is None:
            continue
        for p, src in (e.get("in") or {}).items():
            if p.startswith("dagSet"):
                continue
            if src is None:
                _disconnect(n + "." + p)
                continue
            sn, sp = src.split(".", 1)
            s = names.get(sn) or _find(sn, namespace)
            if s is None:
                print("toolanim: %s.%s: source %s not found" % (n, p, sn))
                continue
            try:
                if not cmds.isConnected(s + "." + sp, n + "." + p):
                    cmds.connectAttr(s + "." + sp, n + "." + p, force=True)
            except Exception as ex:
                print("toolanim: connect %s.%s -> %s.%s: %s" % (s, sp, n, p, ex))
    return names
