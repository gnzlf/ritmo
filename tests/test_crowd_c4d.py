"""python tests/test_crowd_c4d.py [outdir] : crowd for Cinema 4D. Invented box people, no rig needed; outdir keeps the
export (crowd_prueba.py + abc). Cinema 4D itself is not needed: its module is replaced by stand-ins, so what is
checked is toolanim's side (one file per rig, places, clips and moments), not how Cinema 4D plays it."""
import math, os, sys, tempfile, types
from unittest.mock import MagicMock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core import crowd as cr
from ritmo.io import alembic, crowd_c4d
fails = []


def check(name, cond, extra=""):
    print("%-60s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


# ---------------------------------------------------------------- an invented crowd
C = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)])
T = np.array([[0,1,3],[0,3,2],[4,6,7],[4,7,5],[0,4,5],[0,5,1],[2,3,7],[2,7,6],[0,2,6],[0,6,4],[1,5,7],[1,7,3]])
SKIN, DARK = {"name": "skin", "color": [.85, .6, .45]}, {"name": "dark", "color": [.08, .08, .1]}
RIGS = {"Red": (1.0, {"name": "red_shirt", "color": [.8, .08, .06]}), "Blue": (.75, {"name": "blue_shirt", "color": [.08, .2, .8]})}


def rot(P, piv, ax, a):
    c, s = math.cos(a), math.sin(a)
    return (P - piv) @ np.array([[1,0,0],[0,c,s],[0,-s,c]] if ax == 0 else [[c,s,0],[-s,c,0],[0,0,1]]) + piv


def person(h, clip, k, n):
    """Front is +Z; the left arm (+X) waves."""
    w = math.sin(2 * math.pi * k / n); b = lambda c, s: C * s + c
    walk = clip == "walk"
    parts = [("body", b((0,110,0),(40,60,22)), 0),
             ("legL", rot(b((11,40,0),(15,80,16)), np.array([11,80,0]), 0, .6*w if walk else 0), 1),
             ("legR", rot(b((-11,40,0),(15,80,16)), np.array([-11,80,0]), 0, -.6*w if walk else 0), 1),
             ("armR", rot(b((-27,112,0),(11,56,12)), np.array([-27,138,0]), 0, .6*w if walk else 0), 0),
             ("armL", rot(b((27,112,0),(11,56,12)), np.array([27,138,0]), 0 if walk else 2, -.6*w if walk else 2.6+.4*w), 0),
             ("head", b((0,160,0),(26,30,26)), 2), ("nose", b((0,160,17),(6,6,10)), 1)]
    return [(nm, P * [1, h, 1], m) for nm, P, m in parts]


def shading(m):
    return {"materials": [m], "uv": C[:, :2] + .5, "triUV": T, "triMat": np.zeros(12, int)}


def bake(src, clip, progress=None):
    h, shirt = RIGS[src["name"]]; n = clip["end"] - clip["start"] + 1
    fr = [person(h, clip["name"], k, n) for k in range(n)]
    return {"nf": n, "meshes": [{"name": fr[0][i][0], "mi": i, "n": 8, "tris": T.reshape(-1),
                                 "P": np.array([f[i][1] for f in fr], np.float32),
                                 "shading": shading([shirt, DARK, SKIN][fr[0][i][2]])} for i in range(7)]}


cr.bake = bake
cr._rig = lambda p: types.SimpleNamespace(
    meshes=[{"tris": T, "tri_face": np.arange(12), "n": 8, "shading": shading(DARK)} for _ in range(7)])
s = Scene(); s.start, s.end, s.fps = 1, 96, 24
c = cr.data(s)
c["sources"] = [{"name": v, "rig": v, "maya": None} for v in RIGS]
c["clips"] = [{"name": "walk", "start": 1, "end": 24, "values": {}}, {"name": "wave", "start": 1, "end": 32, "values": {}}]
cr.add_agents(s, [((i - 3.5) * 120, 0, -j * 140) for j in range(4) for i in range(8)], yaws=[math.radians(25)] * 32,
              offset_range=(0, 31), scale_range=(.95, 1.05), seed=5)
c["agents"].append({"id": 33, "source": 0, "clip": 1, "offset": 0, "speed": 1.0,
                    "M": cr.agent_matrix((-420, 0, 260), math.radians(90)).reshape(-1).tolist()})
