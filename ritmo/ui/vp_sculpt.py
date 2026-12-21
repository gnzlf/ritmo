"""Viewport: the sculpt layer (corrective shapes painted on a posed character).
Part of the Viewport class, kept in its own file; Viewport inherits it."""
import numpy as np


class SculptMixin:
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
