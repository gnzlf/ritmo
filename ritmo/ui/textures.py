"""Textures for the viewport: UDIM-aware loading, GL upload, and seam-split render meshes."""
import os
import re

import numpy as np
from OpenGL import GL as gl
from PySide6 import QtCore, QtGui

MAX_SIZE = 2048
# decoded images, shared by every viewport pane (each pane has its own GL context and uploads its own copy, but
# reading and scaling the file is done once): path -> (mtime, width, height, RGBA bytes)
_IMAGES = {}


def _image(path):
    mt = os.path.getmtime(path)
    hit = _IMAGES.get(path)
    if hit is not None and hit[0] == mt:
        return hit[1:]
    img = QtGui.QImage(path)
    if img.isNull():
        return None
    if max(img.width(), img.height()) > MAX_SIZE:
        img = img.scaled(MAX_SIZE, MAX_SIZE, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
    img = img.convertToFormat(QtGui.QImage.Format_RGBA8888).mirrored(False, True)
    data = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).copy()
    _IMAGES[path] = (mt, img.width(), img.height(), data)
    return img.width(), img.height(), data


_UDIM_RE = re.compile(r"(?<![0-9])(10[0-9][0-9])(?![0-9])")


def udim_pattern(path):
    """A texture picked as one tile (tex.1001.png, tex_1012.exr) -> tex.<UDIM>.png when it has other tiles
    beside it (Maya's file node does the same with UV Tiling Mode UDIM)."""
    if not path or "<UDIM>" in path:
        return path
    d, b = os.path.split(path)
    ms = list(_UDIM_RE.finditer(b))
    if not ms:
        return path
    m = ms[-1]
    pat = b[:m.start()] + "<UDIM>" + b[m.end():]
    try:
        pre, post = pat.split("<UDIM>")
        n = sum(1 for f in os.listdir(d or ".") if f.startswith(pre) and f.endswith(post)
                and _UDIM_RE.fullmatch(f[len(pre):len(f) - len(post)] or ""))
    except OSError:
        return path
    return os.path.join(d, pat).replace("\\", "/") if n > 1 else path


def udim_tile(u, v):
    return 1001 + int(np.floor(u)) + 10 * int(np.floor(v))


def resolve_path(path, base_dirs=()):
    """Texture path as stored, or the same file name next to the rig / scene / in a 'textures' folder."""
    if not path:
        return None
    if os.path.exists(path.replace("<UDIM>", "1001")) or "<UDIM>" not in path and os.path.exists(path):
        return path
    name = os.path.basename(path.replace("\\", "/"))
    ok = lambda c: os.path.exists(c.replace("<UDIM>", "1001")) or os.path.exists(c) or (
        "<UDIM>" in c and os.path.isdir(os.path.dirname(c)) and any(
            f.startswith(os.path.basename(c).split("<UDIM>")[0]) for f in os.listdir(os.path.dirname(c))))
    for b in base_dirs:
        if not b:
            continue
        for sub in ("", "textures", "sourceimages", "Textures"):
            cand = os.path.join(b, sub, name)
            if ok(cand):
                return cand
    # Maya resolves a path from another drive / project root inside the current project: the same relative
    # path (03_Production/Assets/.../tex.png) under a folder above the Maya file
    parts = [x for x in path.replace("\\", "/").split("/") if x and not x.endswith(":")]
    for b in base_dirs:
        if not b:
            continue
        a = os.path.abspath(b)
        for _ in range(12):
            for k in range(1, len(parts) - 1):
                cand = os.path.join(a, *parts[k:])
                if ok(cand):
                    return cand.replace("\\", "/")
            up = os.path.dirname(a)
            if up == a:
                break
            a = up
    return path


