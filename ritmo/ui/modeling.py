"""Polygon modelling in the viewport (Maya-like): models drawn with hard / soft edges, object and component
selection (F8 object, F9 vertex, F10 edge, F11 face), the move / rotate / scale manipulators on components,
and the Edit Mesh operations (extrude, inset, bevel, insert edge loop, delete, mirror, smooth preview)."""
import ctypes
import math

import numpy as np
from OpenGL import GL as gl

from ..core import polymesh as pm
from ..core import nurbsgeo as ng

VS = """
#version 330
layout(location=0) in vec3 pos;
layout(location=1) in vec3 nrm;
layout(location=2) in vec2 uv;
uniform mat4 viewProj;
uniform mat4 model;
out vec3 vN; out vec3 vP; out vec2 vUV;
void main(){
  vec4 wp = model * vec4(pos, 1.0);
  vP = wp.xyz; vN = mat3(model) * nrm; vUV = uv;
  gl_Position = viewProj * wp;
}
"""

FS = """
#version 330
in vec3 vN; in vec3 vP; in vec2 vUV;
uniform vec4 color; uniform vec3 eye; uniform int flat_;
uniform sampler2D tex; uniform int useTex;
uniform int nLights; uniform int lightType[8]; uniform vec3 lightPos[8]; uniform vec3 lightDir[8];
uniform vec3 lightCol[8]; uniform vec2 lightCone[8];
out vec4 frag;
void main(){
  if(flat_ == 1){ frag = color; return; }
  vec3 n = normalize(vN); vec3 v = normalize(eye - vP);
  if(dot(n, v) < 0.0) n = -n;
  vec3 base = color.rgb;
  if(useTex == 1) base *= texture(tex, vUV).rgb;          // Hypershade file texture through the model's UVs
  vec3 c;
  if(nLights > 0){
    vec3 acc = vec3(0.0);
    for(int i = 0; i < nLights; i++){
      if(lightType[i] == 0){ acc += lightCol[i]; continue; }
      vec3 L = lightType[i] == 1 ? -lightDir[i] : normalize(lightPos[i] - vP);
      float f = max(dot(n, L), 0.0);
      if(lightType[i] == 3) f *= smoothstep(lightCone[i].x, max(lightCone[i].y, lightCone[i].x + 1e-4), dot(-L, lightDir[i]));
      acc += lightCol[i] * f;
    }
    c = base * acc;
  } else {
    c = base * (0.18 + 0.82 * max(dot(n, v), 0.0));        // Maya default lighting: light from the camera
  }
  frag = vec4(clamp(c, 0.0, 1.0), color.a);
}
"""

SEL = (1.0, 0.55, 0.1, 1.0)        # Maya: selected components orange
WIRE = (0.0, 0.016, 0.376, 1.0)    # Maya component wireframe (dark blue)
OBJ_SEL = (0.26, 1.0, 0.64, 1.0)   # Maya: selected object wireframe green
CURVE = (0.0, 0.016, 0.376, 1.0)   # Maya: NURBS curves dark blue


