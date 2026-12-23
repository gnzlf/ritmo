"""Builds a toolanim crowd in Cinema 4D (run it there: Extensions > User Scripts > Run Script, or open it in the
Script Manager and press Execute).

Written by toolanim (Crowd > Export Crowd for Cinema 4D). It needs the "abc" folder next to it: one file per rig,
with that rig's clips one after the other. Each rig is in the scene once, and that one gets the materials:

    <crowd>                 null
      Placement             Python Effector: puts one clone on every agent, in its rig, clip and moment
      Crowd                 Cloner
      Agents                one null per agent: move, turn, scale, hide or delete it; its User Data has the rig,
                            clip, time offset and speed

How each clone shows its own moment (MODE):
    "time"    the rigs are the Cloner's children and every clone has its own time. Exact; every clone is computed.
    "steps"   the rigs are under "Rigs" and the Cloner repeats a few moments of each (at most STEPS per rig and
              clip), made on the fly from the rig, materials included. Offsets are rounded; light with many agents.
    "auto"    "time" if this Cinema 4D can do it with Alembic (measured on a small file), else "steps".
"""
import json
import os

import c4d

MODE = "auto"
STEPS = 12
DATA = json.loads("{}")  # toolanim: crowd data
ALEMBIC = getattr(c4d, "Oalembicgenerator", 1028083)

# what toolanim shows at scene frame F: frame (F - 1) * speed + offset of the clip, in a loop
COMMON = r'''import json
import math

import c4d
from c4d.modules import mograph as mo

FPS = @FPS@


def file_frame(start, frames, offset, speed):
    now = doc.GetTime().Get() * FPS
    return start + int(math.floor((now - 1) * speed + offset + 1e-4)) % frames


def file_time(*clip):
    """In seconds, a little after the frame starts: rounding must not show the one before."""
    return (file_frame(*clip) + 0.25) / FPS
'''

EFFECTOR = COMMON + r'''
CLIPS = json.loads(@CLIPS@)    # per rig: {clip: [first frame in the file, frames]}
CHILD = json.loads(@STEPS@)    # "steps": rig, clip, offset, speed of each child of the Cloner; "time": null
TIME = @TIME@                  # "time": value of the clones' time offset for one second


def children(o):
    out = []
    o = o.GetDown() if o else None
    while o:
        out.append(o)
        o = o.GetNext()
    return out


def nearest(rig, clip, offset):
    frames = CLIPS[rig][str(clip)][1]
    best = None
    for i, (r, c, o, _s) in enumerate(CHILD):
        if r == rig and c == clip:
            d = abs(o - offset) % frames
            d = min(d, frames - d)
            if best is None or d < best[0]:
                best = (d, i)
    return best[1] if best else 0


def main():
    md = mo.GeGetMoData(op)
    if md is None:
        return False
    agents, cloner = children(op[c4d.ID_USERDATA, 1]), op[c4d.ID_USERDATA, 2]
    count = len(children(cloner))
    if not count:
        return True
    now = doc.GetTime().Get()
    mats, clones = md.GetArray(c4d.MODATA_MATRIX), md.GetArray(c4d.MODATA_CLONE)
    flags, times = md.GetArray(c4d.MODATA_FLAGS), md.GetArray(c4d.MODATA_TIME)
    inv, picked = ~cloner.GetMg(), {}
    for i in range(md.GetCount()):
        a = agents[i] if i < len(agents) else None
        if a is None or a.GetEditorMode() == c4d.MODE_OFF:
            flags[i] &= ~c4d.MOGENFLAG_CLONE_ON
            continue
        flags[i] |= c4d.MOGENFLAG_CLONE_ON
        mats[i] = inv * a.GetMg()
        rig = int(a[c4d.ID_USERDATA, 1] or 0) % len(CLIPS)
        clip = int(a[c4d.ID_USERDATA, 2] or 0)
        if str(clip) not in CLIPS[rig]:              # this rig was not exported with that clip: its first one
            clip = int(sorted(CLIPS[rig], key=int)[0])
        offset, speed = int(a[c4d.ID_USERDATA, 3] or 0), float(a[c4d.ID_USERDATA, 4] or 0.0)
        start, frames = CLIPS[rig][str(clip)]
        if CHILD is None:
            child = rig
            flags[i] |= c4d.MOGENFLAG_TIMESET
            times[i] = (file_time(start, frames, offset, speed) - now) * TIME
        else:
            key = (rig, clip, offset % frames)
            if key not in picked:
                picked[key] = nearest(*key)
            child = picked[key]
        clones[i] = (child + 0.5) / count
    md.SetArray(c4d.MODATA_MATRIX, mats, False)
    md.SetArray(c4d.MODATA_CLONE, clones, False)
    md.SetArray(c4d.MODATA_FLAGS, flags, False)
    if CHILD is None:
        md.SetArray(c4d.MODATA_TIME, times, False)
    return True
'''

