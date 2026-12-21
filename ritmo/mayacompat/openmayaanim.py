"""maya.OpenMayaAnim: MAnimControl (time and playback) and MAnimMessage. MFnAnimCurve exists for its
constants; using it on a curve raises MayaCompatError (use cmds.keyframe / keyTangent)."""
from .openmaya import _stub_module, _stub_class, MTime, _add, MMessage


class MAnimControl:
    @staticmethod
    def currentTime():
        from . import bridge
        return MTime(bridge.scene().frame)

    @staticmethod
    def setCurrentTime(t):
        from . import cmds
        cmds.currentTime(float(t.value() if hasattr(t, "value") else t), e=True)

    @staticmethod
    def minTime():
        from . import bridge
        return MTime(bridge.scene().start)

    @staticmethod
    def maxTime():
        from . import bridge
        return MTime(bridge.scene().end)

    animationStartTime = minTime
    animationEndTime = maxTime

    @staticmethod
    def isPlaying():
        from . import app
        a = app()
        return bool(a is not None and getattr(a, "playing", False))

    @staticmethod
    def playForward():
        from . import cmds
        cmds.play(state=True)

    @staticmethod
    def stop():
        from . import cmds
        cmds.play(state=False)

    @staticmethod
    def autoKeyMode():
        from . import cmds
        return 1 if cmds.autoKeyframe(q=True, state=True) else 0


class MAnimMessage(MMessage):
    @staticmethod
    def addAnimCurveEditedCallback(fn, data=None):
        """fn(editedCurves, clientData) when keys are written on the scene (autokey, Set Key), as in Maya."""
        from . import openmaya as om
        cid = om._new_id()
        om._CURVE_CB[cid] = (fn, data)
        om._hook_scene()
        return cid

    @staticmethod
    def addAnimKeyframeEditedCallback(fn, data=None):
        return MAnimMessage.addAnimCurveEditedCallback(fn, data)

    @staticmethod
    def addAnimKeyframeEditCheckCallback(fn, data=None):
        return _add("animCurveEditCheck", fn, data)


TANGENTS = ("global", "fixed", "linear", "flat", "smooth", "step", "slow", "fast", "clamped", "plateau",
            "stepnext", "auto")
_T2TOOL = {"global": "auto", "fixed": "spline", "linear": "linear", "flat": "flat", "smooth": "spline",
           "step": "step", "slow": "spline", "fast": "spline", "clamped": "clamped", "plateau": "auto",
           "stepnext": "step", "auto": "auto"}
_TOOL2T = {"auto": 11, "spline": 4, "linear": 2, "flat": 3, "step": 5, "clamped": 8}


