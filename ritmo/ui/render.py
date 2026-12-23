"""Viewport lighting: key/fill/rim + hemispheric ambient, shadow mapping (PCF), SSAO, shadow-catcher floor.

All passes reuse the mesh vertex shader (GPU skinning / dynamic positions). Modes of the mesh fragment shader:
0 = lit, 1 = pick id, 2 = G-buffer (view-space position + normal), 3 = depth only (shadow map).
"""
import ctypes
import math

import numpy as np
from OpenGL import GL as gl

MESH_FS = """
#version 330
in vec3 vN;
in vec3 vP;
in vec2 vUV;
flat in float vPid;
uniform vec4 color;
uniform sampler2D diffTex;
uniform int useTex;
uniform float texGain;
uniform float mayaGain;
uniform float mayaLift;
uniform vec2 tileOff;
uniform vec3 eye;
uniform int pickMode;
uniform float hiPid;
uniform mat4 view;
uniform mat4 lightVP;
uniform sampler2D shadowMap;
uniform sampler2D aoTex;
uniform int useShadow;
uniform int useAO;
uniform int lit;
uniform vec2 vpSize;
uniform vec3 keyDir;
uniform vec3 fillDir;
uniform float shadowTexel;
uniform float normalOffset;
uniform int nLights;
uniform int lightType[8];
uniform vec3 lightPos[8];
uniform vec3 lightDir[8];
uniform vec3 lightCol[8];
uniform vec2 lightCone[8];
uniform int shadowLight;
layout(location=0) out vec4 frag;
layout(location=1) out vec4 frag2;

float shadowAt(vec3 p, vec3 n){
  float ndl = clamp(dot(n, keyDir), 0.0, 1.0);
  if(ndl < 0.02) return 0.0;                       // facing away: already dark, avoids acne
  vec4 lp = lightVP * vec4(p + n * normalOffset * (2.5 - 1.5 * ndl), 1.0);
  vec3 pc = lp.xyz / lp.w * 0.5 + 0.5;
  if(pc.x <= 0.0 || pc.x >= 1.0 || pc.y <= 0.0 || pc.y >= 1.0 || pc.z >= 1.0) return 1.0;
  float bias = 0.0006;
  float s = 0.0;
  for(int x = -2; x <= 2; x++)
    for(int y = -2; y <= 2; y++){
      float d = texture(shadowMap, pc.xy + vec2(x, y) * shadowTexel).r;
      s += (pc.z - bias > d) ? 0.0 : 1.0;
    }
  return s / 25.0;
}

uniform float meshId;
void main(){
  if(pickMode == 5){
    float id = meshId;
    frag = vec4(mod(id, 256.0) / 255.0, mod(floor(id / 256.0), 256.0) / 255.0, floor(id / 65536.0) / 255.0, 1.0);
    return;
  }
  if(pickMode == 1){
    float id = vPid;
    frag = vec4(mod(id, 256.0) / 255.0, mod(floor(id / 256.0), 256.0) / 255.0, floor(id / 65536.0) / 255.0, 1.0);
    return;
  }
  vec3 n = normalize(vN);
  vec3 v = normalize(eye - vP);
  if(dot(n, v) < 0.0) n = -n;
  if(pickMode == 2){
    vec4 vp = view * vec4(vP, 1.0);
    frag = vec4(vp.xyz, 1.0);
    frag2 = vec4(normalize(mat3(view) * n), 1.0);
    return;
  }
  if(pickMode == 3 || pickMode == 4){ frag = vec4(1.0); return; }   // 3 depth only, 4 white silhouette
  vec3 albedo = color.rgb;
  if(useTex == 1) albedo = texture(diffTex, vUV - tileOff).rgb * texGain;
  vec3 base = pow(albedo, vec3(2.2));
  vec3 c;
  if(lit == 1){
    float sh = useShadow == 1 ? mix(1.0, shadowAt(vP, n), smoothstep(0.0, 0.25, dot(n, keyDir))) : 1.0;
    float ao = useAO == 1 ? texture(aoTex, gl_FragCoord.xy / vpSize).r : 1.0;
    float kd = max(dot(n, keyDir), 0.0);
    vec3 h = normalize(keyDir + v);
    float spec = pow(max(dot(n, h), 0.0), 40.0) * 0.18;
    float fd = max(dot(n, fillDir), 0.0);
    float rim = pow(1.0 - max(dot(n, v), 0.0), 3.0);
    vec3 sky = vec3(0.55, 0.62, 0.75), ground = vec3(0.22, 0.2, 0.18);
    vec3 amb = mix(ground, sky, n.y * 0.5 + 0.5) * 0.38;
    c = base * (vec3(1.0, 0.95, 0.88) * kd * 1.35 * sh + vec3(0.55, 0.65, 0.85) * fd * 0.3 + amb * ao)
        + vec3(spec * sh) + vec3(0.2) * rim * ao * 0.5;
    c = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);   // ACES filmic
    c = pow(c, vec3(1.0 / 2.2));
  } else if(lit == 3){
    // Maya "Use All Lights": the scene's lights (shine down their -Z), shadow of one light
    vec3 acc = vec3(0.0);
    for(int i = 0; i < nLights; i++){
      vec3 col = lightCol[i];
      if(lightType[i] == 0){ acc += col; continue; }                       // ambient
      vec3 L = lightType[i] == 1 ? -lightDir[i] : normalize(lightPos[i] - vP);
      float f = max(dot(n, L), 0.0);
      if(lightType[i] == 3){                                                // spot: cone + penumbra
        float cs = dot(-L, lightDir[i]);
        f *= smoothstep(lightCone[i].x, max(lightCone[i].y, lightCone[i].x + 1e-4), cs);
      }
      if(i == shadowLight && useShadow == 1) f *= shadowAt(vP, n);
      float spec = pow(max(dot(n, normalize(L + v)), 0.0), 40.0) * 0.12 * f;
      acc += col * f + col * spec;
    }
    c = clamp(albedo * acc, 0.0, 1.0);
    if(useAO == 1) c *= texture(aoTex, gl_FragCoord.xy / vpSize).r;   // Maya's SSAO darkens any lighting
  } else if(lit == 2){
    // Maya viewport "default lighting": one directional light from the camera, no tone mapping
    c = clamp(albedo * mayaGain * max(dot(n, v), 0.0) + vec3(mayaLift), 0.0, 1.0);
    if(useAO == 1) c *= texture(aoTex, gl_FragCoord.xy / vpSize).r;
  } else {
    float d = max(dot(n, normalize(vec3(0.4, 0.8, 0.5))), 0.0) * 0.75 + 0.25 * max(dot(n, v), 0.0);
    c = albedo * (0.25 + d) + vec3(pow(1.0 - max(dot(n, v), 0.0), 3.0) * 0.35);
  }
  if(hiPid > 0.5 && abs(vPid - hiPid) < 0.5) c = mix(c, vec3(0.35, 0.75, 1.0), 0.35);
  frag = vec4(c, color.a);
}
"""

