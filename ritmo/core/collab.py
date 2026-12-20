"""Several animators on one shot: a master scene, each animator's published changes, Update and Merge.

Next to the master scene file (shot.toolanim) lives a shared folder shot.toolanim.collab/ (on the studio's network
drive):

    master.json            {"version", "owner", "updated"}      the master's version and who merges into it
    claims.json            {namespace: user}                     characters an animator works on (others: locked)
    deltas/<user>.json     {"user", "time", "seq", "base_version", "rigs": {ns: {...}}}
    history/               deltas already merged into the master

An animator opens the master, Joins, animates, and Publishes: their delta is every channel (curve per layer, or
static value) that differs from the master version they started from. Update brings in the others' newest deltas;
a channel changed by both is a conflict, settled by the claims (the character's owner wins) or by the animator.
The owner's Merge into master saves the master with every delta in, bumps its version and archives the deltas; the
others' next Update moves them onto the new version and keeps their unpublished work.
"""
import getpass
import hashlib
import json
import os
import shutil
import time

from .animation import AnimCurve


def default_user():
    return os.environ.get("RITMO_USER") or getpass.getuser() or "animator"


def _sig(obj):
    return hashlib.md5(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)                       # atomic: a reader never sees half a file


def _is_character(inst):
    r = inst.rig
    return not any(getattr(r, k, False) for k in ("is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig", "is_model_rig"))


