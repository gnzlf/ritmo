"""Cameras of the viewport with Maya's camera model (ritmo.core.cameramodel): the scene cameras (imported from
Maya / Alembic / USD, animated) and the perspective camera share film back, film fit, film offset, overscan,
2D pan/zoom, clipping and depth of field. Per-camera edits (Camera Attributes panel, scripts) live in
scene.camera_overrides[name] and are saved with the scene."""
import math

import numpy as np

from ..core import cameramodel as cm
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


def _overrides(scene, name):
    ov = getattr(scene, "camera_overrides", None)
    if ov is None:
        ov = scene.camera_overrides = {}
    return ov.setdefault(name, {})


def res_aspect(scene):
    r = getattr(scene, "render_resolution", None) or [1920, 1080, 16 / 9.0, 1.0]
    try:
        return float(r[2]) if len(r) > 2 and r[2] else float(r[0]) / float(r[1])
    except (TypeError, ValueError, ZeroDivisionError):
        return 16 / 9.0


class CameraBase:
    """Shared Maya projection: subclasses give the world matrix and the animated attribute values."""
    name = "camera"
    playblast = False            # render region exactly (overscan 1, no 2D pan/zoom) for playblasts

    def world(self):
        raise NotImplementedError

    def base_params(self):
        return {}

    def params(self):
        return cm.params(self.base_params(), _overrides(self.scene, self.name))

    def overrides(self):
        return _overrides(self.scene, self.name)

    def region(self, aspect):
        p = self.params()
        if self.playblast:
            return cm.resolution_gate(dict(p, overscan=1.0), aspect)
        return cm.view_region(p, res_aspect(self.scene), aspect)

    def proj(self, aspect):
        return cm.projection(self.region(aspect), self.params())

    def eye(self):
        return self.world()[3, :3].copy()

    def view(self):
        W = self.world().copy()
        W[:3, :3] = mu.normalize_rows(W[:3, :3].copy())
        return np.linalg.inv(W)

    def vertical_fov(self, aspect):
        return cm.vertical_fov_deg(self.region(aspect), self.params())

    def gates(self, aspect, width, height):
        """Panel rectangles of the film gate and the resolution gate."""
        p = self.params()
        reg = self.region(aspect)
        return (cm.gate_rect(cm.film_gate(p), reg, width, height),
                cm.gate_rect(cm.resolution_gate(p, res_aspect(self.scene)), reg, width, height))


class SceneCamera(CameraBase):
    """A shot camera, evaluated at the scene frame."""

    def __init__(self, name, samples, scene):
        self.name = name
        self.samples = samples          # frame -> (W, focal mm, h aperture in, v aperture in, near, far[, {attr: v}])
        self.frames = sorted(samples)
        self.scene = scene
        self.locked = True

    def at(self, f):
        fr = self.frames
        if not fr:
            return np.identity(4), {}
        if f <= fr[0]:
            return self._unpack(self.samples[fr[0]])
        if f >= fr[-1]:
            return self._unpack(self.samples[fr[-1]])
        i = int(np.searchsorted(fr, f)) - 1
        a, b = fr[i], fr[i + 1]
        if abs(f - a) < 1e-6:
            return self._unpack(self.samples[a])
        t = (f - a) / (b - a)
        WA, PA = self._unpack(self.samples[a])
        WB, PB = self._unpack(self.samples[b])
        qa = mu.mat_to_quat(mu.normalize_rows(WA[:3, :3].copy()))
        qb = mu.mat_to_quat(mu.normalize_rows(WB[:3, :3].copy()))
        R = mu.quat_to_mat(mu.quat_slerp(qa, qb, t))
        W = np.identity(4)
        W[:3, :3] = R[:3, :3] if R.shape[0] == 4 else R
        W[3, :3] = WA[3, :3] * (1 - t) + WB[3, :3] * t
        P = {}
        for k, va in PA.items():
            vb = PB.get(k, va)
            P[k] = va * (1 - t) + vb * t if k not in ("filmFit", "panZoomEnabled", "depthOfField") else va
        return W, P

    @staticmethod
    def _unpack(s):
        W = s[0]
        P = {"focalLength": s[1], "horizontalFilmAperture": s[2], "verticalFilmAperture": s[3],
             "nearClipPlane": s[4], "farClipPlane": s[5]}
        if len(s) > 6 and s[6]:
            P.update(s[6])
        return W, P

    def _cur(self):
        return self.at(float(self.scene.frame))

    def world(self):
        return self._cur()[0]

    def base_params(self):
        return self._cur()[1]

    def film_aspect(self):
        p = self.params()
        return p["horizontalFilmAperture"] / max(p["verticalFilmAperture"], 1e-9)

    # navigation is locked while looking through a scene camera
    @property
    def dist(self):
        return float(np.linalg.norm(self.eye()))

    @dist.setter
    def dist(self, v):
        pass
