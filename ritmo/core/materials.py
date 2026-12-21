"""Materials made or edited in toolanim (Hypershade): Maya lambert and Arnold aiStandardSurface, their
assignments to geometry and what the viewport draws for them. Saved with the scene and rebuilt in Maya.

scene.materials:   [{"name", "type", "attrs": {...}, "ref": bool}]   ref: a shader that came with a set / rig,
                   edited here (Maya: setAttr on that shader instead of a new one)
scene.mat_assign:  [{"target": ["model", name] | ["set", namespace, path] | ["rig", namespace, mesh],
                     "faces": [face ids] (models only, optional), "material": name}]
"""
import copy

TYPES = {
    "lambert": {
        "color": [0.5, 0.5, 0.5], "colorTex": "", "diffuse": 0.8, "transparency": [0.0, 0.0, 0.0],
        "ambientColor": [0.0, 0.0, 0.0], "incandescence": [0.0, 0.0, 0.0], "normalTex": "",
    },
    "aiStandardSurface": {
        "base": 0.8, "baseColor": [0.8, 0.8, 0.8], "baseColorTex": "", "diffuseRoughness": 0.0, "metalness": 0.0,
        "specular": 1.0, "specularColor": [1.0, 1.0, 1.0], "specularRoughness": 0.2, "specularIOR": 1.5,
        "transmission": 0.0, "transmissionColor": [1.0, 1.0, 1.0], "subsurface": 0.0,
        "subsurfaceColor": [1.0, 1.0, 1.0], "coat": 0.0, "coatRoughness": 0.1, "sheen": 0.0,
        "emission": 0.0, "emissionColor": [1.0, 1.0, 1.0], "opacity": [1.0, 1.0, 1.0], "normalTex": "",
    },
}
# Attribute Editor layout (Maya's sections) and nice names
SECTIONS = {
    "lambert": [("Common Material Attributes", ["color", "colorTex", "transparency", "ambientColor", "incandescence",
                                                "diffuse"]),
                ("Bump Mapping", ["normalTex"])],
    "aiStandardSurface": [("Base", ["base", "baseColor", "baseColorTex", "diffuseRoughness", "metalness"]),
                          ("Specular", ["specular", "specularColor", "specularRoughness", "specularIOR"]),
                          ("Transmission", ["transmission", "transmissionColor"]),
                          ("Subsurface", ["subsurface", "subsurfaceColor"]),
                          ("Coat", ["coat", "coatRoughness"]), ("Sheen", ["sheen"]),
                          ("Emission", ["emission", "emissionColor"]),
                          ("Geometry", ["opacity", "normalTex"])],
}
NICE = {"colorTex": "Color (file)", "baseColorTex": "Base Color (file)", "normalTex": "Normal Map (file)",
        "specularIOR": "IOR", "diffuseRoughness": "Diffuse Roughness"}


def nice(attr):
    if attr in NICE:
        return NICE[attr]
    out = ""
    for ch in attr:
        out += (" " + ch) if ch.isupper() else ch
    return out[:1].upper() + out[1:]


MAYA_DEFAULTS = {"lambert1", "standardSurface1", "particleCloud1", "shaderGlow1"}


def new(scene, typ="lambert", name=None, attrs=None, ref=False):
    """A material of any Maya / Arnold type (the other shading nodes: ritmo.core.shadenet.create)."""
    from . import shadenet
    used = {m["name"] for m in scene.materials} | set(getattr(scene, "shade_nodes", {}))
    if not ref:
        used |= set(shadenet.base(scene))
    if typ not in TYPES and not shadenet.is_material(typ):
        raise ValueError("%s is not a material" % typ)
    if not ref:
        used |= MAYA_DEFAULTS                    # Maya's own lambert1 / standardSurface1: the first new is lambert2
    base = name or typ + "1"
    nm = base
    if nm in used:
        stem = base.rstrip("0123456789")
        k = 1
        while "%s%d" % (stem, k) in used:
            k += 1
        nm = "%s%d" % (stem, k)
    mat = {"name": nm, "type": typ, "attrs": copy.deepcopy(TYPES.get(typ, {})), "in": {}}
    if attrs:
        mat["attrs"].update(attrs)
    if ref:
        mat["ref"] = True
    scene.materials.append(mat)
    bump(scene)
    return mat


def get(scene, name):
    return next((m for m in scene.materials if m["name"] == name), None)


def bump(scene):
    scene.mat_rev = getattr(scene, "mat_rev", 0) + 1


def duplicate(scene, name):
    m = get(scene, name)
    if m is None:
        return None
    d = new(scene, m["type"], m["name"], copy.deepcopy(m["attrs"]))
    d["in"] = dict(m.get("in") or {})
    if m.get("ref"):                             # a shot shader: what Maya gave it too
        from . import shadenet
        d["attrs"], d["in"] = copy.deepcopy(shadenet.values(scene, m["name"])), shadenet.inputs(scene, m["name"])
    return d


def rename(scene, old, new_name):
    m = get(scene, old)
    if m is None or not new_name or get(scene, new_name) is not None:
        return False
    from . import shadenet
    return shadenet.rename(scene, old, new_name)


def delete(scene, name):
    from . import shadenet
    if name not in shadenet.base(scene):
        shadenet.delete(scene, name)
    scene.materials[:] = [m for m in scene.materials if m["name"] != name]
    scene.mat_assign[:] = [a for a in scene.mat_assign if a["material"] != name]
    bump(scene)