class Collab:
    def __init__(self, scene, master_path, user=None):
        self.scene = scene
        self.master = os.path.abspath(master_path)
        self.user = user or default_user()
        self.dir = self.master + ".collab"
        self.base = {}              # (ns, layer, cid) -> signature, ("S", ns, cid) -> static value
        self.version = 0
        self.applied = {}           # other user -> seq applied
        self.seq = 0
        self.published = set()     # curves in my last publish (so deleting one of them travels too)

    # ------------------------------------------------------------------ shared files
    def _p(self, *a):
        return os.path.join(self.dir, *a)

    def master_info(self):
        return _read(self._p("master.json"), {"version": 0, "owner": None})

    def claims(self):
        return _read(self._p("claims.json"), {})

    def deltas(self):
        """{user: delta} of everyone (published, not merged yet)."""
        out = {}
        d = self._p("deltas")
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".json"):
                    x = _read(os.path.join(d, f), None)
                    if x:
                        out[x["user"]] = x
        return out

    # ------------------------------------------------------------------ state
    def _channels(self):
        """Every animated channel / static value of the characters: {key: (signature, payload)}."""
        out = {}
        for inst in self.scene.rigs:
            if not _is_character(inst):
                continue
            ns = inst.namespace
            for li, lc in enumerate(inst.layer_curves):
                for cid, c in lc.items():
                    d = c.to_dict()
                    out[(ns, li, cid)] = (_sig(d), d)
            keyed = inst.layer_curves[0] if inst.layer_curves else {}
            for cid, v in inst.static.items():
                if cid in keyed and keyed[cid].keys:
                    continue                              # a keyed channel: its static value is not used
                out[("S", ns, cid)] = (repr(round(float(v), 9)), float(v))
        return out

    def join(self):
        """Start from the master as it is in memory now (open the master first). Creates the shared folder."""
        os.makedirs(self._p("deltas"), exist_ok=True)
        info = self.master_info()
        if not os.path.exists(self._p("master.json")):
            info = {"version": 1, "owner": self.user, "updated": time.time()}
            _write(self._p("master.json"), info)
        self.version = int(info.get("version", 1))
        self.base = {k: v[0] for k, v in self._channels().items()}
        mine = self.deltas().get(self.user)
        self.seq = int(mine.get("seq", 0)) if mine else 0
        self.applied = {}
        if mine and int(mine.get("base_version", 0)) == self.version:
            # back on the shot: my published work comes back as mine (still mine to publish)
            for ns, d in mine.get("rigs", {}).items():
                inst = self._inst(ns, d, {"added": []})
                if inst is None:
                    continue
                for li, lc in d.get("curves", {}).items():
                    for cid, cd in lc.items():
                        self._set(inst, (ns, int(li), cid), cd)
                for cid, v in d.get("static", {}).items():
                    self._set(inst, ("S", ns, cid), v)
            self.published = {(ns, int(li), cid) for ns, d in mine.get("rigs", {}).items()
                              for li, lc in d.get("curves", {}).items() for cid, v in lc.items() if v is not None}
            self.scene.invalidate()
        return info

    def my_changes(self):
        """{ns: {"path", "curves": {layer: {cid: dict or None}}, "static": {cid: v}}} since the base."""
        cur = self._channels()
        rigs = {}
        for k, (sig, payload) in cur.items():
            if self.base.get(k) == sig:
                continue
            if k[0] == "S":
                _s, ns, cid = k
                rigs.setdefault(ns, {"curves": {}, "static": {}})["static"][cid] = payload
            else:
                ns, li, cid = k
                rigs.setdefault(ns, {"curves": {}, "static": {}})["curves"].setdefault(str(li), {})[cid] = payload
        for k in set(self.base) | self.published:       # curves deleted since the base / my last publish
            if k not in cur and k[0] != "S" and (self.base.get(k) is not None or k in self.published):
                ns, li, cid = k
                rigs.setdefault(ns, {"curves": {}, "static": {}})["curves"].setdefault(str(li), {})[cid] = None
        for ns, d in rigs.items():
            inst = next((r for r in self.scene.rigs if r.namespace == ns), None)
            d["path"] = getattr(inst, "path", None) if inst is not None else None
            d["source"] = getattr(inst, "source", None) if inst is not None else None
        return rigs

    def publish(self):
        """Write this animator's changes (all of them since the base) for the others. Returns channels sent."""
        ch = self.my_changes()
        self.published = {(ns, int(li), cid) for ns, d in ch.items() for li, lc in d["curves"].items()
                          for cid, v in lc.items() if v is not None}
        self.seq += 1
        _write(self._p("deltas", "%s.json" % _safe(self.user)),
               {"user": self.user, "time": time.time(), "seq": self.seq, "base_version": self.version, "rigs": ch})
        return sum(len(v) for d in ch.values() for v in d["curves"].values()) + sum(len(d["static"]) for d in ch.values())

    def pending(self):
        """Other animators' deltas newer than what this scene has, and whether the master moved on."""
        info = self.master_info()
        new = {u: d for u, d in self.deltas().items() if u != self.user and d.get("seq", 0) > self.applied.get(u, 0)}
        return new, int(info.get("version", 0)) > self.version

    # ------------------------------------------------------------------ apply
    def _inst(self, ns, d, report):
        inst = next((r for r in self.scene.rigs if r.namespace == ns), None)
        if inst is None and d.get("path") and os.path.exists(d["path"]):
            inst = self.scene.add_rig(d["path"], ns)          # a character the other animator added
            inst.source = d.get("source")
            report["added"].append(ns)
        return inst

    def apply_delta(self, delta, policy="claims", mine_wins=None):
        """Apply another animator's delta. policy: "claims" (the character's owner wins, else ask), "theirs",
        "mine". Returns {"applied": n, "conflicts": [(user, ns, key)], "added": [ns]} - conflicts are left as
        they are (mine) until resolve()."""
        claims = self.claims()
        cur = self._channels()
        report = {"applied": 0, "conflicts": [], "added": []}
        who = delta["user"]
        for ns, d in delta.get("rigs", {}).items():
            inst = self._inst(ns, d, report)
            if inst is None:
                continue
            items = [((ns, int(li), cid), cd) for li, lc in d.get("curves", {}).items() for cid, cd in lc.items()]
            items += [(("S", ns, cid), v) for cid, v in d.get("static", {}).items()]
            for key, payload in items:
                theirs_sig = (_sig(payload) if payload is not None else None) if key[0] != "S" else repr(round(float(payload), 9))
                mine_sig = cur.get(key, (None,))[0]
                changed_by_me = self.base.get(key) != mine_sig
                if changed_by_me and mine_sig != theirs_sig:
                    owner = claims.get(ns)
                    take = (policy == "theirs") or (policy == "claims" and owner == who)
                    keep = (policy == "mine") or (policy == "claims" and owner == self.user)
                    if not take:
                        if not keep:
                            report["conflicts"].append((who, ns, key, payload))
                        continue
                self._set(inst, key, payload)
                self.base[key] = theirs_sig                # theirs: not one of my changes
                report["applied"] += 1
        self.applied[who] = max(self.applied.get(who, 0), int(delta.get("seq", 0)))
        return report

    def resolve(self, conflicts, take_theirs):
        """Settle conflicts left by apply_delta: take theirs (or keep mine, which then wins in my next publish)."""
        n = 0
        for who, ns, key, payload in conflicts:
            if not take_theirs:
                continue
            inst = next((r for r in self.scene.rigs if r.namespace == ns), None)
            if inst is None:
                continue
            self._set(inst, key, payload)
            self.base[key] = (_sig(payload) if payload is not None else None) if key[0] != "S" else repr(round(float(payload), 9))
            n += 1
        if n:
            self.scene.invalidate()
        return n

    def _set(self, inst, key, payload):
        if key[0] == "S":
            inst.static[key[2]] = float(payload)
            return
        ns, li, cid = key
        while len(inst.layer_curves) <= li:
            inst.layer_curves.append({})
        if payload is None:
            inst.layer_curves[li].pop(cid, None)
        else:
            inst.layer_curves[li][cid] = AnimCurve.from_dict(payload)

    def update(self, policy="claims"):
        """Bring in the master's new version (keeping my unpublished work) and the others' new deltas."""
        self.scene.checkpoint()
        reports = {"applied": 0, "conflicts": [], "added": [], "master": False}
        new, master_moved = self.pending()
        if master_moved:
            reports["master"] = True
            self._rebase()
            new, _ = self.pending()
        for who, d in sorted(new.items(), key=lambda x: x[1].get("time", 0)):
            r = self.apply_delta(d, policy)
            reports["applied"] += r["applied"]; reports["conflicts"] += r["conflicts"]; reports["added"] += r["added"]
        self.scene.invalidate()
        return reports

    def _rebase(self):
        """The master was merged: take every channel I did not change from the new master; mine stay mine."""
        from .scene import Scene
        m = Scene()
        m.load(self.master)
        mc = {}
        for inst in m.rigs:
            if not _is_character(inst):
                continue
            for li, lc in enumerate(inst.layer_curves):
                for cid, c in lc.items():
                    d = c.to_dict(); mc[(inst.namespace, li, cid)] = (_sig(d), d)
            for cid, v in inst.static.items():
                mc[("S", inst.namespace, cid)] = (repr(round(float(v), 9)), float(v))
        cur = self._channels()
        for key, (sig, payload) in mc.items():
            ns = key[1] if key[0] == "S" else key[0]
            inst = next((r for r in self.scene.rigs if r.namespace == ns), None)
            if inst is None:
                continue
            if cur.get(key, (None,))[0] == self.base.get(key):        # untouched here: the master's value
                self._set(inst, key, payload)
                self.base[key] = sig
            elif cur.get(key, (None,))[0] == sig:
                self.base[key] = sig                               # my change is in the master already
        self.version = int(self.master_info().get("version", self.version))
        self.applied = {}

    # ------------------------------------------------------------------ master
    def is_owner(self):
        return self.master_info().get("owner") in (None, self.user)

    def set_owner(self, user=None):
        info = self.master_info()
        info["owner"] = user or self.user
        _write(self._p("master.json"), info)

    def merge_into_master(self, policy="claims"):
        """Owner: everyone's deltas into this scene, saved as the master (version + 1); deltas archived."""
        if not self.is_owner():
            raise PermissionError("only the master's owner (%s) merges" % self.master_info().get("owner"))
        rep = self.update(policy)
        rep["merged_users"] = sorted(self.deltas())
        self.scene.save(self.master)
        info = self.master_info()
        info["version"] = int(info.get("version", 1)) + 1
        info["updated"] = time.time()
        info["owner"] = info.get("owner") or self.user
        _write(self._p("master.json"), info)
        hist = self._p("history", "v%d" % (info["version"] - 1))
        os.makedirs(hist, exist_ok=True)
        for f in os.listdir(self._p("deltas")):
            shutil.move(self._p("deltas", f), os.path.join(hist, f))
        self.version = info["version"]
        self.base = {k: v[0] for k, v in self._channels().items()}
        self.applied = {}
        self.seq = 0
        return rep

    # ------------------------------------------------------------------ claims
    def claim(self, ns):
        c = self.claims()
        if c.get(ns) not in (None, self.user):
            raise PermissionError("%s is %s's" % (ns, c[ns]))
        c[ns] = self.user
        _write(self._p("claims.json"), c)

    def release(self, ns):
        c = self.claims()
        if c.get(ns) == self.user:
            del c[ns]
            _write(self._p("claims.json"), c)

    def locked_namespaces(self):
        """Characters claimed by someone else (not editable here)."""
        return {ns for ns, u in self.claims().items() if u != self.user}

    def changed_files_stamp(self):
        """Cheap stamp of the shared folder (polled by the window to show 'updates available')."""
        st = []
        for sub in ("master.json", "claims.json", "deltas"):
            p = self._p(sub)
            if os.path.isdir(p):
                st += [(f, os.path.getmtime(os.path.join(p, f))) for f in sorted(os.listdir(p))]
            elif os.path.exists(p):
                st.append((sub, os.path.getmtime(p)))
        return tuple(st)


def _safe(name):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
