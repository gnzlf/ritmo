"""The Cycles process. Runs in Blender's own Python (blender -b -P worker.py), never inside toolanim.

toolanim sends what changed (points, matrices, materials, camera) over a local, key-protected connection; this
side keeps the scene and renders it: first a quick picture, then better ones until something changes again.
The coordinates stay Maya's (Y up, row-vector matrices); nothing is converted but the matrices' layout.
"""
import os
import sys
import tempfile
import time
import traceback
from multiprocessing.connection import Client

import bpy
import numpy as np
from mathutils import Matrix


def arr(x):
    return None if x is None else np.frombuffer(x[2], dtype=x[0]).reshape(x[1])


def mat4(m):
    return Matrix(np.asarray(m, float).reshape(4, 4).T.tolist())


class Worker:
    def __init__(self, conn):
        self.conn = conn
        self.objs = {}
        self.mats = {}
        self.images = {}
        self.sc = bpy.context.scene
        self.tmp = os.path.join(tempfile.gettempdir(), "toolanim_cycles_%d" % os.getpid())
        self.device = "CPU"
        self.setup()

    # ---------------------------------------------------------------- scene
    def setup(self):
        sc = self.sc
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        sc.render.engine = "CYCLES"
        self.gpu()
        cy = sc.cycles
        cy.use_adaptive_sampling = False
        cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces = 4, 2, 2
        cy.use_denoising = True
        cy.caustics_reflective = cy.caustics_refractive = False
        sc.render.use_persistent_data = True
        sc.render.resolution_percentage = 100
        sc.render.use_compositing = sc.render.use_sequencer = False
        sc.render.use_simplify = True                    # textures: 2K is plenty for a check, and fits in memory
        sc.render.simplify_subdivision_render = 6
        try:
            cy.texture_limit_render = "2048"
        except (AttributeError, TypeError):
            pass
        sc.view_settings.view_transform = "Standard"     # sRGB, like the viewport
        self.cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(self.cam)
        sc.camera = self.cam
        ld = bpy.data.lights.new("key", "SUN")
        ld.angle = 0.12
        self.key = bpy.data.objects.new("key", ld)
        sc.collection.objects.link(self.key)
        w = sc.world or bpy.data.worlds.new("world")
        sc.world = w
        try:
            w.use_nodes = True
        except AttributeError:
            pass
        self.bg = next((n for n in w.node_tree.nodes if n.type == "BACKGROUND"), None)
        if self.bg is None:
            self.bg = w.node_tree.nodes.new("ShaderNodeBackground")
            out = w.node_tree.nodes.new("ShaderNodeOutputWorld")
        else:
            out = next(n for n in w.node_tree.nodes if n.type == "OUTPUT_WORLD")
        nt = w.node_tree                                 # the camera sees a dark grey, the sky only lights
        back, path, mix = (nt.nodes.new("ShaderNode" + x) for x in ("Background", "LightPath", "MixShader"))
        back.inputs[0].default_value = (.035, .037, .04, 1)
        nt.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
        nt.links.new(self.bg.outputs[0], mix.inputs[1])
        nt.links.new(back.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])

    def gpu(self):
        p = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                p.compute_device_type = kind
                p.get_devices()
            except (TypeError, RuntimeError):
                continue
            on = [d for d in p.devices if d.type == kind]
            if on:
                for d in p.devices:
                    d.use = d.type == kind
                self.device = "%s (%s)" % (on[0].name, kind)
                self.sc.cycles.device = "GPU"
                try:
                    self.sc.cycles.denoiser = "OPTIX" if kind == "OPTIX" else "OPENIMAGEDENOISE"
                    self.sc.cycles.denoising_use_gpu = True
                except (AttributeError, TypeError):
                    pass
                return

    # ---------------------------------------------------------------- materials
    @staticmethod
    def new_mat(name):
        m = bpy.data.materials.new(name)
        try:
            m.use_nodes = True
        except AttributeError:
            pass
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        b = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(b.outputs[0], out.inputs[0])
        return m, nt, b, out

    @staticmethod
    def put(b, names, v):
        for n in names:
            if n in b.inputs:
                b.inputs[n].default_value = v
                return

    def clay(self, per_object, flipped):
        """Grey for everything; optionally a colour per object, and faces seen from behind in red."""
        key = ("clay", per_object, flipped)
        if key in self.mats:
            return self.mats[key]
        m, nt, b, out = self.new_mat("clay")
        b.inputs["Base Color"].default_value = (.36, .36, .36, 1)
        b.inputs["Roughness"].default_value = .55
        self.put(b, ("Specular IOR Level", "Specular"), .25)
        if per_object:
            info = nt.nodes.new("ShaderNodeObjectInfo")
            hsv = nt.nodes.new("ShaderNodeCombineColor")
            hsv.mode = "HSV"
            nt.links.new(info.outputs["Random"], hsv.inputs[0])
            hsv.inputs[1].default_value, hsv.inputs[2].default_value = .55, .65
            nt.links.new(hsv.outputs[0], b.inputs["Base Color"])
        if flipped:
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            red = nt.nodes.new("ShaderNodeEmission")
            red.inputs[0].default_value = (1, .02, .02, 1)
            mix = nt.nodes.new("ShaderNodeMixShader")
            nt.links.new(geo.outputs["Backfacing"], mix.inputs[0])
            nt.links.new(b.outputs[0], mix.inputs[1])
            nt.links.new(red.outputs[0], mix.inputs[2])
            nt.links.new(mix.outputs[0], out.inputs[0])
        self.mats[key] = m
        return m

    def image(self, path):
        if path in self.images:
            return self.images[path]
        img = None
        try:
            if "<UDIM>" in path:
                d, b = os.path.split(path)
                pre, post = b.split("<UDIM>")
                ids = sorted(int(f[len(pre):len(f) - len(post)]) for f in os.listdir(d) if f.startswith(pre)
                             and f.endswith(post) and f[len(pre):len(f) - len(post)].isdigit())
                ids = [i for i in ids if 1001 <= i <= 2000]
                if ids:
                    img = bpy.data.images.load(path.replace("<UDIM>", str(ids[0])))
                    img.source = "TILED"
                    img.filepath = path
                    have = {t.number for t in img.tiles}
                    for i in ids:
                        if i not in have:
                            img.tiles.new(i)
                    for t in list(img.tiles):
                        if t.number not in ids:
                            img.tiles.remove(t)
            else:
                img = bpy.data.images.load(path)
        except Exception as e:
            print("texture", path, e, flush=True)
        self.images[path] = img
        return img

    def material(self, d):
        key = repr(sorted(d.items()))
        if key in self.mats:
            return self.mats[key]
        m, nt, b, _out = self.new_mat(d.get("name") or "material")
        c = d.get("color") or (.7, .7, .7)
        b.inputs["Base Color"].default_value = (c[0], c[1], c[2], 1)
        b.inputs["Roughness"].default_value = d.get("rough", .6)
        b.inputs["Metallic"].default_value = d.get("metal", 0.0)
        self.put(b, ("Specular IOR Level", "Specular"), d.get("spec", 0.0))
        if d.get("alpha", 1.0) < .999:
            b.inputs["Alpha"].default_value = d["alpha"]
        img = self.image(d["texture"]) if d.get("texture") else None
        if img is not None:
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = img
            w = float(d.get("weight", 1.0))
            src = t.outputs[0]
            if abs(w - 1.0) > 1e-3:
                mul = nt.nodes.new("ShaderNodeVectorMath")
                mul.operation = "SCALE"
                mul.inputs["Scale"].default_value = w
                nt.links.new(src, mul.inputs[0])
                src = mul.outputs[0]
            nt.links.new(src, b.inputs["Base Color"])
        self.mats[key] = m
        return m

    # ---------------------------------------------------------------- objects
    def update(self, msg):
        for k in msg.get("remove", ()):
            o = self.objs.pop(k, None)
            if o is not None:
                me = o.data
                bpy.data.objects.remove(o)
                bpy.data.meshes.remove(me)
        for d in msg.get("meshes", ()):
            self.mesh(d)
        if msg.get("camera"):
            self.camera(msg["camera"])
        st = msg.get("look")
        if st:
            self.sc.view_layers[0].material_override = None if st["mode"] == "textured" else \
                self.clay(st["mode"] == "objects", st["flipped"])
            self.key.data.energy, self.bg.inputs[1].default_value = st["key"], st["sky"]
            self.bg.inputs[0].default_value = (.82, .9, 1, 1)

    def mesh(self, d):
        o = self.objs.get(d["id"])
        t = d.get("topo")
        if t is not None:
            old = o.data if o is not None else None
            me = bpy.data.meshes.new(str(d["id"]))
            counts, verts = arr(t["counts"]), arr(t["verts"])
            P = arr(d["P"])
            me.vertices.add(len(P))
            me.vertices.foreach_set("co", np.ascontiguousarray(P, np.float32).ravel())
            me.loops.add(len(verts))
            me.loops.foreach_set("vertex_index", np.ascontiguousarray(verts, np.int32))
            me.polygons.add(len(counts))
            me.polygons.foreach_set("loop_start", np.r_[0, np.cumsum(counts)[:-1]].astype(np.int32))
            try:
                me.polygons.foreach_set("loop_total", counts.astype(np.int32))
            except (AttributeError, RuntimeError):
                pass                                    # newer versions work it out from the starts
            uv, mi = arr(t.get("uv")), arr(t.get("mat"))
            if uv is not None:
                me.uv_layers.new(name="map1").data.foreach_set("uv", np.ascontiguousarray(uv, np.float32).ravel())
            if mi is not None and len(mi):
                me.polygons.foreach_set("material_index", np.ascontiguousarray(mi, np.int32))
            me.polygons.foreach_set("use_smooth", np.full(len(counts), bool(t.get("soft", True))))
            me.update(calc_edges=True)
            if o is None:
                o = self.objs[d["id"]] = bpy.data.objects.new(str(d["id"]), me)
                self.sc.collection.objects.link(o)
            else:
                o.data = me
                bpy.data.meshes.remove(old)
            if t.get("normals") is not None:
                me.normals_split_custom_set(arr(t["normals"]).tolist())
        elif d.get("P") is not None:
            me = o.data
            me.vertices.foreach_set("co", np.ascontiguousarray(arr(d["P"]), np.float32).ravel())
            me.update()
        if d.get("M") is not None:
            o.matrix_world = mat4(d["M"])
        if d.get("hide") is not None:
            o.hide_render = d["hide"]
        if d.get("smooth") is not None:
            sub = o.modifiers.get("smooth")
            if d["smooth"] and sub is None:
                sub = o.modifiers.new("smooth", "SUBSURF")
                sub.boundary_smooth = "PRESERVE_CORNERS"
            if sub is not None:
                if d["smooth"]:
                    sub.levels = sub.render_levels = int(d["smooth"])
                else:
                    o.modifiers.remove(sub)
        if d.get("mats") is not None:
            ms = [self.material(x) for x in d["mats"]]
            while len(o.data.materials) > len(ms):
                o.data.materials.pop()
            for i, m in enumerate(ms):
                if i < len(o.data.materials):
                    o.data.materials[i] = m
                else:
                    o.data.materials.append(m)

    def camera(self, c):
        o, d = self.cam, self.cam.data
        o.matrix_world = mat4(c["world"])
        d.sensor_fit, d.sensor_width = "HORIZONTAL", 36.0
        d.clip_start, d.clip_end = c["near"], c["far"]
        d.shift_x, d.shift_y = c["shift"]
        if c["ortho"]:
            d.type, d.ortho_scale = "ORTHO", c["width"]
        else:
            d.type, d.lens = "PERSP", c["lens"]
        r = self.sc.render
        r.resolution_x, r.resolution_y = c["size"]
        a = c["pixel"]                                   # height of a pixel over its width
        r.pixel_aspect_x, r.pixel_aspect_y = (1.0, a) if a >= 1 else (1.0 / a, 1.0)
        d.dof.use_dof = bool(c.get("dof"))
        if c.get("dof"):
            d.dof.focus_distance, d.dof.aperture_fstop = c["dof"]
        self.key.matrix_world = mat4(c["key"])

    # ---------------------------------------------------------------- render
    def render(self, samples, path=None):
        sc = self.sc
        sc.cycles.samples = samples
        im = sc.render.image_settings
        png = bool(path) and path.lower().endswith(".png")
        im.file_format = "PNG" if png else "JPEG"
        im.color_mode = "RGB"
        if not png:
            im.quality = 95
        sc.render.use_file_extension = False
        sc.render.filepath = out = path or self.tmp + ".jpg"
        t = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        dt = time.perf_counter() - t
        if path:
            return dt, b""
        with open(out, "rb") as f:
            return dt, f.read()

    def serve(self):
        c = self.conn
        c.send({"op": "ready", "device": self.device, "version": bpy.app.version_string})
        job, passes = None, []
        while True:
            if not passes or c.poll(0):
                msg = c.recv()
                if msg["op"] == "quit":
                    return
                try:
                    t = time.perf_counter()
                    self.update(msg)
                    job = dict(msg["job"], sync=time.perf_counter() - t)
                    passes = list(job["passes"])
                except Exception:
                    passes = []
                    c.send({"op": "error", "tag": msg["job"]["tag"], "text": traceback.format_exc()})
                    continue
            n = passes.pop(0)
            try:
                dt, data = self.render(n, job.get("path"))
                c.send({"op": "image", "tag": job["tag"], "samples": n, "time": dt, "sync": job["sync"], "data": data,
                        "path": job.get("path"), "last": not passes})
            except Exception:
                passes = []
                c.send({"op": "error", "tag": job["tag"], "text": traceback.format_exc()})


def main():
    port, key = int(os.environ["TOOLANIM_CYCLES_PORT"]), bytes.fromhex(os.environ["TOOLANIM_CYCLES_KEY"])
    conn = Client(("127.0.0.1", port), authkey=key)
    try:
        Worker(conn).serve()
    except (EOFError, ConnectionError):
        pass                                             # toolanim was closed
    except Exception:
        conn.send({"op": "fatal", "text": traceback.format_exc()})
    finally:
        try:
            os.remove(os.path.join(tempfile.gettempdir(), "toolanim_cycles_%d.jpg" % os.getpid()))
        except OSError:
            pass
    sys.stdout.flush()
    os._exit(0)


main()
