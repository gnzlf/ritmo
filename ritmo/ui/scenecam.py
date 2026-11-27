"""Scene cameras (imported from Alembic / USD / .rcam.json) evaluated per frame, Maya-style film fit."""
import math

import numpy as np

from ..core import mathutil as mu


def perspective_from(fovx, aspect, near, far):
    fx = 1.0 / math.tan(fovx / 2.0)
    fy = fx * aspect
    m = np.zeros((4, 4))
    m[0, 0] = fx; m[1, 1] = fy
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1
    return m.T


class SceneCamera:
    """Same interface as the viewport perspective camera (view / proj / eye), driven by the scene frame."""

    def __init__(self, name, samples, scene):
        self.name = name
        self.samples = samples          # frame -> (W, focal mm, h aperture in, v aperture in, near, far)
        self.frames = sorted(samples)
        self.scene = scene
        self.locked = True

    def at(self, f):
        fr = self.frames
        if not fr:
            return np.identity(4), 35.0, 1.417, 0.945, 0.1, 1e5
        if f <= fr[0]:
            return self.samples[fr[0]]
        if f >= fr[-1]:
            return self.samples[fr[-1]]
        i = int(np.searchsorted(fr, f)) - 1
        a, b = fr[i], fr[i + 1]
        if abs(f - a) < 1e-6:
            return self.samples[a]
        t = (f - a) / (b - a)
        A = self.samples[a]; B = self.samples[b]
        qa = mu.mat_to_quat(mu.normalize_rows(A[0][:3, :3].copy()))
        qb = mu.mat_to_quat(mu.normalize_rows(B[0][:3, :3].copy()))
        R = mu.quat_to_mat(mu.quat_slerp(qa, qb, t))
        W = np.identity(4)
        W[:3, :3] = R[:3, :3] if R.shape[0] == 4 else R
        W[3, :3] = A[0][3, :3] * (1 - t) + B[0][3, :3] * t
        lerp = lambda x, y: x * (1 - t) + y * t
        return W, lerp(A[1], B[1]), lerp(A[2], B[2]), lerp(A[3], B[3]), A[4], A[5]

    def _cur(self):
        return self.at(float(self.scene.frame))

    def eye(self):
        return self._cur()[0][3, :3].copy()

    def view(self):
        W = self._cur()[0].copy()
        W[:3, :3] = mu.normalize_rows(W[:3, :3].copy())
        return np.linalg.inv(W)

    def film_aspect(self):
        W, fl, hfa, vfa, n, f = self._cur()
        return hfa / max(vfa, 1e-9)

    def proj(self, aspect):
        W, fl, hfa, vfa, near, far = self._cur()
        fovx = 2.0 * math.atan(hfa * 25.4 * 0.5 / max(fl, 1e-6))
        film = hfa / max(vfa, 1e-9)
        if aspect < film:     # Maya "fill": the film gate covers the view; fit the tighter axis
            fovy = 2.0 * math.atan(vfa * 25.4 * 0.5 / max(fl, 1e-6))
            fovx = 2.0 * math.atan(math.tan(fovy / 2.0) * aspect)
        return perspective_from(fovx, aspect, max(near, 0.01), max(far, near * 10 + 1))

    # navigation is locked while looking through a scene camera
    @property
    def dist(self):
        return float(np.linalg.norm(self.eye()))

    @dist.setter
    def dist(self, v):
        pass
