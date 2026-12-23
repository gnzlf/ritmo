"""Builds a toolanim crowd in Cinema 4D (run it there: Extensions > User Scripts > Run Script, or open it in the
Script Manager and press Execute).

Written by toolanim (Crowd > Export Crowd for Cinema 4D). It needs the "abc" folder next to it. What it makes:

    <crowd>                 null
      Placement             Python Effector: puts one clone on every agent, with the agent's character
      Characters            Cloner; its children are the characters: one per variant, clip and time step
      Agents                one null per agent: move, turn, scale, hide or delete it; its User Data picks the character

Everything stays procedural: add effectors after Placement, replace the Cloner's children, or switch Placement off
and use the Cloner in any other mode (Grid, Object...).
"""
import json
import os

import c4d

DATA = json.loads("{}")  # toolanim: crowd data
SEP = " | "
ALEMBIC = getattr(c4d, "Oalembicgenerator", 1028083)

EFFECTOR = r'''import c4d
from c4d.modules import mograph as mo

# toolanim crowd: one clone per null under "Agents". User Data: 1 = Agents, 2 = Characters (the Cloner).
SEP = " | "


def children(o):
    out = []
    o = o.GetDown() if o else None
    while o:
        out.append(o)
        o = o.GetNext()
    return out


def main():
    md = mo.GeGetMoData(op)
    if md is None:
        return False
    agents, cloner = children(op[c4d.ID_USERDATA, 1]), op[c4d.ID_USERDATA, 2]
    chars = children(cloner)
    if not chars:
        return True
    order, steps = [], {}                      # children by "variant | clip", in the order they come
    for i, ch in enumerate(chars):
        k = ch.GetName().rsplit(SEP, 1)[0]
        if k not in steps:
            order.append(k)
            steps[k] = []
        steps[k].append(i)
    n = md.GetCount()
    mats, clones, flags = md.GetArray(c4d.MODATA_MATRIX), md.GetArray(c4d.MODATA_CLONE), md.GetArray(c4d.MODATA_FLAGS)
    inv = ~cloner.GetMg()
    for i in range(n):
        a = agents[i] if i < len(agents) else None
        if a is None or a.GetEditorMode() == c4d.MODE_OFF:
            flags[i] &= ~c4d.MOGENFLAG_CLONE_ON
            continue
        flags[i] |= c4d.MOGENFLAG_CLONE_ON
        mats[i] = inv * a.GetMg()
        pick = steps[order[int(a[c4d.ID_USERDATA, 1] or 0) % len(order)]]
        child = pick[int(a[c4d.ID_USERDATA, 2] or 0) % len(pick)]
        clones[i] = (child + 0.5) / len(chars)
    md.SetArray(c4d.MODATA_MATRIX, mats, False)
    md.SetArray(c4d.MODATA_CLONE, clones, False)
    md.SetArray(c4d.MODATA_FLAGS, flags, False)
    return True
'''


