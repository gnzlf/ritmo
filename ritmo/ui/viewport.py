"""OpenGL viewport: GPU skinning, control curves, picking on geometry, gizmos, ghosts, trails."""
import ctypes
import os
import math
import time

import numpy as np
import OpenGL
OpenGL.ERROR_CHECKING = False
OpenGL.ERROR_LOGGING = False
from OpenGL import GL as gl
def _box_corners(lo, hi):
    """(8, 4) homogeneous corners of an axis-aligned box (row vectors)."""
    lo = np.asarray(lo, float); hi = np.asarray(hi, float)
    return np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])


# raw entry points (no PyOpenGL argument wrapping) for the per-object draw loop
from OpenGL.raw.GL.VERSION.GL_1_1 import glDrawElements as _rDrawElements
from OpenGL.raw.GL.VERSION.GL_2_0 import glUniform1i as _rUniform1i, glUniform1f as _rUniform1f,     glUniform4f as _rUniform4f
from OpenGL.raw.GL.VERSION.GL_3_0 import glBindVertexArray as _rBindVertexArray
from PySide6 import QtCore, QtGui
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..core import mathutil as mu
from . import prefs, theme
from ..core.timewarp import scene_time
from .render import Lighting
from .textures import TextureCache, build_render_mesh

SET_PID = 1048576    # pick ids of set objects start here

MESH_VS = """
#version 330
layout(location=0) in vec3 pos;
layout(location=1) in vec3 nrm;
layout(location=2) in vec4 widx;
layout(location=3) in vec4 wval;
layout(location=4) in float pid;
layout(location=5) in vec2 uv;
uniform samplerBuffer palette;
uniform int base;
uniform mat4 viewProj;
out vec3 vN;
out vec3 vP;
out vec2 vUV;
flat out float vPid;
mat4 getM(int i){ int o=(base+i)*4; return mat4(texelFetch(palette,o),texelFetch(palette,o+1),texelFetch(palette,o+2),texelFetch(palette,o+3)); }
void main(){
  mat4 sk = getM(int(widx.x))*wval.x + getM(int(widx.y))*wval.y + getM(int(widx.z))*wval.z + getM(int(widx.w))*wval.w;
  vec4 wp = sk*vec4(pos,1.0);
  vP = wp.xyz;
  vN = mat3(sk)*nrm;
  vPid = pid;
  vUV = uv;
  gl_Position = viewProj*wp;
}
"""

MESH_FS = """
#version 330
in vec3 vN;
in vec3 vP;
flat in float vPid;
uniform vec4 color;
uniform vec3 eye;
uniform int pickMode;
uniform float hiPid;
out vec4 frag;
uniform float meshId;
void main(){
  if(pickMode==5){
    float id=meshId;
    frag=vec4(mod(id,256.0)/255.0, mod(floor(id/256.0),256.0)/255.0, floor(id/65536.0)/255.0, 1.0);
    return;
  }
  if(pickMode==1){
    float id=vPid;
    frag=vec4(mod(id,256.0)/255.0, mod(floor(id/256.0),256.0)/255.0, floor(id/65536.0)/255.0, 1.0);
    return;
  }
  vec3 n=normalize(vN);
  vec3 v=normalize(eye-vP);
  if(dot(n,v)<0.0) n=-n;
  vec3 l1=normalize(vec3(0.4,0.8,0.5));
  float d=max(dot(n,l1),0.0)*0.75+0.25*max(dot(n,v),0.0);
  float rim=pow(1.0-max(dot(n,v),0.0),3.0)*0.35;
  vec3 c=color.rgb*(0.25+d)+vec3(rim);
  if(hiPid>0.5 && abs(vPid-hiPid)<0.5) c=mix(c,vec3(0.35,0.75,1.0),0.35);
  frag=vec4(c,color.a);
}
"""

LINE_VS = """
#version 330
layout(location=0) in vec3 pos;
layout(location=1) in vec3 col;
uniform mat4 viewProj;
uniform mat4 model;
uniform int useVertexColor;
uniform vec4 color;
out vec4 vC;
void main(){ vC = useVertexColor==1 ? vec4(col,color.a) : color; gl_Position=viewProj*model*vec4(pos,1.0); }
"""

LINE_FS = """
#version 330
in vec4 vC;
out vec4 frag;
void main(){ frag=vC; }
"""


def _compile(vs, fs):
    def sh(src, typ):
        s = gl.glCreateShader(typ)
        gl.glShaderSource(s, src)
        gl.glCompileShader(s)
        if not gl.glGetShaderiv(s, gl.GL_COMPILE_STATUS):
            raise RuntimeError(gl.glGetShaderInfoLog(s).decode())
        return s
    p = gl.glCreateProgram()
    gl.glAttachShader(p, sh(vs, gl.GL_VERTEX_SHADER))
    gl.glAttachShader(p, sh(fs, gl.GL_FRAGMENT_SHADER))
    gl.glLinkProgram(p)
    if not gl.glGetProgramiv(p, gl.GL_LINK_STATUS):
        raise RuntimeError(gl.glGetProgramInfoLog(p).decode())
    return p


def perspective(fovy, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fovy) / 2)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1
    return m.T  # row-vector form


def look_at(eye, target, up):
    f = target - eye; f /= np.linalg.norm(f)
    s = np.cross(f, up); s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.identity(4)
    m[0, :3] = s; m[1, :3] = u; m[2, :3] = -f
    m[0, 3] = -np.dot(s, eye); m[1, 3] = -np.dot(u, eye); m[2, 3] = np.dot(f, eye)
    return m.T


def compute_normals(pts, tris):
    n = np.zeros_like(pts)
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    fn = np.cross(b - a, c - a)
    for k in range(3):
        np.add.at(n, tris[:, k], fn)
    l = np.linalg.norm(n, axis=1)
    l[l == 0] = 1
    return (n / l[:, None]).astype(np.float32)


_SET_CACHE = {}          # (set file, mtime) -> meshes, shared by every viewport pane
_IDENT = np.identity(4)
MAYA_CURVE_DEFAULT = [0.0, 0.016, 0.376]    # Maya draws curves without a colour override in dark blue
_IDENT.setflags(write=False)
_IDENT_ROW = np.identity(4, dtype=np.float32).reshape(1, 16)

from .scenecam import CameraBase

class Camera(CameraBase):
    """Maya's persp camera: orbit / pan / dolly navigation, 35 mm lens on a 35 mm film back by default; every
    camera attribute (film back, overscan, 2D pan/zoom, DoF...) can be changed like a shot camera."""
    name = "persp"

    def __init__(self, scene=None):
        self.scene = scene
        self.target = np.array([0.0, 8.0, 0.0])
        self.yaw = math.radians(35)
        self.pitch = math.radians(-12)
        self.dist = 40.0
        self._aspect = 16 / 9.0

    def eye(self):
        cp = math.cos(self.pitch)
        d = np.array([math.sin(self.yaw) * cp, -math.sin(self.pitch), math.cos(self.yaw) * cp])
        return self.target + d * self.dist

    def view(self):
        return look_at(self.eye(), self.target, np.array([0.0, 1.0, 0.0]))

    def world(self):
        return np.linalg.inv(self.view())

    def base_params(self):
        # clipping follows the orbit distance (good depth precision at any scale) unless set by hand
        return {"nearClipPlane": max(0.01, self.dist * 0.002), "farClipPlane": self.dist * 200}

    def proj(self, aspect):
        self._aspect = aspect
        if self.scene is None:
            return perspective(37.8, aspect, max(0.01, self.dist * 0.002), self.dist * 200)
        return CameraBase.proj(self, aspect)

    @property
    def fov(self):
        """Vertical field of view in degrees (for framing)."""
        if self.scene is None:
            return 37.8
        return self.vertical_fov(self._aspect)


def ortho_matrix(l, r, b, t, n, f):
    m = np.identity(4)
    m[0, 0] = 2 / (r - l); m[1, 1] = 2 / (t - b); m[2, 2] = -2 / (f - n)
    m[0, 3] = -(r + l) / (r - l); m[1, 3] = -(t + b) / (t - b); m[2, 3] = -(f + n) / (f - n)
    return m.T  # row-vector form


class OrthoCamera(Camera):
    """Maya's top / front / side cameras: orthographic, no tumbling; pan and zoom (the orthographic width)."""
    ortho = True
    VIEWS = {"top": ((0.0, 1.0, 0.0), (0.0, 0.0, -1.0)), "front": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
             "side": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))}

    def __init__(self, scene=None, view="front"):
        super().__init__(scene)
        self.name = view
        self.target = np.array([0.0, 8.0, 0.0])
        self.dist = 40.0

    def eye(self):
        d = np.array(self.VIEWS[self.name][0])
        return self.target + d * self.dist * 20.0

    def view(self):
        return look_at(self.eye(), self.target, np.array(self.VIEWS[self.name][1]))

    def proj(self, aspect):
        self._aspect = aspect
        h = self.dist * math.tan(math.radians(37.8) / 2)
        w = h * aspect
        return ortho_matrix(-w, w, -h, h, self.dist * 0.1, self.dist * 60.0)

    @property
    def fov(self):
        return 37.8


