"""Maya's camera model: film back, film fit, film offset, overscan, 2D pan/zoom, clipping and depth of field.

All film-plane quantities are in millimetres (Maya stores apertures / offsets / pans in inches). The visible
region is Maya's: the film gate fitted to the panel by Film Fit, x Overscan, then 2D pan/zoom (verified against
MFnCamera.getViewingFrustum). The resolution gate is the render region: the film gate fitted to the render
resolution's aspect by Film Fit.
Film shake, shake overscan, film fit offset, film roll / translate / scale and orthographic cameras follow
MFnCamera too (getViewingFrustum and postProjectionMatrix). CATALOG is every attribute of Maya's camera shape,
Arnold's included (tools/make_camera_catalog.py).
"""
import json
import math
import os

import numpy as np

INCH = 25.4
FIT_NAMES = ["Fill", "Horizontal", "Vertical", "Overscan"]

DEFAULTS = {
    "focalLength": 35.0, "horizontalFilmAperture": 1.417, "verticalFilmAperture": 0.945, "filmFit": 0,
    "horizontalFilmOffset": 0.0, "verticalFilmOffset": 0.0, "overscan": 1.0, "lensSqueezeRatio": 1.0,
    "cameraScale": 1.0, "nearClipPlane": 0.1, "farClipPlane": 10000.0,
    "panZoomEnabled": 0, "horizontalPan": 0.0, "verticalPan": 0.0, "zoom": 1.0,
    "depthOfField": 0, "focusDistance": 5.0, "fStop": 5.6, "focusRegionScale": 1.0,
}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "camera_attrs.json"), encoding="utf-8") as _f:
    CATALOG = {e["attr"]: e for e in json.load(_f)}
for _a, _e in CATALOG.items():
    DEFAULTS.setdefault(_a, _e["default"])
STRINGS = {a for a, e in CATALOG.items() if e["type"] == "string"}
STEPPED = {a for a, e in CATALOG.items() if e["type"] in ("bool", "enum", "int", "string")}      # never interpolated
# attributes exported per frame from Maya (camera shape)
ATTRS = list(DEFAULTS)
NICE = {
    "focalLength": "Focal Length (mm)", "horizontalFilmAperture": "Film Back Width (in)",
    "verticalFilmAperture": "Film Back Height (in)", "filmFit": "Film Fit", "horizontalFilmOffset": "Film Offset X (in)",
    "verticalFilmOffset": "Film Offset Y (in)", "overscan": "Overscan", "lensSqueezeRatio": "Lens Squeeze Ratio",
    "cameraScale": "Camera Scale", "nearClipPlane": "Near Clip Plane", "farClipPlane": "Far Clip Plane",
    "panZoomEnabled": "2D Pan/Zoom", "horizontalPan": "Horizontal Pan (in)", "verticalPan": "Vertical Pan (in)",
    "zoom": "Zoom", "depthOfField": "Depth of Field", "focusDistance": "Focus Distance", "fStop": "F Stop",
    "focusRegionScale": "Focus Region Scale",
}
for _a, _e in CATALOG.items():
    NICE.setdefault(_a, _e["nice"][3:] if _a.startswith("ai") and _e["nice"].startswith("Ai ") else _e["nice"])


def params(values=None, overrides=None):
    p = dict(DEFAULTS)
    for d in (values, overrides):
        if d:
            p.update({k: v for k, v in d.items() if k in DEFAULTS and v is not None})
    return p


def film_gate(p):
    """(cx, cy, w, h) of the film gate on the film plane, mm."""
    w = p["horizontalFilmAperture"] * INCH * p["lensSqueezeRatio"]
    h = p["verticalFilmAperture"] * INCH
    return p["horizontalFilmOffset"] * INCH, p["verticalFilmOffset"] * INCH, w, h


def resolution_gate(p, res_aspect, shake=False):
    """(cx, cy, w, h) of the render region (resolution gate) on the film plane: Maya Film Fit.
    shake: with the film shake and its overscan (what the camera sees, not the gate drawn over the view)."""
    cx, cy, fw, fh = film_gate(p)
    if shake:
        if p["shakeOverscanEnabled"]:
            fw *= p["shakeOverscan"]; fh *= p["shakeOverscan"]
        if p["shakeEnabled"]:
            cx += p["horizontalShake"] * INCH; cy += p["verticalShake"] * INCH
    if p["orthographic"]:                       # only the width counts; the region is in scene units
        w = p["orthographicWidth"] * (p["shakeOverscan"] if shake and p["shakeOverscanEnabled"] else 1.0)
        on = shake and p["shakeEnabled"]
        return (p["horizontalShake"] if on else 0.0), (p["verticalShake"] if on else 0.0), w, w / res_aspect
    film_aspect = fw / max(fh, 1e-9)
    fit = kind = int(p["filmFit"])
    if fit == 0:            # Fill: the resolution gate fits inside the film gate
        fit = 1 if res_aspect > film_aspect else 2
    elif fit == 3:          # Overscan: the film gate fits inside the resolution gate
        fit = 2 if res_aspect > film_aspect else 1
    if fit == 1:
        w = fw; h = fw / res_aspect
    else:
        h = fh; w = fh * res_aspect
    if p["filmFitOffset"]:                      # only when the view is larger than the film, along the free side
        if kind == 1 and h > fh:
            cy += p["filmFitOffset"] * (fh - h) / 2
        elif kind == 2 and w > fw:
            cx += p["filmFitOffset"] * (fw - w) / 2
    return cx, cy, w, h