c["agents"][4]["speed"] = 0.8                        # one of them slower
out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else tempfile.mkdtemp()
os.makedirs(out, exist_ok=True)
path = os.path.join(out, "crowd_prueba.py")
r = crowd_c4d.export(s, path)
files = sorted(f for f in os.listdir(os.path.join(out, "abc")) if f != "probe.abc")
check("one Alembic per rig", r["rigs"] == 2 and len(files) == 2, str(files))


# ---------------------------------------------------------------- the script, with stand-ins for Cinema 4D
class Vec(np.ndarray):
    def __new__(cls, *a): return np.array(a, float).view(cls)
    x, y, z = (property(lambda self, i=i: float(self[i])) for i in range(3))


class Mat:
    def __init__(self, off=(0, 0, 0), v1=(1, 0, 0), v2=(0, 1, 0), v3=(0, 0, 1)):
        self.m = np.identity(4); self.m[3, :3] = off; self.m[0, :3] = v1; self.m[1, :3] = v2; self.m[2, :3] = v3
    def _new(self, m): r = Mat(); r.m = m; return r
    def __invert__(self): return self._new(np.linalg.inv(self.m))
    def __mul__(self, o): return self._new(o.m @ self.m) if isinstance(o, Mat) else Vec(*(np.r_[o, 1] @ self.m)[:3])


class Obj:
    def __init__(self, t=0):
        self.t, self.d, self.kids, self.up, self.name, self.tags, self.ud, self.mg, self.ed = t, {}, [], None, "", [], 0, Mat(), 2
    def __getitem__(self, k): return self.d.get(k)
    def __setitem__(self, k, v): self.d[k] = v
    def SetName(self, n): self.name = n
    def GetName(self): return self.name
    def CheckType(self, t): return self.t == t
    def GetDown(self): return self.kids[0] if self.kids else None
    def GetNext(self): i = self.up.kids.index(self) if self.up else -1; return self.up.kids[i + 1] if 0 <= i < len(self.up.kids) - 1 else None
    def GetChildren(self): return self.kids
    def Remove(self): self.up = None
    def InsertUnderLast(self, p): p.kids.append(self); self.up = p
    def GetTag(self, t): return None
    def MakeTag(self, t): self.tags.append(Obj(t)); return self.tags[-1]
    def InsertShader(self, x): pass
    def InsertTrackSorted(self, t): pass
    def AddUserData(self, bc): self.ud += 1; return ("ud", self.ud)
    def SetMg(self, m): self.mg = m
    def SetMl(self, m): self.mg = m
    def GetMg(self): return self.mg
    def GetEditorMode(self): return self.ed
    SetEditorMode = SetRenderMode = lambda self, m: None
    def GetClone(self, f=0):
        o = Obj(self.t); o.name, o.d, o.tags = self.name, dict(self.d), list(self.tags)
        for k in self.kids: k.GetClone().InsertUnderLast(o)
        return o


