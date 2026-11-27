"""Compare Ritmo evaluation against Maya reference poses.

python tests/test_parity.py samples/hero.rrig.json samples/hero_poses.json
"""
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core.graph import Rig, bench  # noqa


def main(rig_path, poses_path, verbose=True):
    rig = Rig(rig_path)
    for w in rig.warnings:
        print("warn:", w)
    poses = json.load(open(poses_path))
    worst = {}
    for pi, pose in enumerate(poses):
        for cid, ch in rig.channels.items():
            ch.set(rig.rest_values[cid])
        for cid, v in pose["values"].items():
            ch = rig.channels.get(cid)
            if ch is None:
                continue
            ch.set(math.radians(v) if ch.kind == "angle" else v)
        rig.evaluate()
        rig.evaluate()
        for name, m in pose["worlds"].items():
            n = rig.nodes.get(name)
            if n is None or "worldMatrix" not in n.out:
                continue
            ref = np.array(m).reshape(4, 4)
            err = float(np.abs(n.out["worldMatrix"] - ref).max())
            worst[name] = max(worst.get(name, 0.0), err)
    bad = {k: v for k, v in worst.items() if v > 1e-3}
    print("nodes compared:", len(worst), "max error:", max(worst.values()))
    for k, v in sorted(bad.items(), key=lambda x: -x[1]):
        print("  MISMATCH %-22s %.5f" % (k, v))
    dt = bench(rig, 200)
    print("eval time: %.3f ms/frame (%d nodes)" % (dt * 1000, len(rig.order)))
    return not bad


if __name__ == "__main__":
    ok = main(*sys.argv[1:3])
    sys.exit(0 if ok else 1)
