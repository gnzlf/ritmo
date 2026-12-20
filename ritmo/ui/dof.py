"""Cinematic depth of field for the viewport, built like a film renderer's "diaphragm" blur: the scene is rendered
antialiased offscreen, then, at half resolution and in linear light,
  1. prefilter: colour (bright spots get their energy back, so they open into bokeh discs) + signed blur size,
  2. the largest foreground blur of each tile is spread to its neighbours (a blurred foreground covers what is
     next to it, past its own silhouette),
  3. background and foreground are gathered apart with a round aperture, so nothing in focus leaks into the blur,
  4. a small fill pass closes the gaps between samples,
and both are laid over the sharp picture.

The focus is the camera's when it was set in Maya or here, else what the camera looks at. The amount is a cinematic
one that follows the f-stop and the lens (at the scale of a Maya scene the real lens hardly blurs); "Exact Blur of the
Maya Camera" gives the one of the lens, like Arnold."""
import numpy as np
from OpenGL import GL as gl

from . import prefs

VS = """
#version 330 core
const vec2 P[3] = vec2[3](vec2(-1.0, -1.0), vec2(3.0, -1.0), vec2(-1.0, 3.0));
out vec2 uv;
void main() { uv = P[gl_VertexID] * 0.5 + 0.5; gl_Position = vec4(P[gl_VertexID], 0.0, 1.0); }
"""
LIB = """
#version 330 core
in vec2 uv;
uniform float nearP, farP, focus, scale, maxR;
float linz(float d) { float z = d * 2.0 - 1.0; return 2.0 * nearP * farP / (farP + nearP - z * (farP - nearP)); }
// signed blur radius in full resolution pixels: < 0 in front of the focus, > 0 behind
float coc(float d) { return clamp(scale * (1.0 - focus / max(linz(d), 1e-5)), -maxR, maxR); }
vec3 hdr(vec3 c) { c = pow(max(c, 0.0), vec3(2.2)); return c / (1.25 - max(c.r, max(c.g, c.b))); }
vec3 ldr(vec3 c) { c = c * 1.25 / (1.0 + max(c.r, max(c.g, c.b))); return pow(max(c, 0.0), vec3(1.0 / 2.2)); }
"""
PREFILTER = LIB + """
layout(location = 0) out vec4 frag;          // linear colour, signed radius (half resolution pixels)
layout(location = 1) out vec4 cover;         // how much of this half resolution pixel is foreground (thin lines)
uniform sampler2D colorTex, depthTex;
void main() {
    ivec2 b = ivec2(gl_FragCoord.xy) * 2, m = textureSize(colorTex, 0) - 1;
    vec3 c[4]; float r[4]; float lo = 1e9, hi = -1e9;
    for (int i = 0; i < 4; i++) {
        ivec2 p = min(b + ivec2(i & 1, i >> 1), m);
        c[i] = hdr(texelFetch(colorTex, p, 0).rgb);
        r[i] = coc(texelFetch(depthTex, p, 0).r);
        lo = min(lo, r[i]); hi = max(hi, r[i]);
    }
    float k = lo < -1.0 ? lo : hi;           // the foreground wins; edges never mix focus and blur
    bool back = lo >= -1.0 && hi > 0.5;
    if (back) {                              // thin things far away blend with what is behind them
        float s = 0.0, n = 0.0;
        for (int i = 0; i < 4; i++) if (r[i] > 0.5) { s += r[i]; n += 1.0; }
        k = s / n;
    }
    vec4 a = vec4(0.0);
    for (int i = 0; i < 4; i++) {
        float w = back ? (r[i] > 0.5 ? 1.0 : 0.001) : max(1.0 - abs(r[i] - k) * 0.5, 0.001);
        a += vec4(c[i], 1.0) * w;
    }
    frag = vec4(a.rgb / a.a, k * 0.5);
    float n = 0.0;
    for (int i = 0; i < 4; i++) n += r[i] < -1.0 ? 0.25 : 0.0;
    cover = vec4(k < -1.0 ? n : 1.0);
}
"""
TILE = """
#version 330 core
out vec4 frag;
uniform sampler2D srcTex;
uniform int tile;
void main() {
    ivec2 b = ivec2(gl_FragCoord.xy) * tile, m = textureSize(srcTex, 0);
    float n = 0.0;
    for (int y = 0; y < tile; y++) for (int x = 0; x < tile; x++) {
        ivec2 p = b + ivec2(x, y);
        if (p.x < m.x && p.y < m.y) n = max(n, -texelFetch(srcTex, p, 0).a);
    }
    frag = vec4(n);
}
"""
DILATE = """
#version 330 core
out vec4 frag;
uniform sampler2D srcTex;
uniform int tile, reach;
void main() {
    ivec2 c = ivec2(gl_FragCoord.xy), m = textureSize(srcTex, 0);
    float n = 0.0;
    for (int y = -reach; y <= reach; y++) for (int x = -reach; x <= reach; x++) {
        ivec2 p = c + ivec2(x, y);
        if (p.x < 0 || p.y < 0 || p.x >= m.x || p.y >= m.y) continue;
        float v = texelFetch(srcTex, p, 0).r;
        if (v > (length(vec2(x, y)) - 1.5) * float(tile)) n = max(n, v);
    }
    frag = vec4(n);
}
"""
GATHER = """
#version 330 core
in vec2 uv;
layout(location = 0) out vec4 farOut;        // colour * a, a (a: this pixel is behind the focus)
layout(location = 1) out vec4 nearOut;       // colour * a, a (a: how much the blurred foreground covers)
uniform sampler2D srcTex, tileTex, covTex;
uniform int rings, tile;
void main() {
    vec2 texel = 1.0 / vec2(textureSize(srcTex, 0));
    vec4 c0 = texture(srcTex, uv);
    float rf = max(c0.a, 0.0);
    float rn = texelFetch(tileTex, min(ivec2(gl_FragCoord.xy) / tile, textureSize(tileTex, 0) - 1), 0).r;
    vec4 F = vec4(c0.rgb, 1.0), N = vec4(0.0), B = vec4(0.0);
    bool isNear = c0.a < -0.5;
    float total = 1.0;
    for (int i = 1; i <= rings; i++) total += float(8 * i);
    if (rn > 0.5) { float w = clamp(-c0.a, 0.0, 1.0) / max(c0.a * c0.a, 1.0) * texture(covTex, uv).r; N += vec4(c0.rgb, 1.0) * w; }
    if (rf > 0.5 || rn > 0.5)
    for (int i = 1; i <= rings; i++) {
        float q = float(i) / float(rings);
        int n = 8 * i;
        float off = (i & 1) == 0 ? 0.5 : 0.0;
        for (int k = 0; k < n; k++) {
            float a = 6.2831853 * (float(k) + off) / float(n);
            vec2 o = vec2(cos(a), sin(a)) * q;
            if (rf > 0.5) {                  // background: only samples behind the focus whose blur reaches here
                vec4 s = textureLod(srcTex, uv + o * rf * texel, 0.0);
                float w = clamp(s.a - q * rf + 1.0, 0.0, 1.0) * clamp(s.a * 2.0, 0.0, 1.0);
                F += vec4(s.rgb, 1.0) * w;
            }
            if (rn > 0.5) {                  // foreground: each sample spreads its energy over its own disc
                vec4 s = textureLod(srcTex, uv + o * rn * texel, 0.0);
                float r = -s.a;
                float w = clamp(r - q * rn + 1.0, 0.0, 1.0) * clamp(r, 0.0, 1.0) / max(r * r, 1.0);
                if (w > 0.0) N += vec4(s.rgb, 1.0) * w * textureLod(covTex, uv + o * rn * texel, 0.0).r;
                if (isNear && r < 0.5) B += vec4(s.rgb, 1.0) / (0.05 + q * q);       // what there is behind it
            }
        }
    }
    float af = clamp(rf * 2.0, 0.0, 1.0);
    farOut = vec4(F.rgb / F.a * af, af);
    if (isNear) { float ab = clamp(B.a * 0.5, 0.0, 1.0); farOut = vec4(B.a > 0.0 ? B.rgb / B.a * ab : vec3(0.0), ab); }
    float an = clamp(N.a * max(rn * rn, 1.0) / total * 1.15, 0.0, 1.0);
    nearOut = vec4(N.a > 0.0 ? N.rgb / N.a * an : vec3(0.0), an);
}
"""
FILL = """
#version 330 core
in vec2 uv;
layout(location = 0) out vec4 farOut;
layout(location = 1) out vec4 nearOut;
uniform sampler2D srcTex, tileTex, farTex, nearTex;
uniform int rings, tile;
void main() {
    vec2 texel = 1.0 / vec2(textureSize(farTex, 0));
    float r0 = texture(srcTex, uv).a;
    float rf = (r0 < -0.5 ? -r0 * 2.0 : max(r0, 0.0)) / float(rings) * 0.75;
    float rn = texelFetch(tileTex, min(ivec2(gl_FragCoord.xy) / tile, textureSize(tileTex, 0) - 1), 0).r / float(rings) * 0.75;
    vec4 F = texture(farTex, uv), N = texture(nearTex, uv);
    float a0 = F.a;
    for (int k = 0; k < 12; k++) {
        float a = 6.2831853 * float(k) / 8.0 + (k >= 8 ? 0.39 : 0.0), q = k < 8 ? 1.0 : 0.5;
        if (k >= 8) a = 1.5707963 * float(k) + 0.39;
        vec2 o = vec2(cos(a), sin(a)) * q * texel;
        if (rf > 0.2) F += texture(farTex, uv + o * rf);
        if (rn > 0.2) N += texture(nearTex, uv + o * rn);
    }
    farOut = F.a > 0.0 ? F / F.a * a0 : vec4(0.0);
    nearOut = rn > 0.2 ? N / 13.0 : N;
}
"""
COMPOSITE = LIB + """
out vec4 frag;
uniform sampler2D colorTex, depthTex, farTex, nearTex;
void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    float d = texelFetch(depthTex, p, 0).r, r = coc(d);
    vec3 sharp = texelFetch(colorTex, p, 0).rgb;
    vec4 F = texture(farTex, uv), N = texture(nearTex, uv);
    // in the foreground the sharp pixel gives way to what is behind it, and the blurred foreground covers that
    float kf = F.a > 0.02 ? smoothstep(0.6, 2.2, abs(r)) : 0.0;
    float kn = N.a;
    if (r < 0.0) kn = max(kn, smoothstep(1.0, 2.5, -r) * (1.0 - smoothstep(0.0, 0.6, F.a)) * step(0.02, N.a));
    gl_FragDepth = d;                        // controls and manipulators drawn later stay hidden by the geometry
    if (kf <= 0.0 && kn <= 0.0) { frag = vec4(sharp, 1.0); return; }
    vec3 c = hdr(sharp);
    if (kf > 0.0) c = mix(c, F.rgb / F.a, kf);
    if (kn > 0.0) c = mix(c, N.rgb / max(N.a, 1e-3), kn);
    frag = vec4(ldr(c), 1.0);
}
"""
TILE_PX = 12
RINGS = 5
MAX_BLUR = 0.04            # largest blur radius, as a part of the picture's width