class TextureCache:
    """GL textures by file path (one per UDIM tile). Missing / unreadable files return 0."""

    def __init__(self):
        self.tex = {}
        self._mat = {}          # (texture, tile, base dirs) -> GL id: no file system access while drawing

    def get(self, path):
        if not path:
            return 0
        if path in self.tex:
            return self.tex[path]
        tid = 0
        self.tex[path] = 0          # a failing file is tried only once
        try:
            tid = self._load(path)
        except Exception as e:
            print("texture failed:", path, e)
        self.tex[path] = tid
        return tid

    def _load(self, path):
        tid = 0
        if os.path.exists(path):
            im = _image(path)
            if im is not None:
                w, h, data = im
                tid = gl.glGenTextures(1)
                gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
                gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4)
                gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA8, w, h, 0,
                                gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
                gl.glGenerateMipmap(gl.GL_TEXTURE_2D)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_REPEAT)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_REPEAT)
                try:
                    gl.glTexParameterf(gl.GL_TEXTURE_2D, 0x84FE, 8.0)   # anisotropic filtering if available
                except Exception:
                    pass
        return tid

    def for_material(self, mat, tile, base_dirs=()):
        key = (mat.get("texture"), tile, tuple(base_dirs) if base_dirs else ())
        tid = self._mat.get(key)
        if tid is None:
            tid = self._mat[key] = self._for_material(mat, tile, base_dirs)
        return tid

    def _for_material(self, mat, tile, base_dirs=()):
        p = resolve_path(mat.get("texture"), base_dirs)
        if not p:
            return 0
        if tile and tile != 1001 and "<UDIM>" not in p:
            p = udim_pattern(p)
        if "<UDIM>" in p:
            p = p.replace("<UDIM>", str(tile))
        return self.get(p)

    def clear(self):
        if self.tex:
            ids = [t for t in self.tex.values() if t]
            if ids:
                gl.glDeleteTextures(len(ids), ids)
        self.tex = {}
        self._mat = {}


def build_render_mesh(tris, tri_uv, tri_mat, uvs, n_materials, udim=True):
    """Split vertices only where UVs differ. Returns (remap, render uvs, index array, groups) where
    groups = [(first index, count, material, udim tile)] sorted so each group is one draw call."""
    same = tri_uv is tris
    tris = np.asarray(tris, np.int64).reshape(-1, 3)
    tri_uv = tris if same else np.asarray(tri_uv, np.int64).reshape(-1, 3)
    nt = len(tris)
    if len(tri_mat) != nt:
        tri_mat = np.zeros(nt, np.int64)
    tri_mat = np.clip(np.asarray(tri_mat, np.int64), 0, max(n_materials - 1, 0))
    if same or np.array_equal(tri_uv, tris):
        # UVs per vertex (sets, props): the used vertices in order, no sort (same result as np.unique)
        flat = tris.ravel()
        used = np.zeros(int(flat.max()) + 1 if len(flat) else 0, bool)
        used[flat] = True
        remap = np.nonzero(used)[0].astype(np.int64)
        lut = np.cumsum(used) - 1
        idx = lut[flat].reshape(-1, 3).astype(np.uint32)
        ruv = uvs[np.clip(remap, 0, len(uvs) - 1)].astype(np.float32)
    else:
        pairs = np.stack([tris.ravel(), tri_uv.ravel()], 1)
        uniq, inv = np.unique(pairs, axis=0, return_inverse=True)
        remap = uniq[:, 0].astype(np.int64)
        ruv = uvs[np.clip(uniq[:, 1], 0, len(uvs) - 1)].astype(np.float32)
        idx = inv.reshape(-1, 3).astype(np.uint32)
    # UDIM tile per triangle from its UV centroid
    c = ruv[idx].mean(1)
    tiles = (1001 + np.floor(c[:, 0]).astype(np.int64) + 10 * np.floor(c[:, 1]).astype(np.int64)) if udim \
        else np.full(nt, 1001, np.int64)
    key = tri_mat * 100000 + tiles
    order = np.argsort(key, kind="stable")
    idx = idx[order]
    key = key[order]
    groups = []
    if nt:
        starts = np.r_[0, np.nonzero(np.diff(key))[0] + 1]
        ends = np.r_[starts[1:], nt]
        for a, b in zip(starts, ends):
            k = int(key[a])
            groups.append((int(a) * 3, int(b - a) * 3, k // 100000, k % 100000))
    return remap, ruv, np.ascontiguousarray(idx.ravel(), np.uint32), groups
