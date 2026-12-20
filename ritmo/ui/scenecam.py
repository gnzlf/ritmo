"""Cameras of the viewport with Maya's camera model (ritmo.core.cameramodel): the scene cameras (imported from
Maya / Alembic / USD, animated) and the perspective camera share film back, film fit, film offset, overscan,
2D pan/zoom, clipping and depth of field. Per-camera edits (Camera Attributes panel, scripts) live in
scene.camera_overrides[name] and are saved with the scene."""
import math
from collections.abc import MutableMapping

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
        if self.playblast:                        # Maya's Render Pan Zoom: the only case it is in the picture
            on = p["panZoomEnabled"] and p["renderPanZoom"]
            return cm.view_region(dict(p, panZoomEnabled=on), res_aspect(self.scene), aspect, overscan=1.0)
        return cm.view_region(p, res_aspect(self.scene), aspect)

    def proj(self, aspect):
        return cm.full_projection(self.params(), self.region(aspect), aspect if self.playblast else res_aspect(self.scene))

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
            P[k] = va * (1 - t) + vb * t if k not in cm.STEPPED and not isinstance(va, str) else va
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
        from ..core.timewarp import scene_time
        return self.at(float(scene_time(self.scene, self.scene.frame)))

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


class _ChannelEdits(MutableMapping):
    """The same dictionary of edits the other cameras have, written to the channels of a camera made here:
    only what is not at Maya's default is in it, and removing an attribute puts the default back."""

    def __init__(self, cam):
        self.cam = cam
        self.extra = _overrides(cam.scene, cam.name)             # notes of the viewport ("_auto_overscan")

    def _values(self):
        base = self.cam.base_params()
        return {a: v for a, v in base.items() if v != cm.DEFAULTS.get(a) and a in cm.CATALOG
                and v != cm.CATALOG[a]["default"]}

    def __getitem__(self, a):
        return self.extra[a] if a.startswith("_") else self._values()[a]

    def __setitem__(self, a, v):
        if a.startswith("_"):
            self.extra[a] = v
        else:
            self.cam.set(a, v)

    def __delitem__(self, a):
        if a.startswith("_"):
            del self.extra[a]
        else:
            self.cam.set(a, cm.CATALOG[a]["default"])

    def __iter__(self):
        return iter(list(self._values()) + list(self.extra))

    def __len__(self):
        return len(self._values()) + len(self.extra)

    def clear(self):
        for a in list(self):
            del self[a]