def _tex(w, h, fmt, linear=True):
    t = gl.glGenTextures(1)
    gl.glBindTexture(gl.GL_TEXTURE_2D, t)
    ext, typ = {gl.GL_RGBA8: (gl.GL_RGBA, gl.GL_UNSIGNED_BYTE), gl.GL_RGBA16F: (gl.GL_RGBA, gl.GL_FLOAT),
                gl.GL_R16F: (gl.GL_RED, gl.GL_FLOAT), gl.GL_DEPTH_COMPONENT24: (gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT)}[fmt]
    gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, fmt, w, h, 0, ext, typ, None)
    flt = gl.GL_LINEAR if linear else gl.GL_NEAREST
    for k, v in ((gl.GL_TEXTURE_MIN_FILTER, flt), (gl.GL_TEXTURE_MAG_FILTER, flt),
                 (gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE), (gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)):
        gl.glTexParameteri(gl.GL_TEXTURE_2D, k, v)
    return t


def _fbo(cols, dep=None):
    f = gl.glGenFramebuffers(1)
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, f)
    for i, c in enumerate(cols):
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0 + i, gl.GL_TEXTURE_2D, c, 0)
    if dep is not None:
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_DEPTH_ATTACHMENT, gl.GL_TEXTURE_2D, dep, 0)
    gl.glDrawBuffers(len(cols), [gl.GL_COLOR_ATTACHMENT0 + i for i in range(len(cols))])
    if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) != gl.GL_FRAMEBUFFER_COMPLETE:
        raise RuntimeError("depth of field: framebuffer not supported")
    return f