# one moment of a rig: a copy of it, with its materials, at its own frame of the file
STEP = COMMON + r'''
START, FRAMES, OFFSET, SPEED = @STEP@


def generators(o):
    out = []
    while o:
        if o.CheckType(@ALEMBIC@):
            out.append(o)
        out += generators(o.GetDown())
        o = o.GetNext()
    return out


def main():
    rig = op[c4d.ID_USERDATA, 1]
    if rig is None:
        return None
    c = rig.GetClone(c4d.COPYFLAGS_NONE)
    c.SetMl(c4d.Matrix())
    t = c4d.BaseTime(file_time(START, FRAMES, OFFSET, SPEED))
    for g in generators(c):
        g[c4d.ALEMBIC_USE_ANIMATION] = False
        g[c4d.ALEMBIC_ANIMATION_FRAME] = t
    return c
'''

PROBE = r'''import c4d
from c4d.modules import mograph as mo


def main():
    md = mo.GeGetMoData(op)
    if md is None:
        return False
    n = md.GetCount()
    md.SetArray(c4d.MODATA_MATRIX, [c4d.Matrix()] * n, False)
    md.SetArray(c4d.MODATA_FLAGS, [f | c4d.MOGENFLAG_TIMESET for f in md.GetArray(c4d.MODATA_FLAGS)], False)
    md.SetArray(c4d.MODATA_TIME, [op[c4d.ID_USERDATA, 1]] * n, False)
    return True
'''


def fill(code, **values):
    values.setdefault("FPS", repr(float(DATA["fps"])))
    values.setdefault("ALEMBIC", repr(int(ALEMBIC)))
    for k, v in values.items():
        code = code.replace("@%s@" % k, v)
    return code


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


def key_frame(gen, seconds):
    """Animate the generator's Frame with two linear keys (frame = time), as an alternative to its own playback:
    a track is what the Cloner's documentation says it can offset."""
    gen[c4d.ALEMBIC_USE_ANIMATION] = False
    tr = c4d.CTrack(gen, c4d.DescID(c4d.DescLevel(c4d.ALEMBIC_ANIMATION_FRAME, c4d.DTYPE_TIME, 0)))
    gen.InsertTrackSorted(tr)
    curve = tr.GetCurve()
    for t in (0.0, float(seconds)):
        k = curve.AddKey(c4d.BaseTime(t))["key"]
        k.SetGeData(curve, c4d.BaseTime(t))
        k.SetInterpolation(curve, c4d.CINTERPOLATION_LINEAR)


def play_file(gen, seconds, how):
    """Frame of the file = time of the scene, whichever way the Cloner can offset."""
    gen[c4d.ALEMBIC_INTERPOLATION] = False
    if how == "track":
        key_frame(gen, seconds)
        return
    gen[c4d.ALEMBIC_USE_ANIMATION] = True
    gen[c4d.ALEMBIC_ANIMATION_MODE] = c4d.ALEMBIC_ANIMATION_MODE_PLAY
    gen[c4d.ALEMBIC_ANIMATION_SPEED] = 1.0
    gen[c4d.ALEMBIC_ANIMATION_OFFSET] = c4d.BaseTime(0.0)


def shown(o):
    """Points of the first mesh that o shows (through generators), or None."""
    while o is not None:
        if o.CheckType(c4d.Opoint) and o.GetPointCount():
            return o.GetAllPoints()
        for x in (o.GetDeformCache(), o.GetCache(), o.GetDown()):
            p = shown(x) if x is not None else None
            if p:
                return p
        o = o.GetNext()
    return None


def refresh(doc, frame, fps):
    doc.SetTime(c4d.BaseTime(float(frame) / fps))
    doc.ExecutePasses(None, True, True, True, c4d.BUILDFLAGS_NONE)