QUAD_VS = """
#version 330
out vec2 uv;
void main(){
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  uv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

SSAO_FS = """
#version 330
in vec2 uv;
uniform sampler2D gPos;
uniform sampler2D gNrm;
uniform sampler2D noiseTex;
uniform mat4 proj;
uniform vec3 samples[16];
uniform float radius;
uniform vec2 noiseScale;
out vec4 frag;
void main(){
  vec4 P4 = texture(gPos, uv);
  if(P4.w == 0.0){ frag = vec4(1.0); return; }
  vec3 P = P4.xyz;
  vec3 N = normalize(texture(gNrm, uv).xyz);
  vec3 r = texture(noiseTex, uv * noiseScale).xyz * 2.0 - 1.0;
  vec3 T = normalize(r - N * dot(r, N));
  vec3 B = cross(N, T);
  mat3 TBN = mat3(T, B, N);
  float occ = 0.0;
  for(int i = 0; i < 16; i++){
    vec3 S = P + TBN * samples[i] * radius;
    vec4 o = proj * vec4(S, 1.0);
    vec2 suv = o.xy / o.w * 0.5 + 0.5;
    vec4 sp = texture(gPos, suv);
    if(sp.w == 0.0) continue;
    float range = smoothstep(0.0, 1.0, radius / abs(P.z - sp.z));
    occ += (sp.z >= S.z + 0.025 * radius ? 1.0 : 0.0) * range;
  }
  float ao = 1.0 - occ / 16.0;
  frag = vec4(vec3(pow(ao, 1.6)), 1.0);
}
"""

BLUR_FS = """
#version 330
in vec2 uv;
uniform sampler2D src;
uniform vec2 texel;
out vec4 frag;
void main(){
  float s = 0.0;
  for(int x = -2; x < 2; x++)
    for(int y = -2; y < 2; y++)
      s += texture(src, uv + (vec2(x, y) + 0.5) * texel).r;
  frag = vec4(vec3(s / 16.0), 1.0);
}
"""

FLOOR_VS = """
#version 330
layout(location=0) in vec3 pos;
uniform mat4 viewProj;
out vec3 wp;
void main(){ wp = pos; gl_Position = viewProj * vec4(pos, 1.0); }
"""

FLOOR_FS = """
#version 330
in vec3 wp;
uniform mat4 lightVP;
uniform sampler2D shadowMap;
uniform sampler2D aoTex;
uniform int useShadow;
uniform int useAO;
uniform vec2 vpSize;
uniform vec3 center;
uniform float radius;
uniform float shadowTexel;
uniform vec3 bg;
out vec4 frag;
void main(){
  float s = 1.0;
  if(useShadow == 1){
    vec4 lp = lightVP * vec4(wp, 1.0);
    vec3 pc = lp.xyz / lp.w * 0.5 + 0.5;
    if(pc.x > 0.0 && pc.x < 1.0 && pc.y > 0.0 && pc.y < 1.0 && pc.z < 1.0){
      s = 0.0;
      for(int x = -2; x <= 2; x++)
        for(int y = -2; y <= 2; y++)
          s += (pc.z - 0.002 > texture(shadowMap, pc.xy + vec2(x, y) * shadowTexel * 1.5).r) ? 0.0 : 1.0;
      s /= 25.0;
    }
  }
  float ao = useAO == 1 ? texture(aoTex, gl_FragCoord.xy / vpSize).r : 1.0;
  float d = length(wp.xz - center.xz) / (radius * 4.0);
  float fade = 1.0 - smoothstep(0.35, 1.0, d);
  vec3 floorc = bg * 1.25;
  vec3 c = mix(bg, floorc * (0.45 + 0.55 * s) * ao, fade);
  frag = vec4(c, 1.0);
}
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


