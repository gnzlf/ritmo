"""python tests/test_partial_eval.py rig.rrig.json [...] : incremental (dirty) evaluation against full runs,
channel by channel (every control world matrix, every deformed mesh point), plus sequences of edits."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.engine.runtime import RigProgram

bad_all = 0
for path in sys.argv[1:]:
    rp = RigProgram(path)
    rp.prepare_partial()
    print("%s: partial=%s" % (os.path.basename(path)[:40], rp.partial))
    if not rp.partial:
        print("   ", [w for w in rp.warnings if "incremental" in w]); bad_all += 1
        continue
    outs = list(rp.ctrl_slot.values())
    oidx = np.concatenate([np.arange(s, s + 16) for s in outs])
    gidx = [(m["goff"], m["n"]) for m in rp.meshes if "goff" in m]
    rng = np.random.RandomState(1)
    rp.run(True, full=True)
    bad = []
    tp = tf = 0.0
    cids = list(rp.channels)
    for k, cid in enumerate(cids):
        slot, meta = rp.channels[cid]
        old = rp.V[slot]
        rp.V[slot] = old + rng.uniform(0.2, 0.6) * (1 if k % 2 else -1)
        t = time.perf_counter(); rp.run(True); tp += time.perf_counter() - t
        pv = rp.V[oidx].copy(); pg = np.concatenate([rp.G[a:a + 3 * n] for a, n in gidx]) if gidx else np.zeros(0)
        t = time.perf_counter(); rp.run(True, full=True); tf += time.perf_counter() - t
        fv = rp.V[oidx]; fg = np.concatenate([rp.G[a:a + 3 * n] for a, n in gidx]) if gidx else np.zeros(0)
        ev = float(np.abs(pv - fv).max()); eg = float(np.abs(pg - fg).max()) if len(fg) else 0.0
        if ev > 1e-6 * max(1, np.abs(fv).max()) or eg > 1e-5 * max(1, np.abs(fg).max()):
            bad.append((cid, ev, eg))
        rp.V[slot] = old
        rp.run(True, full=True)
    # random sequences of several edits between runs (scrubbing / multi-select drags)
    seq_bad = 0
    for it in range(40):
        for cid in rng.choice(cids, rng.randint(1, 6), replace=False):
            rp.V[rp.channels[cid][0]] += rng.uniform(-0.3, 0.3)
        rp.run(True)
        pv = rp.V[oidx].copy()
        rp.run(True, full=True)
        if np.abs(pv - rp.V[oidx]).max() > 1e-6 * max(1, np.abs(rp.V[oidx]).max()):
            seq_bad += 1
    print("   %d channels: %d mismatches, sequences bad %d; partial %.2f ms vs full %.2f ms per edit"
          % (len(cids), len(bad), seq_bad, tp / len(cids) * 1000, tf / len(cids) * 1000))
    for b in bad[:8]:
        print("    ", b)
    bad_all += len(bad) + seq_bad
print("ALL OK" if bad_all == 0 else "FAILED")