class ModelTools:
    def __init__(self, vp):
        self.vp = vp
        self.prog = None
        self.gpu = {}              # model name -> {"key", "vao", "vbo", "ebo", "count", "tri_face"}
        self.geo = {}              # NURBS model name -> (key, tessellation)

    def reset_gl(self):
        self.prog = None
        self.gpu = {}

    # ------------------------------------------------------------------ data
    def scene(self):
        return self.vp.app.scene

    def mesh(self, m):
        mesh = pm.PolyMesh.from_dict(m["mesh"])
        return pm.smooth(mesh, m.get("smooth", 0)) if m.get("smooth") else mesh

    def world(self, name, snaps=None):
        s = self.scene()
        mr = s.model_rig()
        if mr is None:
            return np.identity(4)
        ri = s.rigs.index(mr)
        snaps = snaps if snaps is not None else (self.vp.snaps or s.snapshot(s.frame))
        if ri >= len(snaps) or snaps[ri] is None:
            return np.identity(4)
        W = snaps[ri]["ctrl"].get(name)
        return np.identity(4) if W is None else np.asarray(W, float)

    def nurbs_geo(self, m):
        """Tessellation of a NURBS model, cached per revision: {"P", "N", "T", "iso"} or {"curve"}."""
        key = (m.get("rev", 0), len(m["mesh"]["points"]), id(m["nurbs"]))
        c = self.geo.get(m["name"])
        if c is not None and c[0] == key:
            return c[1]
        if m["nurbs"]["type"] == "curve":
            g = {"curve": ng.curve_points(m["nurbs"], m["mesh"]["points"])}
        else:
            P, N, T, iso = ng.tessellate(m)
            g = {"P": P, "N": N, "T": T, "iso": iso}
        self.geo[m["name"]] = (key, g)
        return g

    def _entry(self, m):
        key = (m.get("rev", 0), m.get("smooth", 0), len(m["mesh"]["points"]), len(m["mesh"]["faces"]),
               getattr(self.scene(), "mat_rev", 0))
        e = self.gpu.get(m["name"])
        if e is not None and e["key"] == key:
            return e
        soft = m.get("soft") and not m.get("smooth") and not m.get("nurbs")
        if soft and e is not None and e.get("topo") is not None and e["key"][1:] == key[1:]:     # sculpting: points only
            P = np.asarray(m["mesh"]["points"], float).reshape(-1, 3)
            data = np.ascontiguousarray(np.hstack([P, e["topo"].normals(P), np.zeros((len(P), 2))]), np.float32)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, e["vbo"])
            gl.glBufferSubData(gl.GL_ARRAY_BUFFER, 0, data.nbytes, data)
            e["key"] = key
            return e
        if e is not None:
            gl.glDeleteVertexArrays(1, [e["vao"]]); gl.glDeleteBuffers(2, [e["vbo"], e["ebo"]])
        topo = None
        if soft:                                   # a character's copy: soft edges everywhere, shared vertices
            from ..core.sculpt import MeshTopo
            P = np.asarray(m["mesh"]["points"], float).reshape(-1, 3)
            tri = [(fi, f[0], f[k], f[k + 1]) for fi, f in enumerate(m["mesh"]["faces"]) for k in range(1, len(f) - 1)]
            tri = np.asarray(tri, np.int64).reshape(-1, 4)
            O, T, UV = tri[:, 0], tri[:, 1:].astype(np.uint32), None
            topo = MeshTopo(T, len(P))
            N = topo.normals(P)
        elif m.get("nurbs"):
            g = self.nurbs_geo(m)
            if "curve" in g:
                P, N, T = np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 3), np.int64)
            else:
                P, N, T = g["P"], g["N"], g["T"]
        else:
            mesh = self.mesh(m)
            P, N, T, O = mesh.triangles()
            UV = mesh.corner_uvs()
        if m.get("nurbs") or UV is None or len(UV) != len(P):
            UV = np.zeros((len(P), 2), np.float32)
        groups = None
        sc = self.scene()
        if getattr(sc, "mat_assign", None) and not m.get("nurbs") and len(T):
            from ..core import materials as mt         # Hypershade: triangles grouped by their face's material
            whole, faces = mt.assigned(sc, ["model", m["name"]])
            if whole or faces:
                # UDIM: a triangle's tile from its UV centre (each tile its own texture file)
                c = UV[T.astype(np.int64)].mean(1)
                tiles = 1001 + np.clip(np.floor(c[:, 0]), 0, 9).astype(int) + 10 * np.maximum(np.floor(c[:, 1]), 0).astype(int)
                names = ["%s\x00%04d" % (faces.get(int(f), whole) or "", t) for f, t in zip(O, tiles)]
                order = np.argsort(np.array(names, dtype=object).astype(str), kind="stable")
                T = T[order]
                names = [names[i] for i in order]
                groups = []
                a = 0
                for i in range(1, len(names) + 1):
                    if i == len(names) or names[i] != names[a]:
                        nm, tl = names[a].split("\x00")
                        groups.append((a * 3, (i - a) * 3, nm, int(tl)))
                        a = i
        data = np.ascontiguousarray(np.hstack([P, N, UV]), np.float32)
        idx = np.ascontiguousarray(T.reshape(-1), np.uint32)
        vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1); ebo = gl.glGenBuffers(1)
        gl.glBindVertexArray(vao)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
        gl.glEnableVertexAttribArray(0); gl.glVertexAttribPointer(0, 3, gl.GL_FLOAT, False, 32, ctypes.c_void_p(0))
        gl.glEnableVertexAttribArray(1); gl.glVertexAttribPointer(1, 3, gl.GL_FLOAT, False, 32, ctypes.c_void_p(12))
        gl.glEnableVertexAttribArray(2); gl.glVertexAttribPointer(2, 2, gl.GL_FLOAT, False, 32, ctypes.c_void_p(24))
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
        gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, idx.nbytes, idx, gl.GL_STATIC_DRAW)
        gl.glBindVertexArray(0)
        e = self.gpu[m["name"]] = {"key": key, "vao": vao, "vbo": vbo, "ebo": ebo, "count": int(idx.size), "groups": groups,
                                   "topo": topo}
        return e

    def _tex_dirs(self):
        import os
        p = getattr(self.scene(), "path", None)
        return (os.path.dirname(p),) if p else ()

    # ------------------------------------------------------------------ draw
    def draw(self, vp_mat):
        s = self.scene()
        if not getattr(s, "models", None):
            return
        if self.prog is None:
            from .viewport import _compile
            self.prog = _compile(VS, FS)
        p = self.prog
        gl.glUseProgram(p)
        u = lambda n: gl.glGetUniformLocation(p, n)
        gl.glUniformMatrix4fv(u("viewProj"), 1, False, np.ascontiguousarray(vp_mat, np.float32))
        gl.glUniform3f(u("eye"), *self.vp.cam.eye())
        lights = self.vp._scene_lights() if self.vp.use_all_lights else None
        gl.glUniform1i(u("nLights"), len(lights) if lights else 0)
        for i, (typ, pos, d, col, c_out, c_in, _sh) in enumerate(lights or []):
            gl.glUniform1i(u("lightType[%d]" % i), int(typ)); gl.glUniform3f(u("lightPos[%d]" % i), *pos)
            gl.glUniform3f(u("lightDir[%d]" % i), *d); gl.glUniform3f(u("lightCol[%d]" % i), *col)
            gl.glUniform2f(u("lightCone[%d]" % i), float(c_out), float(c_in))
        app = self.vp.app
        sel_models = self.selected_models()
        comp = getattr(app, "model_comp", None)
        mr = s.model_rig()
        hidden = (getattr(mr, "hidden_nodes", None) or ()) if mr is not None else ()
        mri = s.rigs.index(mr) if mr is not None and mr in s.rigs else None
        for m in s.models:
            if m["name"] in hidden or (mr is not None and not mr.visible):
                continue                                     # outliner eye / isolate select
            vcid = m["name"] + ".visibility"
            if mri is not None and vcid in mr.rig.channels and s.current_value(mri, vcid) < 0.5:
                continue                                     # Channel Box Visibility (keyable, as in Maya)
            e = self._entry(m)
            M = self.world(m["name"])
            gl.glUniformMatrix4fv(u("model"), 1, False, np.ascontiguousarray(M, np.float32))
            gl.glBindVertexArray(e["vao"])
            gl.glUniform1i(u("flat_"), 0)
            gl.glUniform1i(u("useTex"), 0)
            gl.glUniform1i(u("tex"), 0)
            c = m.get("color", [0.62, 0.62, 0.62])
            gl.glUniform4f(u("color"), c[0], c[1], c[2], 1.0)
            wire = getattr(self.vp, "wire", False)
            if wire and not m.get("nurbs") and m["name"] not in sel_models and not (
                    comp is not None and comp.get("name") == m["name"] and app.model_mode != "object"):
                gl.glBindVertexArray(0)                 # wireframe: the polygons' edges (no triangle diagonals)
                gl.glUseProgram(self.vp.line_prog)
                mesh = self.mesh(m)
                W = (np.c_[mesh.points, np.ones(len(mesh.points))] @ M)[:, :3]
                ed = e.get("edges")
                if ed is None:
                    ed = e["edges"] = np.asarray(list(mesh.edges()) or np.zeros((0, 2)), np.int64).reshape(-1, 2)
                if len(ed):
                    self.vp._draw_dyn(W[ed.reshape(-1)], gl.GL_LINES, (c[0], c[1], c[2], 1.0))
                gl.glUseProgram(p)
                continue
            if wire and not m.get("nurbs"):
                gl.glBindVertexArray(0)                 # selected: its green wire is drawn below
            elif e["count"]:
                gl.glEnable(gl.GL_POLYGON_OFFSET_FILL); gl.glPolygonOffset(1.0, 1.0)
                if e.get("groups"):                      # Hypershade materials (per object / per face)
                    from ..core import materials as mt
                    for first, cnt, mname, tile in e["groups"]:
                        mm = mt.get(s, mname) if mname else None
                        mv = mt.look(s, mm) if mm is not None else None
                        cc = mv["color"] if mv is not None else c
                        tid = 0
                        if mv is not None and mv.get("texture") and getattr(self.vp, "show_textures", True) \
                                and m["mesh"].get("fuv"):
                            tid = self.vp.textures.for_material(mv, tile, self._tex_dirs())
                        if tid:                                  # textured: the map replaces the colour
                            k = float(mv.get("weight", 1.0) or 1.0)
                            cc = [min(1.0, k)] * 3
                            gl.glActiveTexture(gl.GL_TEXTURE0); gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
                        gl.glUniform1i(u("useTex"), 1 if tid else 0)
                        gl.glUniform4f(u("color"), cc[0], cc[1], cc[2], 1.0)
                        gl.glDrawElements(gl.GL_TRIANGLES, cnt, gl.GL_UNSIGNED_INT, ctypes.c_void_p(first * 4))
                    gl.glUniform1i(u("useTex"), 0)
                    gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
                else:
                    gl.glDrawElements(gl.GL_TRIANGLES, e["count"], gl.GL_UNSIGNED_INT, None)
                gl.glDisable(gl.GL_POLYGON_OFFSET_FILL)
            gl.glBindVertexArray(0)
            editing = comp is not None and comp.get("name") == m["name"] and app.model_mode != "object"
            if m.get("nurbs"):
                gl.glUseProgram(self.vp.line_prog)
                self._draw_nurbs(m, M, m["name"] in sel_models, editing)
                gl.glUseProgram(p)
                continue
            if m["name"] in sel_models or editing:
                # the wire / points go through the viewport's line program (its own uniforms): drawn with the
                # shaded program they landed somewhere else than where clicks pick them
                gl.glUseProgram(self.vp.line_prog)
                self._draw_wire(m, M, vp_mat, editing)
                gl.glUseProgram(p)
        gl.glUseProgram(0)

    def _draw_nurbs(self, m, M, selected, editing):
        """Maya: curves dark blue (white-green when selected); surfaces show their isoparms when selected; in
        Control Vertex mode (F9) the hull and the CVs (purple, selected ones orange)."""
        g = self.nurbs_geo(m)
        vp = self.vp
        to_w = lambda X: (np.c_[X, np.ones(len(X))] @ M)[:, :3] if len(X) else X
        if "curve" in g:
            C = to_w(g["curve"])
            gl.glLineWidth(2.0 if selected else 1.5)
            vp._draw_dyn(np.repeat(C, 2, axis=0)[1:-1], gl.GL_LINES, OBJ_SEL if selected else (CURVE if not editing else WIRE))
            gl.glLineWidth(1.0)
        elif selected or editing:
            vp._draw_dyn(to_w(g["iso"]), gl.GL_LINES, WIRE if editing else OBJ_SEL)
        if not editing:
            return
        W = to_w(np.asarray(m["mesh"]["points"], float))
        hull = ng.hull_lines(m)
        if hull:
            vp._draw_dyn(np.array([W[a] for e in hull for a in e]), gl.GL_LINES, (0.75, 0.45, 0.75, 1.0))
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glPointSize(6.0)
        vp._draw_dyn(W, gl.GL_POINTS, (0.65, 0.1, 0.65, 1.0))
        items = (vp.app.model_comp or {}).get("items", set())
        if items:
            gl.glPointSize(8.0)
            vp._draw_dyn(W[[i for i in items if isinstance(i, int) and i < len(W)]], gl.GL_POINTS, SEL)
        gl.glPointSize(1.0)
        gl.glEnable(gl.GL_DEPTH_TEST)

    def _draw_wire(self, m, M, vp_mat, editing):
        """Maya: green wireframe on a selected object; in component mode the cage in dark blue, the selected
        vertices / edges / faces in orange."""
        mesh = pm.PolyMesh.from_dict(m["mesh"])
        W = np.c_[mesh.points, np.ones(len(mesh.points))] @ M
        W = W[:, :3]
        vp = self.vp
        lines = np.array([W[a] for e in mesh.edges() for a in e]) if mesh.faces else np.zeros((0, 3))
        gl.glLineWidth(1.0)
        vp._draw_dyn(lines, gl.GL_LINES, WIRE if editing else OBJ_SEL)
        if not editing:
            return
        comp = vp.app.model_comp
        items = comp.get("items", set())
        kind = vp.app.model_mode
        if kind == "face" and items:
            tris = []
            for fi in items:
                if fi < len(mesh.faces):
                    f = mesh.faces[fi]
                    for k in range(1, len(f) - 1):
                        tris += [W[f[0]], W[f[k]], W[f[k + 1]]]
            gl.glDisable(gl.GL_DEPTH_TEST)
            gl.glEnable(gl.GL_BLEND); gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
            vp._draw_dyn(np.array(tris), gl.GL_TRIANGLES, (1.0, 0.55, 0.1, 0.45))
            gl.glDisable(gl.GL_BLEND); gl.glEnable(gl.GL_DEPTH_TEST)
        if kind == "edge" and items:
            gl.glLineWidth(3.0)
            vp._draw_dyn(np.array([W[a] for e in items for a in e if max(e) < len(W)]), gl.GL_LINES, SEL)
            gl.glLineWidth(1.0)
        if kind == "vertex":
            gl.glPointSize(5.0)
            vp._draw_dyn(W, gl.GL_POINTS, (0.65, 0.1, 0.65, 1.0))
            if items:
                gl.glPointSize(7.0)
                vp._draw_dyn(W[[i for i in items if i < len(W)]], gl.GL_POINTS, SEL)
            gl.glPointSize(1.0)
        if kind == "face":
            gl.glPointSize(4.0)                           # Maya: face centre dots
            vp._draw_dyn(np.array([W[f].mean(0) for f in mesh.faces]), gl.GL_POINTS, (0.2, 0.4, 0.9, 1.0))
            gl.glPointSize(1.0)

    # ------------------------------------------------------------------ selection
    def selected_models(self):
        s = self.scene()
        mr = s.model_rig()
        if mr is None:
            return set()
        ri = s.rigs.index(mr)
        return {n for r, n in self.vp.app.selection if r == ri}

    def _world_tris(self, m):
        mesh = pm.PolyMesh.from_dict(m["mesh"])
        M = self.world(m["name"])
        W = (np.c_[mesh.points, np.ones(len(mesh.points))] @ M)[:, :3]
        tris, owner = [], []
        for fi, f in enumerate(mesh.faces):
            for k in range(1, len(f) - 1):
                tris.append((f[0], f[k], f[k + 1])); owner.append(fi)
        return mesh, W, np.asarray(tris, np.int64).reshape(-1, 3), np.asarray(owner, np.int64)

    def ray_hit(self, x, y, only=None):
        """(model name, face, distance) of the closest model surface under the cursor (Moller-Trumbore).
        NURBS curves are hit within a few pixels of their line."""
        o, r = self.vp._mouse_ray(QtPoint(x, y))
        best = None
        for m in self.scene().models:
            if only is not None and m["name"] != only:
                continue
            if m.get("nurbs"):
                g = self.nurbs_geo(m)
                M = self.world(m["name"])
                if "curve" in g:
                    C = (np.c_[g["curve"], np.ones(len(g["curve"]))] @ M)[:, :3]
                    sp, ok = self.vp.project(C)
                    from .viewport import _seg_dist
                    q = np.array([x, y])
                    d = min((_seg_dist(q, sp[i], sp[i + 1]) for i in range(len(sp) - 1) if ok[i] and ok[i + 1]),
                            default=np.inf)
                    if d < 6.0:
                        dist = float(np.linalg.norm(C.mean(0) - o))
                        if best is None or dist < best[2]:
                            best = (m["name"], -1, dist)
                    continue
                W = (np.c_[g["P"], np.ones(len(g["P"]))] @ M)[:, :3]
                T = g["T"]; O = np.full(len(T), -1)
            else:
                mesh, W, T, O = self._world_tris(m)
            if not len(T):
                continue
            a, b, c = W[T[:, 0]], W[T[:, 1]], W[T[:, 2]]
            e1, e2 = b - a, c - a
            pv = np.cross(r, e2)
            det = (e1 * pv).sum(1)
            ok = np.abs(det) > 1e-12
            inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
            tv = o - a
            u_ = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v_ = (qv * r).sum(1) * inv
            t = (qv * e2).sum(1) * inv
            hit = ok & (u_ >= 0) & (v_ >= 0) & (u_ + v_ <= 1) & (t > 0)
            if hit.any():
                k = int(np.argmin(np.where(hit, t, np.inf)))
                if best is None or t[k] < best[2]:
                    best = (m["name"], int(O[k]), float(t[k]))
        return best

    def pick_component(self, x, y, name, kind, radius=10.0):
        m = self.scene().model(name)
        if m is None:
            return None
        mesh, W, T, O = self._world_tris(m)
        q = np.array([x, y])
        if kind == "face":
            h = self.ray_hit(x, y, only=name)
            return h[1] if h else None
        sp, ok = self.vp.project(W)
        vis = ok & self._visible_points(W, T) if not getattr(self.vp, "xray", False) else ok
        if kind == "vertex":
            d = np.linalg.norm(sp - q, axis=1); d[~vis] = np.inf
            i = int(np.argmin(d))
            return i if d[i] < radius else None
        from .viewport import _seg_dist
        best, bd = None, radius
        for e in mesh.edges():
            if ok[e[0]] and ok[e[1]] and (vis[e[0]] or vis[e[1]]):
                d = _seg_dist(q, sp[e[0]], sp[e[1]])
                if d < bd:
                    best, bd = e, d
        return best

    def _visible_points(self, W, T):
        """Maya picks the components you see: a point hidden behind the model's own surface is skipped."""
        eye = np.asarray(self.vp.cam.eye(), float)
        a, b, c = W[T[:, 0]], W[T[:, 1]], W[T[:, 2]]
        e1, e2 = b - a, c - a
        span = float(np.linalg.norm(W.max(0) - W.min(0))) or 1.0
        out = np.ones(len(W), bool)
        for i, P in enumerate(W):
            r = P - eye
            L = float(np.linalg.norm(r))
            if L < 1e-9:
                continue
            r = r / L
            pv = np.cross(r, e2)
            det = (e1 * pv).sum(1)
            okd = np.abs(det) > 1e-12
            inv = np.where(okd, 1.0 / np.where(okd, det, 1.0), 0.0)
            tv = eye - a
            u_ = (tv * pv).sum(1) * inv
            qv = np.cross(tv, e1)
            v_ = (qv * r).sum(1) * inv
            t = (qv * e2).sum(1) * inv
            hit = okd & (u_ >= -1e-6) & (v_ >= -1e-6) & (u_ + v_ <= 1 + 1e-6) & (t > 0) & (t < L - span * 1e-3)
            out[i] = not hit.any()
        return out

    def components_in_rect(self, rect, name, kind):
        m = self.scene().model(name)
        mesh, W, T, O = self._world_tris(m)
        sp, ok = self.vp.project(W)
        inside = ok & (sp[:, 0] >= rect.left()) & (sp[:, 0] <= rect.right()) & (sp[:, 1] >= rect.top()) & (sp[:, 1] <= rect.bottom())
        if kind == "vertex":
            return set(np.nonzero(inside)[0].tolist())
        if kind == "edge":
            return {e for e in mesh.edges() if inside[e[0]] and inside[e[1]]}
        return {fi for fi, f in enumerate(mesh.faces) if all(inside[v] for v in f)}

    def comp_vertices(self, name=None, kind=None, items=None):
        """Point indices of the component selection (vertices / edge ends / face corners)."""
        app = self.vp.app
        comp = app.model_comp or {}
        name = name or comp.get("name"); kind = kind or app.model_mode
        items = comp.get("items", set()) if items is None else items
        m = self.scene().model(name)
        if m is None:
            return []
        if kind == "vertex":
            return sorted(items)
        if kind == "edge":
            return sorted({v for e in items for v in e})
        faces = m["mesh"]["faces"]
        return sorted({v for fi in items if fi < len(faces) for v in faces[fi]})


class QtPoint:
    """Tiny stand-in for QPointF in ray casts."""
    def __init__(self, x, y):
        self._x, self._y = float(x), float(y)

    def x(self):
        return self._x

    def y(self):
        return self._y