def ortho(l, r, b, t, n, f):
    m = np.identity(4)
    m[0, 0] = 2 / (r - l); m[1, 1] = 2 / (t - b); m[2, 2] = -2 / (f - n)
    m[0, 3] = -(r + l) / (r - l); m[1, 3] = -(t + b) / (t - b); m[2, 3] = -(f + n) / (f - n)
    return m.T


def _tex(w, h, internal, fmt, typ, filt=gl.GL_LINEAR, wrap=gl.GL_CLAMP_TO_EDGE, data=None):
    t = gl.glGenTextures(1)
    gl.glBindTexture(gl.GL_TEXTURE_2D, t)
    gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, internal, w, h, 0, fmt, typ, data)
    gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, filt)
    gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, filt)
    gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, wrap)
    gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, wrap)
    return t


class Lighting:
    """Owns the shadow map, the G-buffer and the SSAO targets."""

    SHADOW_RES = 2048

    def __init__(self, mesh_vs):
        self.mesh_prog = _compile(mesh_vs, MESH_FS)
        self.ssao_prog = _compile(QUAD_VS, SSAO_FS)
        self.blur_prog = _compile(QUAD_VS, BLUR_FS)
        self.floor_prog = _compile(FLOOR_VS, FLOOR_FS)
        self.quad_vao = gl.glGenVertexArrays(1)
        self.key_dir = np.array([0.65, 0.75, 0.35]); self.key_dir /= np.linalg.norm(self.key_dir)
        self.fill_dir = np.array([-0.6, 0.3, 0.4]); self.fill_dir /= np.linalg.norm(self.fill_dir)
        # shadow map
        R = self.SHADOW_RES
        self.shadow_tex = _tex(R, R, gl.GL_DEPTH_COMPONENT24, gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT, gl.GL_NEAREST)
        self.shadow_fbo = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.shadow_fbo)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_TEXTURE_2D, self.shadow_tex, 0)
        gl.glDrawBuffer(gl.GL_NONE); gl.glReadBuffer(gl.GL_NONE)
        # SSAO kernel + noise
        rng = np.random.default_rng(7)
        ks = []
        for i in range(16):
            v = rng.uniform([-1, -1, 0], [1, 1, 1]); v /= np.linalg.norm(v)
            s = (i / 16.0); s = 0.1 + 0.9 * s * s
            ks.append(v * s * rng.uniform(0.3, 1.0))
        self.kernel = np.array(ks, np.float32)
        noise = rng.uniform(0, 1, (4, 4, 3)).astype(np.float32)
        noise[..., 2] = 0.5
        self.noise_tex = _tex(4, 4, gl.GL_RGB16F, gl.GL_RGB, gl.GL_FLOAT, gl.GL_NEAREST, gl.GL_REPEAT, noise)
        self.size = None
        self.floor_vao = gl.glGenVertexArrays(1)
        self.floor_vbo = gl.glGenBuffers(1)
        self.light_vp = np.identity(4)
        self.texel_world = 0.05

    # ------------------------------------------------------------------ targets
    def resize(self, w, h):
        hw, hh = max(1, w // 2), max(1, h // 2)
        if self.size == (hw, hh):
            return
        if self.size is not None:
            gl.glDeleteTextures(4, [self.gpos, self.gnrm, self.ao_raw, self.ao_tex])
            gl.glDeleteFramebuffers(3, [self.gfbo, self.ao_fbo, self.blur_fbo])
            gl.glDeleteRenderbuffers(1, [self.gdepth])
        self.size = (hw, hh)
        self.gpos = _tex(hw, hh, gl.GL_RGBA16F, gl.GL_RGBA, gl.GL_FLOAT, gl.GL_NEAREST)
        self.gnrm = _tex(hw, hh, gl.GL_RGBA16F, gl.GL_RGBA, gl.GL_FLOAT, gl.GL_NEAREST)
        self.gdepth = gl.glGenRenderbuffers(1)
        gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, self.gdepth)
        gl.glRenderbufferStorage(gl.GL_RENDERBUFFER, gl.GL_DEPTH_COMPONENT24, hw, hh)
        self.gfbo = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.gfbo)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, self.gpos, 0)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT1, gl.GL_TEXTURE_2D, self.gnrm, 0)
        gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_RENDERBUFFER, self.gdepth)
        self.ao_raw = _tex(hw, hh, gl.GL_R8, gl.GL_RED, gl.GL_UNSIGNED_BYTE)
        self.ao_tex = _tex(hw, hh, gl.GL_R8, gl.GL_RED, gl.GL_UNSIGNED_BYTE)
        self.ao_fbo = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.ao_fbo)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, self.ao_raw, 0)
        self.blur_fbo = gl.glGenFramebuffers(1)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.blur_fbo)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, self.ao_tex, 0)

    # ------------------------------------------------------------------ passes
    def fit_light(self, center, radius):
        eye = center + self.key_dir * radius * 3.0
        from .viewport import look_at
        up = np.array([0.0, 1.0, 0.0]) if abs(self.key_dir[1]) < 0.99 else np.array([0.0, 0.0, 1.0])
        view = look_at(eye, center, up)
        r = radius * 1.1
        self.texel_world = 2.0 * r / self.SHADOW_RES
        self.light_vp = view @ ortho(-r, r, -r, r, radius * 0.5, radius * 6.0)
        return self.light_vp

    def shadow_pass(self, draw_meshes, default_fbo):
        R = self.SHADOW_RES
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.shadow_fbo)
        gl.glViewport(0, 0, R, R)
        gl.glClear(gl.GL_DEPTH_BUFFER_BIT)
        gl.glEnable(gl.GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(1.5, 3.0)
        draw_meshes(self.light_vp, 3)
        gl.glDisable(gl.GL_POLYGON_OFFSET_FILL)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, default_fbo)

    def ssao_pass(self, draw_meshes, vp, proj, radius, default_fbo):
        hw, hh = self.size
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.gfbo)
        gl.glViewport(0, 0, hw, hh)
        gl.glDrawBuffers(2, [gl.GL_COLOR_ATTACHMENT0, gl.GL_COLOR_ATTACHMENT1])
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        draw_meshes(vp, 2)
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glBindVertexArray(self.quad_vao)
        # AO
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.ao_fbo)
        gl.glDrawBuffers(1, [gl.GL_COLOR_ATTACHMENT0])
        p = self.ssao_prog
        gl.glUseProgram(p)
        for unit, (name, tex) in enumerate((("gPos", self.gpos), ("gNrm", self.gnrm), ("noiseTex", self.noise_tex))):
            gl.glActiveTexture(gl.GL_TEXTURE1 + unit)
            gl.glBindTexture(gl.GL_TEXTURE_2D, tex)
            gl.glUniform1i(gl.glGetUniformLocation(p, name), 1 + unit)
        gl.glUniformMatrix4fv(gl.glGetUniformLocation(p, "proj"), 1, False, np.ascontiguousarray(proj, np.float32))
        gl.glUniform3fv(gl.glGetUniformLocation(p, "samples"), 16, self.kernel)
        gl.glUniform1f(gl.glGetUniformLocation(p, "radius"), radius)
        gl.glUniform2f(gl.glGetUniformLocation(p, "noiseScale"), hw / 4.0, hh / 4.0)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)
        # blur
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.blur_fbo)
        p = self.blur_prog
        gl.glUseProgram(p)
        gl.glActiveTexture(gl.GL_TEXTURE1)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.ao_raw)
        gl.glUniform1i(gl.glGetUniformLocation(p, "src"), 1)
        gl.glUniform2f(gl.glGetUniformLocation(p, "texel"), 1.0 / hw, 1.0 / hh)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)
        gl.glBindVertexArray(0)
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, default_fbo)
        gl.glActiveTexture(gl.GL_TEXTURE0)

    def bind_lit_uniforms(self, p, uloc, view, vpsize, use_shadow, use_ao):
        gl.glUniformMatrix4fv(uloc(p, "view"), 1, False, np.ascontiguousarray(view, np.float32))
        gl.glUniformMatrix4fv(uloc(p, "lightVP"), 1, False, np.ascontiguousarray(self.light_vp, np.float32))
        gl.glActiveTexture(gl.GL_TEXTURE4)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.shadow_tex)
        gl.glUniform1i(uloc(p, "shadowMap"), 4)
        gl.glActiveTexture(gl.GL_TEXTURE5)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.ao_tex if self.size else 0)
        gl.glUniform1i(uloc(p, "aoTex"), 5)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glUniform1i(uloc(p, "useShadow"), 1 if use_shadow else 0)
        gl.glUniform1i(uloc(p, "useAO"), 1 if use_ao else 0)
        gl.glUniform2f(uloc(p, "vpSize"), float(vpsize[0]), float(vpsize[1]))
        gl.glUniform3f(uloc(p, "keyDir"), *self.key_dir)
        gl.glUniform3f(uloc(p, "fillDir"), *self.fill_dir)
        gl.glUniform1f(uloc(p, "shadowTexel"), 1.0 / self.SHADOW_RES)
        gl.glUniform1f(uloc(p, "normalOffset"), self.texel_world * 1.5)

    def draw_floor(self, vp, uloc, center, radius, floor_y, vpsize, use_shadow, use_ao, bg):
        r = radius * 4.0
        cx, cz = center[0], center[2]
        quad = np.array([[cx - r, floor_y, cz - r], [cx + r, floor_y, cz - r], [cx + r, floor_y, cz + r],
                         [cx - r, floor_y, cz - r], [cx + r, floor_y, cz + r], [cx - r, floor_y, cz + r]], np.float32)
        gl.glBindVertexArray(self.floor_vao)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, self.floor_vbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, quad.nbytes, quad, gl.GL_DYNAMIC_DRAW)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 3, gl.GL_FLOAT, False, 12, ctypes.c_void_p(0))
        p = self.floor_prog
        gl.glUseProgram(p)
        gl.glUniformMatrix4fv(uloc(p, "viewProj"), 1, False, np.ascontiguousarray(vp, np.float32))
        gl.glUniformMatrix4fv(uloc(p, "lightVP"), 1, False, np.ascontiguousarray(self.light_vp, np.float32))
        gl.glActiveTexture(gl.GL_TEXTURE4); gl.glBindTexture(gl.GL_TEXTURE_2D, self.shadow_tex)
        gl.glUniform1i(uloc(p, "shadowMap"), 4)
        gl.glActiveTexture(gl.GL_TEXTURE5); gl.glBindTexture(gl.GL_TEXTURE_2D, self.ao_tex if self.size else 0)
        gl.glUniform1i(uloc(p, "aoTex"), 5)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        gl.glUniform1i(uloc(p, "useShadow"), 1 if use_shadow else 0)
        gl.glUniform1i(uloc(p, "useAO"), 1 if use_ao else 0)
        gl.glUniform2f(uloc(p, "vpSize"), float(vpsize[0]), float(vpsize[1]))
        gl.glUniform3f(uloc(p, "center"), *center)
        gl.glUniform1f(uloc(p, "radius"), radius)
        gl.glUniform1f(uloc(p, "shadowTexel"), 1.0 / self.SHADOW_RES)
        gl.glUniform3f(uloc(p, "bg"), *bg)
        gl.glDepthMask(gl.GL_FALSE)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 6)
        gl.glDepthMask(gl.GL_TRUE)
        gl.glBindVertexArray(0)
