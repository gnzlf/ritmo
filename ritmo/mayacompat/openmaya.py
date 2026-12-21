"""maya.OpenMaya / maya.api.OpenMaya: the math classes (MMatrix, MVector, MPoint, MEulerRotation, MTime,
MAngle...), MGlobal messages and MMessage callbacks (wired to toolanim events). Classes that need Maya's
dependency graph exist as names (so imports and constants work) and raise MayaCompatError when used."""
import math
import types

from . import MayaCompatError, note_unsupported


class _Const(int):
    """om.MFn.kAnimCurve, om.MSpace.kWorld ...: any k* constant is a distinct int."""


class _StubMeta(type):
    def __getattr__(cls, name):
        if name.startswith("k"):
            v = _Const(abs(hash((cls.__name__, name))) % 100000)
            setattr(cls, name, v)
            return v
        if name.startswith("__"):
            raise AttributeError(name)

        def missing(*a, **k):
            note_unsupported("%s.%s.%s" % (cls._modname, cls.__name__, name))
            raise MayaCompatError("%s.%s is not available in toolanim" % (cls.__name__, name))
        return missing


def _stub_class(modname, name):
    def init(self, *a, **k):
        note_unsupported("%s.%s" % (modname, name))
        raise MayaCompatError("%s.%s is not available in toolanim" % (modname, name))
    return _StubMeta(name, (object,), {"__init__": init, "_modname": modname})


def _stub_module(modname, members):
    m = types.ModuleType(modname)
    m.__dict__.update(members)

    def ga(name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name.startswith("M") or name[:1].isupper():
            c = _stub_class(modname, name)
            setattr(m, name, c)
            return c
        raise AttributeError(name)
    m.__getattr__ = ga
    return m


# ---------------------------------------------------------------------- math
class MVector:
    def __init__(self, x=0.0, y=0.0, z=0.0, *a):
        if isinstance(x, (MVector, MPoint, list, tuple)):
            x, y, z = x[0], x[1], x[2]
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __getitem__(self, i):
        return (self.x, self.y, self.z)[i]

    def __setitem__(self, i, v):
        setattr(self, "xyz"[i], float(v))

    def __len__(self):
        return 3

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __add__(self, o):
        return type(self)(self.x + o[0], self.y + o[1], self.z + o[2])

    def __sub__(self, o):
        return MVector(self.x - o[0], self.y - o[1], self.z - o[2])

    def __neg__(self):
        return type(self)(-self.x, -self.y, -self.z)

    def __mul__(self, o):
        if isinstance(o, MVector):
            return self.x * o.x + self.y * o.y + self.z * o.z
        if isinstance(o, MMatrix):
            r = o.transform((self.x, self.y, self.z, 0.0))
            return MVector(r[0], r[1], r[2])
        return type(self)(self.x * o, self.y * o, self.z * o)

    __rmul__ = __mul__

    def __truediv__(self, s):
        return type(self)(self.x / s, self.y / s, self.z / s)

    def __xor__(self, o):
        return MVector(self.y * o[2] - self.z * o[1], self.z * o[0] - self.x * o[2], self.x * o[1] - self.y * o[0])

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def normal(self):
        n = self.length() or 1.0
        return MVector(self.x / n, self.y / n, self.z / n)

    def normalize(self):
        n = self.length() or 1.0
        self.x /= n; self.y /= n; self.z /= n
        return self

    def angle(self, o):
        d = (self * MVector(o)) / ((self.length() * MVector(o).length()) or 1.0)
        return math.acos(max(-1.0, min(1.0, d)))

    def isEquivalent(self, o, tol=1e-10):
        return all(abs(a - b) <= tol for a, b in zip(self, o))

    def __eq__(self, o):
        try:
            return self.isEquivalent(o)
        except Exception:
            return False

    def __repr__(self):
        return "%s(%g, %g, %g)" % (type(self).__name__, self.x, self.y, self.z)


class MFloatVector(MVector):
    pass


class MPoint(MVector):
    def __init__(self, x=0.0, y=0.0, z=0.0, w=1.0):
        if isinstance(x, (MVector, list, tuple)):
            vals = list(x) + [1.0] * (4 - len(x))
            x, y, z, w = vals[:4]
        MVector.__init__(self, x, y, z)
        self.w = float(w)

    def __sub__(self, o):
        return MVector(self.x - o[0], self.y - o[1], self.z - o[2])

    def __add__(self, o):
        return MPoint(self.x + o[0], self.y + o[1], self.z + o[2])

    def __mul__(self, o):
        if isinstance(o, MMatrix):
            r = o.transform((self.x, self.y, self.z, self.w))
            return MPoint(r[0], r[1], r[2], r[3])
        return MPoint(self.x * o, self.y * o, self.z * o)

    def distanceTo(self, o):
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(self, o)))


