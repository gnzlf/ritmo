"""GPU instancing of crowd agents: every (variant, clip) bake lives on the GPU once (all its frames in texture
buffers); an agent is one instance (placement matrix + clip frame). Agents outside the camera are culled."""
import ctypes
import math

import numpy as np
from OpenGL import GL as gl

from ..core import crowd as cr
from .textures import build_render_mesh

VS = """
#version 330
layout(location=0) in float orig;
layout(location=1) in vec2 uv;
layout(location=2) in vec4 m0;
layout(location=3) in vec4 m1;
layout(location=4) in vec4 m2;
layout(location=5) in vec4 m3;
layout(location=6) in vec2 fr;
uniform samplerBuffer posTex;
uniform samplerBuffer nrmTex;
uniform int nv;
uniform mat4 viewProj;
out vec3 vN; out vec3 vP; out vec2 vUV; flat out float vSel;
void main(){
  int i = int(fr.x) * nv + int(orig);
  vec3 p = texelFetch(posTex, i).xyz;
  vec3 n = texelFetch(nrmTex, i).xyz;
  mat4 M = mat4(m0, m1, m2, m3);
  vec4 wp = M * vec4(p, 1.0);
  vP = wp.xyz; vN = mat3(M) * n; vUV = uv; vSel = fr.y;
  gl_Position = viewProj * wp;
}
"""

FS = """
#version 330
in vec3 vN; in vec3 vP; in vec2 vUV; flat in float vSel;
uniform vec4 color; uniform vec3 eye; uniform int useTex; uniform sampler2D diffTex; uniform vec2 tileOff;
uniform int pickMode;
out vec4 frag;
void main(){
  if(pickMode==1){ frag=vec4(1.0); return; }
  vec3 n=normalize(vN); vec3 v=normalize(eye-vP);
  if(dot(n,v)<0.0) n=-n;
  vec3 base = color.rgb;
  if(useTex==1) base = texture(diffTex, vUV - tileOff).rgb;
  vec3 l1=normalize(vec3(0.4,0.8,0.5));
  float d=max(dot(n,l1),0.0)*0.7+0.3*max(dot(n,v),0.0);
  vec3 c=base*(0.3+d);
  if(vSel>0.5) c=mix(c, vec3(0.35,0.85,1.0), 0.45);
  frag=vec4(c,1.0);
}
"""