def target(vp):
    """Framebuffer to render the scene into (made again when the panel changes size)."""
    dpr = vp.devicePixelRatioF()
    w, h = max(2, int(vp.width() * dpr)), max(2, int(vp.height() * dpr))
    st = getattr(vp, "_dof", None)
    if st is not None and st["size"] == (w, h):
        return st["ms"]
    from .viewport import _compile
    progs = st["progs"] if st is not None else {k: _compile(VS, fs) for k, fs in (
        ("pre", PREFILTER), ("tile", TILE), ("dilate", DILATE), ("gather", GATHER), ("fill", FILL), ("comp", COMPOSITE))}
    vao = st["vao"] if st is not None else gl.glGenVertexArrays(1)
    if st is not None:
        release(st)
    hw, hh = (w + 1) // 2, (h + 1) // 2
    tw, th = (hw + TILE_PX - 1) // TILE_PX, (hh + TILE_PX - 1) // TILE_PX
    ms = gl.glGenFramebuffers(1)
    rb = [int(x) for x in gl.glGenRenderbuffers(2)]
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, ms)
    n = min(4, int(gl.glGetIntegerv(gl.GL_MAX_SAMPLES)))
    for r, fmt, at in ((rb[0], gl.GL_RGBA8, gl.GL_COLOR_ATTACHMENT0), (rb[1], gl.GL_DEPTH_COMPONENT24, gl.GL_DEPTH_ATTACHMENT)):
        gl.glBindRenderbuffer(gl.GL_RENDERBUFFER, r)
        gl.glRenderbufferStorageMultisample(gl.GL_RENDERBUFFER, n, fmt, w, h)
        gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER, at, gl.GL_RENDERBUFFER, r)
    if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) != gl.GL_FRAMEBUFFER_COMPLETE:
        raise RuntimeError("depth of field: framebuffer not supported")
    T = {"col": _tex(w, h, gl.GL_RGBA8), "dep": _tex(w, h, gl.GL_DEPTH_COMPONENT24, False),
         "pre": _tex(hw, hh, gl.GL_RGBA16F, False), "cov": _tex(hw, hh, gl.GL_R16F), "t0": _tex(tw, th, gl.GL_R16F, False), "t1": _tex(tw, th, gl.GL_R16F, False),
         "f0": _tex(hw, hh, gl.GL_RGBA16F), "n0": _tex(hw, hh, gl.GL_RGBA16F),
         "f1": _tex(hw, hh, gl.GL_RGBA16F), "n1": _tex(hw, hh, gl.GL_RGBA16F)}
    F = {"scene": _fbo([T["col"]], T["dep"]), "pre": _fbo([T["pre"], T["cov"]]), "t0": _fbo([T["t0"]]), "t1": _fbo([T["t1"]]),
         "g0": _fbo([T["f0"], T["n0"]]), "g1": _fbo([T["f1"], T["n1"]])}
    vp._dof = {"ms": ms, "rb": rb, "tex": T, "fbo": F, "size": (w, h), "half": (hw, hh), "tiles": (tw, th),
               "progs": progs, "vao": vao, "loc": {}}
    return ms


