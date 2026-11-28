"""python tests/test_camera.py : the camera model against Maya's MFnCamera.getViewingFrustum (48 cases recorded
from Maya 2024: film fit, film offset, overscan, 2D pan/zoom, four panel aspects)."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core import cameramodel as cm
here = os.path.dirname(__file__)
cases = json.load(open(os.path.join(here, "data", "camera_cases.json")))
maya = json.load(open(os.path.join(here, "data", "camera_maya_frustum.json")))
worst = 0.0
for c, m in zip(cases, maya):
    p = cm.params(c["p"])
    for wa, ref in zip(c["widget"], m):
        cx, cy, w, h = cm.view_region(p, 16 / 9.0, wa)
        f = p["focalLength"] * 10.0          # Maya's frustum is at 1 cm
        ours = [(cx - w / 2) / f, (cx + w / 2) / f, (cy - h / 2) / f, (cy + h / 2) / f]
        worst = max(worst, max(abs(a - b) for a, b in zip(ours, ref)))
print("viewing frustum vs Maya: worst %.2e" % worst)
print("ALL OK" if worst < 1e-5 else "FAILED")
