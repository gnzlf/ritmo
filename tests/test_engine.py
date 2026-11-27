"""python tests/test_engine.py work/prod.rrig.json work/prod_poses.json"""
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram  # noqa


def main(rig_path, poses_path, verbose=1):
    t0 = time.time()
    rp = RigProgram(rig_path)
    print("compile %.2fs: %d ops, V=%d G=%d D=%d" % (time.time() - t0, rp.nops, len(rp.V0), len(rp.G0), len(rp.D)))
    for w in rp.warnings[:25]:
        print("  warn:", w[:300])
    ref = json.load(open(poses_path))
    t0 = time.time(); rp.run(); print("first run (jit) %.2fs" % (time.time() - t0))
    for pi, pose in enumerate(ref["poses"]):
        rp.reset()
        for cid, v in pose["values"].items():
            rp.set_channel(cid, v, degrees=True)
        rp.run()
        werr = []
        for c, m in pose["worlds"].items():
            w = rp.control_world(c)
            if w is None:
                continue
            werr.append((float(np.abs(w - np.array(m).reshape(4, 4)).max()), c))
        werr.sort(reverse=True)
        print("pose %d: controls max err %.5f  (worst: %s)" % (pi, werr[0][0], ", ".join("%s %.3f" % (n, e) for e, n in werr[:4])))
        for mname, pts in pose["points"].items():
            mine = rp.mesh_world(mname)
            if mine is None:
                print("   mesh %-30s MISSING" % mname)
                continue
            ref_p = np.array(pts).reshape(-1, 3)
            if ref_p.shape != mine.shape:
                print("   mesh %-30s shape mismatch %s vs %s" % (mname, mine.shape, ref_p.shape))
                continue
            e = np.linalg.norm(mine - ref_p, axis=1)
            print("   mesh %-30s max %.4f  mean %.5f  bad(>0.01) %d/%d" % (mname, e.max(), e.mean(), (e > 0.01).sum(), len(e)))
    n = 50
    t0 = time.perf_counter()
    for _ in range(n):
        rp.run()
    dt = (time.perf_counter() - t0) / n
    print("EVAL: %.2f ms/frame  (%.0f fps)" % (dt * 1000, 1 / dt))


if __name__ == "__main__":
    main(*sys.argv[1:3])