def make_cloner(count, code, mode):
    cloner = c4d.BaseObject(c4d.Omgcloner)
    cloner[c4d.ID_MG_MOTIONGENERATOR_MODE] = c4d.ID_MG_MOTIONGENERATOR_MODE_LINEAR
    cloner[c4d.MG_LINEAR_COUNT] = count
    cloner[c4d.MGCLONER_MODE] = c4d.MGCLONER_MODE_ITERATE
    cloner[c4d.MGCLONER_VOLUMEINSTANCES_MODE] = mode
    effector = c4d.BaseObject(c4d.Omgpython)
    effector[c4d.OEPYTHON_MODE] = c4d.OEPYTHON_MODE_FULLCONTROL
    effector[c4d.OEPYTHON_FRAME] = True
    effector[c4d.OEPYTHON_STRING] = code
    return cloner, effector


def use_effector(cloner, effector):
    lst = c4d.InExcludeData()
    lst.InsertObject(effector, 1)
    cloner[c4d.ID_MG_MOTIONGENERATOR_EFFECTORLIST] = lst


def probe_axes(d):
    """(x sign, z sign, scale) of this Cinema 4D's Alembic import, read from a triangle whose point 0 is
    (frame + 10, 0, 1). If it cannot be read: z mirrored, as Cinema 4D 2027.1 does."""
    try:
        doc, top = load(os.path.join(d, "abc", "probe.abc"))
        g = generators(top[0])[0]
        refresh(doc, 0, 25)
        p = g.GetMg() * shown(g)[0]
        r = (1 if p.x > 0 else -1), (1 if p.z > 0 else -1), abs(p.z)
        print("toolanim crowd: Alembic check: x %+d, z %+d, scale %g" % r)
        return r
    except Exception as e:
        print("toolanim crowd: Alembic check not possible (%s), using the usual values" % e)
        return 1, -1, 1.0


def probe_time(d):
    """Can a Cloner give each clone its own time of an Alembic file? (how the file is played, value of the time
    offset for one second), or None."""
    fps, at, ahead = 25.0, 5, 3
    for how in ("file", "track"):
        try:
            doc, top = load(os.path.join(d, "abc", "probe.abc"))
            doc.SetFps(int(fps))
            null = c4d.BaseObject(c4d.Onull)
            for o in top:
                o.Remove()
                o.InsertUnderLast(null)
                for g in generators(o):
                    play_file(g, DATA["probe_frames"] / fps, how)
            cloner, eff = make_cloner(1, PROBE, c4d.MGCLONER_VOLUMEINSTANCES_MODE_NONE)
            null.InsertUnder(cloner)
            user_data(eff, "Time", c4d.DTYPE_REAL)
            doc.InsertObject(eff)
            doc.InsertObject(cloner)
            use_effector(cloner, eff)

            def frame(value):
                eff[c4d.ID_USERDATA, 1] = float(value)
                cloner.Message(c4d.MSG_UPDATE)
                refresh(doc, at + 1, fps)
                refresh(doc, at, fps)
                p = shown(cloner.GetCache())
                return int(round(abs(p[0].x / p[0].z))) - 10 if p else None
            zero, sec, frm = frame(0.0), frame(ahead / fps), frame(float(ahead))
            print("toolanim crowd: time check (%s): frame %s shows %s; %g s more, %s; %d more, %s"
                  % (how, at, zero, ahead / fps, sec, ahead, frm))
            if zero != at:
                continue
            for got, one in ((sec, 1.0), (frm, fps)):
                if got in (at + ahead, at - ahead):
                    return how, one if got > at else -one
        except Exception as e:
            print("toolanim crowd: time check (%s) not possible: %s: %s" % (how, type(e).__name__, e))
    return None


