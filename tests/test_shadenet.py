"""python tests/test_shadenet.py : shading networks (every Maya / Arnold node type made and evaluated, connections,
edits of shot nodes, the viewport's look). No window."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core import materials as mt, shadeeval as ev, shadenet as sn

bad = []


def check(n, ok, info=""):
    print("%-62s %s %s" % (n, "OK" if ok else "FAIL", info))
    if not ok:
        bad.append(n)


sc = Scene()
errs, real = [], print
ev.print = lambda *a: errs.append(a)                     # node errors are printed by the evaluator
t = time.time()
for typ in sn.catalog():
    nm = sn.create(sc, typ)
    try:
        ev.thumb(sc, nm, res=16)
    except Exception as e:
        errs.append((typ, e))
check("every node type is made and evaluated", not errs, "%d types, %.1fs %s" % (len(sn.catalog()), time.time() - t, errs[:6]))

sc = Scene()
m, c, b = sn.create(sc, "aiStandardSurface"), sn.create(sc, "checker"), sn.create(sc, "aiColorCorrect")
check("2D texture comes with its place2dTexture", "place2dTexture1" in sc.shade_nodes)
check("connect", sn.connect(sc, c, "outColor", b, "input") and sn.connect(sc, b, "outColor", m, "baseColor"))
check("cycle refused", not sn.connect(sc, b, "outColor", c, "color1"))
check("colour into a float uses its alpha", sn.connect(sc, c, "outColor", m, "specularRoughness")
      and sn.inputs(sc, m)["specularRoughness"] == c + ".outAlpha")
check("float into a colour drives its components", sn.connect(sc, c, "outAlpha", m, "specularColor")
      and sn.inputs(sc, m).get("specularColorG") == c + ".outAlpha")
check("a colour replaces its components", sn.connect(sc, c, "outColor", m, "specularColor") and "specularColorG" not in sn.inputs(sc, m))
lk = ev.look(sc, m)
check("procedural network is baked", lk["texture"] and os.path.exists(lk["texture"]), lk["texture"])
sn.disconnect(sc, m, "baseColor"); sn.set_value(sc, m, "baseColor", [1.0, 0.0, 0.0]); sn.set_value(sc, m, "base", 0.5)
sn.disconnect(sc, m, "specularRoughness"); sn.disconnect(sc, m, "specularColor")
check("constant network is a colour", ev.look(sc, m)["texture"] is None and np.allclose(ev.look(sc, m)["color"], [.5, 0, 0]), ev.look(sc, m)["color"])

# a shot's network: edits stay apart from what Maya gave
sn.merge_base(sc, {"nodes": {"A:matSG": {"type": "shadingEngine", "attrs": {}, "in": {"surfaceShader": "A:mat.outColor"}},
                             "A:mat": {"type": "blinn", "attrs": {"eccentricity": 0.6}, "in": {"color": "A:f.outColor"}},
                             "A:f": {"type": "file", "attrs": {"fileTextureName": "X:/none/tex.png"}, "in": {}}}})
check("mesh shader names find their material", sn.canon(sc, "matSG", "A") == "A:mat" and sn.canon(sc, "mat") == "A:mat")
check("untouched", not sn.touched(sc, "A:mat"))
check("a plain file is used as it is", ev.look(sc, "A:mat")["texture"] == "X:/none/tex.png")
g = sn.create(sc, "gammaCorrect")
sn.connect(sc, "A:f", "outColor", g, "value"); sn.connect(sc, g, "outValue", "A:mat", "color")
check("edited: touched, base kept", sn.touched(sc, "A:mat") and sc.shade_base["A:mat"]["in"]["color"] == "A:f.outColor")
check("deleting a node drops its connections", sn.delete(sc, g) and "color" not in sn.inputs(sc, "A:mat"))
check("shot nodes cannot be deleted", not sn.delete(sc, "A:f"))
check("rename follows connections", sn.connect(sc, c, "outColor", "A:mat", "color") and sn.rename(sc, c, "myChecker")
      and sn.inputs(sc, "A:mat")["color"] == "myChecker.outColor")
p = os.path.join(os.environ.get("TEMP", "."), "shadenet_test.toolanim")
sc.save(p); s2 = Scene(); s2.load(p); os.remove(p)
check("saved and loaded", sn.inputs(s2, "A:mat") == sn.inputs(sc, "A:mat") and s2.shade_base == sc.shade_base and s2.shade_nodes == sc.shade_nodes)
sc.checkpoint(); sn.set_value(sc, "myChecker", "contrast", 0.2); sc.undo()
check("undo", sn.value(sc, "myChecker", "contrast") == 1.0)
old = mt.new(sc, "lambert", "old1"); old["attrs"]["colorTex"] = "C:/x/a.<UDIM>.png"; sn.upgrade(sc, old)
f = sn.inputs(sc, "old1").get("color", "").split(".")[0]
check("texture paths of older scenes become file nodes", sn.node_type(sc, f) == "file" and "colorTex" not in old["attrs"])
print("ALL OK" if not bad else "FAILURES: %s" % bad)
sys.exit(bool(bad))
