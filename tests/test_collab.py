"""python tests/test_collab.py rig.rrig.json : two animators on one master scene - publish / update, claims,
conflicts, a character added by the other, deletions, merge into master (version + 1) and rebase keeping
unpublished work."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core.collab import Collab
fails = []


def check(name, cond, extra=""):
    print("%-58s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


RIG = sys.argv[1]
d = tempfile.mkdtemp()
master = os.path.join(d, "shot.toolanim")
m = Scene(); m.add_rig(RIG, "hero"); m.add_rig(RIG, "prop"); m.start, m.end = 1, 30
m.save(master)


def open_as(user):
    s = Scene(); s.load(master)
    c = Collab(s, master, user); c.join()
    return s, c


A, ca = open_as("ana")
B, cb = open_as("beto")
check("first animator to join owns the master", ca.master_info()["owner"] == "ana" and ca.is_owner() and not cb.is_owner())
ctrls = [n.name for n in A.rigs[0].rig.controls if any(k.endswith("rotateZ") for k in A.rigs[0].rig.channels if k.startswith(n.name + "."))]
c1, c2, c3 = ctrls[1] + ".rotateZ", ctrls[2] + ".rotateZ", ctrls[3] + ".rotateZ"


def key(s, ri, cid, f, v):
    s.frame = f; s.set_value(ri, cid, v); s.set_key(ri, [cid]); s.pending.clear()


key(A, 0, c1, 1, 0.0); key(A, 0, c1, 10, 0.7)
n = ca.publish()
check("ana publishes her keys", n >= 1, "%d channels" % n)
new, moved = cb.pending()
check("beto sees one update", list(new) == ["ana"] and not moved)
r = cb.update()
check("beto gets ana's curve", r["applied"] >= 1 and abs(B.rigs[0].channel_value(c1, 10) - 0.7) < 1e-9)
key(B, 1, c2, 5, 0.4)
cb.publish(); ca.update()
check("ana gets beto's curve on the other character", abs(A.rigs[1].channel_value(c2, 5) - 0.4) < 1e-9)
check("nothing pending after update", not ca.pending()[0] and not cb.pending()[0])
# claims: ana owns hero; both change the same hero channel -> hero's owner wins
ca.claim("hero")
check("claims shared", cb.claims() == {"hero": "ana"} and cb.locked_namespaces() == {"hero"})
key(A, 0, c3, 3, 1.0); key(B, 0, c3, 3, -1.0)
ca.publish(); cb.publish()
cb.update(); ca.update()
check("conflict on hero: ana (owner) wins in beto's scene", abs(B.rigs[0].channel_value(c3, 3) - 1.0) < 1e-9)
check("ana keeps hers", abs(A.rigs[0].channel_value(c3, 3) - 1.0) < 1e-9)
# conflict without a claim: reported, resolved by the animator
key(A, 1, c3, 4, 0.3); key(B, 1, c3, 4, 0.9)
ca.publish()
r = cb.update()
check("conflict on an unclaimed character is reported", len(r["conflicts"]) == 1)
cb.resolve(r["conflicts"], take_theirs=True)
check("take theirs", abs(B.rigs[1].channel_value(c3, 4) - 0.3) < 1e-9)
# a character added by ana appears in beto's scene
A.add_rig(RIG, "extra"); key(A, 2, c1, 1, 0.25)
ca.publish(); r = cb.update()
check("a character added by the other is loaded", "extra" in r["added"] and abs(B.rigs[2].channel_value(c1, 1) - 0.25) < 1e-9)
# deletion travels too
A.rigs[0].layer_curves[0].pop(c1)
ca.publish(); cb.update()
check("deleting a curve travels", c1 not in B.rigs[0].layer_curves[0])
# merge into master: owner only; beto keeps his unpublished work after rebase
try:
    cb.merge_into_master(); ok_perm = False
except PermissionError:
    ok_perm = True
check("only the owner merges", ok_perm)
key(B, 1, ctrls[4] + ".rotateZ", 7, 0.55)            # not published yet
rep = ca.merge_into_master()
check("merge: master version 2, deltas archived", ca.master_info()["version"] == 2 and not ca.deltas() and
      os.path.isdir(os.path.join(master + ".collab", "history", "v1")))
M = Scene(); M.load(master)
check("the master file has everyone's work", abs(M.rigs[1].channel_value(c2, 5) - 0.4) < 1e-9 and
      abs(M.rigs[0].channel_value(c3, 3) - 1.0) < 1e-9 and len(M.rigs) == 3)
new, moved = cb.pending()
check("beto sees the master moved", moved)
cb.update()
check("rebase: beto on version 2, unpublished work kept", cb.version == 2 and
      abs(B.rigs[1].channel_value(ctrls[4] + ".rotateZ", 7) - 0.55) < 1e-9)
check("rebase: master's values for what beto did not touch", abs(B.rigs[1].channel_value(c2, 5) - 0.4) < 1e-9)
ch = cb.my_changes()
check("after rebase only beto's own change is his", list(ch) == ["prop"] and list(ch["prop"]["curves"]["0"]) == [ctrls[4] + ".rotateZ"],
      str({k: list(v["curves"].get("0", {})) for k, v in ch.items()}))
# closing and opening the master again: Join brings back my published (not merged) work
key(B, 1, ctrls[5] + ".rotateZ", 9, 0.77); cb.publish()
B2, cb2 = open_as("beto")
check("reopen + join restores my published work", abs(B2.rigs[1].channel_value(ctrls[5] + ".rotateZ", 9) - 0.77) < 1e-9
      and list(cb2.my_changes()) == ["prop"])
print("ALL OK" if not fails else "FAILED %s" % fails)