def folder():
    """Where the abc files are: next to this script, where toolanim wrote them, or where the user says."""
    tries = [DATA.get("folder", "")]
    try:
        tries.insert(0, os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    for d in tries:
        if d and os.path.exists(os.path.join(d, "abc", "probe.abc")):
            return d
    d = c4d.storage.LoadDialog(title="Folder of the crowd exported by toolanim", flags=c4d.FILESELECT_DIRECTORY)
    if d and os.path.exists(os.path.join(d, "abc", "probe.abc")):
        return d
    return None


def walk(o):
    while o:
        yield o
        for x in walk(o.GetDown()):
            yield x
        o = o.GetNext()


def generators(o):
    """The Alembic generators in o and under it."""
    out = [o] if o.CheckType(ALEMBIC) else []
    return out + [x for x in walk(o.GetDown()) if x.CheckType(ALEMBIC)]


def load(path):
    """Top objects of an Alembic file, in a document of their own (returned too: it must stay alive)."""
    d = c4d.documents.LoadDocument(path, c4d.SCENEFILTER_OBJECTS, None)
    if d is None:
        raise RuntimeError("Cinema 4D could not read %s" % path)
    return d, d.GetObjects()


class ImportScale(object):
    """Alembic files read at 1 unit = 1 cm (toolanim's unit) whatever was used last; put back afterwards."""

    def __enter__(self):
        self.imp = self.old = None
        try:
            plug = c4d.plugins.FindPlugin(c4d.FORMAT_ABCIMPORT, c4d.PLUGINTYPE_SCENELOADER)
            got = {}
            if plug and plug.Message(c4d.MSG_RETRIEVEPRIVATEDATA, got) and got.get("imexporter"):
                self.imp = got["imexporter"]
                self.old = self.imp[c4d.ABCIMPORT_SCALE]
                s = c4d.UnitScaleData()
                s.SetUnitScale(1.0, c4d.DOCUMENT_UNIT_CM)
                self.imp[c4d.ABCIMPORT_SCALE] = s
        except Exception as e:
            print("toolanim crowd: import scale not set (%s)" % e)
        return self

    def __exit__(self, *a):
        if self.imp is not None and self.old is not None:
            self.imp[c4d.ABCIMPORT_SCALE] = self.old


def play(gen, frames, fps, speed=1.0):
    """Loop a generator, `frames` ahead."""
    gen[c4d.ALEMBIC_USE_ANIMATION] = True
    gen[c4d.ALEMBIC_INTERPOLATION] = False
    gen[c4d.ALEMBIC_ANIMATION_MODE] = c4d.ALEMBIC_ANIMATION_MODE_LOOP
    gen[c4d.ALEMBIC_ANIMATION_SPEED] = float(speed)
    gen[c4d.ALEMBIC_ANIMATION_OFFSET] = c4d.BaseTime(float(frames) / fps)


def probe(d):
    """How this Cinema 4D reads Alembic, measured with a triangle whose point 0 is (frame + 10, 0, 1): (x sign,
    z sign, scale, offset sign). If it cannot be measured, what Cinema 4D 2027.1 gave: z mirrored, a
    positive offset delays the animation."""
    fps, n = 25, DATA["probe_frames"]
    try:
        doc, top = load(os.path.join(d, "abc", "probe.abc"))
        gen = generators(top[0])[0]
        doc.SetFps(fps)

        def read(frame, ahead):
            play(gen, ahead, fps)
            gen.Message(c4d.MSG_UPDATE)
            doc.SetTime(c4d.BaseTime(frame, fps))
            doc.ExecutePasses(None, True, True, True, c4d.BUILDFLAGS_NONE)
            o = gen.GetCache() or gen
            while o is not None and not o.CheckType(c4d.Opoint):
                o = o.GetDeformCache() or o.GetCache() or o.GetDown()
            return gen.GetMg() * o.GetPoint(0)
        p = read(0, 0)
        k = abs(p.z)
        sx, sz = (1 if p.x > 0 else -1), (1 if p.z > 0 else -1)

        def at(frame, ahead):
            return int(round(abs(read(frame, ahead).x) / k)) - 10
        sign = 1 if at(5, 3) == 8 else -1 if at(5, 3) == 2 else 0
        loops = at(n + 3, 0) == 3
        print("toolanim crowd: Alembic check: x %+d, z %+d, scale %g, offset %+d, loop %s"
              % (sx, sz, k, sign, "ok" if loops else "reads frame %d instead of 3" % at(n + 3, 0)))
        return sx, sz, k, sign or -1
    except Exception as e:
        print("toolanim crowd: Alembic check not possible (%s), using the usual values" % e)
        return 1, -1, 1.0, -1


def matrix(M, sx, sz, k):
    """A toolanim / Maya matrix (16 numbers, row vectors, right handed) in Cinema 4D's axes."""
    s = (sx, 1, sz)
    r = [[M[i * 4 + j] * s[j] * (s[i] if i < 3 else k) for j in range(3)] for i in range(4)]
    return c4d.Matrix(c4d.Vector(*r[3]), c4d.Vector(*r[0]), c4d.Vector(*r[1]), c4d.Vector(*r[2]))


def user_data(o, name, dtype, cycle=None, value=None):
    bc = c4d.GetCustomDataTypeDefault(dtype)
    bc[c4d.DESC_NAME] = bc[c4d.DESC_SHORT_NAME] = name
    if cycle is not None:
        items = c4d.BaseContainer()
        for i, t in enumerate(cycle):
            items[i] = t
        bc[c4d.DESC_CUSTOMGUI] = c4d.CUSTOMGUI_CYCLE
        bc[c4d.DESC_CYCLE] = items
    did = o.AddUserData(bc)
    if value is not None:
        o[did] = value
    return did


def make_materials(doc):
    out = []
    for m in DATA["materials"]:
        mat = c4d.BaseMaterial(c4d.Mmaterial)
        mat.SetName(m["name"])
        mat[c4d.MATERIAL_COLOR_COLOR] = c4d.Vector(*m["color"])
        if m.get("texture"):
            sh = c4d.BaseShader(c4d.Xbitmap)
            sh[c4d.BITMAPSHADER_FILENAME] = str(m["texture"])
            mat[c4d.MATERIAL_COLOR_SHADER] = sh
            mat.InsertShader(sh)
        if m.get("alpha", 1.0) < 0.999:
            mat[c4d.MATERIAL_USE_TRANSPARENCY] = True
            mat[c4d.MATERIAL_TRANSPARENCY_BRIGHTNESS] = 1.0 - m["alpha"]
        doc.InsertMaterial(mat)
        doc.AddUndo(c4d.UNDOTYPE_NEW, mat)
        out.append(mat)
    return out


def dress(o, mesh_materials, mats):
    """Smooth shading and the material of each mesh (found by the name toolanim gave it)."""
    for g in generators(o):
        ident = [x for x in str(g[c4d.ALEMBIC_IDENTIFIER] or "").split("/") if x]
        mi = next((mesh_materials[x] for x in [g.GetName()] + ident if x in mesh_materials), None)
        if mi is None:
            continue
        if g.GetTag(c4d.Tphong) is None:
            t = g.MakeTag(c4d.Tphong)
            t[c4d.PHONGTAG_PHONG_ANGLELIMIT] = True
            t[c4d.PHONGTAG_PHONG_ANGLE] = c4d.utils.DegToRad(60.0)
        t = g.MakeTag(c4d.Ttexture)
        t[c4d.TEXTURETAG_MATERIAL] = mats[mi]
        t[c4d.TEXTURETAG_PROJECTION] = c4d.TEXTURETAG_PROJECTION_UVW


def build(doc, d):
    fps = DATA["fps"]
    empty = doc.GetFirstObject() is None
    root = c4d.BaseObject(c4d.Onull)
    root.SetName(DATA["name"])
    effector = c4d.BaseObject(c4d.Omgpython)
    effector.SetName("Placement")
    cloner = c4d.BaseObject(c4d.Omgcloner)
    cloner.SetName("Characters")
    agents = c4d.BaseObject(c4d.Onull)
    agents.SetName("Agents")

    with ImportScale():
        sx, sz, k, sign = probe(d)
        mats = make_materials(doc)
        for p in DATA["pairs"]:
            abc, top = load(os.path.join(d, "abc", p["file"]))
            for st in p["steps"]:
                ch = c4d.BaseObject(c4d.Onull)
                ch.SetName(p["name"] + SEP + st["name"])
                for o in top:
                    c = o.GetClone(c4d.COPYFLAGS_NONE)
                    c.InsertUnderLast(ch)
                    for g in generators(c):
                        # toolanim shows frame (F - 1) * speed + offset of the clip at frame F
                        play(g, sign * ((st["offset"] - st["speed"]) % p["frames"]), fps, st["speed"])
                dress(ch, p["meshes"], mats)
                ch.InsertUnderLast(cloner)

    names = [p["name"] for p in DATA["pairs"]]
    for a in DATA["agents"]:
        n = c4d.BaseObject(c4d.Onull)
        n.SetName("agent_%04d" % a["id"])
        user_data(n, "Character", c4d.DTYPE_LONG, names, a["pair"])
        user_data(n, "Time step", c4d.DTYPE_LONG, None, a["step"])
        n.SetMg(matrix(a["M"], sx, sz, k))
        n.InsertUnderLast(agents)

    cloner[c4d.ID_MG_MOTIONGENERATOR_MODE] = c4d.ID_MG_MOTIONGENERATOR_MODE_LINEAR
    cloner[c4d.MG_LINEAR_COUNT] = len(DATA["agents"])
    cloner[c4d.MGCLONER_MODE] = c4d.MGCLONER_MODE_ITERATE
    cloner[c4d.MGCLONER_VOLUMEINSTANCES_MODE] = c4d.MGCLONER_VOLUMEINSTANCES_MODE_RENDERMULTIINSTANCE
    user_data(effector, "Agents", c4d.DTYPE_BASELISTLINK)
    user_data(effector, "Characters", c4d.DTYPE_BASELISTLINK)
    effector[c4d.OEPYTHON_MODE] = c4d.OEPYTHON_MODE_FULLCONTROL
    effector[c4d.OEPYTHON_FRAME] = True
    effector[c4d.OEPYTHON_STRING] = EFFECTOR

    for o in (effector, cloner, agents):
        o.InsertUnderLast(root)
    doc.InsertObject(root)
    doc.AddUndo(c4d.UNDOTYPE_NEW, root)
    effector[c4d.ID_USERDATA, 1] = agents            # links need objects that are in the document
    effector[c4d.ID_USERDATA, 2] = cloner
    lst = c4d.InExcludeData()
    lst.InsertObject(effector, 1)
    cloner[c4d.ID_MG_MOTIONGENERATOR_EFFECTORLIST] = lst

    if empty:                                        # a new scene takes the shot's fps and range
        doc.SetFps(int(round(fps)))
        a, b = (c4d.BaseTime(f, int(round(fps))) for f in DATA["range"])
        doc.SetMinTime(a)
        doc.SetMaxTime(b)
        doc.SetLoopMinTime(a)
        doc.SetLoopMaxTime(b)
        doc.SetTime(a)
    elif abs(doc.GetFps() - fps) > 1e-3:
        print("toolanim crowd: the crowd is at %g fps and this scene at %g" % (fps, doc.GetFps()))
    doc.SetActiveObject(root)
    print("toolanim crowd: %d agents, %d characters" % (len(DATA["agents"]), len(cloner.GetChildren())))


def main():
    d = folder()
    if d is None:
        return
    doc = c4d.documents.GetActiveDocument()
    doc.StartUndo()
    try:
        build(doc, d)
    except Exception as e:
        c4d.gui.MessageDialog("The crowd could not be built:\n%s: %s" % (type(e).__name__, e))
        raise
    finally:
        doc.EndUndo()
        c4d.EventAdd()


if __name__ == "__main__":
    main()
