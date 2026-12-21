"""Maya vs toolanim playblast comparison: same shot, same camera, same resolution, side by side (+ difference)."""
import glob
import os
import sys
import shutil
import subprocess


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def ritmo_playblast(win, folder, start, end, w, h, camera_name=None, clean=True):
    """Render toolanim's viewport at exactly w x h through the shot camera. Frames: folder/ritmo.####.png"""
    from PySide6 import QtCore, QtWidgets
    vp = win.viewport
    s = win.scene
    if camera_name is not None:
        for i, c in enumerate(s.cameras):
            if c["name"] == camera_name:
                win.look_through(i)
    keep = dict(curves=vp.show_curves, trails=vp.show_trails, floor=vp.floor, ghosts=vp.ghosts, overlay=getattr(vp, "hide_overlay", False),
                shadows=vp.shadows, ssao=vp.ssao, maya=vp.maya_lighting)
    keep_bg = vp.bg_color
    if clean:
        vp.show_curves = False; vp.show_trails = False; vp.ghosts = False; vp.floor = False
        vp.shadows = False; vp.ssao = False          # Maya playblast: default lighting, no shadows / AO
        vp.maya_lighting = True
        vp.bg_color = (0.0, 0.0, 0.0)
        keep_grad = vp.bg_gradient; keep_grid = vp.show_grid
        vp.bg_gradient = False; vp.show_grid = False
    vp.hide_overlay = True
    old_min, old_max = vp.minimumSize(), vp.maximumSize()
    dpr = vp.devicePixelRatioF()
    vp.setFixedSize(int(round(w / dpr)), int(round(h / dpr)))
    QtWidgets.QApplication.processEvents()
    os.makedirs(folder, exist_ok=True)
    keep_f = s.frame
    files = []
    for f in range(start, end + 1):
        s.set_frame(f)
        for prefix, sil in (("ritmo", False), ("ritmo_mask", True)):
            vp.silhouette = sil
            img = vp.grabFramebuffer()
            if img.width() != w or img.height() != h:
                img = img.scaled(w, h, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
            p = os.path.join(folder, "%s.%04d.png" % (prefix, f))
            img.save(p)
            if not sil:
                files.append(p)
    vp.silhouette = False
    vp.setMinimumSize(old_min); vp.setMaximumSize(old_max)
    vp.show_curves = keep["curves"]; vp.show_trails = keep["trails"]; vp.floor = keep["floor"]; vp.ghosts = keep["ghosts"]
    vp.hide_overlay = keep["overlay"]
    vp.shadows = keep["shadows"]; vp.ssao = keep["ssao"]; vp.maya_lighting = keep["maya"]
    vp.bg_color = keep_bg
    if clean:
        vp.bg_gradient = keep_grad; vp.show_grid = keep_grid
    s.set_frame(keep_f)
    vp.update()
    return files


def side_by_side(folder, start, fps, out_mp4, diff=True):
    """maya.####.png | ritmo.####.png (+ difference) -> MP4 with labels."""
    ff = ffmpeg_exe()
    if not ff:
        raise RuntimeError("ffmpeg not available")
    # Maya's PNGs carry EXIF blocks some ffmpeg builds reject: re-save them as plain RGB PNGs
    from PySide6 import QtGui
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    for p in sorted(glob.glob(os.path.join(folder, "maya.*.png")) + glob.glob(os.path.join(folder, "maya_mask.*.png"))):
        img = QtGui.QImage(p)
        if not img.isNull():
            img.convertToFormat(QtGui.QImage.Format_RGB888).save(p)
    a = os.path.join(folder, "maya.%04d.png"); b = os.path.join(folder, "ritmo.%04d.png")
    c = os.path.join(folder, "overlay.%04d.png")
    font = "C\\:/Windows/Fonts/arial.ttf"
    lab = lambda t: "drawtext=fontfile='%s':text='%s':x=20:y=20:fontsize=32:fontcolor=white:box=1:boxcolor=black@0.5" % (font, t)
    inputs = ["-framerate", str(fps), "-start_number", str(start), "-i", a,
              "-framerate", str(fps), "-start_number", str(start), "-i", b]
    if diff:
        silhouette_frames(folder, start, 10 ** 6)
        inputs += ["-framerate", str(fps), "-start_number", str(start), "-i", c]
        fc = ("[0:v]format=rgb24,%s[a];[1:v]format=rgb24,%s[b];[2:v]format=rgb24,%s[d];"
              "[a][b][d]hstack=inputs=3,scale=trunc(iw/4)*2:trunc(ih/4)*2[v]") % (
            lab("Maya"), lab("toolanim"), lab("Silhouettes  Maya red / toolanim cyan / both white"))
    else:
        fc = "[0:v]%s[a];[1:v]%s[b];[a][b]hstack=inputs=2[v]" % (lab("Maya"), lab("toolanim"))
    cmd = [ff, "-y"] + inputs + ["-filter_complex", fc, "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                                 "-crf", "18", out_mp4]
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=0x08000000 if sys.platform == "win32" else 0)
    if r.returncode != 0:
        lines = [l for l in r.stderr.splitlines() if "rror" in l or "nvalid" in l or "ailed" in l or "No such" in l]
        raise RuntimeError("\n".join(lines) or r.stderr[-1500:])
    return out_mp4


def _rgb(path):
    from PySide6 import QtGui
    import numpy as np
    im = QtGui.QImage(path).convertToFormat(QtGui.QImage.Format_RGB888)
    return np.frombuffer(im.constBits(), np.uint8, im.sizeInBytes()).reshape(im.height(), im.width(), 3).copy()


def _mask(img, fill=True):
    import numpy as np
    m = img.astype(int).sum(2) > 4          # black background on both sides
    if not fill:                             # flat-white mask passes: no interior detail to fill
        return m
    try:                                     # the silhouette is the outline: dark details inside are not holes
        from scipy.ndimage import binary_fill_holes
        m = binary_fill_holes(m)
    except ImportError:
        pass
    return m


def silhouette_frames(folder, start, end):
    """overlay.####.png: Maya silhouette red, toolanim cyan, both white. Returns per-frame IoU."""
    from PySide6 import QtGui
    import numpy as np
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    ious = []
    for f in range(start, end + 1):
        pa = os.path.join(folder, "maya.%04d.png" % f); pb = os.path.join(folder, "ritmo.%04d.png" % f)
        ma = os.path.join(folder, "maya_mask.%04d.png" % f); mb = os.path.join(folder, "ritmo_mask.%04d.png" % f)
        masks = os.path.exists(ma) and os.path.exists(mb) and _rgb(ma).max() > 4 and _rgb(mb).max() > 4
        if masks:                       # (an empty mask pass falls back to the beauty images)
            pa, pb = ma, mb
        if not (os.path.exists(pa) and os.path.exists(pb)):
            continue
        A = _mask(_rgb(pa), fill=not masks); B = _mask(_rgb(pb), fill=not masks)
        if A.shape != B.shape:
            continue
        out = np.zeros(A.shape + (3,), np.uint8) + 30
        out[A & ~B] = (230, 60, 60); out[B & ~A] = (60, 210, 230); out[A & B] = (235, 235, 235)
        inter = float((A & B).sum()); uni = float((A | B).sum())
        ious.append((f, inter / uni if uni else 1.0))
        h, w = A.shape
        QtGui.QImage(out.tobytes(), w, h, 3 * w, QtGui.QImage.Format_RGB888).save(os.path.join(folder, "overlay.%04d.png" % f))
    return ious


def image_diff_stats(folder, start, end):
    """Mean / max absolute pixel difference per frame (0-255), to quantify the comparison."""
    from PySide6 import QtGui
    import numpy as np
    stats = []
    for f in range(start, end + 1):
        pa = os.path.join(folder, "maya.%04d.png" % f); pb = os.path.join(folder, "ritmo.%04d.png" % f)
        if not (os.path.exists(pa) and os.path.exists(pb)):
            continue
        ia = QtGui.QImage(pa).convertToFormat(QtGui.QImage.Format_RGB888)
        ib = QtGui.QImage(pb).convertToFormat(QtGui.QImage.Format_RGB888)
        if ia.size() != ib.size():
            continue
        A = np.frombuffer(ia.constBits(), np.uint8, ia.sizeInBytes()).astype(np.int16)
        B = np.frombuffer(ib.constBits(), np.uint8, ib.sizeInBytes()).astype(np.int16)
        d = np.abs(A - B)
        stats.append((f, float(d.mean()), int(d.max())))
    return stats
