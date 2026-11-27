"""python tests/test_layers.py rig.rrig.json : animation layer logic (headless)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core.scene import Scene  # noqa

sc = Scene()
inst = sc.add_rig(sys.argv[1])
cid = "FKShoulder_L.rotateZ"
assert cid in inst.rig.channels, "missing channel"
ok = True


def check(name, got, exp, tol=1e-6):
    global ok
    good = abs(got - exp) < tol
    ok &= good
    print("%-45s %s  got %.4f expected %.4f" % (name, "OK  " if good else "FAIL", got, exp))


# base animation: 0 at f1, 1.0 at f11
sc.frame = 1; sc.set_value(0, cid, 0.0); sc.set_key(0, [cid])
sc.frame = 11; sc.set_value(0, cid, 1.0); sc.set_key(0, [cid])
check("base f11", inst.channel_value(cid, 11), 1.0)

# additive layer: +0.5 at f11 -> total 1.5
li = sc.add_layer("Fix")
sc.frame = 11
sc.set_value(0, cid, 1.5)
sc.set_key(0, [cid])
check("layer key stores offset", inst.curves[cid].evaluate(11), 0.5)
check("total with layer", inst.channel_value(cid, 11), 1.5)
check("base untouched", inst.base_value(cid, 11), 1.0)

sc.layers[li - 1]["weight"] = 0.5
check("weight 0.5", inst.channel_value(cid, 11), 1.25)
sc.layers[li - 1]["weight"] = 1.0
sc.layers[li - 1]["mute"] = True
check("muted", inst.channel_value(cid, 11), 1.0)
sc.layers[li - 1]["mute"] = False

# engine evaluation receives the layered value
vals = inst.all_values(11)
check("all_values", vals[cid], 1.5)

# save / load round trip
path = os.path.join(tempfile.gettempdir(), "ritmo_layers_test.rscene")
sc.save(path)
sc2 = Scene(); sc2.load(path)
check("reload total", sc2.rigs[0].channel_value(cid, 11), 1.5)
check("reload layers", len(sc2.layers), 1)

# merge into base
sc.merge_layer(li)
check("merged layers", len(sc.layers), 0)
check("merged base f11", inst.base_value(cid, 11), 1.5)
# undo merge
sc.undo()
check("undo merge layers", len(sc.layers), 1)
check("undo merge total", inst.channel_value(cid, 11), 1.5)
check("undo merge base", inst.base_value(cid, 11), 1.0)

print("ALL OK" if ok else "FAILURES")
sys.exit(0 if ok else 1)