def assign(scene, target, name, faces=None):
    """Maya: Assign Existing Material. Whole objects replace what they had; faces add a per-face assignment."""
    target = list(target)
    if faces:
        fs = sorted(set(int(f) for f in faces))
        for a in scene.mat_assign:                      # faces move from their old per-face assignment
            if a["target"] == target and a.get("faces"):
                a["faces"] = [f for f in a["faces"] if f not in fs]
        scene.mat_assign[:] = [a for a in scene.mat_assign if not (a["target"] == target and a.get("faces") == [])]
        scene.mat_assign.append({"target": target, "faces": fs, "material": name})
    else:
        scene.mat_assign[:] = [a for a in scene.mat_assign if a["target"] != target]
        scene.mat_assign.append({"target": target, "material": name})
    bump(scene)


def assigned(scene, target):
    """(whole-object material or None, {face: material})."""
    target = list(target)
    whole, faces = None, {}
    for a in getattr(scene, "mat_assign", ()):
        if a["target"] != target:
            continue
        if a.get("faces"):
            for f in a["faces"]:
                faces[f] = a["material"]
        else:
            whole = a["material"]
    return whole, faces


def users(scene, name):
    return [a for a in scene.mat_assign if a["material"] == name]


def view(mat):
    """What the viewport draws for a material: {"name", "color", "texture", "pbr", "weight", "alpha"}."""
    a = mat["attrs"]
    if mat["type"] == "aiStandardSurface":
        k = float(a.get("base", 0.8))
        col = [c * k for c in a.get("baseColor", [0.8] * 3)]
        if a.get("emission", 0.0) > 0:
            e = float(a["emission"])
            col = [min(1.0, c + e * ec) for c, ec in zip(col, a.get("emissionColor", [1, 1, 1]))]
        tex = a.get("baseColorTex") or None
        from .shadeeval import see_through
        alpha = see_through(sum(a.get("opacity", [1, 1, 1])) / 3.0, a.get("transmission", 0.0))
        return {"name": mat["name"], "color": col, "texture": tex, "pbr": True, "weight": k, "alpha": alpha}
    k = float(a.get("diffuse", 0.8))
    col = [min(1.0, c * k / 0.8 + i) for c, i in zip(a.get("color", [0.5] * 3), a.get("incandescence", [0, 0, 0]))]
    alpha = 1.0 - sum(a.get("transparency", [0, 0, 0])) / 3.0
    return {"name": mat["name"], "color": col, "texture": a.get("colorTex") or None, "pbr": False,
            "weight": k / 0.8, "alpha": alpha}


def look(scene, mat, dirs=()):
    """view() of a material with its network: textures and utilities connected to it included."""
    from . import shadeeval, shadenet
    if mat is None:
        return None
    if isinstance(mat, str):
        mat = get(scene, mat) or {"name": mat, "type": shadenet.node_type(scene, mat), "attrs": {}, "in": {}, "ref": True}
    tex = any(mat["attrs"].get(k) for k in ("colorTex", "baseColorTex"))
    if mat["type"] in TYPES and not mat.get("in") and (tex or not mat.get("ref")):
        return view(mat)
    if mat.get("ref") and mat["name"] not in shadenet.base(scene):
        return view(mat)                              # an edit of a scene saved before networks were read
    return shadeeval.look(scene, mat["name"], dirs)


def adopt(scene, md):
    """A shader that came with a set / rig, made editable here (its current colour / texture kept)."""
    from . import shadenet
    nm = shadenet.canon(scene, md.get("name", ""), md.get("ns"))
    m = get(scene, nm) or get(scene, md.get("name", ""))
    if m is not None:
        return m
    if nm in shadenet.base(scene):                    # its network is known: edits go on top of it
        return shadenet.edit(scene, nm)
    typ = "aiStandardSurface" if md.get("pbr") else "lambert"
    col = list(md.get("color") or [0.7, 0.7, 0.7])[:3]
    attrs = {"baseColor": col, "baseColorTex": md.get("texture") or ""} if typ == "aiStandardSurface" else \
        {"color": col, "colorTex": md.get("texture") or "", "diffuse": 0.8}
    return new(scene, typ, md.get("name") or "material", attrs, ref=True)


def resolve(scene, md, ns=None, dirs=()):
    """The material the viewport draws for a shader of a set / rig: its toolanim edit, else itself."""
    if not md.get("name") or not (scene.materials or getattr(scene, "shade_nodes", None)
                                  or getattr(scene, "shade_base", None)):
        return md
    from . import shadenet
    m = get(scene, md["name"])
    if m is not None:
        return look(scene, m, dirs)
    nm = shadenet.canon(scene, md["name"], ns)
    if nm not in shadenet.base(scene):
        return md
    if not shadenet.touched(scene, nm):
        if "alpha" in md:
            return md
        from . import shadeeval                       # the shot's own shader: its transparency / transmission
        cache = scene.__dict__.setdefault("_alpha_cache", {})
        key = (id(shadenet.base(scene)), nm)
        a = cache.get(key)
        if a is None:
            a = cache[key] = shadeeval.alpha(scene, nm)
        return md if a >= 1.0 else dict(md, alpha=a)
    return look(scene, nm, dirs)


def export(scene):
    """For ritmo_maya.import_materials."""
    from . import shadenet
    return {"materials": copy.deepcopy(scene.materials), "assign": copy.deepcopy(scene.mat_assign),
            "nodes": shadenet.export_nodes(scene)}
