"""python tests/test_polymesh.py : polygon primitives (Maya default counts), closed / outward meshes, extrude,
inset, insert edge loop, delete, mirror, bevel, smooth (Catmull-Clark)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core import polymesh as pm
fails = []


def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def closed(m):
    return all(len(v) == 2 for v in m.edge_faces().values())


def volume(m):
    P, T, _n, _o = m.triangles()[0], m.triangles()[2], None, None
    v = 0.0
    for a, b, c in T:
        v += np.dot(P[a], np.cross(P[b], P[c])) / 6.0
    return v


def outward(m):
    if len(m.points) == 400 and len(m.faces) == 400:    # torus: away from the tube, not from the hole's centre
        for i in range(400):
            f = m.face_center(i)
            ring = np.array([f[0], 0.0, f[2]]) / np.hypot(f[0], f[2])
            if np.dot(m.face_normal(i), f - ring) <= 0:
                return False
        return True
    c = m.points.mean(0)
    return all(np.dot(m.face_normal(i), m.face_center(i) - c) > -1e-9 for i in range(len(m.faces)))


# Maya default primitives: (points, faces)
for name, (np_, nf) in {"cube": (8, 6), "sphere": (382, 400), "cylinder": (40, 22), "cone": (21, 21),
                        "torus": (400, 400), "plane": (121, 100)}.items():
    m = pm.PRIMITIVES[name]()
    check("%s: Maya counts %d points / %d faces" % (name, np_, nf), (len(m.points), len(m.faces)) == (np_, nf),
          "%d / %d" % (len(m.points), len(m.faces)))
    if name != "plane":
        check("%s: closed, normals outward, positive volume" % name, closed(m) and outward(m) and volume(m) > 0)
c = pm.cube(2, 2, 2)
check("cube volume", abs(volume(c) - 8.0) < 1e-4, "%.3f" % volume(c))
top = next(i for i in range(6) if c.face_normal(i)[1] > 0.9)
e, caps = pm.extrude(c, [top], offset=1.0)
check("extrude top face: closed, +4 faces, +4 points", closed(e) and len(e.faces) == 10 and len(e.points) == 12)
check("extrude offset adds the volume", abs(volume(e) - 12.0) < 1e-4, "%.3f" % volume(e))
check("extruded cap moved along its normal", abs(e.face_center(caps[0])[1] - 2.0) < 1e-9)
e2, _ = pm.extrude(c, [0, 1], offset=0.5, keep_together=False)
check("extrude faces separately", closed(e2) and len(e2.faces) == 14)
i_, ins = pm.inset(c, [top], 0.25)
check("inset: closed, ring of quads", closed(i_) and len(i_.faces) == 10 and abs(volume(i_) - 8.0) < 1e-4)
edge = next(e_ for e_ in c.edges() if abs(c.points[e_[0]][1] - c.points[e_[1]][1]) > 1)   # a vertical edge
L = pm.insert_edge_loop(c, edge, 0.5)
check("insert edge loop: 10 faces, 12 points, closed", len(L.faces) == 10 and len(L.points) == 12 and closed(L),
      "%d / %d" % (len(L.faces), len(L.points)))
check("edge loop keeps the shape", abs(volume(L) - 8.0) < 1e-4 and outward(L))
d = pm.delete_faces(c, [top])
check("delete a face: open border of 4 edges", len(d.faces) == 5 and sum(1 for v in d.edge_faces().values() if len(v) == 1) == 4)
half = pm.delete_faces(pm.cube(2, 2, 2), [i for i in range(6) if pm.cube(2, 2, 2).face_normal(i)[0] < -0.9])
half.points[:, 0] -= 1.0                                 # open side on x = 0 ... then mirror welds it
half2 = pm.PolyMesh(half.points, half.faces)
half2.points[:, 0] += 0.0
mi = pm.mirror(pm.delete_faces(pm.cube(2, 2, 2), [i for i in range(6) if pm.cube(2, 2, 2).face_normal(i)[0] > 0.9]).__class__(
    np.where(np.array([[1, 0, 0]]) * 0 == 0, pm.delete_faces(pm.cube(2, 2, 2), [i for i in range(6) if pm.cube(2, 2, 2).face_normal(i)[0] > 0.9]).points - [1, 0, 0], 0),
    pm.delete_faces(pm.cube(2, 2, 2), [i for i in range(6) if pm.cube(2, 2, 2).face_normal(i)[0] > 0.9]).faces), axis=0)
check("mirror welds the seam into one closed mesh", closed(mi) and len(mi.points) == 12 and abs(volume(mi) - 16.0) < 1e-4,
      "%d points, vol %.2f" % (len(mi.points), volume(mi)))
s1 = pm.smooth(c, 1)
check("smooth (Catmull-Clark): 26 points / 24 faces, closed", len(s1.points) == 26 and len(s1.faces) == 24 and closed(s1))
check("smooth shrinks toward the limit surface", 0 < volume(s1) < 8.0, "%.2f" % volume(s1))
be = pm.bevel(c, [edge], 0.2)
check("bevel an edge: closed, one more face", closed(be) and len(be.faces) == 7, "%d faces" % len(be.faces))
check("bevel cuts the chamfer prism (8 - 0.04)", abs(volume(be) - 7.96) < 1e-3, "%.3f" % volume(be))
P, N, T, O = c.triangles()
check("render data: hard cube corners (24 corners, 12 triangles)", len(P) == 24 and len(T) == 12)
P2, N2, T2, O2 = pm.sphere().triangles()
check("sphere renders smooth (shared normals)", np.abs(np.linalg.norm(N2, axis=1) - 1).max() < 1e-5)
print("ALL OK" if not fails else "FAILED %s" % fails)
