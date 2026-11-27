"""python tests/trace.py rig poses pi node.plug [depth]
Collects upstream plugs, probes them in Maya, and reports root-cause nodes
(outputs differ while all their inputs match)."""
import json, math, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram
from ritmo.engine.compiler import norm_plug

MAYAPY = r"C:\Program Files\Autodesk\Maya2024\bin\mayapy.exe"
SCENE = os.environ.get("RITMO_TEST_SCENE", "")   # Maya scene of the production rig under test
rig, poses, pi, start = sys.argv[1:5]
depth = int(sys.argv[5]) if len(sys.argv) > 5 else 6
rp = RigProgram(rig); c = rp.compiler
rp.reset()
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    rp.set_channel(k, v, degrees=True)
rp.run(); rp.run()

# walk upstream: edges (dst node.plug) <- (src node.plug)
node0, plug0 = start.split(".", 1)
edges = []
seen = set()
frontier = [(node0, plug0)]
for d in range(depth):
    nxt = []
    for n, p in frontier:
        for (dn, dp, dc), (sn, sp, sc) in c.incoming.items():
            if dn != n:
                continue
            if c.nodes[n]["type"] in ("transform", "joint") and dp not in ("translate", "rotate", "scale", "offsetParentMatrix", "jointOrient", "inverseScale"):
                continue
            edges.append((n, dp, dc, sn, sp, sc))
            if (sn, sp) not in seen:
                seen.add((sn, sp))
                nxt.append((sn, sp))
    frontier = nxt
plugs = set()
for n, dp, dc, sn, sp, sc in edges:
    plugs.add((n, dp)); plugs.add((sn, sp))
plugs.add((node0, plug0))
names = sorted("%s.%s" % (n, p) for n, p in plugs if not p.startswith("target[") or p.endswith("targetWeight"))
open("work/trace_plugs.txt", "w").write("\n".join(names))
subprocess.run([MAYAPY, "tests/maya_probe.py", SCENE, poses, pi, "work/trace_probe.json", "work/trace_plugs.txt"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
maya = json.load(open("work/trace_probe.json"))


def ritmo_val(n, p):
    p = norm_plug(p)
    if (n, p) in c.oslots:
        s, size = c.oslots[(n, p)]
    elif ("cmp", n, p) in c.vslots:
        s, size = c.vslots[("cmp", n, p)]
    elif (n, p) in c.vslots:
        s, size = c.vslots[(n, p)]
    else:
        return None
    return rp.V[s:s + size].copy()


def close(n, p, mv):
    rv = ritmo_val(n, p)
    if rv is None or isinstance(mv, str) or mv is None:
        return None
    m = np.array(mv, float).reshape(-1)
    if any(a in p for a in ("rotate", "Rotate")) and "atrix" not in p:
        m = np.radians(m)
    k = min(len(m), len(rv))
    return float(np.abs(m[:k] - rv[:k]).max()), rv[:k], m[:k]


bad = {}
for name in names:
    n, p = name.split(".", 1)
    r = close(n, p, maya.get(name))
    if r and r[0] > 1e-3:
        bad[(n, p)] = r
print("upstream plugs:", len(names), "mismatching:", len(bad))
for (n, p), r in sorted(bad.items()):
    print("  BAD %s.%s (%s) ritmo %s maya %s" % (n, p, c.nodes[n]["type"], np.round(r[1], 4), np.round(r[2], 4)))
# root causes: node whose output mismatches but all inputs match
for (n, p), r in bad.items():
    ins = [(dp, sn, sp) for (nn, dp, dc, sn, sp, sc) in edges if nn == n]
    in_bad = [x for x in ins if (n, x[0]) in bad]
    if not in_bad and not c.is_output(n, p):
        continue
    if not in_bad:
        print("ROOT %s.%s (%s) err %.4f  ritmo %s  maya %s" % (n, p, c.nodes[n]["type"], r[0], np.round(r[1], 4), np.round(r[2], 4)))
        for dp, sn, sp in ins[:8]:
            rr = close(n, dp, maya.get("%s.%s" % (n, dp)))
            print("      in %-40s <- %s.%s   %s" % (dp, sn, sp, "" if rr is None else "ritmo %s maya %s" % (np.round(rr[1], 4), np.round(rr[2], 4))))