class MFnAnimCurve:
    """An animCurve of the toolanim scene (a keyed channel on the active layer). Values in internal units
    (radians for angles), times in UI frames, as Maya's API."""

    def __init__(self, obj=None, *a):
        self._key = None
        if obj is not None:
            self.setObject(obj)

    def setObject(self, obj):
        from . import bridge
        name = getattr(obj, "_name", obj)
        hit = bridge.find_curve(name) if name else None
        if hit is None and name:
            p = bridge.find_plug(name)
            if p is not None and bridge.curve(*p) is not None:
                hit = p
        if hit is None:
            raise RuntimeError("(kInvalidParameter): Object is incompatible with this method")
        self._key = hit

    def _c(self):
        from . import bridge
        return bridge.curve(*self._key, create=True)

    def name(self):
        from . import bridge
        return bridge.curve_name(*self._key)

    def numKeys(self):
        return len(self._c().keys)

    numKeyframes = numKeys

    def input(self, i):
        return MTime(self._c().keys[i].t)

    def time(self, i):
        return self.input(i)

    def value(self, i):
        return self._c().keys[i].v

    def setValue(self, i, v, *a):
        c = self._c()
        c.keys[i].v = float(v)
        c.recompute()
        from . import bridge
        bridge.scene().invalidate()

    def setInput(self, i, t, *a):
        c = self._c()
        c.keys[i].t = float(t.value() if hasattr(t, "value") else t)
        c._sync(); c.recompute()

    def find(self, t, *a):
        tt = float(t.value() if hasattr(t, "value") else t)
        for i, k in enumerate(self._c().keys):
            if abs(k.t - tt) < 1e-6:
                return i
        return None

    def findClosest(self, t, *a):
        tt = float(t.value() if hasattr(t, "value") else t)
        ks = self._c().keys
        return min(range(len(ks)), key=lambda i: abs(ks[i].t - tt)) if ks else 0

    def evaluate(self, t, *a):
        tt = float(t.value() if hasattr(t, "value") else t)
        return float(self._c().evaluate(tt))

    def addKey(self, t, v, itt=None, ott=None, *a):
        tt = float(t.value() if hasattr(t, "value") else t)
        tool = _T2TOOL.get(TANGENTS[ott], None) if isinstance(ott, int) and 0 <= ott < len(TANGENTS) else None
        self._c().set_key(tt, float(v), tool)
        return self.find(tt)

    def remove(self, i, *a):
        c = self._c()
        c.remove_key(c.keys[i].t)

    def inTangentType(self, i):
        return _TOOL2T.get(self._c().keys[i].itype, 11)

    def outTangentType(self, i):
        return _TOOL2T.get(self._c().keys[i].otype, 11)

    def setInTangentType(self, i, t, *a):
        c = self._c(); c.keys[i].itype = _T2TOOL.get(TANGENTS[t], "auto"); c.recompute()

    def setOutTangentType(self, i, t, *a):
        c = self._c(); c.keys[i].otype = _T2TOOL.get(TANGENTS[t], "auto"); c.recompute()

    def isWeighted(self):
        return False

    @property
    def isWeighted_(self):
        return False

    def isStatic(self):
        ks = self._c().keys
        return all(abs(k.v - ks[0].v) < 1e-9 for k in ks)

    def preInfinityType(self):
        return ("constant", "linear", "cycle", "cycleRelative", "oscillate").index(self._c().pre) if self._c().pre in ("constant", "linear", "cycle", "cycleRelative", "oscillate") else 0

    def postInfinityType(self):
        return ("constant", "linear", "cycle", "cycleRelative", "oscillate").index(self._c().post) if self._c().post in ("constant", "linear", "cycle", "cycleRelative", "oscillate") else 0

    def animCurveType(self):
        from . import bridge
        return {"animCurveTA": 0, "animCurveTL": 1, "animCurveTU": 3}[bridge.curve_type(*self._key)]

    def isUnitlessInput(self):
        return False

    def isTimeInput(self):
        return True

    def isBreakdown(self, i):
        return False

    def setIsBreakdown(self, i, on, *a):
        return None

    def getDestinations(self, arr=None, *a):
        """Plugs this curve drives: API 1.0 fills `arr`, 2.0 returns the list."""
        from .openmaya import MPlug
        from . import bridge
        plugs = [MPlug(bridge.plug_name(*self._key))]
        if arr is not None and hasattr(arr, "append"):
            for p in plugs:
                arr.append(p)
            return None
        return plugs

    def object(self):
        from .openmaya import MObject
        return MObject(self.name())

    def tangentsLocked(self, i):
        return not self._c().keys[i].broken

    def weightsLocked(self, i):
        return True

    def getTangentXY(self, i, in_tangent):
        k = self._c().keys[i]
        s = k.islope if in_tangent else k.oslope
        return (1.0, s)

    def getTangentAngleWeight(self, i, in_tangent):
        import math
        k = self._c().keys[i]
        s = k.islope if in_tangent else k.oslope
        from .openmaya import MAngle
        return (MAngle(math.atan(s)), 1.0)


for i, k in enumerate("kTangent" + ("StepNext" if t == "stepnext" else t[:1].upper() + t[1:]) for t in TANGENTS):
    setattr(MFnAnimCurve, k, i)
for i, k in enumerate(("kConstant", "kLinear", "kCycle", "kCycleRelative", "kOscillate")):
    setattr(MFnAnimCurve, k, i)
for i, k in enumerate(("kAnimCurveTA", "kAnimCurveTL", "kAnimCurveTT", "kAnimCurveTU")):
    setattr(MFnAnimCurve, k, i)

class MFnAnimCurve2(MFnAnimCurve):
    """maya.api.OpenMayaAnim.MFnAnimCurve: same, with Python 2.0 API properties."""
    numKeys = property(lambda self: len(self._c().keys))
    numKeyframes = numKeys
    isWeighted = property(lambda self: False)
    isStatic = property(lambda self: MFnAnimCurve.isStatic(self))
    animCurveType = property(lambda self: MFnAnimCurve.animCurveType(self))
    preInfinityType = property(lambda self: MFnAnimCurve.preInfinityType(self))
    postInfinityType = property(lambda self: MFnAnimCurve.postInfinityType(self))
    isUnitlessInput = property(lambda self: False)
    isTimeInput = property(lambda self: True)

    def isBreakdown(self, i):
        return False


MFnAnimCurve2.__name__ = "MFnAnimCurve"
for _k in dir(MFnAnimCurve):
    if _k.startswith("k"):
        setattr(MFnAnimCurve2, _k, getattr(MFnAnimCurve, _k))

_M = {"MAnimControl": MAnimControl, "MAnimMessage": MAnimMessage}
v1 = _stub_module("maya.OpenMayaAnim", dict(_M, MFnAnimCurve=MFnAnimCurve))
v2 = _stub_module("maya.api.OpenMayaAnim", dict(_M, MFnAnimCurve=MFnAnimCurve2))
