"""Image planes (Maya / Rumba): a reference image or image sequence on a camera, behind or in front of the
scene, fitted to the resolution gate keeping its aspect.

scene.image_planes = [{"path", "camera" (camera name, "*" = every camera), "depth": "back" | "front",
"opacity", "offset" (sequence frame = scene frame + offset), "visible"}]. A path ending in a number
(shot.0001.png, ref_0012.jpg) is a sequence: missing frames hold the nearest one.
"""
import os
import re

from OpenGL import GL as gl
from PySide6 import QtGui

_SEQ = re.compile(r"^(.*?)(\d+)(\.[A-Za-z0-9]+)$")


def planes(scene):
    ip = getattr(scene, "image_planes", None)
    if ip is None:
        ip = scene.image_planes = []
    return ip


def add(scene, path, camera="*", depth="back", opacity=1.0, offset=0):
    planes(scene).append({"path": os.path.abspath(path), "camera": camera or "*", "depth": depth,
                          "opacity": float(opacity), "offset": int(offset), "visible": True})
    return len(scene.image_planes) - 1


class _Seq:
    def __init__(self, path):
        d, f = os.path.split(path)
        m = _SEQ.match(f)
        self.single = path
        self.frames = {}
        if m:
            pre, num, ext = m.groups()
            pat = re.compile("^" + re.escape(pre) + r"(\d+)" + re.escape(ext) + "$")
            try:
                for x in os.listdir(d or "."):
                    mm = pat.match(x)
                    if mm:
                        self.frames[int(mm.group(1))] = os.path.join(d, x)
            except OSError:
                pass
        self.keys = sorted(self.frames)

    def file(self, n):
        if len(self.keys) <= 1:
            return self.single
        if n in self.frames:
            return self.frames[n]
        import bisect
        i = min(max(bisect.bisect_right(self.keys, n) - 1, 0), len(self.keys) - 1)
        return self.frames[self.keys[i]]


class ImagePlanes:
    """GL side (textures, quads) owned by the viewport."""

    def __init__(self, vp):
        self.vp = vp
        self.seqs = {}
        self.tex = {}            # file -> (texture id, w, h)
        self.order = []

    def _texture(self, path):
        t = self.tex.get(path)
        if t is not None:
            return t
        img = QtGui.QImage(path)
        if img.isNull():
            return None
        img = img.convertToFormat(QtGui.QImage.Format_RGBA8888).mirrored(False, True)
        tid = gl.glGenTextures(1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)
        data = bytes(img.constBits())[:img.sizeInBytes()]
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA8, img.width(), img.height(), 0, gl.GL_RGBA,
                        gl.GL_UNSIGNED_BYTE, data)
        t = self.tex[path] = (tid, img.width(), img.height())
        self.order.append(path)
        while len(self.order) > 48:                  # keep the latest frames of a sequence on the GPU
            old = self.order.pop(0)
            gl.glDeleteTextures(1, [self.tex.pop(old)[0]])
        return t

    def file_for(self, ip, frame):
        sq = self.seqs.get(ip["path"])
        if sq is None:
            sq = self.seqs[ip["path"]] = _Seq(ip["path"])
        return sq.file(int(round(frame)) + int(ip.get("offset", 0)))

    def rect(self, iw, ih):
        """Panel rectangle (x, y, w, h): the image fitted inside the resolution gate, keeping its aspect."""
        vp = self.vp
        W, H = vp.width(), vp.height()
        try:
            _film, res = vp.cam.gates(W / max(1.0, H), W, H)
            x, y, w, h = res
        except Exception:
            x, y, w, h = 0, 0, W, H
        a = iw / max(ih, 1)
        if w / max(h, 1e-6) > a:
            nw = h * a
            return x + (w - nw) / 2, y, nw, h
        nh = w / a
        return x, y + (h - nh) / 2, w, nh

    def draw(self, depth):
        vp = self.vp
        scene = vp.app.scene
        cam = vp.cam.name
        todo = [ip for ip in planes(scene) if ip.get("visible", True) and ip.get("depth", "back") == depth
                and ip.get("camera", "*") in ("*", cam)]
        if not todo:
            return
        W, H = max(1, vp.width()), max(1, vp.height())
        gl.glUseProgram(0); gl.glBindVertexArray(0)
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_BLEND); gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glEnable(gl.GL_TEXTURE_2D)
        gl.glMatrixMode(gl.GL_PROJECTION); gl.glPushMatrix(); gl.glLoadIdentity()
        gl.glMatrixMode(gl.GL_MODELVIEW); gl.glPushMatrix(); gl.glLoadIdentity()
        for ip in todo:
            t = self._texture(self.file_for(ip, scene.frame))
            if t is None:
                continue
            tid, iw, ih = t
            x, y, w, h = self.rect(iw, ih)
            x0, x1 = x / W * 2 - 1, (x + w) / W * 2 - 1
            y0, y1 = 1 - (y + h) / H * 2, 1 - y / H * 2
            gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
            gl.glTexEnvi(gl.GL_TEXTURE_ENV, gl.GL_TEXTURE_ENV_MODE, gl.GL_MODULATE)
            gl.glColor4f(1, 1, 1, float(ip.get("opacity", 1.0)))
            gl.glBegin(gl.GL_QUADS)
            gl.glTexCoord2f(0, 0); gl.glVertex2f(x0, y0)
            gl.glTexCoord2f(1, 0); gl.glVertex2f(x1, y0)
            gl.glTexCoord2f(1, 1); gl.glVertex2f(x1, y1)
            gl.glTexCoord2f(0, 1); gl.glVertex2f(x0, y1)
            gl.glEnd()
        gl.glMatrixMode(gl.GL_MODELVIEW); gl.glPopMatrix()
        gl.glMatrixMode(gl.GL_PROJECTION); gl.glPopMatrix()
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
        gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glDisable(gl.GL_BLEND)
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glColor4f(1, 1, 1, 1)