class Viewport(QOpenGLWidget):
    selectionChanged = QtCore.Signal()
    poseEdited = QtCore.Signal(bool)   # bool: drag finished
    markingMenu = QtCore.Signal(QtCore.QPoint)   # Ctrl+Shift+click: manipulator space marking menu

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        # every viewport pane of the window (Maya panel layouts): they repaint / rebuild together
        if not hasattr(app, "all_viewports"):
            app.all_viewports = []
        app.all_viewports.append(self)
        self.persp = Camera(app.scene)
        self.scene_cam = None        # SceneCamera when looking through an imported camera
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setMouseTracking(True)
        self.ready = False
        self.mesh_gpu = []        # list of dicts (vao, count, rig idx, mesh idx)
        self.curve_draws = []     # (ri, node, first, count, color)
        self.pick_targets = []    # id-1 -> (ri, node)
        self.tool = "rotate"      # select / translate / rotate / scale
        self.show_sets = True
        self.show_grid = True
        self.brush = {"type": "push", "radius": 60.0, "strength": 0.35}   # sculpt tool
        self.stroke = None
        self.brush_pos = None
        # Maya: controls are hidden by the geometry in front of them; X-Ray controls draws them through it
        self.xray_controls = False
        self.select_visible = False    # Rumba: box selection only picks controls that are not hidden by meshes
        self.maya_lighting = True      # Shading > Maya default lighting (light from the camera, like Maya / a playblast)
        self.maya_gain = 1.0
        self.space = "world"
        self.ghosts = False
        self.ghost_range = 3
        self.ghost_step = 2
        self.show_trails = True
        self.show_joints = False
        self.show_mesh = True
        self.hover_axis = None
        self.hover_pid = 0
        self.drag = None
        self.marquee = None
        self.last_mouse = None
        self.fps_hist = []
        self.snaps = None
        # lighting
        self.shadows = False           # Maya's viewport has no shadows / AO by default (Shading menu turns them on)
        self.ssao = False
        self.lit = True
        self.floor = False             # Maya shows a grid, not a floor (Show > Grid / floor turns it on)
        self.bg_mode = 0               # Alt+B: 0 gradient, 1 dark grey, 2 light grey, 3 black
        self.bg_gradient = True
        self.wire = False              # 4 wireframe
        self.manip_scale = 1.0         # +/- manipulator size
        self._kscrub = None            # K + drag scrubs time (Maya)
        self.show_curves = True
        # Maya camera display: gates, gate mask, depth of field (2D pan/zoom lives on the camera)
        self.show_film_gate = False
        self.show_res_gate = False
        self.gate_mask = False
        self.gate_mask_opacity = 0.7
        self.gate_mask_color = (0.0, 0.0, 0.0)
        self.show_dof = False
        self._bslash = False           # Maya: \ + drag = 2D pan / zoom
        self._pz = None
        self.bg_color = (0.27, 0.28, 0.30)
        if not theme.option("vp_use_gradient"):    # Color Settings: solid background
            self.bg_mode = 1; self._apply_bg()
        self.silhouette = False       # comparison masks: meshes drawn flat white
        self.frustum_culling = True    # skip objects whose bounding box is outside the camera (Display menu)
        self.use_all_lights = False    # Maya Lighting > Use All Lights (7): the scene's lights
        from .modeling import ModelTools
        self.model_tools = ModelTools(self)
        from .imageplane import ImagePlanes
        self.image_planes = ImagePlanes(self)
        from .crowd_draw import CrowdRenderer
        self.crowd = CrowdRenderer(self)   # crowd agents (GPU instancing)
        self._crowd_drag = None
        self.cull_stats = (0, 0)       # (drawn, visible) objects in the last camera pass
        self.set_dressing = False     # set objects are always selectable, but only move with set dressing on
        self.set_sel = None           # (set index, object or group path; "" = the whole set) selected
        self.set_pick = []            # pid - SET_PID -> (set index, path)
        self._bounds = (None, None)
        self._pal_key = None
        self._pal_bases = None
        self._vis_key = None
        self._vis = {}

    @property
    def cam(self):
        return self.scene_cam if self.scene_cam is not None else self.persp

    def look_through(self, cam):
        """cam: SceneCamera or None (perspective)."""
        self.scene_cam = cam
        self.redraw()

    def set_view(self, name):
        """Panel camera: "persp" (this pane's perspective) or an orthographic "top" / "front" / "side"."""
        self.scene_cam = None
        if name == "persp":
            self.persp = getattr(self, "_persp_cam", None) or self.persp
            if getattr(self.persp, "ortho", False):
                self.persp = Camera(self.app.scene)
        else:
            if not getattr(self.persp, "ortho", False):
                self._persp_cam = self.persp
            prev = self.persp
            self.persp = OrthoCamera(self.app.scene, name)
            self.persp.target = np.array(prev.target, float).copy()
            self.persp.dist = prev.dist
        self.redraw()

    # ------------------------------------------------------------------ GL setup
    def initializeGL(self):
        # Qt gives a pane a new GL context when it moves to another place of a panel layout: everything made in
        # the old context is gone (ids would collide with new ones), so forget it without deleting
        for k in ("_ulocs", "cb_vao", "cb_vbo", "_dof", "_pal_layout", "_cb_ranges", "_cb_src"):
            self.__dict__.pop(k, None)
        self._cb_data_key = None
        self._pal_key = None
        self.mesh_gpu = []
        if hasattr(self, "crowd"):
            self.crowd.pairs = {}; self.crowd.prog = None
        if hasattr(self, "image_planes"):
            self.image_planes.tex = {}; self.image_planes.order = []
        if hasattr(self, "model_tools"):
            self.model_tools.reset_gl()
        gl.glClearColor(*self.bg_color, 1.0)
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_MULTISAMPLE)
        try:
            self.lighting = Lighting(MESH_VS)
            self.mesh_prog = self.lighting.mesh_prog
        except Exception as e:   # very old GPUs: fall back to the simple shader
            print("lighting disabled:", e)
            self.lighting = None
            self.mesh_prog = _compile(MESH_VS, MESH_FS)
        self.line_prog = _compile(LINE_VS, LINE_FS)
        self.pal_buf = gl.glGenBuffers(1)
        self.pal_tex = gl.glGenTextures(1)
        self.dyn_vao = gl.glGenVertexArrays(1)
        self.dyn_vbo = gl.glGenBuffers(1)
        self.curve_vao = gl.glGenVertexArrays(1)
        self.curve_vbo = gl.glGenBuffers(1)
        self.grid = self._make_grid()
        self.pick_fbo = None
        self.textures = TextureCache()
        self.show_textures = True
        self.ready = True
        self.rebuild(_all=False)   # this pane only: its context is the current one

    def _upload(self, vao, vbo, data, layout):
        gl.glBindVertexArray(vao)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_DYNAMIC_DRAW)
        stride = data.shape[1] * 4
        off = 0
        for loc, size in layout:
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, size, gl.GL_FLOAT, False, stride, ctypes.c_void_p(off))
            off += size * 4
        gl.glBindVertexArray(0)

    # Alt+B cycles these (Maya): the palette's gradient, the palette's solid colour, light grey, black.
    # The first two come from Windows > Settings/Preferences > Color Settings > 3D Views.
    @property
    def BACKGROUNDS(self):
        return [(theme.rgbf("vp_grad_top"), theme.rgbf("vp_grad_bottom")), theme.rgbf("vp_bg"),
                (0.63, 0.63, 0.63), (0.0, 0.0, 0.0)]

    def cycle_background(self):
        self.bg_mode = (self.bg_mode + 1) % len(self.BACKGROUNDS)
        self._apply_bg()
        self.update()

    def _apply_bg(self):
        b = self.BACKGROUNDS[self.bg_mode]
        self.bg_gradient = isinstance(b[0], tuple)
        self.bg_color = b[1] if self.bg_gradient else b

    def apply_theme(self):
        """The palette changed (Color Settings): background, grid and selection colours."""
        if self.bg_mode in (0, 1):                  # the palette's own backgrounds follow "Use gradient"
            self.bg_mode = 0 if theme.option("vp_use_gradient") else 1
        self._apply_bg()
        self.__dict__.pop("_grid_cache", None)
        self._cb_data_key = None                     # selected-control colours
        self.update()

    def manip_size(self, k):
        self.manip_scale = max(0.2, min(5.0, self.manip_scale * k))
        self.update()

    def _draw_gradient(self):
        """Maya's default gradient background (fixed pipeline quad, compatibility profile)."""
        top, bot = self.BACKGROUNDS[0] if self.bg_mode == 0 else (self.bg_color, self.bg_color)
        gl.glUseProgram(0)
        gl.glBindVertexArray(0)
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glMatrixMode(gl.GL_PROJECTION); gl.glPushMatrix(); gl.glLoadIdentity()
        gl.glMatrixMode(gl.GL_MODELVIEW); gl.glPushMatrix(); gl.glLoadIdentity()
        gl.glBegin(gl.GL_QUADS)
        gl.glColor3f(*bot); gl.glVertex2f(-1, -1); gl.glVertex2f(1, -1)
        gl.glColor3f(*top); gl.glVertex2f(1, 1); gl.glVertex2f(-1, 1)
        gl.glEnd()
        gl.glMatrixMode(gl.GL_MODELVIEW); gl.glPopMatrix()
        gl.glMatrixMode(gl.GL_PROJECTION); gl.glPopMatrix()
        gl.glEnable(gl.GL_DEPTH_TEST)

    @property
    def _grid_lines(self):
        if not hasattr(self, "_grid_cache"):
            lines = []
            n = 10
            axes, minor, major = theme.rgbf("vp_grid_axes"), theme.rgbf("vp_grid"), theme.rgbf("vp_grid_major")
            for i in range(-n, n + 1):
                c = axes if i == 0 else (minor if i % 5 else major)
                lines += [[i, 0, -n, *c], [i, 0, n, *c], [-n, 0, i, *c], [n, 0, i, *c]]
            self._grid_cache = np.array(lines, np.float32)
        return self._grid_cache

    def _make_grid(self):
        """Maya grid: grey lines, black axes. Unit spacing, scaled to the scene when drawn."""
        lines = []
        n, s = 10, 1.0
        for i in range(-n, n + 1):
            c = 0.05 if i == 0 else (0.58 if i % 5 else 0.50)
            lines += [[i * s, 0, -n * s, c, c, c], [i * s, 0, n * s, c, c, c]]
            lines += [[-n * s, 0, i * s, c, c, c], [n * s, 0, i * s, c, c, c]]
        data = np.array(lines, np.float32)
        vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1)
        self._upload(vao, vbo, data, [(0, 3), (1, 3)])
        return vao, len(data)

    def rebuild(self, _all=True, sets=True):
        """sets=False: only the rigs changed (nodes added by a tool...), the sets already uploaded stay."""
        self._vis_key = None
        self._pal_key = None
        self._bounds = (None, None)
        self._rebuild(sets)
        if _all:                                     # the other panes show the same scene
            for v in getattr(self.app, "all_viewports", ()):
                if v is not self:
                    v.rebuild(_all=False, sets=sets)
            if self.ready:
                self.makeCurrent()

    def redraw(self):
        """Repaint this pane only: its camera moved, a hover highlight... the other panes show the same."""
        QOpenGLWidget.update(self)

    def update(self, *a):
        """Repaint this pane and every other visible pane (they show the same scene). While a control is being
        dragged only the pane under the mouse repaints (Maya: Update View Active); the others when it ends, so a
        four-view layout does not make the drag lag."""
        views = [v for v in getattr(self.app, "all_viewports", ()) if v.isVisible()]
        active = next((v for v in views if v.drag is not None), None)
        if active is None and views and any(getattr(getattr(self.app, w, None), "drag", None) for w in ("channelbox",)) \
                or active is None and getattr(getattr(getattr(self.app, "graph", None), "canvas", None), "drag", None):
            active = self.app.viewport if self.app.viewport in views else views[0]   # Channel Box / Graph Editor drag
        if active is None:
            for v in views:
                v._stale = False
            QOpenGLWidget.update(self, *a)
            for v in views:
                if v is not self:
                    QOpenGLWidget.update(v)
            return
        QOpenGLWidget.update(active)          # Maya's default "Update View: Active": the rest when the drag ends
        for v in views:
            if v is not active:
                v._stale = True

    def _refresh_stale(self):
        for v in getattr(self.app, "all_viewports", ()):
            if getattr(v, "_stale", False):
                v._stale = False
                QOpenGLWidget.update(v)

    def _rebuild(self, sets=True):
        """(Re)upload static geometry for all rigs."""
        if not self.ready:
            return
        self.makeCurrent()
        kept = [] if sets else [m for m in self.mesh_gpu if m.get("static")]
        for m in self.mesh_gpu:
            if kept and m.get("static"):
                continue
            gl.glDeleteVertexArrays(1, [m["vao"]])
            gl.glDeleteBuffers(2, [m["vbo"], m["ebo"]])
            if m.get("dvbo"):
                gl.glDeleteBuffers(1, [m["dvbo"]])
        self.mesh_gpu = []
        self._cb_n = None
        self.pick_targets = []
        pid_of = {}
        for ri, inst in enumerate(self.app.scene.rigs):
            for n in inst.rig.controls:
                self.pick_targets.append((ri, n))
                pid_of[(ri, n.name)] = len(self.pick_targets)
        curve_data = []
        self.curve_draws = []
        for ri, inst in enumerate(self.app.scene.rigs):
            rig = inst.rig
            if getattr(rig, "engine", False):
                snap = rig.snapshot()
                for mi, m in enumerate(rig.meshes):
                    pts = snap["mesh"][mi]
                    tris = np.ascontiguousarray(m["tris"], np.uint32)
                    nv0 = len(pts)
                    pids0 = np.zeros(nv0, np.float32)
                    pk = m.get("pick")
                    if pk is not None:
                        for k, cname in enumerate(pk["names"]):
                            pids0[pk["idx"] == k] = pid_of.get((ri, cname), 0)
                    sh = m.get("shading")
                    remap = None; groups = None; ruv = None; mats = None
                    if sh is not None and len(sh["triUV"]) == len(tris.reshape(-1, 3)):
                        mats = sh["materials"]
                        # the same split for every pane (computed once per mesh)
                        rk = (id(m["tris"]), len(tris), id(sh["triUV"]))
                        hit = sh.get("_render")
                        if hit is None or hit[0] != rk:
                            hit = sh["_render"] = (rk, build_render_mesh(tris, sh["triUV"], sh["triMat"], sh["uv"], len(mats)))
                        remap, ruv, tris, groups = hit[1]
                    nv = len(remap) if remap is not None else nv0
                    pids = pids0[remap] if remap is not None else pids0
                    if ruv is None:
                        ruv = np.zeros((nv, 2), np.float32)
                    stat = np.hstack([np.zeros((nv, 4), np.float32), np.tile(np.array([1, 0, 0, 0], np.float32), (nv, 1)),
                                      pids[:, None], ruv]).astype(np.float32)
                    vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1); ebo = gl.glGenBuffers(1); dvbo = gl.glGenBuffers(1)
                    gl.glBindVertexArray(vao)
                    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
                    gl.glBufferData(gl.GL_ARRAY_BUFFER, stat.nbytes, np.ascontiguousarray(stat), gl.GL_STATIC_DRAW)
                    for loc, size, off in ((2, 4, 0), (3, 4, 16), (4, 1, 32), (5, 2, 36)):
                        gl.glEnableVertexAttribArray(loc)
                        gl.glVertexAttribPointer(loc, size, gl.GL_FLOAT, False, 44, ctypes.c_void_p(off))
                    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, dvbo)
                    gl.glBufferData(gl.GL_ARRAY_BUFFER, nv * 24, None, gl.GL_STREAM_DRAW)
                    gl.glEnableVertexAttribArray(0)
                    gl.glVertexAttribPointer(0, 3, gl.GL_FLOAT, False, 0, ctypes.c_void_p(0))
                    gl.glEnableVertexAttribArray(1)
                    gl.glVertexAttribPointer(1, 3, gl.GL_FLOAT, False, 0, ctypes.c_void_p(nv * 12))
                    gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
                    gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, tris.nbytes, tris, gl.GL_STATIC_DRAW)
                    gl.glBindVertexArray(0)
                    self.mesh_gpu.append({"vao": vao, "vbo": vbo, "ebo": ebo, "dvbo": dvbo, "count": tris.size, "ri": ri, "mi": mi,
                                          "color": m.get("color", [0.62, 0.64, 0.68]), "dynamic": True, "tris": tris, "nv": nv, "last": None,
                                          "remap": remap, "groups": groups, "materials": mats,
                                          "base_dirs": [m.get("base_dir", "")] + [
                                              os.path.dirname(x) for x in (getattr(inst, "source", None),
                                                                           (getattr(getattr(rig, "prog", None), "data", None) or {}).get("source"))
                                              if x]})
                for n in rig.nodes.values():
                    for shp in n.shapes:
                        pts = shp.get("points") or []
                        if len(pts) < 2:
                            continue
                        first = len(curve_data)
                        col = shp.get("color") or MAYA_CURVE_DEFAULT
                        for p in pts:
                            curve_data.append([p[0], p[1], p[2]] + list(col))
                        self.curve_draws.append((ri, n, first, len(pts), col))
                continue
            for mi, m in enumerate(rig.meshes):
                pts = m["points"]; tris = m["tris"]
                nrm = m["normals"] if m.get("normals") is not None else compute_normals(pts, tris)
                nv = len(pts)
                if "wIdx" in m:
                    widx = m["wIdx"]; wval = m["wVal"]
                    dom = widx[np.arange(nv), np.argmax(wval, axis=1)].astype(int)
                    pids = np.zeros(nv, np.float32)
                    for k, infn in enumerate(m["inf_nodes"]):
                        if infn is None:
                            continue
                        ctl = inst.pick_map.get(infn.name)
                        if ctl is not None:
                            pids[dom == k] = pid_of.get((ri, ctl.name), 0)
                else:
                    widx = np.zeros((nv, 4), np.float32)
                    wval = np.zeros((nv, 4), np.float32); wval[:, 0] = 1
                    pids = np.zeros(nv, np.float32)
                data = np.hstack([pts, nrm, widx, wval, pids[:, None]]).astype(np.float32)
                vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1); ebo = gl.glGenBuffers(1)
                self._upload(vao, vbo, data, [(0, 3), (1, 3), (2, 4), (3, 4), (4, 1)])
                gl.glBindVertexArray(vao)
                gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
                idx = np.ascontiguousarray(tris, np.uint32)
                gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, idx.nbytes, idx, gl.GL_STATIC_DRAW)
                gl.glBindVertexArray(0)
                self.mesh_gpu.append({"vao": vao, "vbo": vbo, "ebo": ebo, "count": idx.size, "ri": ri, "mi": mi,
                                      "color": m.get("color", [0.62, 0.64, 0.68])})
            for n in rig.nodes.values():
                for shp in n.shapes:
                    pts = shp.get("points") or []
                    if len(pts) < 2:
                        continue
                    first = len(curve_data)
                    col = shp.get("color") or MAYA_CURVE_DEFAULT
                    for p in pts:
                        curve_data.append([p[0], p[1], p[2]] + list(col))
                    self.curve_draws.append((ri, n, first, len(pts), col))
        # referenced sets (FBX / Alembic / USD): static textured meshes
        if kept:
            self.mesh_gpu += kept
        else:
            self.set_pick = []
        for si, st in enumerate(() if kept else self.app.scene.sets):
            try:
                meshes = self._load_set(st["path"])
            except Exception as e:
                print("set reference failed:", st["path"], e)
                continue
            for mi, m in enumerate(meshes):
                self._upload_static(m, si, mi, os.path.dirname(st["path"]))
        if curve_data:
            self._upload(self.curve_vao, self.curve_vbo, np.array(curve_data, np.float32), [(0, 3), (1, 3)])
        self.doneCurrent()
        self.update()

    def _mesh_visibility(self):
        """Which GPU meshes are drawn on this frame (rig / set visibility, display layers, keyed visibility)."""
        scene = self.app.scene
        base_key = (id(self.mesh_gpu), len(self.mesh_gpu), self.show_sets, tuple(r.visible for r in scene.rigs),
                    tuple((st.get("visible", True), repr(st.get("layers")), tuple(st.get("hidden") or ())) for st in scene.sets),
                    tuple(id(r.mesh_vis) for r in scene.rigs))
        key = (scene.frame, base_key)
        if key == self._vis_key:
            return self._vis
        sets = scene.sets

        def one(g):
            if g.get("static"):
                return (g["set"] < len(sets) and sets[g["set"]].get("visible", True) and self.show_sets
                        and self._static_visible(g, sets[g["set"]]))
            return g["ri"] < len(scene.rigs) and scene.rigs[g["ri"]].visible and self._rig_mesh_visible(g)
        if getattr(self, "_vis_base_key", None) != base_key:
            # everything once; afterwards only the meshes whose visibility is keyed are looked at per frame
            self._vis_base = [one(g) for g in self.mesh_gpu]
            self._vis_dyn = [k for k, g in enumerate(self.mesh_gpu) if self._vis_keyed(g)]
            self._vis_base_key = base_key
        vis = list(self._vis_base)
        for k in self._vis_dyn:
            vis[k] = one(self.mesh_gpu[k])
        self._vis_key, self._vis = key, vis
        return vis

    def _vis_keyed(self, g):
        if g.get("static"):
            return g.get("vis") is not None
        if g["ri"] >= len(self.app.scene.rigs):
            return False
        inst = self.app.scene.rigs[g["ri"]]
        mv = getattr(inst, "mesh_vis", None)
        m = inst.rig.meshes[g["mi"]] if g["mi"] < len(inst.rig.meshes) else {}
        return bool(mv and mv["tracks"].get(m.get("name", "")))

    def _rig_mesh_visible(self, g):
        """Rig meshes: visibility keyed in the Maya shot (per frame), else as the rig file shows them."""
        inst = self.app.scene.rigs[g["ri"]]
        m = inst.rig.meshes[g["mi"]] if g["mi"] < len(inst.rig.meshes) else {}
        if m.get("layer_hidden"):                   # a hidden display layer wins over keyed visibility (Maya)
            return False
        mv = getattr(inst, "mesh_vis", None)
        name = m.get("name", "")
        if mv:
            tr = mv["tracks"].get(name)
            if tr:
                i = int(round(inst.wt(self.app.scene.frame))) - int(mv["start"])
                return bool(tr[min(max(i, 0), len(tr) - 1)])
        if m.get("layer_hidden"):
            return False
        return m.get("visible", True) is not False

    def _static_visible(self, g, st):
        """Maya display layers (hidden layer hides its members and their children) and keyed visibility."""
        playing = getattr(self.app, "playing", False)
        hid = st.get("hidden")
        if hid:                                       # outliner eye on a set object or group (its children too)
            p = g["path"]
            for h in hid:
                if p == h or p.startswith(h.rstrip("/") + "/"):
                    return False
        for name, lay in (st.get("layers") or {}).items():
            off = not lay.get("visible", True) or (playing and not lay.get("playback", True))
            if off and g["parts"] & set(lay.get("members", ())):
                return False
        vis = g.get("vis")
        if vis is not None:
            ts, vv = vis
            t = float(scene_time(self.app.scene, self.app.scene.frame)) / float(self.app.scene.fps or 24.0)
            i = int(np.clip(np.searchsorted(ts, t + 1e-6) - 1, 0, len(ts) - 1))
            return bool(vv[i])
        return True

    def set_matrix(self, g):
        """Row-vector world delta of a set object (its override), identity if untouched."""
        sets = self.app.scene.sets
        if g["set"] >= len(sets):
            return _IDENT
        st = sets[g["set"]]
        ov = st.get("overrides", {}).get(g["path"])
        anim = g.get("anim")
        place = st.get("matrix")              # a GPU cache / USD stage: where its node is in the Maya shot
        if not ov and anim is None and place is None:
            return _IDENT
        M = np.identity(4)
        if ov:
            from ..io.sets import override_matrix
            M = override_matrix(ov, g["pivot"])
        if anim is not None:          # animated prop (Alembic): override first, then the baked motion
            ts, D = anim
            sc = self.app.scene
            t = float(scene_time(sc, sc.frame)) / float(sc.fps or 24.0)
            i = int(np.clip(np.searchsorted(ts, t), 1, len(ts) - 1))
            f = float(np.clip((t - ts[i - 1]) / max(ts[i] - ts[i - 1], 1e-12), 0.0, 1.0))
            M = M @ (D[i - 1] * (1.0 - f) + D[i] * f)
        if place is not None:
            M = M @ np.asarray(place, float).reshape(4, 4)
        return M

    def _set_mesh(self, si, path):
        for g in self.mesh_gpu:
            if g.get("static") and g["set"] == si and g["path"] == path:
                return g
        return None

    def _set_meshes(self, si, path):
        """The meshes of a set object, of a group of it, or of the whole set (path "")."""
        pre = path.rstrip("/") + "/"
        return [g for g in self.mesh_gpu if g.get("static") and g["set"] == si
                and (not path or g["path"] == path or g["path"].startswith(pre))]

    def _load_set(self, path):
        cache = _SET_CACHE                       # shared by every pane: a set file is read once
        key = (path, os.path.getmtime(path) if os.path.exists(path) else 0)
        if key not in cache:
            from ..io import sets as setio
            cache[key] = setio.load(path)[0]
        return cache[key]

    @staticmethod
    def _static_prep(m):
        """CPU side of a set mesh, computed once and shared by every viewport pane (each pane only uploads it)."""
        hit = m.get("_render")
        if hit is not None:
            return hit
        P = np.asarray(m["points"], np.float32)
        tris = np.asarray(m["tris"], np.int64)
        N = m.get("normals")
        if N is None:     # flat normals from the triangles (corners are unwelded)
            N = np.zeros_like(P)
            fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
            for k in range(3):
                np.add.at(N, tris[:, k], fn)
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        uv = m.get("uv")
        if uv is None:
            uv = np.zeros((len(P), 2), np.float32)
        remap, ruv, idx, groups = build_render_mesh(tris, tris, m["tri_mat"], uv, len(m["materials"]))
        pos = np.ascontiguousarray(P[remap], np.float32); nrm = np.ascontiguousarray(N[remap], np.float32)
        from ..io.sets import mesh_pivot
        hit = m["_render"] = {"pos": pos, "nrm": nrm, "ruv": np.asarray(ruv, np.float32), "idx": idx, "groups": groups,
                              "remap": remap, "src_tris": tris, "tri_face": m.get("tri_face"),
                              "bbox": _box_corners(P.min(0), P.max(0)), "pivot": mesh_pivot(P)}
        return hit

    def _upload_static(self, m, si, mi, base_dir):
        pr = self._static_prep(m)
        pos, nrm, ruv, idx, groups = pr["pos"], pr["nrm"], pr["ruv"], pr["idx"], pr["groups"]
        mats = m["materials"]
        nv = len(pos)
        self.set_pick.append((si, m.get("path", m["name"])))
        spid = float(SET_PID + len(self.set_pick) - 1)
        stat = np.empty((nv, 11), np.float32)
        stat[:, :4] = 0.0; stat[:, 4:8] = (1, 0, 0, 0); stat[:, 8] = spid; stat[:, 9:11] = ruv
        vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1); ebo = gl.glGenBuffers(1); dvbo = gl.glGenBuffers(1)
        gl.glBindVertexArray(vao)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, stat.nbytes, np.ascontiguousarray(stat), gl.GL_STATIC_DRAW)
        for loc, size, off in ((2, 4, 0), (3, 4, 16), (4, 1, 32), (5, 2, 36)):
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, size, gl.GL_FLOAT, False, 44, ctypes.c_void_p(off))
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, dvbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, nv * 24, None, gl.GL_STATIC_DRAW)
        gl.glBufferSubData(gl.GL_ARRAY_BUFFER, 0, pos.nbytes, pos)
        gl.glBufferSubData(gl.GL_ARRAY_BUFFER, pos.nbytes, nrm.nbytes, nrm)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 3, gl.GL_FLOAT, False, 0, ctypes.c_void_p(0))
        gl.glEnableVertexAttribArray(1)
        gl.glVertexAttribPointer(1, 3, gl.GL_FLOAT, False, 0, ctypes.c_void_p(nv * 12))
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
        gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, idx.nbytes, idx, gl.GL_STATIC_DRAW)
        gl.glBindVertexArray(0)
        self.mesh_gpu.append({"vao": vao, "vbo": vbo, "ebo": ebo, "dvbo": dvbo, "count": idx.size, "ri": -1, "mi": mi,
                              "wire_src": (pr["src_tris"], pr["tri_face"], pr["remap"]),
                              "set": si, "static": True, "bbox": pr["bbox"], "color": [0.7, 0.7, 0.7], "groups": groups, "materials": mats,
                              "base_dirs": [base_dir] + ([os.path.dirname(self.app.scene.sets[si]["source"])]
                                                         if si < len(self.app.scene.sets) and self.app.scene.sets[si].get("source") else []),
                              "path": m.get("path", m["name"]), "pid": spid,
                              "pivot": pr["pivot"], "anim": m.get("anim"),
                              "vis": m.get("vis"),
                              "parts": {x.split(":")[-1] for x in m.get("path", m["name"]).split("/") if x}})

    # ------------------------------------------------------------------ helpers
    def view_proj(self):
        w, h = max(1, self.width()), max(1, self.height())
        # playblasts render the camera's render region (overscan 1, no 2D pan/zoom), like Maya
        self.cam.playblast = bool(getattr(self, "hide_overlay", False))
        return self.cam.view() @ self.cam.proj(w / h)

    def project(self, pts, vp=None):
        vp = self.view_proj() if vp is None else vp
        pts = np.atleast_2d(np.asarray(pts, float))
        hp = np.hstack([pts, np.ones((len(pts), 1))]) @ vp
        w = hp[:, 3:4]
        w[np.abs(w) < 1e-9] = 1e-9
        ndc = hp[:, :3] / w
        sx = (ndc[:, 0] * 0.5 + 0.5) * self.width()
        sy = (1 - (ndc[:, 1] * 0.5 + 0.5)) * self.height()
        return np.stack([sx, sy], 1), hp[:, 3] > 0

    def _uloc(self, prog, name):
        cache = self.__dict__.setdefault("_ulocs", {})
        k = (prog, name)
        if k not in cache:
            cache[k] = gl.glGetUniformLocation(prog, name)
        return cache[k]

    def _set_mat(self, prog, name, m):
        loc = self._uloc(prog, name)
        gl.glUniformMatrix4fv(loc, 1, False, np.ascontiguousarray(m, np.float32))

    def _draw_dyn(self, data, mode, color=(1, 1, 1, 1), vertex_color=False, model=None):
        if len(data) == 0:
            return
        data = np.asarray(data, np.float32)
        if data.shape[1] == 3:
            data = np.hstack([data, np.ones((len(data), 3), np.float32)])
        self._upload(self.dyn_vao, self.dyn_vbo, data, [(0, 3), (1, 3)])
        p = self.line_prog
        self._set_mat(p, "model", np.identity(4) if model is None else model)
        gl.glUniform1i(self._uloc(p, "useVertexColor"), 1 if vertex_color else 0)
        gl.glUniform4f(self._uloc(p, "color"), *color)
        gl.glBindVertexArray(self.dyn_vao)
        gl.glDrawArrays(mode, 0, len(data))
        gl.glBindVertexArray(0)

    # ------------------------------------------------------------------ painting
    def _upload_palettes(self, snaps):
        key = (id(snaps), len(self.mesh_gpu))         # reset at the start of every paint
        if self._pal_key == key and self._pal_bases is not None:
            return self._pal_bases
        bases = self._upload_palettes_now(snaps)
        self._pal_key, self._pal_bases = key, bases
        return bases

    def _palette_layout(self, snaps):
        """Where every mesh's matrices live in the palette buffer. Built once per mesh list: set objects that
        never move keep a constant identity row, so a frame only rewrites what changes."""
        sets = self.app.scene.sets
        key = (id(self.mesh_gpu), len(self.mesh_gpu), tuple(len(st.get("overrides", {})) for st in sets),
               tuple(st.get("matrix") is not None for st in sets),
               tuple(len(snaps[g["ri"]]["mesh"][g["mi"]]) if not g.get("static") and not g.get("dynamic") else 0
                     for g in self.mesh_gpu if not g.get("static")))
        lay = getattr(self, "_pal_layout", None)
        if lay is not None and lay["key"] == key:
            return lay
        bases = {}; rows = []; var_static = []; rig_pal = []; dyn = []
        base = 0
        for g in self.mesh_gpu:
            if g.get("static"):
                bases[(g["ri"], g["mi"], g.get("set"))] = base
                ov = sets[g["set"]].get("overrides", {}).get(g["path"]) if g["set"] < len(sets) else None
                if ov or g.get("anim") is not None or (g["set"] < len(sets) and sets[g["set"]].get("matrix") is not None):
                    var_static.append((base, g))
                rows.append(_IDENT_ROW)
                base += 1
                continue
            bases[(g["ri"], g["mi"], None)] = base
            if g.get("dynamic"):
                dyn.append(g)
                rows.append(_IDENT_ROW)
                base += 1
            else:
                n = len(snaps[g["ri"]]["mesh"][g["mi"]])
                rig_pal.append((base, n, g))
                rows.append(np.zeros((n, 16), np.float32))
                base += n
        lay = {"key": key, "bases": bases, "data": np.ascontiguousarray(np.vstack(rows), np.float32) if rows else None,
               "var_static": var_static, "rig_pal": rig_pal, "dyn": dyn}
        self._pal_layout = lay
        return lay

    def _upload_palettes_now(self, snaps):
        lay = self._palette_layout(snaps)
        data = lay["data"]
        for row, g in lay["var_static"]:
            data[row] = self.set_matrix(g).astype(np.float32).reshape(16)
        for row, n, g in lay["rig_pal"]:
            data[row:row + n] = np.asarray(snaps[g["ri"]]["mesh"][g["mi"]], np.float32).reshape(-1, 16)
        for g in lay["dyn"]:
            sn = snaps[g["ri"]]
            pts = sn["mesh"][g["mi"]]
            if g["last"] is not pts:
                buf = self._mesh_buf(g, sn)
                gl.glBindBuffer(gl.GL_ARRAY_BUFFER, g["dvbo"])
                gl.glBufferSubData(gl.GL_ARRAY_BUFFER, 0, buf.nbytes, buf)      # points then normals, one call
                g["last"] = snaps[g["ri"]]["mesh"][g["mi"]]
        if data is None:
            return lay["bases"]
        gl.glBindBuffer(gl.GL_TEXTURE_BUFFER, self.pal_buf)
        gl.glBufferData(gl.GL_TEXTURE_BUFFER, data.nbytes, data, gl.GL_STREAM_DRAW)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glBindTexture(gl.GL_TEXTURE_BUFFER, self.pal_tex)
        gl.glTexBuffer(gl.GL_TEXTURE_BUFFER, gl.GL_RGBA32F, self.pal_buf)
        return lay["bases"]

    def _mesh_buf(self, g, sn):
        """Points + normals of a deformed mesh in render order, ready for the GPU; kept with the cached frame."""
        memo = sn.get("_gpu")
        if memo is None:
            memo = sn["_gpu"] = {}
        key = (g["ri"], g["mi"])        # stable across panes / rebuilds (an id() can be reused by a new object)
        buf = memo.get(key)
        if buf is None:
            pts = sn["mesh"][g["mi"]]
            nrm = sn["nrm"][g["mi"]]
            if g.get("remap") is not None:
                pts = pts[g["remap"]]
                nrm = nrm[g["remap"]]
            buf = memo[key] = np.concatenate([np.asarray(pts, np.float32).reshape(-1),
                                                np.asarray(nrm, np.float32).reshape(-1)])
        return buf

    def prepare_snapshot(self, ri, sn):
        """Scene hook: a frame entering the cache gets its GPU-ready mesh buffers and control curve points now
        (idle time), so scrubbing / playback only upload them."""
        if not self.mesh_gpu:
            return
        key = (id(self.mesh_gpu), len(self.mesh_gpu))
        if getattr(self, "_dyn_key", None) != key:
            self._dyn_by_rig = {}
            for g in self.mesh_gpu:
                if g.get("dynamic") and not g.get("static"):
                    self._dyn_by_rig.setdefault(g["ri"], []).append(g)
            self._dyn_key = key
        for g in self._dyn_by_rig.get(ri, ()):
            self._mesh_buf(g, sn)
        if getattr(self, "_cb_rigs", None) and ri in self._cb_rigs:
            self._curve_rows(ri, sn)

    def _curve_visibility(self, snaps):
        """Per control curve: visible as the rig shows it (its own / parents' visibility, driven by the rig)."""
        K = len(self.curve_draws)
        out = np.ones(K, bool)
        for ri, (ks, names, pts, local, Ph) in getattr(self, "_cb_rigs", {}).items():
            if ri >= len(snaps):
                continue
            cv = snaps[ri].get("ctrl_vis")
            cn = snaps[ri].get("ctrl_names")
            if cv is None or cn is None:
                continue
            mp = self._cb_map.get(ri)
            if mp is None or mp[0] is not cn:
                pos = {n: i for i, n in enumerate(cn)}
                mp = self._cb_map[ri] = (cn, np.asarray([pos.get(nm, len(cn)) for nm in names], np.int64))
            out[ks] = np.r_[cv, True][mp[1]]
        for key in list(getattr(self, "hidden_ctrls", ())) + list(getattr(self.app.scene, "layer_hidden_ctrls", ())):
            k = getattr(self, "_cb_kidx", {}).get(key)
            if k is not None:
                out[k] = False
        return out

    def control_visible(self, ri, name, snaps=None):
        """False when the rig hides this control (Maya: hidden by its FK/IK switch, a toggle or a hidden parent)."""
        snaps = snaps or self.snaps
        if (ri, name) in getattr(self, "hidden_ctrls", ()) or (ri, name) in getattr(self.app.scene, "layer_hidden_ctrls", ()):
            return False
        if not snaps or ri >= len(snaps):
            return True
        cv = snaps[ri].get("ctrl_vis")
        cn = snaps[ri].get("ctrl_names")
        if cv is None or cn is None:
            return True
        idx = getattr(self, "_cn_index", {}).get(id(cn))
        if idx is None:
            idx = {n: i for i, n in enumerate(cn)}
            self.__dict__.setdefault("_cn_index", {})[id(cn)] = idx
        i = idx.get(name)
        return True if i is None else bool(cv[i])

    def _curve_rows(self, ri, sn):
        """World points of a rig's control curves for one snapshot (kept with the cached frame)."""
        memo = sn.get("_cbW")
        if memo is not None and memo[0] is self._cb_rigs:
            return memo[1]
        ks, names, pts, local, Ph = self._cb_rigs[ri]
        ident = np.identity(4)
        arr = sn.get("ctrl_arr")
        if arr is not None:            # engine rigs: one gather instead of a dict lookup per control
            cn = sn["ctrl_names"]
            mp = self._cb_map.get(ri)
            if mp is None or mp[0] is not cn:
                pos = {n: i for i, n in enumerate(cn)}
                mp = self._cb_map[ri] = (cn, np.asarray([pos.get(nm, len(cn)) for nm in names], np.int64))
            mats = np.concatenate([arr, ident[None]])[mp[1]]
        else:
            ctrl = sn["ctrl"]
            mats = np.stack([ctrl.get(nm, ident) for nm in names]) if names else np.zeros((0, 4, 4))
        rows = np.einsum("ni,nij->nj", Ph, mats[local])[:, :3].astype(np.float32)
        sn["_cbW"] = (self._cb_rigs, rows)
        return rows

    def _draw_meshes(self, snaps, vp, color=None, alpha=1.0, pick=False, mode=None):
        if not self.mesh_gpu:
            return
        p = self.mesh_prog
        gl.glUseProgram(p)
        bases = self._upload_palettes(snaps)
        self._set_mat(p, "viewProj", vp)
        gl.glUniform1i(self._uloc(p, "palette"), 0)
        mode = (1 if pick else 0) if mode is None else mode
        if mode == 0 and self.silhouette:
            mode = 4
        gl.glUniform1i(self._uloc(p, "pickMode"), mode)
        if self.lighting is not None:
            lit = (2 if self.maya_lighting else 1) if (self.lit and mode == 0) else 0
            lights = self._scene_lights() if (mode == 0 and self.use_all_lights) else None
            if lights:
                lit = 3
                self._bind_lights(p, lights)
            gl.glUniform1i(self._uloc(p, "lit"), lit)
            gl.glUniform1f(self._uloc(p, "mayaGain"), float(self.maya_gain))
            gl.glUniform1f(self._uloc(p, "mayaLift"), 0.0)
            if mode == 0 and self.lit:
                dpr = self.devicePixelRatioF()
                self.lighting.bind_lit_uniforms(p, self._uloc, self.cam.view(),
                                                (self.width() * dpr, self.height() * dpr),
                                                self.shadows and color is None, self.ssao and color is None)
            elif mode == 2:
                self._set_mat(p, "view", self.cam.view())
        hi = self.hover_pid
        if self.set_sel is not None:
            g_sel = self._set_mesh(*self.set_sel)
            hi = g_sel["pid"] if g_sel is not None else hi
        gl.glUniform1f(self._uloc(p, "hiPid"), float(hi if not pick and color is None else 0))
        gl.glUniform3f(self._uloc(p, "eye"), *self.cam.eye())
        vis = self._mesh_visibility()
        gl.glUniform1i(self._uloc(p, "useTex"), 0)
        gl.glUniform1f(self._uloc(p, "texGain"), 1.0)
        gl.glUniform1f(self._uloc(p, "mayaGain"), float(self.maya_gain))
        gl.glUniform1f(self._uloc(p, "mayaLift"), 0.0)
        cur = (0, 1.0, False, 0, 0, None, None, None)     # uniform state already set (useTex, gain, pbr, tex, tile, rgb)
        if self.frustum_culling:
            vis = self._cull(vis, snaps, vp, count=(mode == 0 and color is None))
        # every object keeps its own buffers (nothing is merged): the per-object loop uses PyOpenGL's raw entry
        # points, so hundreds of set objects cost a few milliseconds
        l_base = self._uloc(p, "base"); l_mid = self._uloc(p, "meshId")
        l_tex = self._uloc(p, "useTex"); l_col = self._uloc(p, "color")
        TRI, UINT = gl.GL_TRIANGLES, gl.GL_UNSIGNED_INT
        for k, g in enumerate(self.mesh_gpu):
            if not vis[k] or (color is not None and g.get("static")):
                continue
            _rUniform1i(l_base, bases[(g["ri"], g["mi"], g.get("set"))])
            _rBindVertexArray(g["vao"])
            if mode == 5:
                _rUniform1f(l_mid, float(k + 1))
            if self.wire and mode == 0 and color is None:      # wireframe: the polygons' edges, no diagonals
                ne = self._wire_ebo(g)
                if ne:
                    if cur[0] != 0:
                        _rUniform1i(l_tex, 0)
                    cur = (0, cur[1], cur[2], 0, 0, None, None, None)
                    c = g["color"]
                    _rUniform4f(l_col, c[0], c[1], c[2], alpha)
                    gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, g["wire_ebo"])
                    _rDrawElements(gl.GL_LINES, ne, UINT, None)
                    gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, g["ebo"])
                    continue
            if g.get("groups") and color is None and mode == 0:
                cur = self._draw_groups(p, g, self._group_states(g), cur, alpha)
                continue
            c = color or g["color"]
            if color is None and mode == 0 and self.app.scene.mat_assign:
                ov = g.get("_ovc")
                if ov is None or ov[0] != self.app.scene.mat_rev:
                    av = self._assigned_view(g)
                    ov = g["_ovc"] = (self.app.scene.mat_rev, av["color"] if av else None)
                c = ov[1] or c
            if cur[0] != 0:
                _rUniform1i(l_tex, 0)
            cur = (0, cur[1], cur[2], 0, 0, None, None, None)
            _rUniform4f(l_col, c[0], c[1], c[2], alpha)
            _rDrawElements(TRI, g["count"], UINT, None)
        _rBindVertexArray(0)

    def _wire_ebo(self, g):
        """Line index buffer of a mesh's polygon edges, built the first time the wireframe shows it."""
        if "wire_n" in g:
            return g["wire_n"]
        from .wireedges import render_edges
        try:
            if g.get("static"):
                tris, tf, remap = g.get("wire_src") or (None, None, None)
            else:
                m = self.app.scene.rigs[g["ri"]].rig.meshes[g["mi"]]
                tris, tf, remap = m["tris"], m.get("tri_face"), g.get("remap")
            if tris is None:
                g["wire_n"] = 0
                return 0
            E = np.ascontiguousarray(render_edges(tris, tf, remap).reshape(-1), np.uint32)
        except Exception:
            g["wire_n"] = 0
            return 0
        ebo = gl.glGenBuffers(1)
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
        gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, E.nbytes, E, gl.GL_STATIC_DRAW)
        g["wire_ebo"], g["wire_n"] = ebo, int(E.size)
        return g["wire_n"]

    # ------------------------------------------------------------------ scene lights
    def _scene_lights(self):
        scene = self.app.scene
        if not getattr(scene, "lights", None):
            return None
        lr = scene.light_rig()
        if lr is None:
            return None
        snaps = self.snaps or []
        ri = scene.rigs.index(lr)
        if ri >= len(snaps) or snaps[ri] is None:
            return None
        from ..core import lights as lt
        return lt.viewport_lights(scene.lights, snaps[ri])

    def _bind_lights(self, p, lights):
        u = self._uloc
        gl.glUniform1i(u(p, "nLights"), len(lights))
        sh = -1
        for i, (typ, pos, d, col, c_out, c_in, shadows) in enumerate(lights):
            gl.glUniform1i(u(p, "lightType[%d]" % i), int(typ))
            gl.glUniform3f(u(p, "lightPos[%d]" % i), *pos)
            gl.glUniform3f(u(p, "lightDir[%d]" % i), *d)
            gl.glUniform3f(u(p, "lightCol[%d]" % i), *col)
            gl.glUniform2f(u(p, "lightCone[%d]" % i), float(c_out), float(c_in))
            if shadows and sh < 0:
                sh = i
        gl.glUniform1i(u(p, "shadowLight"), sh)

    def _shadow_light_dir(self, center):
        """Direction toward the first shadow-casting scene light (for the shadow map), or None."""
        if not self.use_all_lights:
            return None
        for typ, pos, d, col, c_out, c_in, shadows in (self._scene_lights() or []):
            if shadows:
                v = -d if typ == 1 else (pos - center)
                n = np.linalg.norm(v)
                return v / n if n > 1e-9 else None
        return None

    # ------------------------------------------------------------------ frustum culling
    def _cull(self, vis, snaps, vp, count=False):
        """vis with the objects outside the view frustum of vp turned off. Set objects test their box (moved by
        their override / Alembic motion), deformed meshes the box of the frame's points (kept with the cached
        frame). Objects without a box (GPU-skinned v1 meshes) are always drawn.
        The result is kept for the frame: the lit pass, the depth / normal passes and picking share the camera."""
        scene = self.app.scene
        mkey = (id(snaps), id(vis), np.asarray(vp, np.float32).tobytes(), scene.frame, len(scene.pending),
                id(self.mesh_gpu), len(self.mesh_gpu))
        memo = getattr(self, "_cull_memo", None)
        if memo is not None and memo[0] == mkey and memo[1][0] is snaps and not (self.drag and "set" in self.drag):
            return memo[1][1]
        res = self._cull_now(vis, snaps, vp, count)
        self._cull_memo = (mkey, (snaps, res))
        return res

    def _static_boxes(self):
        """World boxes of the set objects {k: (8, 4)}: they only move with their overrides / Alembic motion, so
        they are kept while a control is dragged and otherwise refreshed at most every half second."""
        sc = self.app.scene
        anim = any(g.get("anim") is not None for g in self.mesh_gpu if g.get("static"))
        key = (id(self.mesh_gpu), len(self.mesh_gpu), sc.frame if anim else None)
        memo = getattr(self, "_sbox_memo", None)
        now = time.perf_counter()
        if memo is not None and memo[0] == key and (self.drag is not None and "set" not in self.drag
                                                    or now - memo[1] < 0.5):
            return memo[2]
        out = {}
        for k, g in enumerate(self.mesh_gpu):
            if g.get("static") and g.get("bbox") is not None:
                M = self.set_matrix(g)
                out[k] = g["bbox"] if M is _IDENT else g["bbox"] @ M
        self._sbox_memo = (key, now, out)
        return out

    def _cull_now(self, vis, snaps, vp, count=False):
        ks, boxes = [], []
        live = {ri for ri, _c in self.app.scene.pending}   # the character being edited: always drawn
        sboxes = self._static_boxes()
        for k, g in enumerate(self.mesh_gpu):
            if not vis[k]:
                continue
            if g.get("static"):
                bb = sboxes.get(k)
                if bb is None:
                    continue
                boxes.append(bb)
                ks.append(k)
            elif g.get("dynamic") and g["ri"] not in live and g["ri"] < len(snaps) and snaps[g["ri"]] is not None:
                sn = snaps[g["ri"]]
                memo = sn.get("_bb")
                if memo is None:
                    memo = sn["_bb"] = {}
                bb = memo.get(g["mi"])
                if bb is None:
                    P = np.asarray(sn["mesh"][g["mi"]])
                    if P.ndim != 2 or len(P) == 0:
                        continue
                    bb = memo[g["mi"]] = _box_corners(P.min(0), P.max(0))
                boxes.append(bb)
                ks.append(k)
        if not ks:
            return vis
        C = np.stack(boxes) @ vp                       # (n, 8, 4) clip space
        w = C[..., 3]
        out = ((C[..., 0] < -w).all(1) | (C[..., 0] > w).all(1) | (C[..., 1] < -w).all(1) | (C[..., 1] > w).all(1)
               | (C[..., 2] < -w).all(1) | (C[..., 2] > w).all(1))
        vis = list(vis)
        for k, o in zip(ks, out):
            if o:
                vis[k] = False
        if count:
            self.cull_stats = (sum(1 for v in vis if v), sum(1 for v in vis if v) + int(out.sum()))
        return vis

    def mat_target(self, g):
        """Hypershade target of a GPU mesh: ["set", namespace, path] or ["rig", namespace, mesh name]."""
        sc = self.app.scene
        if g.get("static"):
            st = sc.sets[g["set"]] if 0 <= g.get("set", -1) < len(sc.sets) else None
            return ["set", st.get("name", ""), g.get("path")] if st is not None else None
        if 0 <= g.get("ri", -1) < len(sc.rigs):
            inst = sc.rigs[g["ri"]]
            ms = inst.rig.meshes
            return ["rig", inst.namespace, ms[g["mi"]].get("name")] if g["mi"] < len(ms) else None
        return None

    def _assigned_view(self, g):
        """The material assigned to the whole mesh in the Hypershade (its viewport look), or None."""
        sc = self.app.scene
        if not getattr(sc, "mat_assign", None):
            return None
        from ..core import materials as mt
        t = self.mat_target(g)
        whole = mt.assigned(sc, t)[0] if t else None
        m = mt.get(sc, whole) if whole else None
        return mt.look(sc, m, g.get("base_dirs") or ()) if m is not None else None

    def _group_states(self, g):
        """Draw list built once per mesh: (first, count, uniform state) per material group (the Hypershade's
        assignments and edits included)."""
        from ..core import materials as mt
        sc = self.app.scene
        dk = (self.show_textures, getattr(sc, "mat_rev", 0))
        dl = g.get("_dl")
        if dl is None or dl[0] != dk:
            items = []
            over = self._assigned_view(g)
            groups = g["groups"]
            ns = (self.mat_target(g) or (None, None))[1]
            if over is not None and groups:              # one material on the whole mesh
                tile = groups[0][3]
                groups = [(0, g["count"], -1, tile)]
            for grp in groups:
                first, count, mat, tile = grp[:4]
                md, dirs = (g["materials"][mat] if 0 <= mat < len(g["materials"]) else {}), g["base_dirs"]
                md = over if over is not None else mt.resolve(sc, md, ns, dirs or ())
                c = md.get("color") or g["color"]
                tid = self.textures.for_material(md, tile, dirs) if self.show_textures else 0
                # Maya VP2 shades physically based materials (standardSurface) much darker than lambert/blinn
                pbr = bool(md.get("pbr"))
                items.append((ctypes.c_void_p(first * 4), count, (1 if tid else 0, float(md.get("weight", 1.0) or 1.0), pbr, tid,
                                             tile if tid else 0, c[0], c[1], c[2])))
            dl = g["_dl"] = (dk, items)
        return dl[1]

    def _draw_groups(self, p, g, items, cur, alpha):
        TRI, UINT = gl.GL_TRIANGLES, gl.GL_UNSIGNED_INT
        l_col = self._uloc(p, "color")
        for first, count, st in items:
            # uniforms only when they change: hundreds of material groups per frame in a crowd shot
            if st != cur:
                pbr = st[2]; tid = st[3]; tile = st[4]
                if st[0] != cur[0]:
                    _rUniform1i(self._uloc(p, "useTex"), st[0])
                if st[1] != cur[1]:
                    _rUniform1f(self._uloc(p, "texGain"), st[1])
                if pbr != cur[2]:
                    _rUniform1f(self._uloc(p, "mayaGain"), float(self.maya_gain * (0.36 if pbr else 1.0)))
                    _rUniform1f(self._uloc(p, "mayaLift"), 0.03 if pbr else 0.0)
                if tid and (tid != cur[3] or tile != cur[4]):
                    gl.glActiveTexture(gl.GL_TEXTURE6)
                    gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
                    _rUniform1i(self._uloc(p, "diffTex"), 6)
                    gl.glUniform2f(self._uloc(p, "tileOff"), float((tile - 1001) % 10), float((tile - 1001) // 10))
                    gl.glActiveTexture(gl.GL_TEXTURE0)
                if st[5:] != cur[5:]:
                    _rUniform4f(l_col, st[5], st[6], st[7], alpha)
                cur = st
            _rDrawElements(TRI, count, UINT, first)        # first: byte offset (c_void_p) of the group
        return cur

    def paintGL(self):
        c = self.scene_cam
        if c is not None and getattr(c, "native", False) and not c.alive():      # deleted, or undone
            self.scene_cam = None
        try:
            self._paint()
        finally:
            if self.scene_cam is not None and getattr(self.scene_cam, "native", False):
                self.scene_cam.sync(None)

    def _paint(self):
        t0 = time.perf_counter()
        if getattr(self.app, "_loading", False):       # the scene is being read in the background
            gl.glClearColor(*self.bg_color, 1.0)
            gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
            return
        self._pal_key = None
        gl.glViewport(0, 0, int(self.width() * self.devicePixelRatioF()), int(self.height() * self.devicePixelRatioF()))
        # QPainter (overlay) changes GL state: restore what the 3D passes need
        gl.glEnable(gl.GL_DEPTH_TEST); gl.glDepthFunc(gl.GL_LESS); gl.glDepthMask(gl.GL_TRUE)
        gl.glDisable(gl.GL_BLEND); gl.glDisable(gl.GL_CULL_FACE); gl.glDisable(gl.GL_SCISSOR_TEST)
        gl.glDisable(gl.GL_STENCIL_TEST); gl.glEnable(gl.GL_MULTISAMPLE)
        scene = self.app.scene
        snaps = scene.snapshot(scene.frame, live=self.drag is not None) if scene.rigs else []
        if self.scene_cam is not None and getattr(self.scene_cam, "native", False):
            self.scene_cam.sync(snaps)
        vp = self.view_proj()
        if self.stroke is not None:
            snaps = self._stroke_snaps(snaps)
        self.snaps = snaps
        dof = self._dof_target()          # depth of field: render the scene offscreen, then blur by depth
        target = dof if dof else self.defaultFramebufferObject()
        if dof:
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, dof)
        L = self.lighting if (self.lit and self.show_mesh and snaps and self.mesh_gpu and not self.silhouette) else None
        center = radius = None
        if L is not None:
            center, radius, floor_y = self._scene_bounds(snaps)
            dfbo = target
            if self.shadows:
                sd = self._shadow_light_dir(np.asarray(center, float))
                if sd is not None:
                    L.key_dir = sd                     # Use All Lights: shadows of the scene's light
                elif not hasattr(L, "_key_dir0"):
                    L._key_dir0 = L.key_dir.copy()
                else:
                    L.key_dir = L._key_dir0.copy()
                L.fit_light(center, radius)
                L.shadow_pass(lambda m, mode: self._draw_meshes(snaps, m, mode=mode), dfbo)
            if self.ssao:
                dpr = self.devicePixelRatioF()
                L.resize(int(self.width() * dpr), int(self.height() * dpr))
                w, h = max(1, self.width()), max(1, self.height())
                L.ssao_pass(lambda m, mode: self._draw_meshes(snaps, m, mode=mode), vp, self.cam.proj(w / h),
                            radius * 0.06, dfbo)
            gl.glViewport(0, 0, int(self.width() * self.devicePixelRatioF()), int(self.height() * self.devicePixelRatioF()))
            gl.glClearColor(*self.bg_color, 1.0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        if self.bg_gradient and not self.silhouette:
            try:
                self._draw_gradient()
            except Exception:
                self.bg_gradient = False
        if not self.silhouette:
            self.image_planes.draw("back")           # reference images behind the scene
        if L is not None and self.floor:
            dpr = self.devicePixelRatioF()
            L.draw_floor(vp, self._uloc, center, radius, floor_y, (self.width() * dpr, self.height() * dpr),
                         self.shadows, self.ssao, tuple(self.bg_color))
        # grid
        gl.glUseProgram(self.line_prog)
        self._set_mat(self.line_prog, "viewProj", vp)
        # grid size follows the scene (cm rigs, metre rigs...): 10 cells each side, "nice" spacing
        rad = self._scene_bounds(snaps)[1] if snaps else 20.0
        raw = max(rad / 4.0, 1e-3)
        mag = 10 ** math.floor(math.log10(raw))
        cell = next(m * mag for m in (1, 2, 5, 10) if raw <= m * mag)
        self._grid_cell = cell                                 # X snaps to it (move tool, curve tools)
        self._set_mat(self.line_prog, "model", np.identity(4))
        if getattr(self, "show_grid", True) and not self.silhouette:
            g = self._grid_lines.copy()
            g[:, :3] *= cell
            cv = getattr(self.cam, "name", "") if getattr(self.cam, "ortho", False) else ""
            if cv == "front":                       # Maya: the grid lies in the view plane of front / side
                g[:, [1, 2]] = g[:, [2, 1]]
            elif cv == "side":
                g[:, [0, 1]] = g[:, [1, 0]]
            self._draw_dyn(g, gl.GL_LINES, (1, 1, 1, 1), vertex_color=True)
        if self.show_mesh and getattr(self.app.scene, "models", None):
            self.model_tools.draw(vp)                   # polygon / NURBS models made in toolanim (wire: their edges)
        if self.tool in ("cvcurve", "epcurve"):
            from . import curvetool
            gl.glUseProgram(self.line_prog)
            curvetool.draw(self)
        if self.show_mesh and getattr(self.app.scene, "crowd", None):
            if self.wire:
                gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)
            self.crowd.draw(vp, self.app.scene.frame, getattr(self.app, "crowd_sel", ()), self.frustum_culling)
            if self.wire:
                gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        if snaps:
            if self.show_mesh:
                if self.wire:
                    gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)
                self._draw_meshes(snaps, vp)
                if self.wire:
                    gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
            if self.ghosts:
                self._draw_ghosts(vp)
            if self.show_mesh:
                self._draw_selected_geometry(vp)
                from ..mayacompat import graphwrap
                if graphwrap.COLORS or getattr(self.app, "rig_vtx", False):
                    from . import rigverts
                    gl.glUseProgram(self.line_prog)
                    self._set_mat(self.line_prog, "viewProj", vp)
                    rigverts.draw(self)
            if self.tool == "skinpaint" and self.show_mesh:
                from . import skinpaint
                gl.glUseProgram(self.line_prog)
                self._set_mat(self.line_prog, "viewProj", vp)
                skinpaint.state(self.app).draw(self)
        if dof:
            self._dof_composite()
        if getattr(self.app.scene, "grease", None):
            from . import grease
            grease.draw_gl(self, vp)                 # 3D grease pencil strokes, hidden by the geometry in front
        if not self.silhouette:
            self.image_planes.draw("front")          # reference images over the geometry (opacity)
        if snaps:
            gl.glUseProgram(self.line_prog)
            self._set_mat(self.line_prog, "viewProj", vp)
            if self.show_joints:
                self._draw_joints(snaps)
            if self.show_curves and not (self._geo_on() and prefs.get("geo/hideControls")):
                self._draw_curves(snaps)
            if self.show_trails:
                self._draw_trails()
            self._draw_gizmo(snaps, vp)
        gl.glUseProgram(0)
        self._draw_overlay(t0)

    def _scene_bounds(self, snaps):
        # grid size / shadow frustum: the scene extent, refreshed at most once a second (scrubbing and
        # dragging must not scan every mesh on every frame)
        now = time.perf_counter()
        if self._bounds[1] is not None and now - getattr(self, "_bounds_t", 0.0) < 1.0 \
                and getattr(self, "_bounds_n", None) == (len(snaps), id(self.mesh_gpu)):
            return self._bounds[1]                              # (the key below costs a few ms with big sets)
        self._bounds_n = (len(snaps), id(self.mesh_gpu))
        key = (len(snaps), tuple(r.visible for r in self.app.scene.rigs), id(self.mesh_gpu), len(self.mesh_gpu or ()),
               tuple((st.get("visible", True), repr(st.get("matrix"))) for st in self.app.scene.sets),
               len(getattr(self.app.scene, "models", None) or ()))
        if self._bounds[1] is not None and self._bounds[0] == key and now - getattr(self, "_bounds_t", 0.0) < 1.0:
            return self._bounds[1]
        self._bounds_t = now
        lo = np.full(3, np.inf); hi = np.full(3, -np.inf)
        rigs = self.app.scene.rigs
        for ri, sn in enumerate(snaps):
            if ri >= len(rigs) or not rigs[ri].visible:        # snapshots of a scene just closed (File > New)
                continue
            for pts in sn.get("mesh", []):
                if pts is None or len(pts) == 0 or pts.ndim != 2:
                    continue
                lo = np.minimum(lo, pts.min(0)); hi = np.maximum(hi, pts.max(0))
        sets = self.app.scene.sets                              # sets / props / caches, where they are drawn
        for g in self.mesh_gpu or []:
            if not g.get("static") or g.get("bbox") is None or g.get("set", -1) >= len(sets) \
                    or not sets[g["set"]].get("visible", True):
                continue
            B = np.asarray(g["bbox"], float)
            B = B.reshape(8, -1)[:, :3] if B.size in (24, 32) else B.reshape(-1, 3)
            B = (np.c_[B, np.ones(len(B))] @ self.set_matrix(g))[:, :3]
            lo = np.minimum(lo, B.min(0)); hi = np.maximum(hi, B.max(0))
        mt = getattr(self, "model_tools", None)                 # objects made in toolanim
        for m in getattr(self.app.scene, "models", None) or []:
            try:
                P = np.asarray(m["mesh"]["points"], float)
                if len(P) and mt is not None:
                    W = (np.c_[P, np.ones(len(P))] @ mt.world(m["name"]))[:, :3]
                    lo = np.minimum(lo, W.min(0)); hi = np.maximum(hi, W.max(0))
            except Exception:
                pass
        if not np.all(np.isfinite(lo)):
            lo, hi = np.array([-10.0, 0, -10]), np.array([10.0, 20, 10])
        center = (lo + hi) * 0.5
        radius = max(float(np.linalg.norm(hi - lo)) * 0.5, 1.0)
        res = (center, radius, float(lo[1]))
        self._bounds = (key, res)
        return res

    def _draw_ghosts(self, vp):
        scene = self.app.scene
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glDepthMask(False)
        for k in range(1, self.ghost_range + 1):
            for sign, col in ((-1, (0.95, 0.45, 0.35)), (1, (0.35, 0.85, 0.5))):
                f = scene.frame + sign * k * self.ghost_step
                if f < scene.start or f > scene.end:
                    continue
                a = 0.28 * (1 - (k - 1) / (self.ghost_range + 0.5))
                self._draw_meshes(scene.snapshot(f), vp, color=col, alpha=a)
        gl.glDepthMask(True)
        gl.glDisable(gl.GL_BLEND)

    def _build_curve_batch(self):
        pts, owner, seg = [], [], []
        base = 0
        self._curve_keys = []
        for k, (ri, n, first, count, col) in enumerate(self.curve_draws):
            shp_pts = None
            for shp in n.shapes:
                if len(shp.get("points") or []) == count:
                    shp_pts = shp["points"]
                    break
            if shp_pts is None:
                continue
            pts.append(np.asarray(shp_pts, np.float64))
            owner += [k] * count
            seg += [(base + i, base + i + 1) for i in range(count - 1)]
            base += count
            self._curve_keys.append((ri, n.name))
        self._cb_pts = np.vstack(pts) if pts else np.zeros((0, 3))
        self._cb_owner = np.asarray(owner, np.int64)
        self._cb_seg = np.asarray(seg, np.int64).reshape(-1)
        self._cb_col = np.asarray([self.curve_draws[k][4] for k in owner], np.float32).reshape(-1, 3) if owner else np.zeros((0, 3), np.float32)

    def _draw_curves(self, snaps):
        if getattr(self, "_cb_n", None) != len(self.curve_draws):
            self._build_curve_batch()
            self._cb_n = len(self.curve_draws)
            # per rig: its curves and points, so only the rigs whose pose changed are transformed again
            K = len(self.curve_draws)
            self._cb_ri = np.asarray([d[0] for d in self.curve_draws], np.int64) if K else np.zeros(0, np.int64)
            self._cb_kidx = {(d[0], d[1].name): k for k, d in enumerate(self.curve_draws)}
            self._cb_rigs = {}
            own_ri = self._cb_ri[self._cb_owner] if len(self._cb_owner) else np.zeros(0, np.int64)
            for ri in sorted(set(self._cb_ri.tolist())):
                ks = np.nonzero(self._cb_ri == ri)[0]
                pts = np.nonzero(own_ri == ri)[0]
                local = np.searchsorted(ks, self._cb_owner[pts])
                self._cb_rigs[ri] = (ks, [self.curve_draws[k][1].name for k in ks], pts, local,
                                     np.c_[self._cb_pts[pts], np.ones(len(pts))])
            self._cb_W = np.zeros((len(self._cb_pts), 3), np.float32)
            self._cb_src = {}
            self._cb_map = {}
            self._cb_data_key = None
            self._cb_ranges = None
        if not len(self._cb_owner):
            return
        changed = []
        ident = np.identity(4)
        for ri, (ks, names, pts, local, Ph) in self._cb_rigs.items():
            if ri >= len(snaps):
                continue
            ctrl = snaps[ri]["ctrl"]
            if self._cb_src.get(ri) is ctrl:
                continue
            self._cb_W[pts] = self._curve_rows(ri, snaps[ri])
            self._cb_src[ri] = ctrl
            changed.append(ri)
        sel = self.app.selection
        scene_rigs = self.app.scene.rigs
        vis = tuple(r.visible for r in scene_rigs)
        cvis = self._curve_visibility(snaps)
        if self.scene_cam is not None and getattr(self.scene_cam, "native", False):     # not its own icon
            cvis = np.array(cvis, bool)
            for k, d in enumerate(self.curve_draws):
                if d[1].name == self.scene_cam.name and getattr(scene_rigs[d[0]].rig, "is_cam_rig", False):
                    cvis[k] = False
        key = (tuple(sel), vis, hash(cvis.tobytes()))
        if not hasattr(self, "cb_vao"):
            self.cb_vao = gl.glGenVertexArrays(1)
            self.cb_vbo = gl.glGenBuffers(1)
        ranges = getattr(self, "_cb_ranges", None)
        if key == self._cb_data_key and changed and ranges is not None and all(ri in ranges for ri in changed):
            # only the rigs that moved: rewrite their slice of the control buffer
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.cb_vbo)
            for ri in changed:
                a0, a1 = ranges[ri]
                if a1 <= a0:
                    continue
                self._cb_data[a0:a1, :3] = self._cb_W[self._cb_idx[a0:a1]]
                part = np.ascontiguousarray(self._cb_data[a0:a1])
                gl.glBufferSubData(gl.GL_ARRAY_BUFFER, a0 * 24, part.nbytes, part)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, 0)
        elif changed or key != self._cb_data_key:
            cols = self._cb_col.copy()
            if sel:
                K = len(self.curve_draws)
                selk = np.zeros(K, bool)
                for it in sel:
                    k = self._cb_kidx.get(tuple(it))
                    if k is not None:
                        selk[k] = True
                cols[selk[self._cb_owner]] = theme.rgbf("vp_sel")
                lk = self._cb_kidx.get(tuple(sel[-1]))
                if lk is not None:
                    cols[self._cb_owner == lk] = theme.rgbf("vp_lead")
            hidden = ~np.asarray(vis, bool)[self._cb_ri] if len(vis) else np.zeros(len(self._cb_ri), bool)
            hidden |= ~cvis
            keep = ~hidden[self._cb_owner[self._cb_seg]]
            idx = self._cb_seg[keep]
            self._cb_data = np.ascontiguousarray(np.hstack([self._cb_W[idx], cols[idx]]), np.float32)
            self._cb_data_key = key
            self._cb_idx = idx
            # contiguous slice of the buffer per rig (curves are listed rig by rig)
            vri = self._cb_ri[self._cb_owner[idx]] if len(idx) else np.zeros(0, np.int64)
            ranges = {}
            for ri in self._cb_rigs:
                where = np.nonzero(vri == ri)[0]
                if len(where) and where[-1] - where[0] + 1 == len(where):
                    ranges[ri] = (int(where[0]), int(where[-1]) + 1)
                elif not len(where):
                    ranges[ri] = (0, 0)
            self._cb_ranges = ranges
            if len(self._cb_data):
                self._upload(self.cb_vao, self.cb_vbo, self._cb_data, [(0, 3), (1, 3)])
        if not len(self._cb_data):
            return
        gl.glUseProgram(self.line_prog)
        gl.glLineWidth(2.0)
        if self.xray_controls:
            gl.glDisable(gl.GL_DEPTH_TEST)
        else:
            # depth tested against the meshes; a slightly compressed depth range keeps curves lying on the
            # skin from flickering through it
            gl.glEnable(gl.GL_DEPTH_TEST); gl.glDepthFunc(gl.GL_LEQUAL); gl.glDepthRange(0.0, 0.99995)
        p = self.line_prog
        self._set_mat(p, "model", _IDENT)
        gl.glUniform1i(self._uloc(p, "useVertexColor"), 1)
        gl.glUniform4f(self._uloc(p, "color"), 1, 1, 1, 1)
        gl.glBindVertexArray(self.cb_vao)
        gl.glDrawArrays(gl.GL_LINES, 0, len(self._cb_data))
        gl.glBindVertexArray(0)
        gl.glLineWidth(1.0)
        gl.glDepthRange(0.0, 1.0); gl.glDepthFunc(gl.GL_LESS)
        gl.glEnable(gl.GL_DEPTH_TEST)

    def _draw_joints(self, snaps):
        """Maya joints: a bone from each visible joint to its visible parent joint and a point at each joint."""
        lines, pts = [], []
        for ri, inst in enumerate(self.app.scene.rigs):
            if not inst.visible or ri >= len(snaps):
                continue
            js = snaps[ri].get("joints") or {}
            if not js:
                continue
            for name, m in js.items():
                n = inst.rig.nodes.get(name)
                pts.append(m[3, :3])
                p = n.parent if n is not None else None
                while p is not None and p.type != "joint":
                    p = p.parent
                if p is not None and p.name in js:
                    lines += [js[p.name][3, :3], m[3, :3]]
        if not pts:
            return
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glLineWidth(1.5)
        if lines:
            self._draw_dyn(np.array(lines), gl.GL_LINES, (0.36, 0.78, 0.95, 1))
        gl.glPointSize(6.0)
        self._draw_dyn(np.array(pts), gl.GL_POINTS, (0.3, 0.62, 0.85, 1))
        gl.glPointSize(1.0); gl.glLineWidth(1.0)
        gl.glEnable(gl.GL_DEPTH_TEST)

    def _draw_trails(self):
        """Motion trails of the selected controls (Rumba: editable). Frame ticks in yellow, keys in red; the key
        points are remembered so they can be dragged (_trail_press)."""
        scene = self.app.scene
        self._trail_keys = []
        for ri, name in self.app.selection:
            pts = []
            keys = set(scene.key_times(ri, self.app.channels_of(ri, name)))
            kp = []
            uncached = self._trail_frames(ri) if not getattr(scene, "cached_playback", True) else None
            for f in range(scene.start, scene.end + 1):
                s = scene.cache.get(f) if uncached is None else None
                if uncached is not None:
                    m = uncached.get(f, {}).get(name)
                elif s is None or ri >= len(s) or s[ri] is None:
                    continue
                else:
                    m = s[ri]["ctrl"].get(name)
                if m is None:
                    continue
                pts.append(m[3, :3])
                if f in keys:
                    kp.append(m[3, :3])
                    self._trail_keys.append((ri, name, f, np.asarray(m, float).copy()))
            if len(pts) > 1:
                gl.glDisable(gl.GL_DEPTH_TEST)
                self._draw_dyn(np.array(pts), gl.GL_LINE_STRIP, (1.0, 0.75, 0.2, 0.9))
                gl.glPointSize(3.0)
                self._draw_dyn(np.array(pts), gl.GL_POINTS, (1.0, 0.85, 0.35, 0.9))
                gl.glPointSize(8.0)
                if kp:
                    self._draw_dyn(np.array(kp), gl.GL_POINTS, (1.0, 0.25, 0.2, 1.0))
                d = getattr(self, "_trail_drag", None)
                if d is not None:
                    self._draw_dyn(np.array([d["p"]]), gl.GL_POINTS, (0.4, 0.9, 1.0, 1.0))
                gl.glPointSize(1.0)
                gl.glEnable(gl.GL_DEPTH_TEST)

    def _trail_frames(self, ri, span=20):
        """Without cached playback: control matrices of one character around the current frame, evaluated once
        per animation change ({frame: {control: world}})."""
        scene = self.app.scene
        inst = scene.rigs[ri]
        f0 = int(round(scene.frame))
        key = (ri, inst._anim_sig() if hasattr(inst, "_anim_sig") else 0, max(scene.start, f0 - span), min(scene.end, f0 + span))
        memo = self.__dict__.setdefault("_trail_memo", {})
        if memo.get(ri, (None,))[0] != key:
            out = {}
            for f in range(key[2], key[3] + 1):
                sn = scene._eval_rigs(f, [ri], False, True)[ri]
                out[f] = {n: np.asarray(m, float).copy() for n, m in sn["ctrl"].items()}
            scene._eval_rigs(scene.frame, [ri], True, True)       # the rig back on the frame on screen
            memo[ri] = (key, out)
        return memo[ri][1]

    # ------------------------------------------------------------------ editable motion trails
    def _trail_press(self, e):
        if not self.show_trails or not getattr(self, "_trail_keys", None):
            return False
        p = e.position()
        best = None
        cur = int(round(self.app.scene.frame))
        for ri, name, f, W in self._trail_keys:
            if f == cur:                      # the control itself is there: its manipulator wins
                continue
            sp, ok = self.project(W[3, :3])
            if not ok[0]:
                continue
            d = math.hypot(sp[0, 0] - p.x(), sp[0, 1] - p.y())
            if d < 9 and (best is None or d < best[0]):
                best = (d, ri, name, f, W)
        if best is None:
            return False
        _d, ri, name, f, W = best
        inst = self.app.scene.rigs[ri]
        tcs = ["%s.translate%s" % (name, a) for a in "XYZ"]
        if not any(c in inst.rig.channels for c in tcs):
            return False
        hom = np.r_[W[3, :3], 1.0] @ self.view_proj()
        self.app.scene.checkpoint()
        if int(self.app.scene.frame) != f:
            self.app.goto(f)
        self._trail_drag = {"ri": ri, "name": name, "f": f, "W": W, "z": hom[2] / hom[3], "p": W[3, :3].copy()}
        return True

    def _trail_move(self, e):
        d = self._trail_drag
        scene = self.app.scene
        p = e.position()
        W_, H_ = max(1, self.width()), max(1, self.height())
        ndc = np.array([p.x() / W_ * 2 - 1, 1 - p.y() / H_ * 2, d["z"], 1.0]) @ np.linalg.inv(self.view_proj())
        q = ndc[:3] / ndc[3]
        ri, name, f = d["ri"], d["name"], d["f"]
        inst = scene.rigs[ri]
        ch = inst.rig.channels
        cids = ["%s.translate%s" % (name, a) for a in "XYZ"]
        live = [k for k, c in enumerate(cids) if c in ch]
        t0 = np.array([inst.channel_value(c, f) if c in ch else 0.0 for c in cids])

        def pos(tv):                          # the control's world position with these translate values
            inst.apply(f, {cids[k]: float(tv[k]) for k in live}, True)
            node = inst.rig.nodes.get(name)
            W = node.out.get("worldMatrix") if node is not None else None
            return np.asarray(W, float)[3, :3] if W is not None else np.zeros(3)
        # Newton steps with a finite-difference Jacobian: works whatever the rig does with its translate
        # (pivots, offset parents, controls that also drive their own parent)
        p0 = pos(t0)
        h = 1.0
        J = np.zeros((3, len(live)))
        for j, k in enumerate(live):
            tv = t0.copy(); tv[k] += h
            J[:, j] = (pos(tv) - p0) / h
        tl = t0.copy()
        for _ in range(2):
            pc = pos(tl)
            dt = np.linalg.lstsq(J, q - pc, rcond=None)[0]
            for j, k in enumerate(live):
                tl[k] += dt[j]
        from ..core.animation import AnimCurve
        for k, a in enumerate("XYZ"):
            cid = "%s.translate%s" % (name, a)
            if cid not in ch:
                continue
            c = inst.curves.get(cid)
            if c is None:
                c = inst.curves[cid] = AnimCurve()
            c.set_key(f, inst.to_layer_value(cid, f, float(tl[k])))
        d["p"] = q
        # the trail between the neighbouring keys follows while dragging
        ts = sorted(scene.key_times(ri, self.app.channels_of(ri, name)))
        i = ts.index(f) if f in ts else 0
        a0 = int(ts[max(0, i - 2)]) if ts else scene.start
        a1 = int(ts[min(len(ts) - 1, i + 2)]) if ts else scene.end
        if i - 2 < 0:
            a0 = scene.start
        if i + 2 >= len(ts):
            a1 = scene.end
        frames = list(range(max(scene.start, a0), min(scene.end, a1) + 1))
        scene.invalidate(frames=frames, rigs=[ri])
        for fr in frames:
            scene.snapshot(fr)
        self.app.pose_changed(False)
        self.update()

    def _trail_release(self, e):
        self._trail_drag = None
        self.app.pose_changed(True)
        self.update()

    # ------------------------------------------------------------------ gizmo
    def gizmo_frame(self, snaps=None):
        """Returns (center, axes 3x3 rows, size) for the primary selection or None."""
        if self.tool == "select":
            return None
        comp = getattr(self.app, "model_comp", None)
        if comp and getattr(self.app, "model_mode", "object") != "object":
            vs = self.model_tools.comp_vertices()
            m = self.app.scene.model(comp["name"])
            if not vs or m is None:
                return None
            M = self.model_tools.world(comp["name"], snaps)
            P = (np.c_[np.asarray(m["mesh"]["points"], float)[vs], np.ones(len(vs))] @ M)[:, :3]
            c = P.mean(0)
            return c, np.identity(3), np.linalg.norm(self.cam.eye() - c) * 0.12 * self.manip_scale
        if self.set_sel is not None and not self.app.selection and self.set_dressing:
            g = self._set_mesh(*self.set_sel)
            if g is None:
                return None
            M = self.set_matrix(g)
            c = (np.r_[g["pivot"], 1.0] @ M)[:3]
            axes = mu.normalize_rows(M[:3, :3].copy()) if self.space != "world" else np.identity(3)
            return c, axes, np.linalg.norm(self.cam.eye() - c) * 0.12 * self.manip_scale
        if not self.app.selection:
            return None
        ri, name = self.app.selection[-1]
        if self.app._attrs_only(ri, name):                 # a mesh with sliders: nothing to move
            return None
        snaps = snaps or self.snaps
        if not snaps:
            return None
        m = snaps[ri]["ctrl"].get(name)
        if m is None:
            return None
        c = m[3, :3].copy()
        c = self._rot_pivot_world(ri, name, m)
        cp = getattr(self, "custom_pivots", {}).get((ri, name))
        if cp is not None:                                   # D on a control: Maya's custom pivot
            c = (np.r_[cp, 1.0] @ m)[:3]
        if self.space == "gimbal" and self.tool == "rotate":
            axes = self.gimbal_axes(ri, name)
        elif self.space in ("local", "gimbal") or self.tool == "scale":     # scale is always in object space
            axes = mu.normalize_rows(m[:3, :3].copy())
        else:
            axes = np.identity(3)
        size = np.linalg.norm(self.cam.eye() - c) * 0.12 * self.manip_scale
        return c, axes, size

    def _rot_pivot_world(self, ri, name, m):
        """World position of a node's rotate pivot (Maya: the manipulator sits on it)."""
        node_ = self.app.scene.rigs[ri].rig.nodes.get(name) if ri < len(self.app.scene.rigs) else None
        rp = getattr(node_, "values", {}).get("rotatePivot") if node_ is not None else None
        if rp is not None and any(abs(float(x)) > 1e-9 for x in rp):
            return (np.r_[np.asarray(rp, float), 1.0] @ m)[:3]
        return np.asarray(m)[3, :3].copy()

    def reset_custom_pivot(self):
        """Maya: Reset the custom pivot of the selected controls (the manipulator goes back to their pivot)."""
        cps = getattr(self, "custom_pivots", {})
        for key in list(self.app.selection) or list(cps):
            cps.pop(tuple(key), None)
        self.update()

    def gimbal_axes(self, ri, name):
        """Maya gimbal: the true Euler axes of the control. For rotate order abc (R = Ra Rb Rc, row vectors)
        axis c is the parent's, axis b is rotated by Rc, axis a by Rb Rc (= local a)."""
        inst = self.app.scene.rigs[ri]
        node = inst.rig.nodes[name]
        parent = node.parent.out.get("worldMatrix", np.identity(4)) if node.parent is not None else np.identity(4)
        opm = mu.as_mat(node.values.get("offsetParentMatrix"))
        A = mu.normalize_rows((opm @ parent)[:3, :3].copy())
        JO = mu.euler_to_mat(np.asarray(node.values.get("jointOrient", [0, 0, 0]), float))[:3, :3]             if node.type == "joint" else np.identity(3)
        chans = self.app.channel_map(ri, name)
        r = [self.app.scene.current_value(ri, chans[k]) if k in chans else 0.0 for k in ("rx", "ry", "rz")]
        o = mu.ORDERS[int(node.values.get("rotateOrder", 0) or 0)]
        idx = {"x": 0, "y": 1, "z": 2}
        Rax = {c: mu.euler_to_mat([r[0] if c == "x" else 0, r[1] if c == "y" else 0, r[2] if c == "z" else 0], 0)[:3, :3]
               for c in "xyz"}
        a, b, c = o[0], o[1], o[2]
        E = np.identity(3)
        axes = np.zeros((3, 3))
        axes[idx[c]] = E[idx[c]] @ JO @ A
        axes[idx[b]] = E[idx[b]] @ Rax[c] @ JO @ A
        axes[idx[a]] = E[idx[a]] @ Rax[b] @ Rax[c] @ JO @ A
        return mu.normalize_rows(axes)

    # handle ids: 0-2 axes · 3 view ring · 4 trackball · 5-7 planes (normal x, y, z) · 8 centre (view plane / uniform)
    PLANE_OF = {5: (1, 2), 6: (0, 2), 7: (0, 1)}

    def _plane_square(self, gf, h):
        """Maya move / scale plane handle: a small square between two axes."""
        c, axes, size = gf
        i, j = self.PLANE_OF[h]
        a, b = axes[i] * size, axes[j] * size
        lo, hi = 0.18, 0.40
        return np.array([c + a * lo + b * lo, c + a * hi + b * lo, c + a * hi + b * hi, c + a * lo + b * hi])

    def _gizmo_geometry(self, gf):
        c, axes, size = gf
        segs = {}
        if self.tool in ("translate", "scale"):
            for i in range(3):
                segs[i] = np.array([c, c + axes[i] * size])
            for h in (5, 6, 7):
                segs[h] = self._plane_square(gf, h)
        else:
            ts = np.linspace(0, 2 * math.pi, 97)
            for i in range(3):
                n = axes[i]
                u = np.cross(n, [0.0, 1.0, 0.0] if abs(n[1]) < 0.9 else [1.0, 0.0, 0.0]); u /= np.linalg.norm(u)
                v = np.cross(n, u)
                segs[i] = c + size * (np.outer(np.cos(ts), u) + np.outer(np.sin(ts), v))
            # Maya: outer ring turns around the view axis, the inner sphere rotates freely (trackball)
            vd = self.cam.eye() - c
            vd /= max(np.linalg.norm(vd), 1e-9)
            vinv = np.linalg.inv(self.cam.view())
            up = vinv[1, :3] / max(np.linalg.norm(vinv[1, :3]), 1e-9)
            right = np.cross(up, vd); right /= max(np.linalg.norm(right), 1e-9)
            up2 = np.cross(vd, right)
            circ = np.outer(np.cos(ts), right) + np.outer(np.sin(ts), up2)
            segs[3] = c + size * 1.25 * circ
            segs[4] = c + size * circ
        return segs

    def _ring_front(self, pts, c):
        """True for ring samples on the camera's side of the manipulator (Maya draws / picks those)."""
        vd = self.cam.eye() - c
        return (pts - c) @ vd >= -1e-6 * max(1.0, float(np.linalg.norm(vd)))

    def _draw_gizmo(self, snaps, vp):
        gf = self.gizmo_frame(snaps)
        if gf is None:
            return
        segs = self._gizmo_geometry(gf)
        cols = [(0.95, 0.25, 0.25, 1), (0.3, 0.9, 0.3, 1), (0.3, 0.5, 1.0, 1), (0.45, 0.85, 1.0, 1), (0.6, 0.6, 0.6, 1)]
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glLineWidth(3.0)
        active = self.drag.get("axis") if self.drag else None
        for i, pts in segs.items():
            hot = self.hover_axis == i or active == i
            col = (1, 1, 0.2, 1) if hot else cols[i if i < 5 else i - 5]     # Maya: a plane square takes its normal's colour
            if self.tool == "rotate" and i < 3:
                front = self._ring_front(pts, gf[0])
                dim = tuple(x * 0.38 for x in col[:3]) + (1.0,)
                gl.glLineWidth(1.5)
                self._draw_dyn(np.repeat(pts, 2, axis=0)[1:-1].reshape(-1, 2, 3)[~(front[:-1] & front[1:])].reshape(-1, 3),
                               gl.GL_LINES, dim)
                gl.glLineWidth(4.0 if hot else 3.0)
                self._draw_dyn(np.repeat(pts, 2, axis=0)[1:-1].reshape(-1, 2, 3)[front[:-1] & front[1:]].reshape(-1, 3),
                               gl.GL_LINES, col)
                continue
            if i == 4:                                    # trackball: thin grey sphere outline
                gl.glLineWidth(2.0 if hot else 1.0)
            elif i == 3:
                gl.glLineWidth(3.0 if hot else 2.0)
            else:
                gl.glLineWidth(3.0)
            if i in (5, 6, 7):                            # plane square: translucent fill + outline
                gl.glEnable(gl.GL_BLEND); gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
                fill = (col[0], col[1], col[2], 0.55 if hot else 0.32)
                self._draw_dyn(pts[[0, 1, 2, 0, 2, 3]], gl.GL_TRIANGLES, fill)
                gl.glDisable(gl.GL_BLEND)
                gl.glLineWidth(1.5)
                self._draw_dyn(np.vstack([pts, pts[:1]]), gl.GL_LINE_STRIP, col)
                continue
            self._draw_dyn(pts, gl.GL_LINE_STRIP, col)
            if self.tool == "translate" and i < 3:      # Maya move: an arrow cone at the end of each axis
                self._draw_dyn(self._cone(gf, i), gl.GL_TRIANGLES, col)
            if self.tool == "scale":          # Maya scale handles: little cubes at the axis ends
                self._draw_dyn(self._cube(pts[-1], gf[2] * 0.06), gl.GL_TRIANGLES, col)
        if self.tool in ("translate", "scale"):         # centre: view-plane move / uniform scale
            hot = self.hover_axis == 8 or active == 8
            ccol = (1, 1, 0.2, 1) if hot else ((0.45, 0.85, 1.0, 1) if self.tool == "translate" else (0.85, 0.85, 0.85, 1))
            sq = self._center_square(gf)
            gl.glLineWidth(2.0 if hot else 1.5)
            self._draw_dyn(np.vstack([sq, sq[:1]]), gl.GL_LINE_STRIP, ccol)
        if self.tool == "rotate" and self.drag and "rot" in self.drag and self.drag.get("axis", 9) < 4:
            self._draw_rotate_slice(gf)
        gl.glLineWidth(1.0)
        gl.glEnable(gl.GL_DEPTH_TEST)

    def _cone(self, gf, i):
        c, axes, size = gf
        ax = axes[i] / max(np.linalg.norm(axes[i]), 1e-9)
        u = np.cross(ax, [0.0, 1.0, 0.0] if abs(ax[1]) < 0.9 else [1.0, 0.0, 0.0]); u /= np.linalg.norm(u)
        v = np.cross(ax, u)
        tip = c + ax * size * 1.18
        base = c + ax * size * 0.96
        r = size * 0.055
        ts = np.linspace(0, 2 * math.pi, 13)
        ring = base + r * (np.outer(np.cos(ts), u) + np.outer(np.sin(ts), v))
        tris = []
        for k in range(12):
            tris += [tip, ring[k], ring[k + 1], base, ring[k + 1], ring[k]]
        return np.array(tris)

    def _cube(self, p, h):
        o = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], float)
        v = p + o * h
        f = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 3, 7, 4)]
        return np.array([v[q[k]] for q in f for k in (0, 1, 2, 0, 2, 3)])

    def _center_square(self, gf):
        """Screen-facing square at the manipulator centre (Maya: move in the view plane)."""
        c, axes, size = gf
        vinv = np.linalg.inv(self.cam.view())
        r = vinv[0, :3] / np.linalg.norm(vinv[0, :3]) * size * 0.09
        u = vinv[1, :3] / np.linalg.norm(vinv[1, :3]) * size * 0.09
        return np.array([c - r - u, c + r - u, c + r + u, c - r + u])

    def _draw_rotate_slice(self, gf):
        """Maya rotate feedback: the swept angle as a translucent pie slice on the ring being dragged."""
        d = self.drag
        ang = d.get("last_ang")
        p0 = d["rot"].get("p0")
        if ang is None or p0 is None or abs(ang) < 1e-4:
            return
        c = gf[0]
        ax = self._rot_axis(d["axis"], gf)
        v0 = p0 - c
        pts = [c]
        for t in np.linspace(0.0, ang, 33):
            pts.append(c + v0 @ mu.axis_angle_mat(ax, t)[:3, :3])
        pts = np.array(pts)
        tris = np.array([x for k in range(1, len(pts) - 1) for x in (pts[0], pts[k], pts[k + 1])])
        gl.glEnable(gl.GL_BLEND); gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        self._draw_dyn(tris, gl.GL_TRIANGLES, (1.0, 0.85, 0.3, 0.28))
        gl.glDisable(gl.GL_BLEND)

    def _pick_axis(self, pos):
        gf = self.gizmo_frame()
        if gf is None:
            return None
        vp = self.view_proj()
        m = np.array([pos.x(), pos.y()])
        geo = self._gizmo_geometry(gf)
        if self.tool != "rotate":
            cs, okc = self.project(gf[0][None], vp)
            sq, _ = self.project(self._center_square(gf), vp)
            half = max(6.0, float(np.abs(sq - cs[0]).max()) + 3.0)
            if okc[0] and np.abs(m - cs[0]).max() <= half:
                return 8                                   # centre: view plane / uniform scale
            for h in (5, 6, 7):                            # plane squares
                sp, ok = self.project(geo[h], vp)
                if ok.all() and _in_quad(m, sp):
                    return h
            best, bd = None, 14.0
            for i in range(3):
                pts = geo[i]
                if self.tool == "translate":
                    pts = np.vstack([pts, gf[0] + (pts[-1] - gf[0]) * 1.18])   # the cone counts too
                sp, ok = self.project(pts, vp)
                if not ok.all():
                    continue
                for a, b in zip(sp[:-1], sp[1:]):
                    d = _seg_dist(m, a, b)
                    if d < bd:
                        best, bd = i, d
            return best
        # Maya rotate: the closest front ring within a generous band, then the view ring, then the free sphere
        best, bd = None, 16.0
        for i in range(3):
            pts = geo[i]
            sp, ok = self.project(pts, vp)
            if not ok.all():
                continue
            front = self._ring_front(pts, gf[0])
            for k in range(len(sp) - 1):
                if not (front[k] or front[k + 1]):
                    continue
                d = _seg_dist(m, sp[k], sp[k + 1])
                if d < bd:
                    best, bd = i, d
        cs, ok = self.project(gf[0][None], vp)
        sp4, _ = self.project(geo[4], vp)
        r_px = float(np.mean(np.linalg.norm(sp4 - cs[0], axis=1)))
        dist = float(np.linalg.norm(m - cs[0]))
        d_view = abs(dist - r_px * 1.25)
        if d_view < 10.0 and (best is None or d_view < bd):    # the closest ring wins (small manipulators)
            return 3
        if best is not None:
            return best
        if dist < r_px:
            return 4
        return None

    def _rotation_start(self, axis, pos, gf):
        """Drag state for a rotate handle: the grabbed ring point and its screen tangent (Maya: dragging along
        the ring turns it that way), or the trackball radius for free rotation."""
        c, axes, size = gf
        vp = self.view_proj()
        m = np.array([pos.x(), pos.y()])
        st = {"m0": m, "D": np.identity(3), "last": m}
        cs = self.project(c[None], vp)[0][0]
        st["center"] = cs
        if axis == 4:
            sp4, _ = self.project(self._gizmo_geometry(gf)[4], vp)
            st["r_px"] = max(20.0, float(np.mean(np.linalg.norm(sp4 - cs, axis=1))))
            return st
        geo = self._gizmo_geometry(gf)
        ring = geo[axis]
        sp, ok = self.project(ring, vp)
        front = self._ring_front(ring, c) if axis < 3 else np.ones(len(ring), bool)
        dd = np.linalg.norm(sp - m, axis=1) + np.where(front, 0.0, 1e6)
        k = int(np.argmin(dd))
        p = ring[k]
        ax = self._rot_axis(axis, gf)
        tang = np.cross(ax, p - c)                     # dp/dtheta for a right-handed turn about ax
        h = 1e-3
        a2 = self.project(np.array([p, p + tang * h]), vp)[0]
        sd = (a2[1] - a2[0]) / h                       # screen pixels per radian along the ring
        st["p0"] = p
        st["tdir"] = sd / max(np.linalg.norm(sd), 1e-9)
        st["px_per_rad"] = float(np.linalg.norm(sd))
        st["a0"] = math.atan2(m[1] - cs[1], m[0] - cs[0])
        return st

    def _rot_axis(self, axis, gf):
        c, axes, size = gf
        if axis < 3:
            return axes[axis] / max(np.linalg.norm(axes[axis]), 1e-9)
        vd = self.cam.eye() - c
        return vd / max(np.linalg.norm(vd), 1e-9)

    def _rotation_delta(self, pos):
        """(world rotation 3x3, angle about the handle axis) since the drag started."""
        d = self.drag
        st = d["rot"]
        gf = d["gf"]
        m = np.array([pos.x(), pos.y()])
        if d["axis"] == 4 and st.get("grab") is not None:
            c = gf[0]
            o, r = self._mouse_ray(pos)
            n = self.cam.eye() - c
            # the grabbed point moves on a sphere around the joint: where the mouse ray meets it, on the same side
            r_ = r / max(np.linalg.norm(r), 1e-9)
            R2 = float(np.dot(st["grab"] - c, st["grab"] - c))
            tb = float(np.dot(c - o, r_))
            d2 = float(np.dot(c - o, c - o)) - tb * tb
            h = math.sqrt(max(R2 - d2, 0.0))
            q = o + r_ * (tb - h if float(np.dot(st["grab"] - c, n)) >= 0 else tb + h)
            a, b = st["grab"] - c, q - c
            a = a / max(np.linalg.norm(a), 1e-9); b = b / max(np.linalg.norm(b), 1e-9)
            w = np.cross(a, b)
            s = float(np.linalg.norm(w))
            if s > 1e-7:
                st["D"] = mu.axis_angle_mat(w / s, math.atan2(s, float(np.dot(a, b))))[:3, :3]
            else:
                st["D"] = np.identity(3)
            return st["D"], 0.0
        if d["axis"] == 4:
            # trackball: the drag direction on screen turns the control around the perpendicular screen axis
            dm = m - st["last"]
            st["last"] = m
            L = float(np.linalg.norm(dm))
            if L > 1e-6:
                c = gf[0]
                vinv = np.linalg.inv(self.cam.view())
                right = vinv[0, :3] / np.linalg.norm(vinv[0, :3])
                up = vinv[1, :3] / np.linalg.norm(vinv[1, :3])
                n = self.cam.eye() - c; n /= max(np.linalg.norm(n), 1e-9)
                mw = right * dm[0] - up * dm[1]
                w = np.cross(n, mw)
                if np.linalg.norm(w) > 1e-9:
                    st["D"] = st["D"] @ mu.axis_angle_mat(w / np.linalg.norm(w), L / st["r_px"])[:3, :3]
            return st["D"], 0.0
        ax = self._rot_axis(d["axis"], gf)
        if st.get("px_per_rad", 0.0) > 4.0:
            ang = float(np.dot(m - st["m0"], st["tdir"])) / st["px_per_rad"]
        else:                                          # ring seen edge-on: turn around the manipulator centre
            cc = st["center"]
            ang = math.atan2(m[1] - cc[1], m[0] - cc[0]) - st["a0"]
            if np.dot(ax, self.cam.eye() - gf[0]) > 0:
                ang = -ang
        d["last_ang"] = ang
        return mu.axis_angle_mat(ax, ang)[:3, :3], ang

    # ------------------------------------------------------------------ picking
    # ------------------------------------------------------------------ animate on the geometry (Rumba, Presto)
    def _geo_on(self):
        return bool(getattr(self.app, "geo_anim", False)) and not self.silhouette

    def _geo_map(self):
        """Pick ids and depth of the meshes as on screen, read once per view and pose (hovering only looks them up)."""
        key = (id(self.snaps), self.app.scene.frame, len(self.app.scene.pending), self.width(), self.height(),
               np.asarray(self.view_proj(), np.float32).tobytes(), id(self.mesh_gpu))
        memo = getattr(self, "_geo_memo", None)
        if memo is not None and memo[0] == key:
            return memo[1]
        d = self.mesh_depth()                          # fills the pick buffer too
        if d is None:
            return None
        self.makeCurrent()
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.pick_fbo[0])
        w, h = self.pick_fbo[1]
        px = np.frombuffer(gl.glReadPixels(0, 0, w, h, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE), np.uint8).reshape(h, w, 4)[::-1]
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        self.doneCurrent()
        self._geo_memo = (key, (px, d))
        return self._geo_memo[1]

    def _geo_pid(self, pos):
        m = self._geo_map()
        if m is None:
            return 0, None
        px, depth = m
        dpr = self.devicePixelRatioF()
        x, y = int(pos.x() * dpr), int(pos.y() * dpr)
        if not (0 <= y < px.shape[0] and 0 <= x < px.shape[1]):
            return 0, None
        r, g, b = (int(v) for v in px[y, x, :3])
        pid = r + g * 256 + b * 65536
        if not 0 < pid <= len(self.pick_targets):
            return 0, None
        ndc = np.array([2 * (x + 0.5) / px.shape[1] - 1, 1 - 2 * (y + 0.5) / px.shape[0], 2 * float(depth[y, x]) - 1, 1.0])
        p = ndc @ np.linalg.inv(np.asarray(self.view_proj(), float))
        return pid, p[:3] / p[3]

    def geo_hit(self, pos):
        """(rig index, control, "translate" | "rotate" | None, world point) of the skin under the mouse, or None."""
        from ..core import geopick
        pid, p = self._geo_pid(pos)
        if not pid:
            return None
        ri, n = self.pick_targets[pid - 1]
        rig = self.app.scene.rigs[ri].rig
        joint, best = None, None
        self.app.geo_clicked = None                     # the mesh under the mouse: its materials are the ones shown
        for mi, P in enumerate(self.snaps[ri].get("mesh") or ()):
            pk = rig.meshes[mi].get("pick") if mi < len(rig.meshes) else None
            if not pk or pk.get("inf") is None or n.name not in pk["names"]:
                continue
            P = np.asarray(P)
            if P.ndim != 2 or len(P) != len(pk["inf"]):
                continue
            d2 = ((P[:, :3] - p) ** 2).sum(1)
            k = int(np.argmin(d2))
            if best is None or d2[k] < best:
                best = float(d2[k]); joint = geopick.vertex_joint(rig, mi, k)
                self.app.geo_clicked = (ri, mi)
        ctl, how = geopick.resolve(self.app.scene, ri, joint, n.name, lambda c: self.control_visible(ri, c))
        return ri, ctl, how, p

    def _geo_press(self, pos, mods):
        """Click on the skin: select what moves it; dragging poses it right away."""
        hit = self.geo_hit(pos)
        if hit is None:
            return False
        ri, ctl, how, p = hit
        self.set_sel = None
        if (ri, ctl) not in self.app.selection or mods:
            self.app.select([(ri, ctl)], mods)
        if mods:
            return True
        from ..core import geopick
        inst = self.app.scene.rigs[ri]
        if self.tool == "translate" and geopick.channels(inst, ctl, "t"):
            how = "translate"                          # W / E decide when the control can do it; Q: the rig decides
        elif self.tool == "rotate" and geopick.channels(inst, ctl, "r"):
            how = "rotate"
        self._geo_pending = (how, QtCore.QPointF(pos), p)
        self.update()
        return True

    def _geo_begin(self):
        how, pos, p = self._geo_pending
        self._geo_pending = None
        if how is None:
            return
        self._geo_tool = self.tool
        self.tool = how
        if self.gizmo_frame() is None:
            self.tool = self._geo_tool
            self._geo_tool = None
            return
        self._begin_drag(3 if how == "translate" else 4, pos)
        if how == "rotate" and self.drag:
            c = self.drag["gf"][0]
            # the grabbed point follows the mouse around the joint, unless it is right on it (then: trackball)
            sp, _ = self.project(np.array([c, p]))
            if np.linalg.norm(sp[1] - sp[0]) > 14:
                self.drag["rot"]["grab"] = np.asarray(p, float)

    def _geo_hover(self, pos):
        pid = self._geo_pid(pos)[0] if prefs.get("geo/highlight") else 0
        if pid != self.hover_pid:
            self.hover_pid = pid
            self.redraw()

    def leaveEvent(self, e):
        if self.hover_pid:
            self.hover_pid = 0
            self.redraw()
        super().leaveEvent(e)

    def pick_curve(self, pos, radius=8.0):
        """Control under the cursor: the closest curve segment within `radius` pixels. Uses the control buffer of the
        last frame drawn (every visible control of every rig), projected and measured at once."""
        data = getattr(self, "_cb_data", None)
        idx = getattr(self, "_cb_idx", None)
        if data is not None and idx is not None and len(data) >= 2 and len(idx) == len(data):
            sp, ok = self.project(data[:, :3])
            A, B = sp[0::2], sp[1::2]
            okk = ok[0::2] & ok[1::2]
            q = np.array([pos.x(), pos.y()])
            ab = B - A
            t = np.clip(((q - A) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-9), 0.0, 1.0)
            d = np.linalg.norm(A + ab * t[:, None] - q, axis=1)
            d[~okk] = np.inf
            owner = self._cb_owner[idx[0::2]]
            rigs = self.app.scene.rigs
            locked = getattr(self.app.scene, "layer_locked_ctrls", set())
            ctrl_ok = np.asarray([d[1].is_control and not rigs[d[0]].layer_locked and (d[0], d[1].name) not in locked
                                  and self.mask_allows(d[1]) for d in self.curve_draws], bool)      # template / reference layers: not selectable
            d[~ctrl_ok[owner]] = np.inf
            j = int(np.argmin(d)) if len(d) else -1
            if j < 0 or d[j] >= radius:
                return None
            if not self.xray_controls and self.show_mesh and self.sel_mask["geometry"]:
                # geometry selectable: the mesh in front wins over a control hidden behind it. With the geometry
                # mask off (default) a click goes through the body to the curve, like Maya
                near = np.nonzero(d < radius)[0]
                near = near[np.argsort(d[near])]
                j = self._first_unoccluded(data, near, t)
                if j is None:
                    return None
            ri, n = self.curve_draws[owner[j]][0], self.curve_draws[owner[j]][1]
            return (ri, n.name)
        best, bd = None, radius
        vp = self.view_proj()
        snaps = self.snaps
        p = np.array([pos.x(), pos.y()])
        for ri, n, first, count, col in self.curve_draws:
            if not n.is_control or not self.mask_allows(n):
                continue
            m = snaps[ri]["ctrl"].get(n.name)
            if m is None:
                continue
            for shp in n.shapes:
                pts = np.asarray(shp["points"], float)
                wp = (np.hstack([pts, np.ones((len(pts), 1))]) @ m)[:, :3]
                sp, ok = self.project(wp, vp)
                if not ok.any():
                    continue
                for a, b in zip(sp[:-1], sp[1:]):
                    d = _seg_dist(p, a, b)
                    if d < bd:
                        best, bd = (ri, n.name), d
        return best

    @property
    def sel_mask(self):
        """Maya selection mask (status line "select by object type"), shared by every panel of the window."""
        m = getattr(self.app, "sel_mask", None)
        if m is None:
            m = self.app.sel_mask = {"curves": True, "joints": True, "geometry": False, "sets": False}
        m["sets"] = bool(self.set_dressing)
        return m

    def mask_allows(self, n):
        """Selection mask (Maya): controls that are joints follow the joint mask (shape-less ones also need the
        joints shown), the others the curve mask."""
        if getattr(n, "type", "") == "joint":
            return self.sel_mask["joints"] and (bool(n.shapes) or self.show_joints)
        return self.sel_mask["curves"]

    def set_select_mask(self, kind, on):
        if kind == "sets":                  # set objects are selectable while set dressing is on
            if hasattr(self.app, "toggle_set_dressing"):
                self.app.toggle_set_dressing(bool(on))
            else:
                self.set_dressing = bool(on)
        else:
            self.sel_mask[kind] = bool(on)
        if hasattr(self.app, "_sync_select_mask"):
            self.app._sync_select_mask()
        self.update()

    def pick_joint(self, pos, radius=8.0):
        """Joint control under the cursor (Maya joint mask): the closest joint point within `radius` pixels."""
        if not self.show_joints or not self.snaps:
            return None
        best, bd = None, radius
        p = np.array([pos.x(), pos.y()])
        for ri, n in self.pick_targets:
            if getattr(n, "type", "") != "joint" or n.shapes or ri >= len(self.snaps):
                continue
            if not self.app.scene.rigs[ri].visible:
                continue
            m = self.snaps[ri]["ctrl"].get(n.name)
            if m is None:
                continue
            sp, ok = self.project(m[3:4, :3])
            if not ok[0]:
                continue
            d = float(np.linalg.norm(sp[0] - p))
            if d < bd:
                best, bd = (ri, n.name), d
        return best

    def _first_unoccluded(self, data, segs, t):
        """First of `segs` (control buffer segments, closest first) whose picked point is in front of the meshes."""
        depth = self.mesh_depth()
        if depth is None:
            return int(segs[0]) if len(segs) else None
        for j in segs:
            P = data[2 * j, :3] * (1 - t[j]) + data[2 * j + 1, :3] * t[j]
            if not self.behind_mesh(P, depth):
                return int(j)
        return None

    def behind_mesh(self, P, depth, VP=None):
        """True if world point P is hidden by the meshes in `depth` (from mesh_depth). Compared as distances
        from the camera (the depth buffer is far from linear), with a small margin so curves on the skin show."""
        VP = self.view_proj() if VP is None else VP
        H, W = depth.shape
        dpr = self.devicePixelRatioF()
        clip = np.r_[np.asarray(P, float)[:3], 1.0] @ VP
        if clip[3] <= 1e-6:
            return False
        ndc = clip[:3] / clip[3]
        px = int((ndc[0] * 0.5 + 0.5) * self.width() * dpr)
        py = int((1 - (ndc[1] * 0.5 + 0.5)) * self.height() * dpr)
        if not (0 <= px < W and 0 <= py < H):
            return False
        d = float(depth[max(0, py - 1):py + 2, max(0, px - 1):px + 2].max())     # farthest of the 3x3: lenient
        if d >= 1.0:
            return False
        Q = np.array([ndc[0], ndc[1], d * 2.0 - 1.0, 1.0]) @ np.linalg.inv(VP)
        Q = Q[:3] / Q[3]
        eye = self._eye_pos()
        dp = float(np.linalg.norm(np.asarray(P, float)[:3] - eye)); dq = float(np.linalg.norm(Q - eye))
        return dp > dq + max(0.01 * dq, 0.05)

    def _eye_pos(self):
        try:
            return np.linalg.inv(self.cam.view())[3, :3]
        except Exception:
            return self.cam.eye()

    def pick_mesh(self, pos):
        if not self.mesh_gpu or not self.snaps:
            return None
        self.makeCurrent()
        dpr = self.devicePixelRatioF()
        w, h = int(self.width() * dpr), int(self.height() * dpr)
        if self.pick_fbo is None or self.pick_fbo[1] != (w, h):
            fbo = gl.glGenFramebuffers(1)
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, fbo)
            rb = gl.glGenRenderbuffers(2)
            gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, rb[0])
            gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, gl.GL_RGBA8, w, h)
            gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_RENDERBUFFER, rb[0])
            gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, rb[1])
            gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, gl.GL_DEPTH_COMPONENT24, w, h)
            gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_RENDERBUFFER, rb[1])
            self.pick_fbo = (fbo, (w, h))
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.pick_fbo[0])
        gl.glViewport(0, 0, w, h)
        gl.glDisable(gl.GL_MULTISAMPLE)
        gl.glClearColor(0, 0, 0, 1)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        gl.glEnable(gl.GL_DEPTH_TEST)
        self._draw_meshes(self.snaps, self.view_proj(), pick=True)
        px = gl.glReadPixels(int(pos.x() * dpr), int(h - pos.y() * dpr - 1), 1, 1, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
        px = np.frombuffer(px, np.uint8)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        gl.glClearColor(*self.bg_color, 1.0)
        gl.glEnable(gl.GL_MULTISAMPLE)
        self.doneCurrent()
        pid = int(px[0]) + int(px[1]) * 256 + int(px[2]) * 65536
        if pid >= SET_PID:
            k = pid - SET_PID
            if k < len(self.set_pick):
                return ("set",) + tuple(self.set_pick[k]), pid
            return None, 0
        if 0 < pid <= len(self.pick_targets):
            ri, n = self.pick_targets[pid - 1]
            return (ri, n.name), pid
        return None, 0

    def pick_geometry(self, pos):
        """Rig mesh under the cursor -> (rig index, mesh index) or None (Maya: clicking geometry). An object of a
        set under the cursor is left in self.picked_set: (set index, object path)."""
        self.picked_set = None
        if not self.mesh_gpu or not self.snaps:
            return None
        self.pick_mesh(pos)                          # makes sure the pick buffer exists at this size
        self.makeCurrent()
        dpr = self.devicePixelRatioF()
        w, h = self.pick_fbo[1]
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.pick_fbo[0])
        gl.glViewport(0, 0, w, h)
        gl.glDisable(gl.GL_MULTISAMPLE)
        gl.glClearColor(0, 0, 0, 1)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        gl.glEnable(gl.GL_DEPTH_TEST)
        self._draw_meshes(self.snaps, self.view_proj(), pick=True, mode=5)
        px = np.frombuffer(gl.glReadPixels(int(pos.x() * dpr), int(h - pos.y() * dpr - 1), 1, 1, gl.GL_RGBA,
                                           gl.GL_UNSIGNED_BYTE), np.uint8)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        gl.glClearColor(*self.bg_color, 1.0)
        gl.glEnable(gl.GL_MULTISAMPLE)
        self.doneCurrent()
        k = int(px[0]) + int(px[1]) * 256 + int(px[2]) * 65536
        if 0 < k <= len(self.mesh_gpu):
            g = self.mesh_gpu[k - 1]
            if not g.get("static"):
                return (g["ri"], g["mi"])
            self.picked_set = (g["set"], g["path"])
        return None

    def _draw_selected_geometry(self, vp):
        """Selected meshes: Maya's green wireframe over the shaded mesh."""
        sel = set(getattr(self.app, "geo_selection", []) or [])
        env = {id(g) for g in self._set_meshes(*self.set_sel)} if self.set_sel is not None else set()
        if not (sel or env) or (not self.snaps and self.app.scene.rigs):
            return
        vis = self._mesh_visibility()
        p = self.mesh_prog
        gl.glUseProgram(p)
        bases = self._upload_palettes(self.snaps)
        self._set_mat(p, "viewProj", vp)
        gl.glUniform1i(self._uloc(p, "pickMode"), 0)
        gl.glUniform1i(self._uloc(p, "lit"), 0)
        gl.glUniform1i(self._uloc(p, "useTex"), 0)
        gl.glUniform1f(self._uloc(p, "hiPid"), 0.0)
        gl.glUniform4f(self._uloc(p, "color"), 0.3, 1.0, 0.55, 1.0)
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)
        gl.glEnable(gl.GL_POLYGON_OFFSET_LINE); gl.glPolygonOffset(-1.0, -1.0)
        gl.glDepthFunc(gl.GL_LEQUAL)
        for k, g in enumerate(self.mesh_gpu):
            if (id(g) not in env or not vis[k]) if g.get("static") else (g["ri"], g["mi"]) not in sel:
                continue
            gl.glUniform1i(self._uloc(p, "base"), bases[(g["ri"], g["mi"], g.get("set"))])
            gl.glBindVertexArray(g["vao"])
            gl.glDrawElements(gl.GL_TRIANGLES, g["count"], gl.GL_UNSIGNED_INT, None)
        gl.glBindVertexArray(0)
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        gl.glDisable(gl.GL_POLYGON_OFFSET_LINE)
        gl.glDepthFunc(gl.GL_LESS)

    def mesh_depth(self):
        """Window-space depth (0..1, row 0 = top) of the meshes only, for 'select visible'."""
        if not self.mesh_gpu or not self.snaps:
            return None
        self.pick_mesh(QtCore.QPointF(0, 0))           # draws the meshes into the pick FBO (colour + depth)
        self.makeCurrent()
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.pick_fbo[0])
        w, h = self.pick_fbo[1]
        d = gl.glReadPixels(0, 0, w, h, gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
        self.doneCurrent()
        return np.frombuffer(d, np.float32).reshape(h, w)[::-1]

    def _visible_controls(self, cands, rect):
        """Controls (ri, name) with at least one curve point inside rect and in front of the meshes."""
        depth = self.mesh_depth()
        if depth is None:
            return cands
        dpr = self.devicePixelRatioF()
        H, W = depth.shape
        VP = self.view_proj()
        keep = []
        byname = {(ri, n.name): n for ri, n in self.pick_targets}
        for key in cands:
            n = byname.get(key)
            m = self.snaps[key[0]]["ctrl"].get(key[1]) if n is not None else None
            if m is None:
                continue
            ok = False
            for shp in n.shapes:
                pts = np.asarray(shp["points"], float)
                wp = np.hstack([pts, np.ones((len(pts), 1))]) @ m
                clip = wp @ VP
                w_ = clip[:, 3]
                front = w_ > 1e-6
                ndc = clip[front, :3] / w_[front, None]
                sx = (ndc[:, 0] * 0.5 + 0.5) * self.width()
                sy = (1 - (ndc[:, 1] * 0.5 + 0.5)) * self.height()
                z = ndc[:, 2] * 0.5 + 0.5
                for x, y, zz in zip(sx, sy, z):
                    if not rect.contains(QtCore.QPointF(x, y)):
                        continue
                    px, py = int(x * dpr), int(y * dpr)
                    if 0 <= px < W and 0 <= py < H and zz <= depth[py, px] + 2e-4:
                        ok = True
                        break
                if ok:
                    break
            if ok:
                keep.append(key)
        return keep

    # ------------------------------------------------------------------ overlay
    def _draw_frustums(self, painter):
        """Cameras made here: their Frustum Display Controls (near / far clip, frustum), as lines."""
        from . import scenecam
        from ..core import cameramodel as cm
        s = self.app.scene
        inst = s.cam_rig()
        if inst is None or not inst.visible or not self.snaps:
            return
        snap = self.snaps[s.rigs.index(inst)]
        VP = self.view_proj()
        asp = scenecam.res_aspect(s)
        painter.setPen(QtGui.QPen(QtGui.QColor(110, 190, 120), 1.0))
        for nm, q in (snap.get("params") or {}).items():
            on = [q["displayCameraNearClip"], q["displayCameraFarClip"], q["displayCameraFrustum"]]
            if not any(on) or self.scene_cam is not None and self.scene_cam.name == nm:
                continue
            p = cm.params(q)
            cx, cy, w, h = cm.resolution_gate(p, asp, shake=True)
            f = p["focalLength"] / max(p["cameraScale"], 1e-6)
            W = np.asarray(snap["ctrl"][nm], float)
            R = W[:3, :3] / np.maximum(np.linalg.norm(W[:3, :3], axis=1), 1e-9)[:, None]
            rings = []
            for d in (p["nearClipPlane"], p["farClipPlane"]):
                k = 1.0 if p["orthographic"] else d / f
                rings.append(np.array([[(cx + sx * w / 2) * k, (cy + sy * h / 2) * k, -d]
                                       for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]) @ R + W[3, :3])
            segs = []
            for ring, o in zip(rings, on):
                if o:
                    segs += [(ring[i], ring[(i + 1) % 4]) for i in range(4)]
            if on[2]:
                segs += [(rings[0][i], rings[1][i]) for i in range(4)]
            for a, b in segs:                             # cut at this view's near plane
                A, B = np.r_[a, 1.0] @ VP, np.r_[b, 1.0] @ VP
                e = 1e-4
                if A[3] <= e and B[3] <= e:
                    continue
                if A[3] <= e:
                    A = A + (B - A) * ((e - A[3]) / (B[3] - A[3]))
                elif B[3] <= e:
                    B = B + (A - B) * ((e - B[3]) / (A[3] - B[3]))
                pts = [QtCore.QPointF((c[0] / c[3] * 0.5 + 0.5) * self.width(), (0.5 - c[1] / c[3] * 0.5) * self.height())
                       for c in (A, B)]
                if max(abs(x) for q_ in pts for x in (q_.x(), q_.y())) < 1e6:
                    painter.drawLine(*pts)

    def _draw_gates(self, painter):
        """Maya film gate / resolution gate / gate mask over the view."""
        cams = getattr(self.app.scene, "cams", None)
        if cams:
            self._draw_frustums(painter)
        p = self.cam.params()                             # what the camera itself asks to show (its Display Options)
        film_on = self.show_film_gate or bool(p["displayFilmGate"])
        res_on = self.show_res_gate or bool(p["displayResolution"])
        safe = [k for a, k in (("displaySafeAction", 0.9), ("displaySafeTitle", 0.8)) if p[a]]
        if not (film_on or res_on or self.gate_mask or safe or p["displayFieldChart"]):
            return
        W, H = self.width(), self.height()
        film, res = self.cam.gates(W / max(1.0, H), W, H)
        main = res if (res_on or not film_on) else film
        own = getattr(self.scene_cam, "native", False) and (film_on or res_on)
        if self.gate_mask or own and p["displayGateMask"]:
            x, y, w, h = main
            col = QtGui.QColor.fromRgbF(*self.gate_mask_color, self.gate_mask_opacity)
            if own and not self.gate_mask:
                col = QtGui.QColor.fromRgbF(*[max(0.0, min(1.0, float(p["displayGateMask" + k]))) for k in
                                              ("ColorR", "ColorG", "ColorB", "Opacity")])
            path = QtGui.QPainterPath(); path.addRect(QtCore.QRectF(0, 0, W, H))
            inner = QtGui.QPainterPath(); inner.addRect(QtCore.QRectF(x, y, w, h))
            painter.fillPath(path.subtracted(inner), col)
        x, y, w, h = res
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(QtGui.QPen(QtGui.QColor(200, 200, 200), 1.0))
        for k in safe:
            painter.drawRect(QtCore.QRectF(x + w * (1 - k) / 2, y + h * (1 - k) / 2, w * k, h * k))
        if p["displayFieldChart"]:                        # 12 fields to each side of the centre
            painter.setPen(QtGui.QPen(QtGui.QColor(170, 170, 170, 150), 1.0))
            for i in range(25):
                a = i / 24.0
                painter.drawLine(QtCore.QPointF(x + w * a, y), QtCore.QPointF(x + w * a, y + h))
                painter.drawLine(QtCore.QPointF(x, y + h * a), QtCore.QPointF(x + w, y + h * a))
        if film_on:
            painter.setPen(QtGui.QPen(QtGui.QColor(120, 120, 120), 1.0))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRect(QtCore.QRectF(*film))
        if res_on:
            painter.setPen(QtGui.QPen(QtGui.QColor(225, 225, 225), 1.0))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRect(QtCore.QRectF(*res))
            r = getattr(self.app.scene, "render_resolution", None) or [1920, 1080]
            painter.drawText(QtCore.QPointF(res[0] + 4, res[1] - 4), "%d x %d" % (int(r[0]), int(r[1])))

    def set_camera_display(self, attr, on):
        """Panel toggles: gates / gate mask / DoF (viewport), 2D pan/zoom (camera attribute, like Maya)."""
        if attr == "pan_zoom_ui":
            self.cam.overrides()["panZoomEnabled"] = 1 if on else 0
        else:
            setattr(self, attr, bool(on))
            if attr in ("show_res_gate", "show_film_gate"):
                # Maya: showing a gate gives the camera some overscan so the gate is seen inside the view
                ov = self.cam.overrides()
                anyg = self.show_res_gate or self.show_film_gate
                if anyg and self.cam.params()["overscan"] <= 1.0 + 1e-6:
                    ov["overscan"] = 1.3; ov["_auto_overscan"] = 1
                elif not anyg and ov.pop("_auto_overscan", None):
                    ov.pop("overscan", None)
            if attr == "show_dof" and on:
                self.cam.overrides().setdefault("depthOfField", 1)
            if attr == "show_dof" and not on:
                pass
        self.update()

    @property
    def pan_zoom_ui(self):
        try:
            return bool(self.cam.params()["panZoomEnabled"])
        except Exception:
            return False

    # ------------------------------------------------------------------ depth of field
    def _dof_on(self):
        if not self.show_dof or self.silhouette or getattr(self.cam, "ortho", False):
            return False
        try:
            return bool(self.cam.params()["depthOfField"])
        except Exception:
            return False

    def _dof_target(self):
        if not self._dof_on():
            return 0
        from . import dof
        try:
            return dof.target(self)
        except Exception as e:                  # a graphics card that cannot do it: the viewport goes on without
            print("depth of field not available:", e)
            self.show_dof = False
            self._dof = None
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
            return 0

    def _dof_composite(self):
        from . import dof
        dof.composite(self)

    def _draw_overlay(self, t0):
        gp = QtGui.QPainter(self)
        gp.setRenderHint(QtGui.QPainter.Antialiasing)
        from . import grease
        grease.draw(self, gp)                # grease pencil (also in playblasts unless turned off)
        if not getattr(self, "hide_overlay", False):
            self._draw_gates(gp)
            cd = self._crowd_drag
            if cd and "box" in cd:            # crowd agents box select
                gp.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine)); gp.setBrush(QtCore.Qt.NoBrush)
                gp.drawRect(QtCore.QRectF(cd["box"][0], cd["box"][1]).normalized())
            if self.tool == "crowd":
                st = self.crowd.stats
                gp.setPen(QtGui.QColor(150, 220, 255))
                gp.drawText(QtCore.QPointF(12, self.height() - 34), "Crowd edit: %d agents (%d drawn) · %d selected · "
                            "click / box select · drag moves · Ctrl+drag turns" % (st[1], st[0], len(getattr(self.app, "crowd_sel", []))))
        gp.end()
        if self.scene_cam is not None and not getattr(self, "hide_overlay", False):
            pg = QtGui.QPainter(self)
            pg.setPen(QtGui.QColor(255, 220, 120))
            pg.drawText(12, 40, "camera: %s   (%s)" % (self.scene_cam.name, "Alt+drag moves it" if getattr(
                self.scene_cam, "native", False) else "Alt+drag leaves the shot camera"))
            pg.end()
        if getattr(self, "hide_overlay", False):
            return
        dt = time.perf_counter() - t0
        now = time.perf_counter()
        self.fps_hist.append(now)
        self.fps_hist = [t for t in self.fps_hist if now - t < 1.0]
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setPen(QtGui.QColor(220, 220, 220))
        f = painter.font(); f.setPointSize(10); painter.setFont(f)
        scene = self.app.scene
        txt = "frame %d   |   %d fps   |   draw %.1f ms   |   cache %d%%" % (
            scene.frame, len(self.fps_hist), dt * 1000, scene.cache_ratio() * 100)
        painter.drawText(12, 20, txt)
        # Maya view axis (bottom-left) and camera name (bottom-centre)
        R = self.cam.view()[:3, :3]
        o = QtCore.QPointF(34, self.height() - 34)
        for k, (lab, col) in enumerate((("X", QtGui.QColor(230, 70, 70)), ("Y", QtGui.QColor(90, 220, 90)),
                                        ("Z", QtGui.QColor(90, 140, 255)))):
            d = np.eye(3)[k] @ R
            e = o + QtCore.QPointF(d[0] * 22, -d[1] * 22)
            painter.setPen(QtGui.QPen(col, 2)); painter.drawLine(o, e)
            painter.drawText(e + QtCore.QPointF(2, 4), lab)
        cam_name = self.scene_cam.name if self.scene_cam is not None else "persp"
        fm = painter.fontMetrics()
        painter.setPen(QtGui.QColor(230, 230, 230))
        painter.drawText(QtCore.QPointF((self.width() - fm.horizontalAdvance(cam_name)) / 2, self.height() - 10), cam_name)
        painter.setPen(QtGui.QColor(150, 150, 150))
        painter.drawText(80, self.height() - 30, "%s (%s)   Alt+LMB orbit · Alt+MMB pan · Alt+RMB zoom · F frame · Ctrl+Shift+click: space" % (
            {"translate": "move", "scale": "scale", "rotate": "rotate", "select": "select"}.get(self.tool, self.tool),
            {"local": "object"}.get(self.space, self.space)))
        if self.tool == "skinpaint" and self.brush_pos is not None:
            from . import skinpaint
            skinpaint.state(self.app).draw_brush(self, painter, self.brush_pos)
        if self.tool == "sculpt" and self.brush_pos is not None:
            r = self.brush["radius"]
            col = {"push": QtGui.QColor(255, 170, 60), "inflate": QtGui.QColor(255, 120, 200), "smooth": QtGui.QColor(120, 220, 255),
                   "grab": QtGui.QColor(140, 255, 140), "erase": QtGui.QColor(230, 230, 230)}.get(self.brush["type"], QtGui.QColor(255, 255, 255))
            painter.setPen(QtGui.QPen(col, 1.5)); painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawEllipse(self.brush_pos, r, r)
            painter.drawText(self.brush_pos + QtCore.QPointF(r * 0.72, -r * 0.72), "%s %.2f" % (self.brush["type"], self.brush["strength"]))
        if self.marquee:
            a, b = self.marquee
            painter.setPen(QtGui.QPen(QtGui.QColor(120, 200, 255), 1, QtCore.Qt.DashLine))
            painter.drawRect(QtCore.QRectF(a, b).normalized())
        painter.end()

    # ------------------------------------------------------------------ input
    def event(self, e):
        # the grease pencil's keys (Tab, E, G / R / S in Edit...) win over the window's shortcuts while it is on
        if e.type() == QtCore.QEvent.ShortcutOverride and self.tool == "pencil":
            from . import grease
            if grease.wants_key(self, e):
                e.accept()
                return True
        if e.type() == QtCore.QEvent.ShortcutOverride and self.tool in ("cvcurve", "epcurve"):
            from . import curvetool
            if curvetool.wants_key(self, e):          # Enter / Backspace / Esc / X belong to the curve tool
                e.accept()
                return True
        if e.type() == QtCore.QEvent.ShortcutOverride and self.tool in ("select", "translate", "rotate", "scale") \
                and not e.modifiers() and e.key() in (QtCore.Qt.Key_V, QtCore.Qt.Key_D, QtCore.Qt.Key_Insert,
                                                      QtCore.Qt.Key_X, QtCore.Qt.Key_C):
            e.accept()                # Maya: hold V points / X grid / C curves to snap, hold D / Insert = edit pivot
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if self.tool == "pencil":
            from . import grease
            if grease.key(self, e):
                return
        if self.tool in ("cvcurve", "epcurve"):
            from . import curvetool
            if curvetool.key(self, e):
                return
        if e.key() == QtCore.Qt.Key_Backslash and not e.isAutoRepeat():
            self._bslash = True
            return
        if e.key() == QtCore.Qt.Key_K and not e.isAutoRepeat() and not e.modifiers():
            self._kscrub = {"x": None, "moved": False, "f0": self.app.scene.frame}
            return
        snaps_k = {QtCore.Qt.Key_V: ("snap_points", "Snap to points: vertices and pivots under the cursor"),
                   QtCore.Qt.Key_X: ("snap_grid", "Snap to grid"),
                   QtCore.Qt.Key_C: ("snap_curve", "Snap to curves: control and NURBS curves under the cursor")}
        if e.key() in snaps_k and not e.modifiers() and self.tool in ("select", "translate", "rotate", "scale"):
            if not e.isAutoRepeat():
                at, msg = snaps_k[e.key()]
                setattr(self, at, True)
                self._status(msg)
            return
        if e.key() in (QtCore.Qt.Key_D, QtCore.Qt.Key_Insert) and not e.modifiers():
            if not e.isAutoRepeat():
                if e.key() == QtCore.Qt.Key_Insert:   # Maya: Insert toggles, D is held
                    self.pivot_mode = not getattr(self, "pivot_mode", False)
                else:
                    self.pivot_mode = True
                self._status("Edit pivot: move the manipulator, the object stays" if self.pivot_mode else "")
                self.update()
            return
        super().keyPressEvent(e)

    def _status(self, msg):
        st = getattr(self.app, "status", None)
        if st is not None:
            st.showMessage(msg, 3000) if msg else st.clearMessage()

    def _panzoom_press(self, e):
        if not self._bslash:
            return False
        ov = self.cam.overrides()
        ov["panZoomEnabled"] = 1
        p = self.cam.params()
        self._pz = {"pos": e.position(), "btn": e.button(), "h": p["horizontalPan"], "v": p["verticalPan"], "z": p["zoom"]}
        if hasattr(self.app, "_cam_changed"):
            self.app._cam_changed()
        return True

    def _panzoom_move(self, e):
        st = self._pz
        d = e.position() - st["pos"]
        ov = self.cam.overrides()
        W, H = max(1, self.width()), max(1, self.height())
        reg = self.cam.region(W / H)
        if st["btn"] == QtCore.Qt.MiddleButton:
            ov["horizontalPan"] = st["h"] - d.x() / W * reg[2] / 25.4
            ov["verticalPan"] = st["v"] + d.y() / H * reg[3] / 25.4
        else:
            ov["zoom"] = max(0.01, st["z"] * math.exp(-(d.x() - d.y()) * 0.004))
        self.redraw()

    def keyReleaseEvent(self, e):
        if self.tool in ("cvcurve", "epcurve"):
            from . import curvetool
            if curvetool.key_release(self, e):
                return
        if e.key() == QtCore.Qt.Key_Backslash and not e.isAutoRepeat():
            self._bslash = False
            return
        if e.key() == QtCore.Qt.Key_K and not e.isAutoRepeat() and self._kscrub is not None:
            if not self._kscrub["moved"]:
                self.app.step(1)
            self._kscrub = None
            return
        rel = {QtCore.Qt.Key_V: "snap_points", QtCore.Qt.Key_X: "snap_grid", QtCore.Qt.Key_C: "snap_curve"}
        if e.key() in rel and not e.isAutoRepeat() and getattr(self, rel[e.key()], False):
            setattr(self, rel[e.key()], False)
            return
        if e.key() == QtCore.Qt.Key_D and not e.isAutoRepeat():
            self.pivot_mode = False
            self._status("")
            self.update()
            return
        super().keyReleaseEvent(e)

    def mousePressEvent(self, e):
        self.last_mouse = e.position()
        mods = e.modifiers()
        if self._kscrub is not None:
            self._kscrub["x"] = e.position().x()
            self._kscrub["f0"] = self.app.scene.frame
            return
        if self._panzoom_press(e):           # \ + drag: 2D pan / zoom of the camera (Maya)
            return
        cb = getattr(self.app, "channelbox", None)
        if e.button() == QtCore.Qt.MiddleButton and not (mods & QtCore.Qt.AltModifier) and cb is not None \
                and cb.slider_on and not self.drag and cb.slider_begin(e.position().x()):
            self._cb_slider = True           # Maya: attributes selected in the Channel Box, middle-drag changes them
            self.setCursor(QtCore.Qt.SizeHorCursor)
            return
        if getattr(self, "_dof_pick", False) and e.button() == QtCore.Qt.LeftButton and not (mods & QtCore.Qt.AltModifier):
            from . import dof
            self._dof_pick = False           # depth of field: focus on what is clicked
            dof.focus_at(self, e.position())
            return
        from . import grease
        if grease.press(self, e):            # grease pencil: draw / erase on the current frame
            return
        if self.tool in ("cvcurve", "epcurve"):
            from . import curvetool
            if curvetool.press(self, e):     # CV / EP Curve Tool: place a point
                return
        if self.tool == "crowd" and e.button() == QtCore.Qt.LeftButton and not (mods & QtCore.Qt.AltModifier):
            self._crowd_press(e)
            return
        if self.tool == "skinpaint":
            from . import skinpaint
            if skinpaint.press(self, e):
                return
        if e.button() == QtCore.Qt.LeftButton and not (mods & QtCore.Qt.AltModifier) and self.tool != "sculpt" \
                and self._trail_press(e):          # drag a key of the motion trail (Rumba)
            return
        if (mods & QtCore.Qt.ControlModifier) and (mods & QtCore.Qt.ShiftModifier):
            self.markingMenu.emit(e.globalPosition().toPoint())
            return
        if self.tool == "sculpt" and e.button() == QtCore.Qt.LeftButton and not (mods & QtCore.Qt.AltModifier):
            self._sculpt_begin(e.position(), bool(mods & QtCore.Qt.ControlModifier))
            return
        alt = e.modifiers() & QtCore.Qt.AltModifier
        if alt:
            return
        if e.button() == QtCore.Qt.LeftButton or e.button() == QtCore.Qt.MiddleButton:
            axis = self._pick_axis(e.position()) if e.button() == QtCore.Qt.LeftButton else self.hover_axis
            if e.button() == QtCore.Qt.MiddleButton and axis is None and self.gizmo_frame() is not None:
                axis = 0 if self.tool in ("translate", "scale") else 1
            if axis is not None:
                if e.button() == QtCore.Qt.LeftButton and self._component_mode():
                    # Maya: a click (no drag) on the manipulator over another component selects it; the
                    # manipulator only takes the mouse once it moves
                    self._pending_drag = (axis, QtCore.QPointF(e.position()))
                    return
                self._begin_drag(axis, e.position())
                return
            if e.button() == QtCore.Qt.LeftButton and self._geo_on() and not self.set_dressing \
                    and getattr(self.app, "model_mode", "object") == "object" and self._geo_press(e.position(), mods):
                return
            if e.button() == QtCore.Qt.LeftButton:
                self.marquee = [e.position(), e.position()]

    _cb_slider = False           # middle-dragging the attributes selected in the Channel Box

    def mouseMoveEvent(self, e):
        if self._cb_slider:
            self.app.channelbox.slider_move(e.position().x(), e.modifiers())
            return
        if self._pz is not None:
            self._panzoom_move(e)
            return
        if self._crowd_drag is not None:
            self._crowd_move(e)
            return
        if getattr(self, "_trail_drag", None) is not None:
            self._trail_move(e)
            return
        pos = e.position()
        if self.last_mouse is None:
            self.last_mouse = pos
        d = pos - self.last_mouse
        self.last_mouse = pos
        btn = e.buttons()
        if e.modifiers() & QtCore.Qt.AltModifier and btn and getattr(self.scene_cam, "native", False):
            if not self._cam_nav:                         # Maya: looking through a camera, navigating moves it
                self._cam_nav = True
                self.app.scene.checkpoint()
            self.scene_cam._width = self.width()
            if btn & QtCore.Qt.LeftButton:
                self.scene_cam.navigate("tumble", d.x(), d.y())
            elif btn & QtCore.Qt.MiddleButton:
                self.scene_cam.navigate("track", d.x(), d.y())
            elif btn & QtCore.Qt.RightButton:
                self.scene_cam.navigate("dolly", 1 - (d.x() - d.y()) * 0.005, 0)
            self.app.pose_changed(False)
            return
        if e.modifiers() & QtCore.Qt.AltModifier and btn and self.scene_cam is not None:
            # leave the locked shot camera: continue from its point of view in the perspective camera
            self._persp_from_scene_cam()
        if e.modifiers() & QtCore.Qt.AltModifier and btn:
            if btn & QtCore.Qt.LeftButton:
                if getattr(self.cam, "ortho", False):     # Maya: orthographic views do not tumble
                    self.redraw()
                    return
                self.cam.yaw -= d.x() * 0.008
                self.cam.pitch = max(-1.55, min(1.55, self.cam.pitch - d.y() * 0.008))   # Maya: drag up tumbles the world up
            elif btn & QtCore.Qt.MiddleButton:
                v = self.cam.view()
                right = v[:3, 0]; up = v[:3, 1]
                k = self.cam.dist * 0.0018
                self.cam.target += (-right * d.x() + up * d.y()) * k
            elif btn & QtCore.Qt.RightButton:
                self._dolly(1 - (d.x() - d.y()) * 0.005)
            self.redraw()
            return
        if self._kscrub is not None and self._kscrub["x"] is not None and btn:
            s = self.app.scene
            f = int(round(self._kscrub["f0"] + (pos.x() - self._kscrub["x"]) / 8.0))
            self._kscrub["moved"] = True
            self.app.goto(max(s.start, min(s.end, f)))
            return
        if self.tool == "pencil":
            from . import grease
            grease.move(self, e)
            return
        if self.tool == "skinpaint" and not (e.modifiers() & QtCore.Qt.AltModifier):
            from . import skinpaint
            if skinpaint.move(self, e):
                return
        if self.tool == "sculpt":
            self.brush_pos = pos
            if self.stroke is not None and (btn & QtCore.Qt.LeftButton):
                self._sculpt_apply(pos)
            else:
                self.update()
            return
        if getattr(self, "_geo_pending", None) is not None:
            if (pos - self._geo_pending[1]).manhattanLength() < 4:
                return
            self._geo_begin()
        pend = getattr(self, "_pending_drag", None)
        if pend is not None:
            if (pos - pend[1]).manhattanLength() < 4:
                return
            self._pending_drag = None
            self._begin_drag(pend[0], pend[1])
        if self.drag:
            self._update_drag(pos)
            return
        if self.marquee:
            self.marquee[1] = pos
            self.redraw()
            return
        if not btn:
            ax = self._pick_axis(pos)
            if ax != self.hover_axis:
                self.hover_axis = ax
                self.redraw()
            if self._geo_on() and not getattr(self.app, "playing", False):
                self._geo_hover(pos if ax is None else QtCore.QPointF(-1, -1))
            elif self.hover_pid:
                self.hover_pid = 0
                self.redraw()

    _cam_nav = False             # navigating a camera made here (it moves)
    _cam_wheel = 0.0

    def mouseReleaseEvent(self, e):
        if self._cb_slider:
            if e.button() == QtCore.Qt.MiddleButton:
                self._cb_slider = False
                self.unsetCursor()
                self.app.channelbox.slider_end()
            return
        if self._cam_nav:
            self._cam_nav = False
            self.app.pose_changed(True)
            self.app._cam_changed()
            return
        self._geo_pending = None
        if self._pz is not None:
            self._pz = None
            return
        if self._crowd_drag is not None:
            self._crowd_release(e)
            return
        if getattr(self, "_trail_drag", None) is not None:
            self._trail_release(e)
            return
        if self.tool == "pencil":
            from . import grease
            grease.release(self, e)
            return
        if self.tool == "skinpaint":
            from . import skinpaint
            if skinpaint.state(self.app).stroke is not None:
                skinpaint.release(self, e)
                return
        if self.stroke is not None:
            self._sculpt_end()
            self.poseEdited.emit(True)
            self.update()
            return
        pend = getattr(self, "_pending_drag", None)
        if pend is not None:                          # clicked on the manipulator without dragging: select
            self._pending_drag = None
            self.marquee = [pend[1], pend[1]]
        if self.drag:
            self._end_drag()
            return
        if self.marquee and getattr(self.app, "rig_vtx", False):        # F9 on a character's mesh
            from . import rigverts
            a, b = self.marquee
            self.marquee = None
            rigverts.select(self, a, b, e.modifiers())
            self.update()
            return
        if self.marquee and getattr(self.app, "model_comp", None) and getattr(self.app, "model_mode", "object") != "object":
            a, b = self.marquee
            self.marquee = None
            self._select_components(a, b, e.modifiers())
            self.update()
            return
        if self.marquee:
            a, b = self.marquee
            self.marquee = None
            mods = e.modifiers()
            mask = self.sel_mask
            if (b - a).manhattanLength() < 4 and mask["geometry"] and not self.set_dressing:
                hit = self.pick_curve(a) if (mask["curves"] or mask["joints"]) else None
                if hit is None and mask["joints"]:
                    hit = self.pick_joint(a)
                if hit is not None:
                    self.set_sel = None
                    self.app.geo_clicked = self.pick_geometry(a) if self.snaps and self.show_mesh else None
                    self.app.select([hit], mods)
                    self.update()
                    return
                geo = self.pick_geometry(a)
                env = self.picked_set
                if env is not None and mods:              # Shift / Ctrl on the environment: the selection stays
                    return
                self.set_sel = None
                self.app.geo_clicked = geo
                self.app.select_geometry([geo] if geo else [], mods)
                if env is not None:
                    self.app.select_set(*env)
                self.update()
                return
            if (b - a).manhattanLength() < 4:
                hit = None if self.set_dressing else (self.pick_curve(a) if (mask["curves"] or mask["joints"]) else None)
                if hit is None and not self.set_dressing and mask["joints"]:
                    hit = self.pick_joint(a)
                if hit is None and getattr(self.app.scene, "models", None):
                    mh = self.model_tools.ray_hit(a.x(), a.y())
                    if mh is not None:                    # a polygon model: select its transform
                        mr = self.app.scene.model_rig()
                        hit = (self.app.scene.rigs.index(mr), mh[0])
                if hit is None:
                    hit, pid = self.pick_mesh(a)
                    if hit and hit[0] != "set" and not mask["curves"]:
                        hit = None                        # clicking a body picks its control: a curve pick
                if hit and hit[0] == "set":
                    if not mods:                          # Shift / Ctrl on the environment: the selection stays
                        self.app.select_set(hit[1], hit[2])
                else:
                    self.set_sel = None
                    # a body picks its control: remember the mesh, its materials are what the editors show
                    self.app.geo_clicked = self.pick_geometry(a) if hit and self.snaps and self.show_mesh else None
                    self.app.select([hit] if hit else [], mods)
            else:
                rect = QtCore.QRectF(a, b).normalized()
                hits = []
                for ri, n in self.pick_targets:
                    if not self.mask_allows(n) or self.app._attrs_only(ri, n.name):
                        continue
                    m = self.snaps[ri]["ctrl"].get(n.name)
                    if m is None or not self.app.scene.rigs[ri].visible or not self.control_visible(ri, n.name):
                        continue
                    sp, ok = self.project(m[3:4, :3])
                    if ok[0] and rect.contains(QtCore.QPointF(sp[0, 0], sp[0, 1])):
                        hits.append((ri, n.name))
                mr = self.app.scene.model_rig() if getattr(self.app.scene, "models", None) else None
                if mr is not None:                          # models whose centre is in the box
                    mri = self.app.scene.rigs.index(mr)
                    for m in self.app.scene.models:
                        W = self.model_tools.world(m["name"])
                        c3 = (np.c_[np.asarray(m["mesh"]["points"], float), np.ones(len(m["mesh"]["points"]))] @ W)[:, :3].mean(0)
                        sp, ok = self.project(c3[None])
                        if ok[0] and rect.contains(QtCore.QPointF(sp[0, 0], sp[0, 1])):
                            hits.append((mri, m["name"]))
                if self.select_visible:
                    # Rumba "select visible": also catch controls whose curve (not pivot) is in the box
                    allc = [(ri, n.name) for ri, n in self.pick_targets if self.mask_allows(n)]
                    hits = self._visible_controls(allc, rect)
                self.app.select(hits, mods)
            self.update()

    # ------------------------------------------------------------------ sculpt layer
    # A stroke never re-evaluates the rig per dab: the pose is fixed while painting, so the surface without the
    # sculpt layer and its local frames are taken once per touched mesh, every dab only touches the vertices under
    # the brush, and the viewport shows the stroke's meshes directly. The rig's frame cache is refreshed at the end.
    def _sculpt_begin(self, pos, invert):
        if not self.app.scene.rigs:
            return
        self._sculpt_end()
        scene = self.app.scene
        scene.checkpoint()
        models = self._sculpt_models()
        if models:                                         # a selected polygon model: its own points are sculpted
            self.stroke = {"last": pos, "invert": invert, "models": models}
            self._sculpt_model_apply(pos)
            return
        self.stroke = {"last": pos, "invert": invert, "depth": self.mesh_depth(), "f": int(round(scene.frame)),
                       "rigs": {}, "meshes": {}, "bbox": {}, "show": {}, "changed": set()}
        self._sculpt_apply(pos)

    def _sculpt_end(self):
        st = self.stroke
        self.stroke = None
        if st and st.get("changed"):
            # sculpt keys interpolate: every frame of the touched rigs can change
            self.app.scene.invalidate(rigs=sorted(st["changed"]))

    def _sculpt_models(self):
        """Selected polygon models ready for the brush (a character's sculpt duplicate, any polygon object)."""
        from ..core.sculpt import MeshTopo
        out = []
        s = self.app.scene
        for ri, name in self.app.selection:
            m = s.model(name) if s.rigs[ri] is s.model_rig() else None
            if m is None or m.get("nurbs") or not m["mesh"]["faces"]:
                continue
            T = np.array([[f[0], f[k], f[k + 1]] for f in m["mesh"]["faces"] for k in range(1, len(f) - 1)], np.int64)
            P = np.array(m["mesh"]["points"], float).reshape(-1, 3)
            M = self.model_tools.world(name)
            out.append({"m": m, "topo": MeshTopo(T, len(P)), "M": M, "Mi": np.linalg.inv(M),
                        "P": (np.c_[P, np.ones(len(P))] @ M)[:, :3]})
        return out

    def _sculpt_model_apply(self, pos):
        """The sculpt brush on polygon models: Maya's sculpt tools on a mesh (world space, the points facing us)."""
        st = self.stroke
        VP = self.view_proj(); iVP = np.linalg.inv(VP)
        W, H = max(1, self.width()), max(1, self.height())
        R, typ = float(self.brush["radius"]), self.brush["type"]
        s = float(self.brush["strength"]) * (-1.0 if st["invert"] else 1.0)
        tan_half = 1.0 / max(abs(float(self.cam.proj(W / H)[1, 1])), 1e-6)
        eye = np.asarray(self.cam.eye(), float)
        dx, dy = pos.x() - st["last"].x(), pos.y() - st["last"].y()
        st["last"] = pos
        if typ == "erase":
            self.app.status.showMessage("Erase works on the sculpt layer of a character, not on a model: use Smooth", 4000)
            return
        touched = False
        for e in st["models"]:
            P = e["P"]
            hom = P @ VP[:3] + VP[3]
            w_ = np.where(hom[:, 3] > 1e-6, hom[:, 3], np.inf)
            ndc = hom[:, :3] / w_[:, None]
            d2 = ((ndc[:, 0] * 0.5 + 0.5) * W - pos.x()) ** 2 + ((0.5 - ndc[:, 1] * 0.5) * H - pos.y()) ** 2
            idx = np.nonzero((hom[:, 3] > 1e-6) & (d2 < R * R))[0]
            if not len(idx):
                continue
            N = e["topo"].normals(P)
            idx = idx[(N[idx] * (eye - P[idx])).sum(1) > 0]
            if not len(idx):
                continue
            w = (1.0 - d2[idx] / (R * R)) ** 2
            amount = 2.0 * float(np.linalg.norm(P[idx] - eye, axis=1).mean()) * tan_half / H * R * 0.08
            if typ == "push":
                avg = (N[idx] * w[:, None]).sum(0)
                dW = np.outer(w, avg / max(np.linalg.norm(avg), 1e-12)) * s * amount
            elif typ == "inflate":
                dW = N[idx] * (w * s * amount)[:, None]
            elif typ == "smooth":
                dW = (e["topo"].ring_mean(P, idx) - P[idx]) * np.clip(abs(s) * w * 1.5, 0, 1)[:, None]
            else:                                          # grab
                a = np.c_[ndc[idx], np.ones(len(idx))]
                b = a + np.array([dx / W * 2.0, -dy / H * 2.0, 0.0, 0.0])
                a = a @ iVP; b = b @ iVP
                dW = (b[:, :3] / b[:, 3:4] - a[:, :3] / a[:, 3:4]) * w[:, None]
            P[idx] += dW
            local = (np.c_[P[idx], np.ones(len(idx))] @ e["Mi"])[:, :3].tolist()
            pts = e["m"]["mesh"]["points"]
            for i, p in zip(idx.tolist(), local):
                pts[i] = p
            e["m"]["rev"] = e["m"].get("rev", 0) + 1
            e["m"].pop("params", None)
            touched = True
        if touched:
            self.poseEdited.emit(False)
        self.update()

    def _stroke_mesh(self, ri, mi, P_shown):
        """Stroke data of one mesh: surface without the sculpt layer, its frames / normals, the shown points."""
        st = self.stroke
        e = st["meshes"].get((ri, mi))
        if e is None:
            scene = self.app.scene
            inst = scene.rigs[ri]
            raw = st["rigs"].get(ri)
            if raw is None:                                # one evaluation per rig per stroke
                inst.apply(st["f"], scene.pending_for(ri), True)
                raw = st["rigs"][ri] = [np.array(m, float) for m in inst.rig.snapshot()["mesh"]]
            topo = inst.topo(mi)
            P0 = raw[mi]
            e = st["meshes"][(ri, mi)] = {"P0": P0, "F0": topo.frames(P0), "topo": topo,
                                          "cur": np.array(P_shown, float), "N": None}
        return e

    def _sculpt_apply(self, pos):
        from ..core.sculpt import interp
        scene = self.app.scene
        st = self.stroke
        if st is None:
            return
        if st.get("models"):
            return self._sculpt_model_apply(pos)
        f = st["f"]
        snaps = scene.snapshot(f)          # cached frame (the stroke's own meshes replace the touched ones)
        VP = self.view_proj()
        iVP = np.linalg.inv(VP)
        W, H = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF()
        depth = st["depth"]
        R = float(self.brush["radius"])
        typ = self.brush["type"]
        s = float(self.brush["strength"]) * (-1.0 if st["invert"] else 1.0)
        tan_half = 1.0 / max(abs(float(self.cam.proj(W / H)[1, 1])), 1e-6)
        eye = np.asarray(self.cam.eye(), float)
        dmouse = np.array([pos.x() - st["last"].x(), pos.y() - st["last"].y()])
        st["last"] = pos
        px, py = pos.x(), pos.y()
        touched = False
        for ri, inst in enumerate(scene.rigs):
            f = int(round(inst.wt(st["f"])))          # sculpt keys live in the character's time (time warp)
            if not inst.visible or ri >= len(snaps) or snaps[ri] is None:
                continue
            wgt = float(inst.sculpt_weight) if inst.sculpt_on else 0.0
            for mi, m in enumerate(inst.rig.meshes):
                e = st["meshes"].get((ri, mi))
                if e is not None:
                    P = e["cur"]
                else:
                    P = np.asarray(snaps[ri]["mesh"][mi])
                    if P.ndim != 2 or len(P) != m["n"]:
                        continue
                    g = next((x for x in self.mesh_gpu if not x.get("static") and x.get("ri") == ri and x.get("mi") == mi), None)
                    if g is not None and not self._rig_mesh_visible(g):
                        continue
                    # quick reject: the mesh's screen box against the brush circle
                    bb = st["bbox"].get((ri, mi))
                    if bb is None:
                        lo, hi = P.min(0), P.max(0)
                        pad = float((hi - lo).max()) * 0.1
                        bb = st["bbox"][(ri, mi)] = np.array([[x, y, z, 1.0] for x in (lo[0] - pad, hi[0] + pad)
                                                              for y in (lo[1] - pad, hi[1] + pad)
                                                              for z in (lo[2] - pad, hi[2] + pad)])
                    hb = bb @ VP
                    if (hb[:, 3] > 1e-6).all():
                        bx = ((hb[:, 0] / hb[:, 3]) * 0.5 + 0.5) * W
                        by = (1 - ((hb[:, 1] / hb[:, 3]) * 0.5 + 0.5)) * H
                        if bx.max() < px - R or bx.min() > px + R or by.max() < py - R or by.min() > py + R:
                            continue
                hom = P @ VP[:3] + VP[3]
                front = hom[:, 3] > 1e-6
                ndc = np.zeros((len(P), 3))
                ndc[front] = hom[front, :3] / hom[front, 3:4]
                sx = (ndc[:, 0] * 0.5 + 0.5) * W
                sy = (1 - (ndc[:, 1] * 0.5 + 0.5)) * H
                d2 = (sx - px) ** 2 + (sy - py) ** 2
                sel = front & (d2 < R * R)
                if not sel.any():
                    continue
                if depth is not None:
                    ix = np.clip((sx[sel] * dpr).astype(int), 0, depth.shape[1] - 1)
                    iy = np.clip((sy[sel] * dpr).astype(int), 0, depth.shape[0] - 1)
                    z = ndc[sel, 2] * 0.5 + 0.5
                    vis = z <= depth[iy, ix] + 2e-3
                    idx = np.nonzero(sel)[0][vis]
                else:
                    idx = np.nonzero(sel)[0]
                if len(idx) == 0:
                    continue
                e = self._stroke_mesh(ri, mi, P)
                P = e["cur"]
                w = (1.0 - d2[idx] / (R * R)) ** 2
                world_px = 2.0 * float(np.linalg.norm(P[idx] - eye, axis=1).mean()) * tan_half / H
                keys = inst.sculpt.setdefault(mi, {})
                if f not in keys:
                    cur = interp(keys, f)
                    keys[f] = cur.copy() if cur is not None else np.zeros((m["n"], 3))
                F0 = e["F0"][idx]
                if typ == "erase":
                    keys[f][idx] *= (1.0 - np.clip(abs(s) * w, 0, 1))[:, None]
                else:
                    if e["N"] is None:
                        e["N"] = e["topo"].normals(P)
                    Nn = e["N"][idx]
                    if typ == "push":
                        avg = (Nn * w[:, None]).sum(0)
                        avg /= max(np.linalg.norm(avg), 1e-12)
                        dW = np.outer(w, avg) * s * world_px * R * 0.08
                    elif typ == "inflate":
                        dW = Nn * (w * s * world_px * R * 0.08)[:, None]
                    elif typ == "smooth":
                        dW = (e["topo"].ring_mean(P, idx) - P[idx]) * np.clip(abs(s) * w * 1.5, 0, 1)[:, None]
                    elif typ == "grab":
                        a = np.c_[ndc[idx, 0], ndc[idx, 1], ndc[idx, 2], np.ones(len(idx))]
                        b = a.copy()
                        b[:, 0] += dmouse[0] / W * 2.0
                        b[:, 1] -= dmouse[1] / H * 2.0
                        wa = a @ iVP
                        wb = b @ iVP
                        wa = wa[:, :3] / wa[:, 3:4]
                        wb = wb[:, :3] / wb[:, 3:4]
                        dW = (wb - wa) * w[:, None]
                    else:
                        continue
                    keys[f][idx] += np.einsum("vj,vkj->vk", dW, F0)
                # shown surface: raw + weighted sculpt, rewritten only where the brush was
                P[idx] = e["P0"][idx] + np.einsum("vk,vkj->vj", keys[f][idx], F0) * wgt
                e["N"] = e["topo"].normals(P)
                st["show"][(ri, mi)] = (P.astype(np.float32), e["N"].astype(np.float32))
                st["changed"].add(ri)
                touched = True
        if touched:
            self.poseEdited.emit(False)
        self.update()

    def _stroke_snaps(self, snaps):
        """The frame's snapshots with the meshes of the stroke in progress."""
        st = self.stroke
        if not st or not st.get("show") or int(round(self.app.scene.frame)) != st["f"]:
            return snaps
        out = list(snaps)
        done = {}
        for (ri, mi), (P, N) in st["show"].items():
            if ri >= len(out) or out[ri] is None:
                continue
            sn = done.get(ri)
            if sn is None:
                sn = done[ri] = dict(out[ri])
                sn.pop("_gpu", None)
                sn["mesh"] = list(sn["mesh"])
                sn["nrm"] = list(sn.get("nrm") or [])
                out[ri] = sn
            sn["mesh"][mi] = P
            if mi < len(sn["nrm"]):
                sn["nrm"][mi] = N
        return out

    # ------------------------------------------------------------------ component selection (F9 / F10 / F11)
    def _component_mode(self):
        return bool(getattr(self.app, "model_comp", None)) and getattr(self.app, "model_mode", "object") != "object"

    def _select_components(self, a, b, mods):
        app = self.app
        comp = app.model_comp
        kind = app.model_mode
        if (b - a).manhattanLength() < 4:
            hit = self.model_tools.pick_component(a.x(), a.y(), comp["name"], kind)
            got = set() if hit is None else {hit}
        else:
            got = self.model_tools.components_in_rect(QtCore.QRectF(a, b).normalized(), comp["name"], kind)
        items = set(comp.get("items", set()))
        if mods & QtCore.Qt.ShiftModifier:
            items ^= got                                 # Maya: Shift toggles
        elif mods & QtCore.Qt.ControlModifier:
            items -= got
        else:
            items = got
        comp["items"] = items
        app.status.showMessage("%d %s%s selected" % (len(items), kind, "" if len(items) == 1 else "s"), 2000)

    # ------------------------------------------------------------------ crowd edit (Crowd panel: Edit agents)
    def _ground_hit(self, x, y, height):
        """Point under the cursor on the horizontal plane y = height."""
        W, H = max(1, self.width()), max(1, self.height())
        iVP = np.linalg.inv(self.view_proj())
        nx, ny = x / W * 2 - 1, 1 - y / H * 2
        a = np.array([nx, ny, -1.0, 1.0]) @ iVP; b = np.array([nx, ny, 1.0, 1.0]) @ iVP
        a = a[:3] / a[3]; b = b[:3] / b[3]
        d = b - a
        if abs(d[1]) < 1e-9:
            return None
        t = (height - a[1]) / d[1]
        return a + d * t if t > 0 else None

    def _crowd_press(self, e):
        app = self.app
        p = e.position()
        hit = self.crowd.pick(p.x(), p.y())
        sel = list(getattr(app, "crowd_sel", []))
        if e.modifiers() & QtCore.Qt.ShiftModifier:
            if hit is not None:
                sel = [x for x in sel if x != hit] if hit in sel else sel + [hit]
        elif hit is not None and hit not in sel:
            sel = [hit]
        elif hit is None:
            sel = []
            self._crowd_drag = {"box": (p, p)}
            app.crowd_sel = sel
            self.update()
            return
        app.crowd_sel = sel
        if hit is not None:
            from ..core import crowd as cr
            c = cr.data(app.scene)
            ag = {a["id"]: a for a in c["agents"]}
            M0 = {i: np.asarray(ag[i]["M"], float).reshape(4, 4) for i in sel if i in ag}
            y0 = M0[hit][3, 1]
            app.scene.checkpoint()
            self._crowd_drag = {"ids": sel, "M0": M0, "start": self._ground_hit(p.x(), p.y(), y0), "y0": y0,
                                "rotate": bool(e.modifiers() & QtCore.Qt.ControlModifier), "x0": p.x()}
        if hasattr(app, "crowd_panel"):
            app.crowd_panel.refresh_selection()
        self.update()

    def _crowd_move(self, e):
        d = self._crowd_drag
        p = e.position()
        if "box" in d:
            d["box"] = (d["box"][0], p)
            self.update()
            return
        from ..core import crowd as cr
        c = cr.data(self.app.scene)
        ag = {a["id"]: a for a in c["agents"]}
        if d["rotate"]:                              # Ctrl + drag: turn the agents around their own position
            ang = (p.x() - d["x0"]) * 0.01
            R = mu.compose((0, 0, 0), (0, ang, 0), (1, 1, 1), 0)
            for i, M in d["M0"].items():
                M2 = M.copy(); t = M[3, :3].copy()
                M2[3, :3] = 0; M2 = M2 @ R; M2[3, :3] = t
                ag[i]["M"] = M2.reshape(-1).tolist()
        else:
            q = self._ground_hit(p.x(), p.y(), d["y0"])
            if q is None or d["start"] is None:
                return
            dv = q - d["start"]
            for i, M in d["M0"].items():
                M2 = M.copy(); M2[3, :3] += dv
                ag[i]["M"] = M2.reshape(-1).tolist()
        self.update()

    def _crowd_release(self, e):
        d = self._crowd_drag
        self._crowd_drag = None
        if "box" in d:
            a, b = d["box"]
            r = QtCore.QRectF(a, b).normalized()
            if r.width() > 3 and r.height() > 3:
                self.app.crowd_sel = self.crowd.pick_rect(r)
                if hasattr(self.app, "crowd_panel"):
                    self.app.crowd_panel.refresh_selection()
        self.update()

    def tabletEvent(self, e):
        """Pen tablets (Wacom, Windows Ink, Linux evdev through Qt): the pencil gets real pressure; other tools
        take the synthesized mouse events Qt sends when the tablet event is not accepted."""
        if self.tool != "pencil":
            e.ignore()
            return
        from . import grease
        self._gp_tablet = True
        t = e.type()
        if t == QtCore.QEvent.TabletPress:
            ok = grease.press(self, e)
        elif t == QtCore.QEvent.TabletMove:
            ok = grease.move(self, e)
        elif t == QtCore.QEvent.TabletRelease:
            ok = grease.release(self, e)
            self._gp_tablet = False
        else:
            ok = False
        if ok:
            e.accept()
        else:
            e.ignore()

    def _persp_from_scene_cam(self):
        sc = self.scene_cam
        eye = sc.eye()
        fwd = -sc.view()[:3, 2]          # camera looks down -Z
        fwd = -np.linalg.inv(sc.view())[2, :3]
        d = max(np.linalg.norm(eye - (self.persp.target if self.persp.target is not None else eye)), 100.0)
        self.persp.target = eye + fwd * d
        self.persp.dist = d
        self.persp.yaw = math.atan2(-fwd[0], -fwd[2])
        self.persp.pitch = -math.asin(max(-1.0, min(1.0, -fwd[1])))
        self.scene_cam = None
        if hasattr(self.app, "_cam_changed"):
            self.app._cam_changed()

    def wheelEvent(self, e):
        if self._bslash:                     # \ + wheel: 2D zoom
            ov = self.cam.overrides(); ov["panZoomEnabled"] = 1
            ov["zoom"] = max(0.01, self.cam.params()["zoom"] * (0.9 if e.angleDelta().y() > 0 else 1.1))
            self.update()
            return
        if getattr(self.scene_cam, "native", False):
            now = time.perf_counter()
            if now - self._cam_wheel > 1.0:               # a run of wheel notches is one undo step
                self.app.scene.checkpoint()
            self._cam_wheel = now
            self.scene_cam.navigate("dolly", 0.9 if e.angleDelta().y() > 0 else 1.1, 0)
            self.app.pose_changed(True)
            return
        if self.scene_cam is not None:
            self._persp_from_scene_cam()
        self._dolly(0.9 if e.angleDelta().y() > 0 else 1.1)
        self.redraw()

    # closest the orbit distance gets; past it the camera keeps moving forward with the centre of interest,
    # so there is never a wall when getting close to something (wheel or Alt+right drag)
    MIN_DOLLY = 0.02

    def _dolly(self, factor):
        new = self.cam.dist * factor
        if factor < 1.0 and new < self.MIN_DOLLY * 10:
            # near the centre of interest: step forward by what the dolly would have moved
            step = max(self.cam.dist - new, self.MIN_DOLLY)
            fwd = self.cam.target - self.cam.eye()
            n = float(np.linalg.norm(fwd)) or 1.0
            self.cam.target = self.cam.target + fwd / n * step
            new = max(new, self.MIN_DOLLY * 10)
        self.cam.dist = max(self.MIN_DOLLY, new)

    def _selection_points(self):
        """World points that outline what is selected: control curve shapes, set objects, mesh components."""
        comp = getattr(self.app, "model_comp", None)
        if comp and getattr(self.app, "model_mode", "object") != "object":
            vs = self.model_tools.comp_vertices()
            m = self.app.scene.model(comp["name"])
            if vs and m is not None:
                M = self.model_tools.world(comp["name"], self.snaps)
                return (np.c_[np.asarray(m["mesh"]["points"], float)[vs], np.ones(len(vs))] @ M)[:, :3]
        if self.set_sel is not None and not self.app.selection:
            pts = []
            for g in self._set_meshes(*self.set_sel):
                B = np.asarray(g["bbox"], float).reshape(-1, 3)
                pts.append((np.c_[B, np.ones(len(B))] @ self.set_matrix(g))[:, :3])
            if pts:
                return np.concatenate(pts)
        if not self.snaps or not self.app.selection:
            return None
        pts = []
        rigs = self.app.scene.rigs
        for ri, name in self.app.selection:
            if ri >= len(self.snaps):
                continue
            m = self.snaps[ri]["ctrl"].get(name)
            if m is None:
                continue
            pts.append(m[3:4, :3])
            node = getattr(rigs[ri].rig, "nodes", {}).get(name) if ri < len(rigs) else None
            for shp in getattr(node, "shapes", None) or []:
                sp = np.asarray(shp.get("points") or [], float)
                if sp.ndim == 2 and len(sp):
                    pts.append((np.c_[sp, np.ones(len(sp))] @ m)[:, :3])
        return np.vstack(pts) if pts else None

    def _frame_cam(self, c, dist):
        """F looking through a camera made here: the camera moves back or forward, without turning."""
        self.app.scene.checkpoint()
        self.scene_cam.frame(np.asarray(c, float), max(self.MIN_DOLLY, float(dist)))
        self.app.pose_changed(True)

    def frame_selection(self):
        """F (Maya): frame exactly what is selected, keeping the view direction; nothing selected frames all."""
        if not self.snaps and self.app.scene.rigs:
            self.snaps = self.app.scene.snapshot(self.app.scene.frame)
        pts = self._selection_points()
        if pts is None or not len(pts):
            if not (self.mesh_gpu or self.snaps or getattr(self.app.scene, "models", None)):
                return
            c, r, _ = self._scene_bounds(self.snaps or [])
            if getattr(self.scene_cam, "native", False):
                self._frame_cam(c, r * 1.15 / math.tan(math.radians(self.cam.fov / 2)))
                return
            if self.scene_cam is not None:
                self._persp_from_scene_cam()
            self.cam.target = np.array(c, float)
            self.cam.dist = max(self.MIN_DOLLY, r * 1.15 / math.tan(math.radians(self.cam.fov / 2)))
            self.redraw()
            return
        if self.scene_cam is not None and not getattr(self.scene_cam, "native", False):       # the locked shot camera does not move: continue in persp
            self._persp_from_scene_cam()
        lo, hi = pts.min(0), pts.max(0)
        c = (lo + hi) * 0.5
        r = max(float(np.linalg.norm(hi - lo)) * 0.5, 0.05)
        # bounding sphere fully in view (the narrower of the two fields of view), a little margin like Maya
        fov = math.radians(self.cam.fov)
        aspect = getattr(self.cam, "_aspect", 16 / 9.0) or 1.0
        half = min(fov, 2 * math.atan(math.tan(fov / 2) * aspect)) / 2 if aspect < 1 else fov / 2
        if getattr(self.scene_cam, "native", False):
            self._frame_cam(c, r * 1.1 / math.sin(half))
            return
        self.cam.target = c
        self.cam.dist = max(self.MIN_DOLLY, r * 1.1 / math.sin(half))
        self.redraw()

    # ------------------------------------------------------------------ manipulation
    def _begin_drag(self, axis, pos):
        comp = getattr(self.app, "model_comp", None)
        if comp and getattr(self.app, "model_mode", "object") != "object":
            gf = self.gizmo_frame()
            m = self.app.scene.model(comp["name"])
            self.app.scene.checkpoint()
            self.drag = {"axis": axis, "start": np.array([pos.x(), pos.y()]), "gf": gf, "comps": comp["name"],
                         "verts": self.model_tools.comp_vertices(), "P0": np.asarray(m["mesh"]["points"], float).copy(),
                         "M": self.model_tools.world(comp["name"])}
            if self.tool == "rotate":
                self.drag["rot"] = self._rotation_start(axis, pos, gf)
            if self.tool == "translate":
                self.drag["p0"] = self._move_point(axis, pos, gf)
            return
        if self.set_sel is not None and not self.app.selection:
            gf = self.gizmo_frame()
            si, path = self.set_sel
            st = self.app.scene.sets[si]
            self.app.scene.checkpoint()
            ov = dict(st.setdefault("overrides", {}).get(path) or {"t": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1]})
            self.drag = {"axis": axis, "start": np.array([pos.x(), pos.y()]), "gf": gf, "set": (si, path), "ov0": ov}
            if self.tool == "rotate":
                self.drag["rot"] = self._rotation_start(axis, pos, gf)
            return
        self._begin_drag_controls(axis, pos)

    def _drag_set(self, pos):
        from ..io.sets import euler_xyz
        d = self.drag
        c, axes, size = d["gf"]
        ax = axes[min(d["axis"], 2)]
        m = np.array([pos.x(), pos.y()])
        si, path = d["set"]
        ov = {k: list(v) for k, v in d["ov0"].items()}
        if self.tool == "translate":
            if "p0" not in d:
                d["p0"] = self._move_point(d["axis"], QtCore.QPointF(*d["start"]), d["gf"])
            p1 = self._move_point(d["axis"], pos, d["gf"])
            if d["p0"] is None or p1 is None:
                return
            ov["t"] = list(np.asarray(ov["t"], float) + (p1 - d["p0"]))
        else:
            D, _ang = self._rotation_delta(pos)
            R = euler_xyz(ov["r"]) @ D
            ov["r"] = [math.degrees(a) for a in mu.rot3_to_euler(R, 0)]
        self.app.scene.sets[si]["overrides"][path] = ov
        self.update()

    def _begin_drag_controls(self, axis, pos):
        # rig node state may belong to another frame (background caching): re-evaluate the selected rigs live,
        # the rest of the shot comes from the cache (a crowd shot must not stall the first drag event)
        scene = self.app.scene
        sel_ris = sorted({ri for ri, _n in self.app.selection})
        snaps = list(scene.snapshot(scene.frame))
        for ri, sn in scene._eval_rigs(scene.frame, sel_ris, True, True).items():
            snaps[ri] = sn
        self.snaps = snaps
        gf = self.gizmo_frame()
        self.app.scene.checkpoint()
        items = []
        for sri, sname in self.app.selection:
            snode = self.app.scene.rigs[sri].rig.nodes[sname]
            world = self.snaps[sri]["ctrl"].get(sname, np.identity(4))
            parent = snode.parent.out.get("worldMatrix", np.identity(4)) if snode.parent is not None else np.identity(4)
            opm = mu.as_mat(snode.values.get("offsetParentMatrix"))
            A = (opm @ parent)[:3, :3]
            chans = self.app.channel_map(sri, sname)
            vals = {k: self.app.scene.current_value(sri, cid) for k, cid in chans.items()}
            items.append({"ri": sri, "node": snode, "world": world, "A": A, "chans": chans, "vals": vals})
        self.drag = {"axis": axis, "start": np.array([pos.x(), pos.y()]), "gf": gf, "items": items}
        if self.tool == "rotate":
            self.drag["rot"] = self._rotation_start(axis, pos, gf)
            cps = getattr(self, "custom_pivots", {})
            prim = tuple(self.app.selection[-1]) if self.app.selection else None
            if prim in cps and len(items) <= 24 and not getattr(self, "pivot_mode", False):
                self.drag["cpiv_c"] = gf[0]            # rotate about the custom pivot: translate follows
                for it in items:
                    it["J"] = self._translate_jacobian(it)
                    it["rp0"] = self._rot_pivot_world(it["ri"], it["node"].name, it["world"])
        if self.tool in ("translate", "rotate", "scale") and getattr(self, "pivot_mode", False):
            self.tool_before_pivot = self.tool
            if len(items) == 1 and self._pivot_editable(items[0]):
                self.drag["pivot"] = True                # D: the manipulator moves the pivot, the object stays
                self.drag["p0"] = self._move_point(axis, pos, gf)
                self.drag["piv_name"] = items[0]["node"].name
                self.drag["piv0"] = self.app.scene.model(items[0]["node"].name).get("pivot") or [0.0, 0.0, 0.0]
                self.tool = "translate"
                return
            if items:                                 # rig controls: Maya custom pivot (the rig is not changed)
                self.drag["cpivot"] = True
                self.drag["p0"] = self._move_point(axis, pos, gf)
                self.tool = "translate"
                return
        if self.tool == "translate":
            self.drag["p0"] = self._move_point(axis, pos, gf)
            if len(items) <= 24:
                for it in items:
                    it["J"] = self._translate_jacobian(it)

    # ------------------------------------------------------------------ V snap / D pivot (Maya)
    def _rig_mesh_points(self, ri, sn):
        """Deformed world vertices of a character's meshes (engine rigs give points, others skin palettes)."""
        rig = self.app.scene.rigs[ri].rig
        out = []
        for mi, P in enumerate(sn.get("mesh", []) or []):
            P = np.asarray(P) if P is not None else None
            if P is None or not len(P):
                continue
            if P.ndim == 2 and P.shape[1] == 3:
                out.append(P[:: max(1, len(P) // 60000)])
                continue
            m = rig.meshes[mi] if mi < len(rig.meshes) else None
            if m is None or P.ndim != 3 or m.get("points") is None:
                continue
            V = np.asarray(m["points"], float)
            step = max(1, len(V) // 60000)
            V = V[::step]
            Vh = np.c_[V, np.ones(len(V))]
            if "wIdx" in m and len(P) > 1:
                idx = np.asarray(m["wIdx"]).astype(int)[::step]
                w = np.asarray(m["wVal"], float)[::step]
                W = np.zeros((len(V), 3))
                for j in range(idx.shape[1]):
                    W += w[:, j:j + 1] * np.einsum("ni,nij->nj", Vh, P[np.clip(idx[:, j], 0, len(P) - 1)])[:, :3]
                out.append(W)
            else:
                out.append((Vh @ P[0])[:, :3])
        return out

    def _snap_points_world(self):
        """World points V snaps to: mesh vertices (characters, models, sets) and control / object pivots."""
        key = (id(self.snaps), self.app.scene.frame, len(self.app.scene.models or ()))
        memo = getattr(self, "_snap_memo", None)
        if memo is not None and memo[0] == key:
            return memo[1]
        pts = []
        moving = {(it["ri"], it["node"].name) for it in (self.drag or {}).get("items", [])}
        for ri, sn in enumerate(self.snaps or []):
            if sn is None or ri >= len(self.app.scene.rigs) or not self.app.scene.rigs[ri].visible:
                continue
            for nm, M in (sn.get("ctrl") or {}).items():
                if (ri, nm) not in moving:
                    pts.append(np.asarray(M)[3, :3][None])
            if any(r == ri for r, _n in moving) and not getattr(self.app.scene.rigs[ri].rig, "is_model_rig", False):
                continue                               # the character being moved does not snap to itself
            try:
                pts += self._rig_mesh_points(ri, sn)
            except Exception:
                pass
        mt = getattr(self, "model_tools", None)
        mr = self.app.scene.model_rig()
        mri = self.app.scene.rigs.index(mr) if mr is not None else -1
        for m in self.app.scene.models or []:
            if (mri, m["name"]) in moving or mt is None:
                continue
            P = np.asarray(m["mesh"]["points"], float)
            if len(P):
                pts.append((np.c_[P, np.ones(len(P))] @ mt.world(m["name"]))[:, :3])
        for g in self.mesh_gpu or []:
            if g.get("static") and g.get("bbox") is not None and g.get("set", -1) < len(self.app.scene.sets):
                B = np.asarray(g["bbox"], float).reshape(8, -1)[:, :3]
                pts.append((np.c_[B, np.ones(8)] @ self.set_matrix(g))[:, :3])
        W = np.concatenate(pts) if pts else np.zeros((0, 3))
        self._snap_memo = (key, W)
        return W

    def _curve_points_world(self):
        """Points along the control curves and NURBS curves (C snap), densified so a snap can land mid-span."""
        segs = []
        moving = {(it["ri"], it["node"].name) for it in (self.drag or {}).get("items", [])}
        for ri, inst in enumerate(self.app.scene.rigs):
            if not inst.visible:
                continue
            for n in inst.rig.nodes.values():
                if (ri, n.name) in moving:
                    continue
                sn = self.snaps[ri] if self.snaps and ri < len(self.snaps) and self.snaps[ri] else {}
                M = (sn.get("ctrl") or {}).get(n.name)
                if M is None and hasattr(n, "out"):
                    M = n.out.get("worldMatrix")
                for shp in getattr(n, "shapes", ()) or ():
                    pts = shp.get("points") or []
                    if len(pts) < 2 or M is None:
                        continue
                    P = np.asarray(pts, float)[:, :3]
                    segs.append((np.c_[P, np.ones(len(P))] @ np.asarray(M))[:, :3])
        mt = getattr(self, "model_tools", None)
        for m in self.app.scene.models or []:
            if m.get("nurbs") and mt is not None and m["nurbs"].get("kind", "curve") == "curve":
                P = np.asarray(m["mesh"]["points"], float)
                if len(P) > 1:
                    segs.append((np.c_[P, np.ones(len(P))] @ mt.world(m["name"]))[:, :3])
        out = []
        for P in segs:
            a, b = P[:-1], P[1:]
            t = np.linspace(0, 1, 9)[:-1]
            out.append((a[:, None, :] + (b - a)[:, None, :] * t[None, :, None]).reshape(-1, 3))
            out.append(P[-1:])
        return np.concatenate(out) if out else np.zeros((0, 3))

    def _grid_snap(self, p):
        cell = float(getattr(self, "_grid_cell", None) or 1.0)
        return np.round(np.asarray(p, float) / cell) * cell

    def _snap_target(self, pos, radius=30.0):
        """Closest snap point to the cursor on screen (within radius px), in front of the camera: vertices and
        pivots (V) or curves (C)."""
        W = []
        if getattr(self, "snap_points", False):
            W.append(self._snap_points_world())
        if getattr(self, "snap_curve", False):
            W.append(self._curve_points_world())
        W = np.concatenate(W) if W else np.zeros((0, 3))
        if not len(W):
            return None
        sp, ok = self.project(W)
        d = np.hypot(sp[:, 0] - pos.x(), sp[:, 1] - pos.y())
        d = np.where(ok, d, np.inf)
        k = int(np.argmin(d))
        return W[k].copy() if d[k] <= radius else None

    def _pivot_editable(self, it):
        mr = self.app.scene.model_rig()
        return mr is not None and self.app.scene.rigs[it["ri"]] is mr and self.app.scene.model(it["node"].name) is not None

    def _drag_pivot(self, pos):
        """D: the pivot follows the manipulator (snaps with V); the object does not move (Maya keeps it in place
        with rotatePivotTranslate)."""
        d = self.drag
        c, axes, size = d["gf"]
        snap = self._snap_target(pos)
        p1 = snap if snap is not None else self._move_point(d["axis"], pos, d["gf"])
        if p1 is None or d.get("p0") is None:
            return
        target = p1 if snap is not None else c + (p1 - d["p0"])
        if snap is None and getattr(self, "snap_grid", False):
            target = self._grid_snap(target)
        name = d["piv_name"]
        W = self.model_tools.world(name)
        local = np.r_[target, 1.0] @ np.linalg.inv(W)
        self.app.scene.set_model_pivot(name, local[:3].tolist())
        self.update()

    def _drag_custom_pivot(self, pos):
        """D on a rig control: the manipulator's pivot moves (stored in the control's space, so it follows it)."""
        d = self.drag
        c, axes, size = d["gf"]
        snap = self._snap_target(pos)
        p1 = snap if snap is not None else self._move_point(d["axis"], pos, d["gf"])
        if p1 is None or d.get("p0") is None:
            return
        target = p1 if snap is not None else c + (p1 - d["p0"])
        if snap is None and getattr(self, "snap_grid", False):
            target = self._grid_snap(target)
        ri, name = self.app.selection[-1]
        M = self.snaps[ri]["ctrl"].get(name)
        if M is None:
            return
        if not hasattr(self, "custom_pivots"):
            self.custom_pivots = {}
        self.custom_pivots[(ri, name)] = (np.r_[target, 1.0] @ np.linalg.inv(np.asarray(M, float)))[:3]
        self.update()

    def _mouse_ray(self, pos):
        W, H = max(1, self.width()), max(1, self.height())
        iVP = np.linalg.inv(self.view_proj())
        nx, ny = pos.x() / W * 2 - 1, 1 - pos.y() / H * 2
        a = np.array([nx, ny, -1.0, 1.0]) @ iVP; b = np.array([nx, ny, 1.0, 1.0]) @ iVP
        a = a[:3] / a[3]; b = b[:3] / b[3]
        d = b - a
        return a, d / max(np.linalg.norm(d), 1e-12)

    def _move_point(self, axis, pos, gf):
        """World point the move handle follows: on the axis line (closest to the mouse ray), on the handle's plane
        or on the view plane (Maya: the control stays under the cursor)."""
        c, axes, size = gf
        o, r = self._mouse_ray(pos)
        if axis in (0, 1, 2):
            u = axes[axis] / max(np.linalg.norm(axes[axis]), 1e-9)
            w0 = c - o
            b = float(np.dot(u, r)); dd = float(np.dot(u, w0)); e = float(np.dot(r, w0))
            den = 1.0 - b * b
            if den < 1e-6:                                  # axis pointing at the camera
                return None
            t = (b * e - dd) / den
            return c + u * t
        if axis in (5, 6, 7):
            n = axes[axis - 5]
        else:
            n = self.cam.eye() - c
        n = n / max(np.linalg.norm(n), 1e-9)
        den = float(np.dot(n, r))
        if abs(den) < 1e-6:
            return None
        t = float(np.dot(n, c - o)) / den
        return o + r * t

    def _translate_jacobian(self, it):
        """World position change per unit of each translate channel, measured on the rig (pivots, offset
        parents, controls that also drive their parent): moving by world delta dw is solving J @ dt = dw."""
        scene = self.app.scene
        inst = scene.rigs[it["ri"]]
        node = it["node"]
        keys = [k for k in ("tx", "ty", "tz") if k in it["chans"]]
        if not keys:
            return None
        pend = {cid: v for (r_, cid), v in scene.pending.items() if r_ == it["ri"]}
        base = {it["chans"][k]: it["vals"][k] for k in keys}

        def pos(vals):
            p_ = dict(pend); p_.update(vals)
            inst.apply(scene.frame, p_, False)
            W = node.out.get("worldMatrix")
            return None if W is None else np.asarray(W, float)[3, :3]
        p0 = pos(base)
        if p0 is None:
            return None
        J = np.zeros((3, 3))
        for j, k in enumerate(("tx", "ty", "tz")):
            if k not in keys:
                continue
            v = dict(base); v[it["chans"][k]] = base[it["chans"][k]] + 1.0
            p1 = pos(v)
            if p1 is None:
                return None
            J[:, j] = p1 - p0
        pos(base)
        return J

    def _drag_comps(self, pos):
        """Move / rotate / scale the selected vertices (in the model's space, about the selection centre)."""
        d = self.drag
        c, axes, size = d["gf"]
        M = d["M"]; iM = np.linalg.inv(M)
        P0 = d["P0"]; vs = d["verts"]
        W0 = (np.c_[P0[vs], np.ones(len(vs))] @ M)[:, :3]
        if self.tool == "translate":
            p1 = self._move_point(d["axis"], pos, d["gf"])
            if p1 is None or d.get("p0") is None:
                return
            W1 = W0 + (p1 - d["p0"])
        elif self.tool == "rotate":
            D, _ang = self._rotation_delta(pos)
            W1 = (W0 - c) @ D + c
        else:
            m = np.array([pos.x(), pos.y()])
            f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
            k = np.ones(3)
            if d["axis"] in (0, 1, 2):
                k[d["axis"]] = f
            elif d["axis"] in (5, 6, 7):
                k[list(self.PLANE_OF[d["axis"]])] = f
            else:
                k[:] = f
            W1 = (W0 - c) * k + c
        P = P0.copy()
        P[vs] = (np.c_[W1, np.ones(len(vs))] @ iM)[:, :3]
        mdl = self.app.scene.model(d["comps"])
        mdl["mesh"] = dict(mdl["mesh"], points=P.tolist())          # faces / UVs unchanged
        mdl["rev"] = mdl.get("rev", 0) + 1
        self.update()

    def _update_drag(self, pos):
        if "comps" in self.drag:
            return self._drag_comps(pos)
        if "set" in self.drag:
            return self._drag_set(pos)
        d = self.drag
        c, axes, size = d["gf"]
        ax = axes[min(d["axis"], 2)]
        m = np.array([pos.x(), pos.y()])
        scene = self.app.scene
        if self.tool == "scale":
            sp, _ = self.project(np.array([c, c + ax * size]))
            sdir = sp[1] - sp[0]
            L2 = float(np.dot(sdir, sdir))
            if L2 < 1e-6:
                return
            if d["axis"] == 8:                               # centre: uniform (Maya: drag right grows)
                f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
                ks = ("sx", "sy", "sz")
            elif d["axis"] in (5, 6, 7):
                f = max(0.01, 1.0 + float(m[0] - d["start"][0]) / 120.0)
                ks = tuple(("sx", "sy", "sz")[i] for i in self.PLANE_OF[d["axis"]])
            else:
                f = max(0.01, 1.0 + float(np.dot(m - d["start"], sdir)) / L2)
                ks = (("sx", "sy", "sz")[d["axis"]],)
            for it in d["items"]:
                for k in ks:
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] * f)
            self.poseEdited.emit(False)
            self.update()
            return
        if self.tool == "translate" and d.get("pivot"):
            return self._drag_pivot(pos)
        if self.tool == "translate" and d.get("cpivot"):
            return self._drag_custom_pivot(pos)
        if self.tool == "translate":
            p1 = self._move_point(d["axis"], pos, d["gf"]) if d.get("p0") is not None else None
            snap = self._snap_target(pos)
            if snap is None and getattr(self, "snap_grid", False) and p1 is not None:
                snap = self._grid_snap(c + (p1 - d["p0"]))
            if snap is not None:                       # Maya V / C / X: the pivot lands on the point (along the handle)
                dw = snap - c
                if d["axis"] in (0, 1, 2):
                    u = ax / max(np.linalg.norm(ax), 1e-9); dw = u * float(np.dot(dw, u))
                elif d["axis"] in (5, 6, 7):
                    n_ = axes[d["axis"] - 5] / max(np.linalg.norm(axes[d["axis"] - 5]), 1e-9)
                    dw = dw - n_ * float(np.dot(dw, n_))
            elif p1 is not None:
                dw = p1 - d["p0"]
            else:                                           # fall back to the screen projection of the axis
                sp, _ = self.project(np.array([c, c + ax * size]))
                sdir = sp[1] - sp[0]
                L2 = float(np.dot(sdir, sdir))
                if L2 < 1e-6:
                    return
                dw = ax * (float(np.dot(m - d["start"], sdir)) / L2 * size)
            for it in d["items"]:
                J = it.get("J")
                if J is not None and np.linalg.matrix_rank(J, 1e-9) > 0:
                    cols = [j for j, k in enumerate(("tx", "ty", "tz")) if k in it["chans"]]
                    sol = np.linalg.lstsq(J[:, cols], dw, rcond=None)[0]
                    dl = np.zeros(3); dl[cols] = sol
                else:
                    dl = dw @ mu.inv(np.pad(it["A"], ((0, 1), (0, 1))) + np.diag([0, 0, 0, 1]))[:3, :3]
                for i, k in enumerate(("tx", "ty", "tz")):
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + dl[i])
        else:
            D, ang = self._rotation_delta(pos)
            if self.space == "gimbal" and d["axis"] < 3:
                k = ("rx", "ry", "rz")[d["axis"]]
                for it in d["items"]:
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + ang)
                self._custom_pivot_follow(D)
                self.poseEdited.emit(False)
                self.update()
                return
            for it in d["items"]:
                node = it["node"]
                ro = int(node.values.get("rotateOrder", 0) or 0)
                r0 = np.array([it["vals"].get(k, 0.0) for k in ("rx", "ry", "rz")])
                R = mu.euler_to_mat(r0, ro)[:3, :3]
                JO = mu.euler_to_mat(np.asarray(node.values.get("jointOrient", [0, 0, 0]), float))[:3, :3] if node.type == "joint" else np.identity(3)
                A = mu.normalize_rows(it["A"].copy())
                Rn = R @ JO @ A @ D @ A.T @ JO.T
                e = np.array(mu.rot3_to_euler(Rn, ro))
                e = r0 + (e - r0 + math.pi) % (2 * math.pi) - math.pi  # closest to previous
                for i, k in enumerate(("rx", "ry", "rz")):
                    if k in it["chans"]:
                        scene.set_value(it["ri"], it["chans"][k], float(e[i]))
            self._custom_pivot_follow(D)
        self.poseEdited.emit(False)
        self.update()

    def _custom_pivot_follow(self, D):
        """Rotating about a custom pivot: each control's own pivot swings around it, so its translate follows."""
        d = self.drag
        c = d.get("cpiv_c")
        if c is None:
            return
        scene = self.app.scene
        for it in d["items"]:
            J = it.get("J")
            if J is None or "rp0" not in it:
                continue
            cols = [j for j, k in enumerate(("tx", "ty", "tz")) if k in it["chans"]]
            if not cols:
                continue
            dw = (c + (it["rp0"] - c) @ D) - it["rp0"]
            sol = np.linalg.lstsq(J[:, cols], dw, rcond=None)[0]
            for j, col in enumerate(cols):
                k = ("tx", "ty", "tz")[col]
                scene.set_value(it["ri"], it["chans"][k], it["vals"][k] + sol[j])

    def _end_drag(self):
        if getattr(self, "_geo_tool", None) is not None:          # a drag on the geometry: the tool stays as it was
            self.tool, self._geo_tool = self._geo_tool, None
        if self.drag is not None and self.drag.get("cpivot"):
            self.tool = getattr(self, "tool_before_pivot", self.tool)
            self.drag = None
            self.update()
            return
        if self.drag is not None and self.drag.get("pivot"):
            self.tool = getattr(self, "tool_before_pivot", self.tool)
            self.drag = None
            self.app.pose_changed(True)
            self.update()
            return
        if self.drag is not None and "comps" in self.drag:
            self.drag = None
            self.update()
            return
        was_set = self.drag is not None and "set" in self.drag
        self.drag = None
        if was_set:
            self.update()
            return
        self.poseEdited.emit(True)
        self.update()


def _in_quad(p, q):
    """Point inside a convex screen quad (either winding)."""
    s = []
    for k in range(4):
        a, b = q[k], q[(k + 1) % 4]
        s.append((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
    return all(x >= 0 for x in s) or all(x <= 0 for x in s)


def _seg_dist(p, a, b):
    ab = b - a
    L = float(np.dot(ab, ab))
    if L < 1e-9:
        return float(np.linalg.norm(p - a))
    t = max(0.0, min(1.0, float(np.dot(p - a, ab)) / L))
    return float(np.linalg.norm(p - (a + ab * t)))