def view_region(p, res_aspect, widget_aspect, overscan=None):
    """(cx, cy, w, h) of the film plane shown in the panel, exactly like Maya's viewport (checked against
    MFnCamera.getViewingFrustum): the film gate fitted to the panel's aspect by Film Fit, x Overscan, then
    2D pan / zoom. res_aspect is not used for the view (it only places the resolution gate)."""
    cx, cy, w, h = resolution_gate(p, widget_aspect, shake=True)
    ov = p["overscan"] if overscan is None else overscan
    w *= ov; h *= ov
    if p["panZoomEnabled"]:
        z = max(p["zoom"], 1e-4)
        w *= z; h *= z
        u = 1.0 if p["orthographic"] else INCH
        cx += p["horizontalPan"] * u
        cy += p["verticalPan"] * u
    return cx, cy, w, h


def post_projection(p, aspect):
    """Film roll, film translate and pre / post scale (row vectors, in the frame of the rendered picture), or None.
    Same numbers as MFnCamera.postProjectionMatrix."""
    if not (p["filmRollValue"] or p["filmTranslateH"] or p["filmTranslateV"] or p["preScale"] != 1.0 or p["postScale"] != 1.0):
        return None
    a = math.radians(p["filmRollValue"])
    c, s = math.cos(a), math.sin(a)
    R = np.array([[c, s], [-s, c]])
    piv = np.array([p["horizontalRollPivot"], p["verticalRollPivot"]])
    t = -np.array([p["filmTranslateH"], p["filmTranslateV"]])
    off = piv + R @ (t - piv) if int(p["filmRollOrder"]) else piv - R @ piv + t
    A = R * p["preScale"] * p["postScale"]
    off = off * p["postScale"]
    m = np.identity(4)
    m[0, 0] = A[0, 0]; m[1, 0] = A[0, 1] / aspect
    m[0, 1] = A[1, 0] * aspect; m[1, 1] = A[1, 1]
    m[3, 0] = off[0]; m[3, 1] = off[1] * aspect
    return m


def full_projection(p, region, res_aspect, shake=True):
    """projection() plus the film roll / translate / scale, which Maya applies to the rendered picture."""
    P = projection(region, p)
    post = post_projection(p, res_aspect)
    if post is None:
        return P
    gx, gy, gw, gh = resolution_gate(p, res_aspect, shake=shake)
    cx, cy, w, h = region
    G = np.identity(4)                          # panel NDC -> NDC of the resolution gate
    G[0, 0] = w / gw; G[1, 1] = h / gh
    G[3, 0] = (cx - gx) / (gw / 2); G[3, 1] = (cy - gy) / (gh / 2)
    return P @ G @ post @ np.linalg.inv(G)


def projection(region, p):
    """Off-axis perspective (row-vector convention, like the viewport's other matrices)."""
    cx, cy, w, h = region
    f = p["focalLength"] / max(p["cameraScale"], 1e-6)
    n = max(p["nearClipPlane"], 1e-4)
    far = max(p["farClipPlane"], n * 10)
    l = (cx - w / 2) / f * n; r = (cx + w / 2) / f * n
    b = (cy - h / 2) / f * n; t = (cy + h / 2) / f * n
    if p["orthographic"]:
        m = np.identity(4)
        m[0, 0] = 2 / w; m[1, 1] = 2 / h; m[2, 2] = -2 / (far - n)
        m[0, 3] = -2 * cx / w; m[1, 3] = -2 * cy / h; m[2, 3] = -(far + n) / (far - n)
        return m.T
    m = np.zeros((4, 4))
    m[0, 0] = 2 * n / (r - l); m[0, 2] = (r + l) / (r - l)
    m[1, 1] = 2 * n / (t - b); m[1, 2] = (t + b) / (t - b)
    m[2, 2] = (far + n) / (n - far); m[2, 3] = 2 * far * n / (n - far)
    m[3, 2] = -1
    return m.T


def gate_rect(gate, region, width, height):
    """Panel pixels (x, y, w, h) of a gate (film plane rectangle) inside the shown region."""
    gx, gy, gw, gh = gate
    cx, cy, vw, vh = region
    x0 = ((gx - gw / 2) - (cx - vw / 2)) / vw * width
    y0 = ((cy + vh / 2) - (gy + gh / 2)) / vh * height
    return x0, y0, gw / vw * width, gh / vh * height


def vertical_fov_deg(region, p):
    f = p["focalLength"] / max(p["cameraScale"], 1e-6)
    if p["orthographic"]:                       # the angle that frames the same height from the centre of interest
        return math.degrees(2 * math.atan(region[3] / 2 / max(p["centerOfInterest"], 1e-6)))
    return math.degrees(2 * math.atan(region[3] / 2 / f))


def coc_pixels(depth, p, region, width_px, units_per_cm=1.0):
    """Circle of confusion diameter in panel pixels for a scene depth (Maya: focusDistance in scene units,
    fStop, focal length in mm, scene units assumed cm unless units_per_cm says otherwise)."""
    f = p["focalLength"] / 10.0                          # cm
    s = max(p["focusDistance"] * p["focusRegionScale"] / units_per_cm, f * 1.01)
    d = np.maximum(np.asarray(depth, float) / units_per_cm, 1e-6)
    c = np.abs(f * f * (d - s) / (max(p["fStop"], 0.1) * d * (s - f)))   # cm on the sensor
    return c / (region[2] / 10.0) * width_px