class MFloatPoint(MPoint):
    pass


class MMatrix:
    """Row-major 4x4 like Maya (row vectors: p' = p * M)."""

    def __init__(self, m=None):
        if m is None:
            self._m = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
        elif isinstance(m, MMatrix):
            self._m = [r[:] for r in m._m]
        else:
            vals = [float(v) for row in m for v in (row if isinstance(row, (list, tuple)) else [row])]
            self._m = [vals[i * 4:(i + 1) * 4] for i in range(4)]

    def __getitem__(self, i):
        if isinstance(i, tuple):
            return self._m[i[0]][i[1]]
        return self._m[i // 4][i % 4]

    def __setitem__(self, i, v):
        if isinstance(i, tuple):
            self._m[i[0]][i[1]] = float(v)
        else:
            self._m[i // 4][i % 4] = float(v)

    def getElement(self, r, c):
        return self._m[r][c]

    def setElement(self, r, c, v):
        self._m[r][c] = float(v)

    def __len__(self):
        return 16

    def __iter__(self):
        return iter([v for r in self._m for v in r])

    def __mul__(self, o):
        if isinstance(o, MMatrix):
            a, b = self._m, o._m
            return MMatrix([[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)])
        return MMatrix([[v * o for v in r] for r in self._m])

    def transform(self, v):
        m = self._m
        return [sum(v[k] * m[k][j] for k in range(4)) for j in range(4)]

    def transpose(self):
        return MMatrix([[self._m[j][i] for j in range(4)] for i in range(4)])

    def inverse(self):
        import numpy as np
        return MMatrix(np.linalg.inv(np.asarray(self._m)).tolist())

    def det4x4(self):
        import numpy as np
        return float(np.linalg.det(np.asarray(self._m)))

    def isEquivalent(self, o, tol=1e-10):
        return all(abs(a - b) <= tol for a, b in zip(self, o))

    def __eq__(self, o):
        return isinstance(o, MMatrix) and self.isEquivalent(o)

    def __repr__(self):
        return "MMatrix(%s)" % [list(r) for r in self._m]


MMatrix.kIdentity = MMatrix()
MFloatMatrix = MMatrix


class MEulerRotation:
    kXYZ, kYZX, kZXY, kXZY, kYXZ, kZYX = range(6)

    def __init__(self, x=0.0, y=0.0, z=0.0, order=0):
        if isinstance(x, (MVector, list, tuple)):
            x, y, z = x[0], x[1], x[2]
        self.x, self.y, self.z, self.order = float(x), float(y), float(z), int(order)

    def __getitem__(self, i):
        return (self.x, self.y, self.z)[i]

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def asVector(self):
        return MVector(self.x, self.y, self.z)

    def asMatrix(self):
        from ..core import mathutil as mu
        return MMatrix(mu.euler_to_mat((self.x, self.y, self.z), self.order).tolist())

    def asQuaternion(self):
        from ..core import mathutil as mu
        return MQuaternion(*[float(v) for v in mu.mat_to_quat(mu.euler_to_mat((self.x, self.y, self.z), self.order))])

    def reorder(self, order):
        from ..core import mathutil as mu
        import numpy as np
        e = mu.rot3_to_euler(mu.euler_to_mat((self.x, self.y, self.z), self.order)[:3, :3], int(order))
        return MEulerRotation(*[float(v) for v in e], order=int(order))

    def closestSolution(self, other):
        return self

    def __repr__(self):
        return "MEulerRotation(%g, %g, %g, %d)" % (self.x, self.y, self.z, self.order)


def _euler_matrix(e):
    cx, sx, cy, sy, cz, sz = math.cos(e.x), math.sin(e.x), math.cos(e.y), math.sin(e.y), math.cos(e.z), math.sin(e.z)
    X = MMatrix([[1, 0, 0, 0], [0, cx, sx, 0], [0, -sx, cx, 0], [0, 0, 0, 1]])
    Y = MMatrix([[cy, 0, -sy, 0], [0, 1, 0, 0], [sy, 0, cy, 0], [0, 0, 0, 1]])
    Z = MMatrix([[cz, sz, 0, 0], [-sz, cz, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    mats = {"x": X, "y": Y, "z": Z}
    order = ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"][e.order]
    r = MMatrix()
    for a in order:
        r = r * mats[a]
    return r


class MQuaternion:
    def __init__(self, x=0.0, y=0.0, z=0.0, w=1.0):
        if isinstance(x, (list, tuple)):
            x, y, z, w = x
        self.x, self.y, self.z, self.w = float(x), float(y), float(z), float(w)

    def __getitem__(self, i):
        return (self.x, self.y, self.z, self.w)[i]

    def asMatrix(self):
        from ..core import mathutil as mu
        return MMatrix(mu.quat_to_mat((self.x, self.y, self.z, self.w)).tolist())

    def asEulerRotation(self):
        from ..core import mathutil as mu
        import numpy as np
        e = mu.rot3_to_euler(np.asarray(self.asMatrix()._m)[:3, :3], 0)
        return MEulerRotation(*e)

    def normal(self):
        n = math.sqrt(self.x ** 2 + self.y ** 2 + self.z ** 2 + self.w ** 2) or 1.0
        return MQuaternion(self.x / n, self.y / n, self.z / n, self.w / n)

    @staticmethod
    def slerp(a, b, t, *k):
        from ..core import mathutil as mu
        return MQuaternion(*[float(v) for v in mu.quat_slerp(tuple(a), tuple(b), t)])

    def __iter__(self):
        return iter((self.x, self.y, self.z, self.w))


class MTransformationMatrix:
    """translate / rotate / scale of a matrix (Maya: S * R * T, row vectors)."""
    kInvalid, kXYZ, kYZX, kZXY, kXZY, kYXZ, kZYX = 0, 1, 2, 3, 4, 5, 6

    def __init__(self, m=None):
        import numpy as np
        from ..core import mathutil as mu
        M = np.asarray((m._m if isinstance(m, MMatrix) else MMatrix(m)._m) if m is not None else np.eye(4), float)
        self._t, self._r, self._s = mu.decompose(M, 0)
        self._order = 0

    def _euler(self):
        return MEulerRotation(*[float(v) for v in self._r], order=self._order)

    def asMatrix(self, *a):
        from ..core import mathutil as mu
        return MMatrix(mu.compose(self._t, self._r, self._s, self._order).tolist())

    asMatrixInverse = lambda self: self.asMatrix().inverse()

    def translation(self, space=None):
        return MVector(*[float(v) for v in self._t])

    getTranslation = translation

    def setTranslation(self, v, space=None):
        self._t = [float(x) for x in v][:3]
        return self

    def rotation(self, asQuaternion=False):
        if asQuaternion:
            from ..core import mathutil as mu
            import numpy as np
            q = mu.mat_to_quat(mu.euler_to_mat(self._r, self._order))
            return MQuaternion(*[float(v) for v in q])
        return self._euler()

    eulerRotation = lambda self: self._euler()

    def setRotation(self, r, *a):
        import numpy as np
        from ..core import mathutil as mu
        if isinstance(r, MQuaternion):
            self._r = mu.rot3_to_euler(np.asarray(r.asMatrix()._m)[:3, :3], self._order)
        else:
            self._r = [float(x) for x in r][:3]
            if isinstance(r, MEulerRotation):
                self._order = r.order
        return self

    def rotateBy(self, r, space=None):
        e = self._euler()
        m = (r.asMatrix() if hasattr(r, "asMatrix") else MEulerRotation(r).asMatrix())
        import numpy as np
        from ..core import mathutil as mu
        R = np.asarray((_euler_matrix(e) * m)._m)[:3, :3]
        self._r = mu.rot3_to_euler(R, self._order)
        return self

    def scale(self, space=None):
        return [float(v) for v in self._s]

    def setScale(self, s, space=None):
        self._s = [float(x) for x in s][:3]
        return self

    def rotationOrder(self):
        return self._order + 1

    def reorderRotation(self, order):
        import numpy as np
        from ..core import mathutil as mu
        R = mu.euler_to_mat(self._r, self._order)[:3, :3]
        self._order = max(0, int(order) - 1)
        self._r = mu.rot3_to_euler(R, self._order)
        return self


class _Num(float):
    """A number that is also callable: API 1.0 calls t.value(), API 2.0 reads t.value."""
    def __call__(self, *a):
        return float(self)


class MTime:
    kSeconds, kMilliseconds, kFilm, kPALFrame, kNTSCFrame, kShowScan, kPALField, kNTSCField = 1, 2, 6, 7, 8, 5, 9, 10
    k24FPS, k25FPS, k30FPS, k48FPS, k50FPS, k60FPS = 6, 7, 8, 5, 9, 10
    _FPS = {1: 1.0, 2: 1000.0, 6: 24.0, 7: 25.0, 8: 30.0, 5: 48.0, 9: 50.0, 10: 60.0}

    def __init__(self, value=0.0, unit=None):
        self.unit = MTime.uiUnit() if unit is None else unit
        self._v = float(value)

    @staticmethod
    def uiUnit():
        from . import bridge
        fps = round(bridge.scene().fps)
        for k, v in MTime._FPS.items():
            if v == fps and k not in (1, 2):
                return k
        return 6

    @property
    def value(self):
        return _Num(self._v)

    @value.setter
    def value(self, v):
        self._v = float(v)

    def setValue(self, v):
        self._v = float(v)

    def asUnits(self, unit):
        return self._v / self._FPS.get(self.unit, 24.0) * self._FPS.get(unit, 24.0)

    def __float__(self):
        return self._v

    @property
    def value_(self):
        return self._v


class MAngle:
    kRadians, kDegrees = 1, 2

    def __init__(self, v=0.0, unit=1):
        self._r = math.radians(v) if unit == 2 else float(v)

    @staticmethod
    def uiUnit():
        return MAngle.kDegrees

    @staticmethod
    def uiToInternal(v):
        return math.radians(float(v))

    @staticmethod
    def internalToUI(v):
        return math.degrees(float(v))

    @property
    def value(self):
        return _Num(self._r)

    def asDegrees(self):
        return math.degrees(self._r)

    def asRadians(self):
        return self._r

    def asUnits(self, u):
        return self.asDegrees() if u == 2 else self._r


class MDistance:
    kCentimeters, kInches, kFeet, kMeters, kMillimeters = 6, 1, 2, 8, 7

    def __init__(self, v=0.0, unit=6):
        self._v = float(v)

    @staticmethod
    def uiUnit():
        return MDistance.kCentimeters

    @staticmethod
    def uiToInternal(v):
        return float(v)

    @staticmethod
    def internalToUI(v):
        return float(v)

    @property
    def value(self):
        return _Num(self._v)

    def asUnits(self, u):
        return self._v

    def asCentimeters(self):
        return self._v


class MColor(list):
    def __init__(self, c=(0.0, 0.0, 0.0, 1.0), *a):
        if a:
            c = (c,) + a
        c = list(c) + [1.0] * (4 - len(c))
        list.__init__(self, [float(x) for x in c[:4]])

    r = property(lambda s: s[0]); g = property(lambda s: s[1]); b = property(lambda s: s[2]); a = property(lambda s: s[3])


class _Array(list):
    def length(self):
        return len(self)

    def append(self, v):
        list.append(self, v)

    def setLength(self, n):
        del self[n:]
        self.extend([self._zero()] * (n - len(self)))

    def clear(self):
        del self[:]

    @staticmethod
    def _zero():
        return 0


class MDoubleArray(_Array):
    pass


class MIntArray(_Array):
    pass


class MPointArray(_Array):
    @staticmethod
    def _zero():
        return MPoint()


class MVectorArray(_Array):
    @staticmethod
    def _zero():
        return MVector()


MFloatArray = MDoubleArray
MFloatPointArray = MPointArray


class MSpace:
    kInvalid, kTransform, kPreTransform, kPostTransform, kWorld, kObject = 0, 1, 2, 3, 4, 2


class MGlobal:
    @staticmethod
    def displayWarning(msg):
        from . import cmds
        cmds.warning(msg)

    @staticmethod
    def displayError(msg):
        import sys
        sys.stderr.write("# Error: %s\n" % msg)

    @staticmethod
    def displayInfo(msg):
        print(msg)

    @staticmethod
    def mayaState():
        return 0

    kInteractive = 0

    @staticmethod
    def executeCommand(cmd, *a):
        from . import mel
        return mel.eval(cmd)

    @staticmethod
    def executePythonCommand(cmd, *a):
        exec(cmd, {"__name__": "__main__"})

    @staticmethod
    def getActiveSelectionList():
        from . import cmds
        s = MSelectionList()
        for n in cmds.ls(sl=True):
            s.add(n)
        return s


class MSelectionList:
    """Names only: enough for scripts that build a list and read the names back."""

    def __init__(self, other=None):
        self._items = list(other._items) if isinstance(other, MSelectionList) else []

    def add(self, name, *a):
        from . import cmds
        if not cmds.objExists(name):
            raise RuntimeError("(kInvalidParameter): Object does not exist")
        self._items.append(str(name))
        return self

    def length(self):
        return len(self._items)

    def isEmpty(self):
        return not self._items

    def getSelectionStrings(self, *a):
        return list(self._items)

    def clear(self):
        self._items = []

    def getDependNode(self, i, *a):
        if a and isinstance(a[0], MObject):          # API 1.0 fills the out argument
            a[0]._name = self._items[i]
            return None
        return MObject(self._items[i])

    def getDagPath(self, i, *a):
        if a and isinstance(a[0], MDagPath):
            a[0]._name = self._items[i]
            return None
        return MDagPath(self._items[i])

    def getPlug(self, i, *a):
        if a and isinstance(a[0], MPlug):
            a[0]._name = self._items[i]
            return None
        return MPlug(self._items[i])


class MObject:
    kNullObj = None

    def __init__(self, name=None):
        self._name = name.name if isinstance(name, MObject) else name

    def isNull(self):
        return self._name is None

    def hasFn(self, t):
        return False

    def apiType(self):
        return 0


MObject.kNullObj = MObject()


class MObjectHandle:
    def __init__(self, obj=None):
        self._obj = obj if obj is not None else MObject()

    def object(self):
        return self._obj

    def isValid(self):
        from . import cmds
        n = getattr(self._obj, "_name", None)
        return bool(n) and cmds.objExists(n)

    isAlive = isValid

    def hashCode(self):
        return hash(getattr(self._obj, "_name", None)) & 0x7FFFFFFF

    def __eq__(self, o):
        return isinstance(o, MObjectHandle) and getattr(o._obj, "_name", None) == getattr(self._obj, "_name", None)

    def __hash__(self):
        return self.hashCode()


class MPlug:
    """A plug by name ("ns:ctrl.translateX")."""

    def __init__(self, name=None, *a):
        self._name = getattr(name, "_name", name)

    def name(self):
        return self._name or ""

    def node(self):
        return MObject((self._name or "").split(".")[0])

    def partialName(self, *a, **k):
        attr = (self._name or "").split(".", 1)[-1]
        use_long = bool(a[5]) if len(a) > 5 else bool(k.get("useLongNames", True))
        from .bridge import LONG2SHORT
        return attr if use_long else LONG2SHORT.get(attr, attr)

    def isNull(self):
        return not self._name

    def asDouble(self, *a):
        from . import cmds
        return float(cmds.getAttr(self._name))

    asFloat = asDouble

    def asInt(self, *a):
        return int(round(self.asDouble()))

    def asBool(self, *a):
        return bool(self.asDouble())

    def setDouble(self, v):
        from . import cmds
        cmds.setAttr(self._name, v)

    setFloat = setDouble
    setInt = setDouble

    def isConnected(self):
        from . import cmds
        return bool(cmds.listConnections(self._name, s=True, d=False))

    def isKeyable(self):
        return True

    def isLocked(self):
        return False

    def __eq__(self, o):
        return isinstance(o, MPlug) and o._name == self._name

    def __hash__(self):
        return hash(self._name)


class MPlugArray(_Array):
    @staticmethod
    def _zero():
        return MPlug()


class MDagPath:
    def __init__(self, name=None):
        self._name = name

    def fullPathName(self):
        from . import cmds
        r = cmds.ls(self._name, long=True)
        return r[0] if r else self._name

    def partialPathName(self):
        return self._name

    def node(self):
        return MObject(self._name)

    def isValid(self):
        return self._name is not None

    def inclusiveMatrix(self):
        from . import cmds
        return MMatrix(cmds.xform(self._name, q=True, ws=True, m=True))


class MFnDependencyNode:
    def __init__(self, obj=None):
        self._name = getattr(obj, "_name", obj)

    def name(self):
        return self._name

    def typeName(self):
        from . import cmds
        return cmds.nodeType(self._name)

    def hasAttribute(self, a):
        from . import cmds
        return cmds.objExists("%s.%s" % (self._name, a))

    def setObject(self, obj):
        self._name = getattr(obj, "_name", obj)

    def findPlug(self, attr, *a):
        from . import cmds
        n = "%s.%s" % (self._name, getattr(attr, "_name", attr))
        if not cmds.objExists(n):
            raise RuntimeError("(kInvalidParameter): No plug %s" % n)
        return MPlug(n)

    def isFromReferencedFile(self):
        return True

    def uuid(self):
        from .bridge import node_uuid
        u = node_uuid(self._name) if self._name else None
        if u is None:
            raise RuntimeError("(kInvalidParameter): Object does not exist")
        return MUuid(u)

    @property
    def namespace(self):
        return self._name.rpartition(":")[0] if self._name else ""


class MUuid:
    def __init__(self, value=None):
        self._v = str(value or "")

    def asString(self):
        return self._v

    def valid(self):
        return bool(self._v)

    def __str__(self):
        return self._v

    def __eq__(self, o):
        return str(o) == self._v

    def __hash__(self):
        return hash(self._v)


class MFnDagNode(MFnDependencyNode):
    def fullPathName(self):
        return MDagPath(self._name).fullPathName()

    def partialPathName(self):
        return self._name


class MScriptUtil:
    def __init__(self, *a):
        self._v = 0.0

    def createFromDouble(self, *v):
        self._v = list(v) if len(v) > 1 else v[0]

    def asDoublePtr(self):
        return self

    @staticmethod
    def getDouble(p):
        return p._v if not isinstance(p._v, list) else p._v[0]


# ---------------------------------------------------------------------- messages: toolanim events
_CB = {}
_NEXT = [1]


def _add(event, fn, data=None):
    from . import ui
    cid = _NEXT[0]; _NEXT[0] += 1
    _CB[cid] = ui.add_job(event, (lambda *a: fn(data)) if event else fn)
    return cid


# callbacks fed by the scene's channel edits (core.scene.CHANGE_HOOKS): {id: (rig index, node, fn, data)} for
# MNodeMessage.addAttributeChangedCallback, {id: (fn, data)} for MAnimMessage.addAnimCurveEditedCallback
_ATTR_CB = {}
_CURVE_CB = {}


def _scene_changed(kind, ri, cids):
    """A value set or keys written on the toolanim scene -> Maya's attribute-changed / animCurve-edited
    callbacks, called right away as Maya does (during the setAttr, with its message, plug and client data)."""
    from . import bridge as B
    if kind == "value" and _ATTR_CB:
        for cid in cids:
            node, attr = cid.split(".", 1)
            plug = None
            for key, (cri, cnode, fn, data) in list(_ATTR_CB.items()):
                if cri != ri or cnode != node or key not in _ATTR_CB:
                    continue
                if plug is None:
                    plug = MPlug(B.plug_name(ri, cid))
                fn(MNodeMessage.kAttributeSet | MNodeMessage.kIncomingDirection, plug, MPlug(), data)
    elif kind == "keys" and _CURVE_CB:
        curves = [MObject(B.curve_name(ri, cid)) for cid in cids]
        if curves:
            for key, (fn, data) in list(_CURVE_CB.items()):
                if key in _CURVE_CB:
                    fn(curves, data)


def _hook_scene():
    from ..core import scene as core_scene
    if _scene_changed not in core_scene.CHANGE_HOOKS:
        core_scene.CHANGE_HOOKS.append(_scene_changed)


def _unhook_scene():
    if _ATTR_CB or _CURVE_CB:
        return
    from ..core import scene as core_scene
    if _scene_changed in core_scene.CHANGE_HOOKS:
        core_scene.CHANGE_HOOKS.remove(_scene_changed)


def _new_id():
    cid = _NEXT[0]; _NEXT[0] += 1
    return cid


class MMessage:
    @staticmethod
    def removeCallback(cid):
        from . import ui
        cid = int(cid) if not isinstance(cid, int) else cid
        if cid in _ATTR_CB or cid in _CURVE_CB:
            _ATTR_CB.pop(cid, None); _CURVE_CB.pop(cid, None)
            _unhook_scene()
            return
        ui.kill_job(_CB.pop(cid, None))

    @staticmethod
    def removeCallbacks(ids):
        for c in list(ids or []):
            MMessage.removeCallback(c)

    @staticmethod
    def currentCallbackId():
        return 0


class MSceneMessage(MMessage):
    kBeforeNew, kAfterNew, kBeforeOpen, kAfterOpen, kBeforeSave, kAfterSave, kSceneUpdate, kBeforeImport, \
        kAfterImport, kBeforeReference, kAfterReference, kMayaExiting, kBeforeRemoveReference, \
        kAfterRemoveReference, kAfterCreateReference, kAfterLoadReference, kAfterUnloadReference = range(17)
    _EV = {0: "BeforeNew", 1: "NewSceneOpened", 2: "BeforeOpen", 3: "SceneOpened", 4: "BeforeSave", 5: "SceneSaved",
           6: "SceneOpened", 11: "quitApplication"}

    @staticmethod
    def addCallback(msg, fn, data=None):
        return _add(MSceneMessage._EV.get(int(msg), "scene%d" % int(msg)), fn, data)

    @staticmethod
    def addCheckCallback(msg, fn, data=None):
        return _add("check%d" % int(msg), fn, data)


class MEventMessage(MMessage):
    @staticmethod
    def addEventCallback(event, fn, data=None):
        return _add(str(event), fn, data)

    @staticmethod
    def getEventNames():
        from .ui import EVENTS
        return sorted(EVENTS)


class MDGMessage(MMessage):
    @staticmethod
    def addTimeChangeCallback(fn, data=None):
        return _add("timeChanged", lambda d=None: fn(MTime(_frame()), data) if True else None)

    @staticmethod
    def addNodeAddedCallback(fn, *a):
        return _add("nodeAdded", fn)

    @staticmethod
    def addNodeRemovedCallback(fn, *a):
        return _add("nodeRemoved", fn)

    @staticmethod
    def addForceUpdateCallback(fn, data=None):
        return _add("timeChanged", fn, data)


def _frame():
    from . import bridge
    return bridge.scene().frame


class MNodeMessage(MMessage):
    kConnectionMade, kConnectionBroken, kAttributeEval, kAttributeSet, kAttributeLocked, kAttributeUnlocked, \
        kAttributeAdded, kAttributeRemoved, kAttributeRenamed, kAttributeKeyable, kAttributeUnkeyable, \
        kIncomingDirection, kAttributeArrayAdded, kAttributeArrayRemoved, kOtherPlugSet = \
        1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384

    @staticmethod
    def addAttributeChangedCallback(node, fn, data=None):
        """fn(msg, plug, otherPlug, clientData) whenever a channel of the node is set (viewport drag, Channel
        Box, setAttr, autokey), as in Maya."""
        from . import bridge as B
        hit = B.find_node(getattr(node, "_name", node) or "")
        if hit is None:
            raise RuntimeError("(kInvalidParameter): Object does not exist")
        cid = _new_id()
        _ATTR_CB[cid] = (hit[0], hit[1], fn, data)
        _hook_scene()
        return cid

    @staticmethod
    def addNodeDestroyedCallback(node, fn, data=None):
        return _add("nodeRemoved", lambda *a: fn(node, data))

    @staticmethod
    def addNameChangedCallback(node, fn, data=None):
        return _add("nameChanged", fn, data)

    @staticmethod
    def addNodeDirtyCallback(node, fn, data=None):
        return _add("nodeDirty", fn, data)

    @staticmethod
    def addNodePreRemovalCallback(node, fn, data=None):
        return _add("nodeRemoved", fn, data)

    @staticmethod
    def addNodeAboutToDeleteCallback(node, fn, data=None):
        return _add("nodeRemoved", fn, data)


class MModelMessage(MMessage):
    kActiveListModified = 0

    @staticmethod
    def addCallback(msg, fn, data=None):
        return _add("SelectionChanged", fn, data)


class MUserEventMessage(MMessage):
    @staticmethod
    def registerUserEvent(name):
        from .ui import EVENTS
        EVENTS.add(name)

    @staticmethod
    def isUserEvent(name):
        from .ui import EVENTS
        return name in EVENTS

    @staticmethod
    def postUserEvent(name, data=None):
        from .ui import fire
        fire(name, data)

    @staticmethod
    def addUserEventCallback(name, fn, data=None):
        return _add(name, fn, data)

    @staticmethod
    def deregisterUserEvent(name):
        return None


class MFn:
    kInvalid, kBase, kNamedObject, kDependencyNode, kDagNode, kTransform, kJoint, kMesh, kNurbsCurve, \
        kAnimCurve, kAnimCurveTimeToAngular, kAnimCurveTimeToDistance, kAnimCurveTimeToUnitless, kCamera, \
        kLocator, kConstraint, kAnimLayer, kSet, kShape = range(19)


class MFnNumericData:
    kInvalid, kBoolean, kByte, kChar, kShort, k2Short, k3Short, kLong, kInt, k2Long, k2Int, k3Long, k3Int, \
        kFloat, k2Float, k3Float, kDouble, k2Double, k3Double, k4Double, kAddr = range(21)


# ---------------------------------------------------------------------- meshes of the rigs (read only)
def _rig_mesh_of(path):
    from . import graphcmds as G
    name = path._name if isinstance(path, MDagPath) else str(path)
    m = G.rig_mesh(name)
    if m is None:
        raise RuntimeError("(kInvalidParameter): %s is not a mesh of a rig" % name)
    return m


class MFnMesh:
    def __init__(self, path):
        self._ri, self._mesh, self._mi = _rig_mesh_of(path)

    def _data(self):
        from . import bridge as B
        return B.scene().rigs[self._ri].rig.meshes[self._mi]

    @property
    def numVertices(self):
        return int(self._data()["n"])

    @property
    def numEdges(self):
        from . import graphwrap as W
        return len(W.edges_of(self._ri, self._mi))

    def getPoints(self, space=None):
        from . import graphcmds as G
        return MPointArray([MPoint(*map(float, p)) for p in G.mesh_points_now(self._ri, self._mi)])

    def getPoint(self, i, space=None):
        return self.getPoints(space)[i]

    def getTriangles(self):
        import numpy as np
        T = np.asarray(self._data()["tris"]).reshape(-1, 3)
        tf = self._data().get("tri_face")
        n = np.bincount(np.asarray(tf)) if tf is not None and len(tf) else np.ones(len(T), int)
        return MIntArray([int(x) for x in n]), MIntArray([int(x) for x in T.reshape(-1)])


class MItMeshEdge:
    def __init__(self, path, *a):
        from . import graphwrap as W
        ri, _m, mi = _rig_mesh_of(path)
        self._e = W.edges_of(ri, mi)
        self._i = 0

    def isDone(self):
        return self._i >= len(self._e)

    def next(self):
        self._i += 1

    def reset(self, *a):
        self._i = 0

    def index(self):
        return self._i

    def count(self):
        return len(self._e)

    def vertexId(self, k):
        return int(self._e[self._i][k])


_MEMBERS = {k: v for k, v in dict(globals()).items() if k.startswith("M") and isinstance(v, type)}
v1 = _stub_module("maya.OpenMaya", dict(_MEMBERS))
v2 = _stub_module("maya.api.OpenMaya", dict(_MEMBERS))
v2.maya_useNewAPI = True