def run(mode, way):
    """Runs the exported script; {object name: object} of what it builds and the clip frame every clone shows."""
    c4d = MagicMock()
    c4d.BaseObject = c4d.BaseMaterial = c4d.BaseShader = Obj
    c4d.Vector, c4d.Matrix = Vec, Mat
    c4d.BaseTime = lambda a=0.0, b=1.0: a / b
    c4d.ID_USERDATA, c4d.MODE_OFF, c4d.MOGENFLAG_CLONE_ON, c4d.MOGENFLAG_TIMESET, c4d.Oalembicgenerator = "ud", 1, 1, 32, 77
    docm = MagicMock(); docm.GetFirstObject.return_value = None; docm.InsertObject = lambda o: tops.append(o)
    c4d.documents.GetActiveDocument.return_value = docm
    tops, now = [], [0.0]

    def LoadDocument(p, f, t):
        d, rt = MagicMock(), Obj()
        for o, _k in alembic.Archive(p).walk():
            if "Xform" in (o.schema or ""):
                g = Obj(77); g.name = o.name; g.InsertUnderLast(rt)
        d.GetObjects.return_value = list(rt.kids)
        return d
    c4d.documents.LoadDocument = LoadDocument
    mograph = c4d.modules.mograph
    sys.modules.update({"c4d": c4d, "c4d.modules": c4d.modules, "c4d.modules.mograph": mograph})
    src = open(path, encoding="utf-8").read().replace('MODE = "auto"', 'MODE = "%s"' % mode, 1)
    ns = {"__name__": "crowd_script", "__file__": path}
    exec(compile(src, path, "exec"), ns)
    ns["probe_time"], ns["probe_axes"] = lambda d: way, lambda d: (1, -1, 1.0)
    ns["main"]()
    root = tops[0]
    by = {k.name: k for k in root.kids}
    eff, cloner = by["Placement"], by["Crowd"]
    fd = MagicMock(); fd.GetTime.return_value.Get = lambda: now[0]

    def at(frame):
        now[0] = frame / 24.0
        n = cloner[c4d.MG_LINEAR_COUNT]
        arr = {c4d.MODATA_MATRIX: [Mat()] * n, c4d.MODATA_CLONE: [0.0] * n, c4d.MODATA_FLAGS: [0] * n, c4d.MODATA_TIME: [0.0] * n}
        md = MagicMock(); md.GetCount.return_value = n; md.GetArray = lambda k: list(arr[k])
        md.SetArray = lambda k, v, f: arr.__setitem__(k, v)
        mograph.GeGetMoData = lambda o: md
        g = {"op": eff, "doc": fd}
        exec(compile(eff[c4d.OEPYTHON_STRING], "effector", "exec"), g); g["main"]()
        res = []
        for M, cl, fl, tm in zip(*(arr[k] for k in (c4d.MODATA_MATRIX, c4d.MODATA_CLONE, c4d.MODATA_FLAGS, c4d.MODATA_TIME))):
            ch = cloner.kids[int(cl * len(cloner.kids))]
            if way:
                rig, f = ch, frame + tm / way[1] * 24
            else:
                g = {"op": ch, "doc": fd}
                exec(compile(ch[c4d.OPYTHON_CODE], "step", "exec"), g)
                rig = g["main"](); f = rig.kids[0][c4d.ALEMBIC_ANIMATION_FRAME] * 24
            res.append((rig, f, M, fl & 1))
        return res
    return ns["DATA"], by, at


def same(D, at, frame, tol=0):
    """Every clone: its agent's rig, place and frame of the file."""
    bad = 0
    for a, (rig, f, M, on) in zip(sorted(c["agents"], key=lambda a: a["id"]), at(frame)):
        clip = c["clips"][a["clip"]]
        st, n = D["rigs"][[x["name"] for x in D["rigs"]].index(c["sources"][a["source"]]["name"])]["clips"][str(a["clip"])]
        d = abs(math.floor(f + 1e-6) - st - cr.agent_frame(a, clip, frame)); d = min(d, n - d)
        S = np.diag([1, 1, -1, 1.0])
        ok = rig.name == c["sources"][a["source"]]["name"] and (st - .01 <= f < st + n) and np.allclose(
            M.m, S @ np.array(a["M"]).reshape(4, 4) @ S, atol=1e-4)
        bad += not (ok and on and (d < 1e-3 or (tol and a["speed"] != 1.0) or d <= tol))
    return bad == 0


for way in (("file", 1.0), ("track", -24.0)):
    D, by, at = run("auto", way)
    check("time mode (%s): rigs once, in the Cloner, with materials" % way[0], [k.name for k in by["Crowd"].kids] == ["Red", "Blue"]
          and all(any(t["x"] is None for t in g.tags) for k in by["Crowd"].kids for g in k.kids) and "Rigs" not in by)
    check("time mode (%s): every clone as in toolanim" % way[0], all(same(D, at, f) for f in (1, 10, 57, 96)))
by["Agents"].kids[0].ed = 1
check("a hidden agent hides its clone", at(5)[0][3] == 0 and at(5)[1][3] == 1)
D, by, at = run("auto", None)
check("steps mode: rigs once, under Rigs", [k.name for k in by["Rigs"].kids] == ["Red", "Blue"])
check("steps mode: every clone as in toolanim, offsets rounded", all(same(D, at, f, 2) for f in (1, 10, 57, 96)),
      "%d steps" % len(by["Crowd"].kids))

# the caches: each clip where the script looks for it
A = alembic.Archive(os.path.join(out, "abc", D["rigs"][1]["file"]))
P = next(o for o, _k in A.walk() if o.name == "armLShape").props[".geom"].children["P"]
ok = all(np.allclose(A.read(P, st + k), next(m for m in bake({"name": "Blue"}, c["clips"][int(ci)])["meshes"] if m["name"] == "armL")["P"][k], atol=1e-3)
         for ci, (st, n) in D["rigs"][1]["clips"].items() for k in range(n))
check("clips one after the other in the rig's file", ok and P.nsamples == D["rigs"][1]["frames"] == 56)
print("ALL OK" if not fails else "FAILED %s" % fails)
sys.exit(1 if fails else 0)