def release(st):
    fb = [st["ms"]] + list(st["fbo"].values())
    gl.glDeleteFramebuffers(len(fb), fb)
    gl.glDeleteRenderbuffers(2, st["rb"])
    gl.glDeleteTextures(len(st["tex"]), list(st["tex"].values()))


def authored_focus(vp):
    """The shot camera came from Maya with its depth of field on and a focus of its own (5 is Maya's untouched value)."""
    if vp.scene_cam is None:
        return False
    try:
        b = vp.scene_cam.base_params()
        return bool(b.get("depthOfField")) and abs(float(b.get("focusDistance", 5.0)) - 5.0) > 1e-3
    except Exception:
        return False


def focus_distance(vp, depth_at=None):
    """Distance to the plane in focus: the camera's own when it was set, else what the camera looks at."""
    cp = vp.cam.params()
    if vp.cam.overrides().get("focusDistance") or authored_focus(vp):
        return max(float(cp["focusDistance"] * cp["focusRegionScale"]), 1e-4)
    if vp.scene_cam is None:
        return float(vp.cam.dist)                 # free perspective: what you orbit stays sharp
    z = depth_at() if depth_at else None          # shot camera: what is in the middle of the picture
    if z is not None:
        vp._dof_focus = z
    return float(getattr(vp, "_dof_focus", 0) or cp["focusDistance"])