def time_steps(limit):
    """Moments the "steps" mode shows: [rig, clip, offset, speed], at most `limit` per rig and clip (0 = all)."""
    by = {}
    for a in DATA["agents"]:
        n = DATA["rigs"][a["rig"]]["clips"][str(a["clip"])][1]
        by.setdefault((a["rig"], a["clip"], n), set()).add((a["offset"] % n, a["speed"]))
    out = []
    for (r, c, n), uses in sorted(by.items()):
        if limit and len(uses) > limit:
            sp = round(sum(s for _o, s in uses) / len(uses), 4)
            m = min(limit, n)
            uses = set((int(round((int(round(o * m / float(n))) % m) * n / float(m))), sp) for o, _s in uses)
        out += [[r, c, o, s] for o, s in sorted(uses)]
    return out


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
    agents = c4d.BaseObject(c4d.Onull)
    agents.SetName("Agents")

    rigs = []
    with ImportScale():
        sx, sz, k = probe_axes(d)
        way = probe_time(d) if MODE != "steps" else None
        if MODE == "time" and way is None:
            raise RuntimeError('this Cinema 4D cannot offset Alembic in a Cloner: use MODE = "steps"')
        mats = make_materials(doc)
        for r in DATA["rigs"]:
            _abc, top = load(os.path.join(d, "abc", r["file"]))
            null = c4d.BaseObject(c4d.Onull)
            null.SetName(r["name"])
            for o in top:
                o.Remove()
                o.InsertUnderLast(null)
                for g in generators(o):
                    play_file(g, r["frames"] / fps, way[0] if way else "file")
            dress(null, r["meshes"], mats)
            rigs.append(null)

    clips = "%r" % json.dumps([r["clips"] for r in DATA["rigs"]])
    steps = None if way else time_steps(STEPS)
    code = fill(EFFECTOR, CLIPS=clips, STEPS="%r" % json.dumps(steps), TIME=repr(way[1] if way else 0.0))
    cloner, effector = make_cloner(len(DATA["agents"]), code, c4d.MGCLONER_VOLUMEINSTANCES_MODE_NONE if way
                                   else c4d.MGCLONER_VOLUMEINSTANCES_MODE_RENDERMULTIINSTANCE)
    effector.SetName("Placement")
    cloner.SetName("Crowd")
    names = [r["name"] for r in DATA["rigs"]]
    holder, links = None, []
    if way:
        for r in rigs:
            r.InsertUnderLast(cloner)
    else:
        holder = c4d.BaseObject(c4d.Onull)
        holder.SetName("Rigs")
        holder.SetEditorMode(c4d.MODE_OFF)           # only their copies in the Cloner are seen
        holder.SetRenderMode(c4d.MODE_OFF)
        for r in rigs:
            r.InsertUnderLast(holder)
        for r, c, o, sp in steps:
            g = c4d.BaseObject(getattr(c4d, "Opython", 1023866))
            g.SetName("%s | %s | +%d" % (names[r], DATA["clips"][c], o))
            start, frames = DATA["rigs"][r]["clips"][str(c)]
            g[c4d.OPYTHON_CODE] = fill(STEP, STEP=repr((start, frames, o, sp)))
            g[c4d.OPYTHON_OPTIMIZE] = False          # built again on every frame
            user_data(g, "Rig", c4d.DTYPE_BASELISTLINK)
            g.InsertUnderLast(cloner)
            links.append((g, rigs[r]))

    for a in DATA["agents"]:
        n = c4d.BaseObject(c4d.Onull)
        n.SetName("agent_%04d" % a["id"])
        user_data(n, "Rig", c4d.DTYPE_LONG, names, a["rig"])
        user_data(n, "Clip", c4d.DTYPE_LONG, DATA["clips"], a["clip"])
        user_data(n, "Time offset", c4d.DTYPE_LONG, None, a["offset"])
        user_data(n, "Speed", c4d.DTYPE_REAL, None, a["speed"])
        n.SetMg(matrix(a["M"], sx, sz, k))
        n.InsertUnderLast(agents)

    user_data(effector, "Agents", c4d.DTYPE_BASELISTLINK)
    user_data(effector, "Crowd", c4d.DTYPE_BASELISTLINK)
    for o in (effector, holder, cloner, agents):
        if o is not None:
            o.InsertUnderLast(root)
    doc.InsertObject(root)
    doc.AddUndo(c4d.UNDOTYPE_NEW, root)
    effector[c4d.ID_USERDATA, 1] = agents            # links need objects that are in the document
    effector[c4d.ID_USERDATA, 2] = cloner
    for g, r in links:
        g[c4d.ID_USERDATA, 1] = r
    use_effector(cloner, effector)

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
    print("toolanim crowd: %d agents, %d rigs, mode %s" % (len(DATA["agents"]), len(rigs), "time (%s, %g)" % way if way
                                                          else "steps (%d)" % len(steps)))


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