class CrowdRenderer:
    def __init__(self, vp):
        self.vp = vp
        self.prog = None
        self.pairs = {}            # bake key -> {"meshes": [gpu mesh], "inst": vbo, "radius"}
        self.stats = (0, 0)        # drawn / total agents

    def _program(self):
        if self.prog is None:
            from .viewport import _compile
            self.prog = _compile(VS, FS)
        return self.prog

    def free(self):
        for pr in self.pairs.values():
            for m in pr["meshes"]:
                gl.glDeleteVertexArrays(1, [m["vao"]])
                gl.glDeleteBuffers(4, [m["vbo"], m["ebo"], m["pbuf"], m["nbuf"]])
                gl.glDeleteTextures(2, [m["ptex"], m["ntex"]])
            gl.glDeleteBuffers(1, [pr["inst"]])
        self.pairs = {}

    def _upload(self, key, b):
        inst = gl.glGenBuffers(1)
        meshes = []
        for m in b["meshes"]:
            nv = m["n"]
            tris = m["tris"].reshape(-1, 3).astype(np.int64)
            sh = m.get("shading")
            groups = None; mats = []
            if sh is not None and len(sh["triUV"]) == len(tris):
                mats = sh["materials"]
                remap, ruv, idx, groups = build_render_mesh(tris, sh["triUV"], sh["triMat"], sh["uv"], len(mats))
                orig = np.asarray(remap, np.float32)
                uv = np.asarray(ruv, np.float32)
            else:
                orig = np.arange(nv, dtype=np.float32)
                uv = np.zeros((nv, 2), np.float32)
                idx = tris.reshape(-1).astype(np.uint32)
            stat = np.ascontiguousarray(np.c_[orig, uv], np.float32)
            idx = np.ascontiguousarray(np.asarray(idx, np.uint32).reshape(-1))
            vao = gl.glGenVertexArrays(1); vbo = gl.glGenBuffers(1); ebo = gl.glGenBuffers(1)
            gl.glBindVertexArray(vao)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
            gl.glBufferData(gl.GL_ARRAY_BUFFER, stat.nbytes, stat, gl.GL_STATIC_DRAW)
            gl.glEnableVertexAttribArray(0); gl.glVertexAttribPointer(0, 1, gl.GL_FLOAT, False, 12, ctypes.c_void_p(0))
            gl.glEnableVertexAttribArray(1); gl.glVertexAttribPointer(1, 2, gl.GL_FLOAT, False, 12, ctypes.c_void_p(4))
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, inst)
            for k in range(4):
                gl.glEnableVertexAttribArray(2 + k)
                gl.glVertexAttribPointer(2 + k, 4, gl.GL_FLOAT, False, 72, ctypes.c_void_p(16 * k))
                gl.glVertexAttribDivisor(2 + k, 1)
            gl.glEnableVertexAttribArray(6)
            gl.glVertexAttribPointer(6, 2, gl.GL_FLOAT, False, 72, ctypes.c_void_p(64))
            gl.glVertexAttribDivisor(6, 1)
            gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
            gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, idx.nbytes, idx, gl.GL_STATIC_DRAW)
            gl.glBindVertexArray(0)
            bufs = []
            for arr in (m["P"], m["N"]):
                a = np.ascontiguousarray(arr.reshape(-1), np.float32)
                buf = gl.glGenBuffers(1); tex = gl.glGenTextures(1)
                gl.glBindBuffer(gl.GL_TEXTURE_BUFFER, buf)
                gl.glBufferData(gl.GL_TEXTURE_BUFFER, a.nbytes, a, gl.GL_STATIC_DRAW)
                gl.glBindTexture(gl.GL_TEXTURE_BUFFER, tex)
                gl.glTexBuffer(gl.GL_TEXTURE_BUFFER, gl.GL_RGB32F, buf)
                bufs += [buf, tex]
            meshes.append({"vao": vao, "vbo": vbo, "ebo": ebo, "count": int(idx.size), "nv": nv,
                           "pbuf": bufs[0], "ptex": bufs[1], "nbuf": bufs[2], "ntex": bufs[3],
                           "groups": groups, "materials": mats, "color": m.get("color", [0.62, 0.64, 0.68]),
                           "base_dirs": [m.get("base_dir", "")]})
        self.pairs[key] = {"meshes": meshes, "inst": inst, "radius": b["radius"], "nf": b["nf"]}
        return self.pairs[key]

    def draw(self, vp_mat, frame, selected=(), cull=True):
        scene = self.vp.app.scene
        c = getattr(scene, "crowd", None)
        if not c or not c.get("agents") or not c.get("visible", True):
            self.stats = (0, 0)
            return
        by = {}
        for a in c["agents"]:
            if a["source"] < len(c["sources"]) and a["clip"] < len(c["clips"]):
                by.setdefault((a["source"], a["clip"]), []).append(a)
        p = self._program()
        gl.glUseProgram(p)
        u = lambda n: gl.glGetUniformLocation(p, n)
        gl.glUniformMatrix4fv(u("viewProj"), 1, False, np.ascontiguousarray(vp_mat, np.float32))
        gl.glUniform3f(u("eye"), *self.vp.cam.eye())
        gl.glUniform1i(u("posTex"), 1); gl.glUniform1i(u("nrmTex"), 2); gl.glUniform1i(u("diffTex"), 6)
        gl.glUniform1i(u("pickMode"), 0)
        drawn = total = 0
        sel = set(selected)
        for (si, ci), agents in by.items():
            src, clip = c["sources"][si], c["clips"][ci]
            key = cr.bake_key(src, clip)
            pr = self.pairs.get(key)
            if pr is None:
                b = cr._BAKES.get(key)
                if b is None:
                    continue                        # not baked yet (the Crowd panel bakes in the background)
                pr = self._upload(key, b)
            total += len(agents)
            M = np.asarray([a["M"] for a in agents], np.float32).reshape(-1, 4, 4)
            if cull:
                ctr = np.c_[M[:, 3, :3] + np.array([0, pr["radius"] * 0.5, 0], np.float32), np.ones(len(M), np.float32)] @ vp_mat
                r = pr["radius"] * np.linalg.norm(M[:, 0, :3], axis=1)
                w = ctr[:, 3]
                # sphere against the clip planes (conservative: radius scaled by the clip w)
                k = (ctr[:, 0] > -w - r * 2) & (ctr[:, 0] < w + r * 2) & (ctr[:, 1] > -w - r * 2) & \
                    (ctr[:, 1] < w + r * 2) & (w > -r)
                agents = [a for a, ok in zip(agents, k) if ok]
                M = M[k]
            if not agents:
                continue
            drawn += len(agents)
            fr = np.asarray([[cr.agent_frame(a, clip, frame), 1.0 if a["id"] in sel else 0.0] for a in agents], np.float32)
            inst = np.ascontiguousarray(np.c_[M.reshape(len(agents), 16), fr], np.float32)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, pr["inst"])
            gl.glBufferData(gl.GL_ARRAY_BUFFER, inst.nbytes, inst, gl.GL_STREAM_DRAW)
            for m in pr["meshes"]:
                gl.glUniform1i(u("nv"), m["nv"])
                gl.glActiveTexture(gl.GL_TEXTURE1); gl.glBindTexture(gl.GL_TEXTURE_BUFFER, m["ptex"])
                gl.glActiveTexture(gl.GL_TEXTURE2); gl.glBindTexture(gl.GL_TEXTURE_BUFFER, m["ntex"])
                gl.glActiveTexture(gl.GL_TEXTURE0)
                gl.glBindVertexArray(m["vao"])
                if m["groups"]:
                    for first, count, mat, tile in m["groups"]:
                        md = m["materials"][mat] if 0 <= mat < len(m["materials"]) else {}
                        col = md.get("color") or m["color"]
                        tid = self.vp.textures.for_material(md, tile, m["base_dirs"]) if self.vp.show_textures else 0
                        gl.glUniform1i(u("useTex"), 1 if tid else 0)
                        if tid:
                            gl.glActiveTexture(gl.GL_TEXTURE6); gl.glBindTexture(gl.GL_TEXTURE_2D, tid)
                            gl.glActiveTexture(gl.GL_TEXTURE0)
                            gl.glUniform2f(u("tileOff"), float((tile - 1001) % 10), float((tile - 1001) // 10))
                        gl.glUniform4f(u("color"), col[0], col[1], col[2], 1.0)
                        gl.glDrawElementsInstanced(gl.GL_TRIANGLES, count, gl.GL_UNSIGNED_INT,
                                                   ctypes.c_void_p(first * 4), len(agents))
                else:
                    gl.glUniform1i(u("useTex"), 0)
                    col = m["color"]
                    gl.glUniform4f(u("color"), col[0], col[1], col[2], 1.0)
                    gl.glDrawElementsInstanced(gl.GL_TRIANGLES, m["count"], gl.GL_UNSIGNED_INT, None, len(agents))
        gl.glBindVertexArray(0)
        self.stats = (drawn, total)

    # ------------------------------------------------------------------ picking (CPU, agent roots)
    def pick(self, x, y, radius=28.0):
        c = getattr(self.vp.app.scene, "crowd", None)
        if not c or not c.get("agents"):
            return None
        pts = np.asarray([np.asarray(a["M"], float).reshape(4, 4)[3, :3] for a in c["agents"]])
        hgt = np.asarray([self._height(c, a) for a in c["agents"]])
        best = None
        for frac in (0.5, 0.15, 0.85):
            sp, ok = self.vp.project(pts + np.c_[np.zeros(len(pts)), hgt * frac, np.zeros(len(pts))])
            d = np.hypot(sp[:, 0] - x, sp[:, 1] - y)
            d[~ok] = 1e9
            i = int(np.argmin(d))
            if d[i] < radius and (best is None or d[i] < best[1]):
                best = (c["agents"][i]["id"], d[i])
        return None if best is None else best[0]

    def pick_rect(self, rect):
        c = getattr(self.vp.app.scene, "crowd", None)
        if not c or not c.get("agents"):
            return []
        pts = np.asarray([np.asarray(a["M"], float).reshape(4, 4)[3, :3] for a in c["agents"]])
        sp, ok = self.vp.project(pts)
        x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
        inside = ok & (sp[:, 0] >= x0) & (sp[:, 0] <= x1) & (sp[:, 1] >= y0) & (sp[:, 1] <= y1)
        return [a["id"] for a, k in zip(c["agents"], inside) if k]

    def _height(self, c, a):
        key = cr.bake_key(c["sources"][a["source"]], c["clips"][a["clip"]])
        pr = self.pairs.get(key)
        return (pr["radius"] if pr else 100.0) * float(np.linalg.norm(np.asarray(a["M"], float)[:3]))