class NodeCamera(CameraBase):
    """A camera made in toolanim (ritmo.core.cams): a node of the scene, so looking through it one can move it,
    like in Maya. Navigation changes its channels (with Auto Key they are keyed)."""
    native = True

    def __init__(self, app, name):
        self.app, self.scene, self.name = app, app.scene, name
        self._shown = None                                       # (world, params) of the frame being drawn

    # ---- what it is now
    def _rig(self):
        inst = self.scene.cam_rig()
        return (self.scene.rigs.index(inst), inst) if inst is not None and self.name in inst.rig.nodes else (None, None)

    def alive(self):
        return self._rig()[1] is not None

    def sync(self, snaps):
        """Before drawing: take the camera from the snapshots of the frame (None: stop)."""
        ri, inst = self._rig()
        sn = snaps[ri] if snaps and ri is not None and ri < len(snaps) else None
        self._shown = (np.asarray(sn["ctrl"][self.name], float), self._with_strings(sn["params"][self.name])) \
            if sn and self.name in (sn.get("params") or {}) else None

    def _with_strings(self, p):
        st = (self.scene.cam(self.name) or {}).get("strings")
        return dict(p, **st) if st else p

    def _now(self):
        if self._shown is not None:
            return self._shown
        ri, inst = self._rig()
        if inst is None:
            return np.identity(4), {}
        sn = self.scene.snapshot(self.scene.frame)[ri]
        return np.asarray(sn["ctrl"][self.name], float), self._with_strings(sn["params"][self.name])

    def world(self):
        return self._now()[0]

    def base_params(self):
        return self._now()[1]

    def params(self):
        return cm.params(self.base_params())

    def overrides(self):
        return _ChannelEdits(self)

    def is_aim(self):
        return (self.scene.cam(self.name) or {}).get("type", "camera") != "camera"

    def set(self, attr, v):
        if attr in cm.STRINGS:
            c = self.scene.cam(self.name)
            c.setdefault("strings", {})[attr] = v
            return
        ri, inst = self._rig()
        if inst is not None:
            self._shown = None
            self.scene.set_value(ri, "%s.%s" % (self.name, attr), float(v), autokey=self.app.autokey)

    # ---- what the viewport asks of any camera
    @property
    def dist(self):
        return max(float(self.params()["centerOfInterest"]), 1e-4)

    @property
    def target(self):
        W = self.world()
        return W[3, :3] - W[2, :3] / max(np.linalg.norm(W[2, :3]), 1e-9) * self.dist

    _aspect = 16 / 9.0

    def proj(self, aspect):
        self._aspect = aspect
        return CameraBase.proj(self, aspect)

    @property
    def fov(self):
        return self.vertical_fov(self._aspect)

    # ---- navigation
    def _place(self, W, coi=None, target=None):
        """World matrix (and centre of interest, or aim position) -> channels."""
        from ..core.constraints import _euler_near
        ri, inst = self._rig()
        if inst is None:
            return
        s = self.scene
        snap = s.snapshot(s.frame)[ri]
        c = s.cam(self.name)
        par = np.identity(4)
        if self.is_aim():
            par = np.asarray(snap["ctrl"][self.name + "_group"], float)
        ipar = np.linalg.inv(par)
        vals = {}
        t = (np.r_[W[3, :3], 1.0] @ ipar)[:3]
        vals.update({"%s.translate%s" % (self.name, x): t[k] for k, x in enumerate("XYZ")})
        if not self.is_aim():
            order = int(inst.rig.nodes[self.name].values.get("rotateOrder", 0) or 0)
            ref = [s.current_value(ri, "%s.rotate%s" % (self.name, x)) for x in "XYZ"]
            e = _euler_near(mu.normalize_rows(W[:3, :3].copy()), order, ref)
            vals.update({"%s.rotate%s" % (self.name, x): e[k] for k, x in enumerate("XYZ")})
            if coi is not None:
                vals[self.name + ".centerOfInterest"] = coi
        elif target is not None:
            g = (np.r_[target, 1.0] @ ipar)[:3]
            vals.update({"%s_aim.translate%s" % (self.name, x): g[k] for k, x in enumerate("XYZ")})
        self._shown = None
        for cid, v in vals.items():
            if abs(s.current_value(ri, cid) - v) > 1e-9:
                s.set_value(ri, cid, float(v))

    def navigate(self, what, dx, dy):
        """Alt + left (tumble), middle (track) or right (dolly), as a dolly factor for the wheel."""
        W = self.world().copy()
        W[:3, :3] = mu.normalize_rows(W[:3, :3].copy())
        d = self.dist
        c = W[3, :3] - W[2, :3] * d
        p = self.params()
        if what == "tumble":
            R = _axis_rot(W[0, :3], -dy * 0.008) @ _axis_rot(np.array([0.0, 1.0, 0.0]), -dx * 0.008)
            W[:3, :3] = W[:3, :3] @ R
            W[3, :3] = c + W[2, :3] * d
            self._place(W)
        elif what == "track":
            k = d * 0.0018 if not p["orthographic"] else p["orthographicWidth"] / max(self._width, 1)
            mv = (-W[0, :3] * dx + W[1, :3] * dy) * k
            W[3, :3] += mv
            self._place(W, target=c + mv)
        elif p["orthographic"]:
            self.set("orthographicWidth", max(1e-3, p["orthographicWidth"] * dx))
        else:
            nd = max(d * dx, 1e-3)
            if dx < 1.0 and nd < d * 0.02 + 0.2:                 # past the centre of interest: keep going forward
                W[3, :3] -= W[2, :3] * (d - nd)
                self._place(W, coi=d, target=c - W[2, :3] * (d - nd))
                return
            W[3, :3] = c + W[2, :3] * nd
            self._place(W, coi=nd)

    _width = 1000

    def frame(self, center, dist):
        W = self.world().copy()
        W[:3, :3] = mu.normalize_rows(W[:3, :3].copy())
        W[3, :3] = np.asarray(center, float) + W[2, :3] * dist
        if self.params()["orthographic"]:
            self.set("orthographicWidth", dist * 2 * math.tan(math.radians(20)) * self._aspect)
        self._place(W, coi=dist, target=center)


def _axis_rot(axis, a):
    """3x3 rotation about an axis, row vectors."""
    x, y, z = np.asarray(axis, float) / max(np.linalg.norm(axis), 1e-9)
    c, s = math.cos(a), math.sin(a)
    C = 1 - c
    return np.array([[c + x * x * C, y * x * C + z * s, z * x * C - y * s],
                     [x * y * C - z * s, c + y * y * C, z * y * C + x * s],
                     [x * z * C + y * s, y * z * C - x * s, c + z * z * C]])
