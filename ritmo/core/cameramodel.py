"""Maya's camera model: film back, film fit, film offset, overscan, 2D pan/zoom, clipping and depth of field.

All film-plane quantities are in millimetres (Maya stores apertures / offsets / pans in inches). The visible
region is Maya's: the film gate fitted to the panel by Film Fit, x Overscan, then 2D pan/zoom (verified against
MFnCamera.getViewingFrustum). The resolution gate is the render region: the film gate fitted to the render
resolution's aspect by Film Fit.
"""
import math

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


def resolution_gate(p, res_aspect):
    """(cx, cy, w, h) of the render region (resolution gate) on the film plane: Maya Film Fit."""
    cx, cy, fw, fh = film_gate(p)
    film_aspect = fw / max(fh, 1e-9)
    fit = int(p["filmFit"])
    if fit == 0:            # Fill: the resolution gate fits inside the film gate
        fit = 1 if res_aspect > film_aspect else 2
    elif fit == 3:          # Overscan: the film gate fits inside the resolution gate
        fit = 2 if res_aspect > film_aspect else 1
    if fit == 1:
        w = fw; h = fw / res_aspect
    else:
        h = fh; w = fh * res_aspect
    return cx, cy, w, h


def view_region(p, res_aspect, widget_aspect, overscan=None):
    """(cx, cy, w, h) of the film plane shown in the panel, exactly like Maya's viewport (checked against
    MFnCamera.getViewingFrustum): the film gate fitted to the panel's aspect by Film Fit, x Overscan, then
    2D pan / zoom. res_aspect is not used for the view (it only places the resolution gate)."""
    cx, cy, w, h = resolution_gate(p, widget_aspect)
    ov = p["overscan"] if overscan is None else overscan
    w *= ov; h *= ov
    if p["panZoomEnabled"]:
        z = max(p["zoom"], 1e-4)
        w *= z; h *= z
        cx += p["horizontalPan"] * INCH
        cy += p["verticalPan"] * INCH
    return cx, cy, w, h


def projection(region, p):
    """Off-axis perspective (row-vector convention, like the viewport's other matrices)."""
    cx, cy, w, h = region
    f = p["focalLength"] / max(p["cameraScale"], 1e-6)
    n = max(p["nearClipPlane"], 1e-4)
    far = max(p["farClipPlane"], n * 10)
    l = (cx - w / 2) / f * n; r = (cx + w / 2) / f * n
    b = (cy - h / 2) / f * n; t = (cy + h / 2) / f * n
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
    return math.degrees(2 * math.atan(region[3] / 2 / f))


def coc_pixels(depth, p, region, width_px, units_per_cm=1.0):
    """Circle of confusion diameter in panel pixels for a scene depth (Maya: focusDistance in scene units,
    fStop, focal length in mm, scene units assumed cm unless units_per_cm says otherwise)."""
    f = p["focalLength"] / 10.0                          # cm
    s = max(p["focusDistance"] * p["focusRegionScale"] / units_per_cm, f * 1.01)
    d = np.maximum(np.asarray(depth, float) / units_per_cm, 1e-6)
    c = np.abs(f * f * (d - s) / (max(p["fStop"], 0.1) * d * (s - f)))   # cm on the sensor
    return c / (region[2] / 10.0) * width_px