def blur_scale(vp, w, focus):
    """Blur radius in pixels of something infinitely far away."""
    cp = vp.cam.params()
    reg = vp.cam.region(vp.width() / max(1.0, vp.height()))
    f = cp["focalLength"] / 10.0
    stop = max(cp["fStop"], 0.1)
    k = prefs.get("dof/blur") / 100.0
    if prefs.get("dof/physical"):
        s = max(focus, f * 1.01)
        return f * f / (stop * (s - f)) / (reg[2] / 10.0) * w * 0.5
    lens = min(3.0, max(0.5, (cp["focalLength"] / 35.0) * (36.0 / max(reg[2], 1e-3)) ** 0.5))
    return 0.013 * w * lens * 5.6 / stop * k


def composite(vp):
    st = vp._dof
    T, F, P = st["tex"], st["fbo"], st["progs"]
    w, h = st["size"]
    out = vp.defaultFramebufferObject()
    gl.glBindFramebuffer(gl.GL_READ_FRAMEBUFFER, st["ms"])
    gl.glBindFramebuffer(gl.GL_DRAW_FRAMEBUFFER, F["scene"])
    gl.glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT, gl.GL_NEAREST)
    cp = vp.cam.params()
    near = max(cp["nearClipPlane"], 1e-4); far = max(cp["farClipPlane"], near * 10)

    def middle():
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, F["scene"])
        n = max(3, h // 40)
        d = np.frombuffer(gl.glReadPixels(w // 2 - n // 2, h // 2 - n // 2, n, n, gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT), np.float32)
        d = d[d < 0.99999]
        if not len(d):
            return None
        z = float(np.median(d)) * 2 - 1
        return 2 * near * far / (far + near - z * (far - near))
    focus = focus_distance(vp, middle)
    common = {"nearP": near, "farP": far, "focus": focus, "scale": blur_scale(vp, w, focus), "maxR": MAX_BLUR * w}
    gl.glDisable(gl.GL_BLEND)
    gl.glDisable(gl.GL_DEPTH_TEST)
    gl.glBindVertexArray(st["vao"])

    def run(prog, fbo, size, texs, ints=None, floats=None):
        p = P[prog]
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, fbo)
        gl.glViewport(0, 0, *size)
        gl.glUseProgram(p)

        def u(n):
            k = (prog, n)
            if k not in st["loc"]:
                st["loc"][k] = gl.glGetUniformLocation(p, n)
            return st["loc"][k]
        for i, (n, t) in enumerate(texs.items()):
            gl.glActiveTexture(gl.GL_TEXTURE0 + i)
            gl.glBindTexture(gl.GL_TEXTURE_2D, T[t])
            gl.glUniform1i(u(n), i)
        for n, v in (ints or {}).items():
            gl.glUniform1i(u(n), int(v))
        for n, v in (floats or {}).items():
            gl.glUniform1f(u(n), float(v))
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)
    reach = int(np.ceil(MAX_BLUR * w * 0.5 / TILE_PX)) + 1
    run("pre", F["pre"], st["half"], {"colorTex": "col", "depthTex": "dep"}, None, common)
    run("tile", F["t0"], st["tiles"], {"srcTex": "pre"}, {"tile": TILE_PX})
    run("dilate", F["t1"], st["tiles"], {"srcTex": "t0"}, {"tile": TILE_PX, "reach": reach})
    run("gather", F["g0"], st["half"], {"srcTex": "pre", "tileTex": "t1", "covTex": "cov"}, {"rings": RINGS, "tile": TILE_PX})
    run("fill", F["g1"], st["half"], {"srcTex": "pre", "tileTex": "t1", "farTex": "f0", "nearTex": "n0"},
        {"rings": RINGS, "tile": TILE_PX})
    gl.glEnable(gl.GL_MULTISAMPLE)
    gl.glEnable(gl.GL_DEPTH_TEST); gl.glDepthFunc(gl.GL_ALWAYS); gl.glDepthMask(gl.GL_TRUE)
    run("comp", out, (w, h), {"colorTex": "col", "depthTex": "dep", "farTex": "f1", "nearTex": "n1"}, None, common)
    gl.glDepthFunc(gl.GL_LESS)
    for i in range(3, -1, -1):
        gl.glActiveTexture(gl.GL_TEXTURE0 + i)
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
    gl.glBindVertexArray(0)


# ---------------------------------------------------------------------------------------------------- panel menu
def focus_at(vp, pos):
    """Put the focus on what is under the mouse (Unreal's focus picker). The camera keeps it as its Focus Distance."""
    d = vp.mesh_depth()
    dpr = vp.devicePixelRatioF()
    x, y = int(pos.x() * dpr), int(pos.y() * dpr)
    if d is None or not (0 <= y < d.shape[0] and 0 <= x < d.shape[1]) or d[y, x] >= 0.99999:
        vp.app.status.showMessage("Nothing to focus on there: click on a character or an object", 3000)
        return False
    cp = vp.cam.params()
    near = max(cp["nearClipPlane"], 1e-4); far = max(cp["farClipPlane"], near * 10)
    dist = 2 * near * far / (far + near - (float(d[y, x]) * 2 - 1) * (far - near))
    ov = vp.cam.overrides()
    ov["focusDistance"] = dist / max(cp["focusRegionScale"], 1e-6)
    ov["depthOfField"] = 1
    vp.show_dof = True
    vp.app._cam_changed()
    vp.app.vpanel.sync()
    vp.app.status.showMessage("Focus at %.1f" % dist, 3000)
    vp.update()
    return True


def fill_menu(menu, vp):
    menu.clear()
    app = vp.app

    def pick():
        vp._dof_pick = True
        app.status.showMessage("Click on what should be in focus", 6000)

    def auto():
        vp.cam.overrides().pop("focusDistance", None)
        app._cam_changed(); vp.update()
    menu.addAction("Focus on What I Click", pick)
    a = menu.addAction("Automatic Focus", auto)
    a.setCheckable(True); a.setChecked(not vp.cam.overrides().get("focusDistance"))
    menu.addSeparator()
    for label, v in (("Soft Blur", 50), ("Cinematic Blur", 100), ("Strong Blur", 200)):
        a = menu.addAction(label, lambda v=v: (prefs.set_("dof/physical", False), prefs.set_("dof/blur", v), vp.update()))
        a.setCheckable(True); a.setChecked(not prefs.get("dof/physical") and prefs.get("dof/blur") == v)
    a = menu.addAction("Exact Blur of the Maya Camera", lambda: (prefs.set_("dof/physical", True), vp.update()))
    a.setCheckable(True); a.setChecked(prefs.get("dof/physical"))
    menu.addSeparator()
    menu.addAction("Camera Attributes (F Stop, Focus Distance)…", app.camera_attributes)
