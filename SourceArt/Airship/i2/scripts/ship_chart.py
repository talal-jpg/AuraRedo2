"""Flank chart for the airship hull: rays in the (y, z) plane of each station x toward an axis point
(x, side * 1.5, 0.3), angle phi (0 = horizontal outward, + = up), like round 3's FlankChart."""
import math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import ship_scene as S

AY, AZ = 1.5, 0.3


def bvh_from(obs, face_mask=None):
    verts, polys, off = [], [], 0
    for k, ob in enumerate(obs):
        me = ob.data
        vs = np.zeros(len(me.vertices) * 3); me.vertices.foreach_get('co', vs)
        verts.extend(Vector(v) for v in vs.reshape(-1, 3))
        m = face_mask[k] if face_mask is not None else None
        for i, p in enumerate(me.polygons):
            if m is None or m[i]:
                polys.append(tuple(off + v for v in p.vertices))
        off += len(me.vertices)
    return BVHTree.FromPolygons(verts, polys)


class Chart:
    def __init__(self, skin, obst, xs, phis_deg, side=1, clear=0.45):
        self.side = side
        self.xs = np.asarray(xs, float)
        self.phd = np.asarray(phis_deg, float)
        self.ph = np.radians(self.phd)
        nx, nphi = len(self.xs), len(self.ph)
        self.P = np.full((nx, nphi, 3), np.nan)
        self.N = np.full((nx, nphi, 3), np.nan)
        self.hit = np.zeros((nx, nphi), bool)
        self.cov = np.zeros((nx, nphi), bool)
        self.skin, self.obst = skin, obst
        for i, x in enumerate(self.xs):
            ax = Vector((x, side * AY, AZ))
            for j, p in enumerate(self.ph):
                d = Vector((0.0, side * math.cos(p), math.sin(p)))
                o = ax + d * 20.0
                loc, nrm, idx, dist = skin.ray_cast(o, -d, 20.0)
                if loc is None:
                    continue
                if nrm.dot(d) < 0:
                    nrm = -nrm
                self.hit[i, j] = True
                self.P[i, j] = loc
                self.N[i, j] = nrm
                lo, no, io, do = obst.ray_cast(o, -d, 20.0)
                if lo is not None and do < dist + 0.002 and dist - do < clear:
                    self.cov[i, j] = True
                # also anything just above the skin along the normal (pipes overhanging at an angle)
                l2, n2, i2, d2 = obst.ray_cast(loc + nrm * 0.005, nrm, clear)
                if l2 is not None:
                    self.cov[i, j] = True

    def free(self):
        return self.hit & ~self.cov

    def at(self, x, phi):
        """bilinear chart point + normal at (x, phi deg)"""
        fi = np.interp(x, self.xs, np.arange(len(self.xs)))
        fj = np.interp(phi, self.phd[::-1], np.arange(len(self.phd))[::-1]) if self.phd[0] > self.phd[-1] else \
            np.interp(phi, self.phd, np.arange(len(self.phd)))
        i0, j0 = int(min(fi, len(self.xs) - 2)), int(min(fj, len(self.phd) - 2))
        a, b = fi - i0, fj - j0
        P = (self.P[i0, j0] * (1 - a) * (1 - b) + self.P[i0 + 1, j0] * a * (1 - b) +
             self.P[i0, j0 + 1] * (1 - a) * b + self.P[i0 + 1, j0 + 1] * a * b)
        N = (self.N[i0, j0] * (1 - a) * (1 - b) + self.N[i0 + 1, j0] * a * (1 - b) +
             self.N[i0, j0 + 1] * (1 - a) * b + self.N[i0 + 1, j0 + 1] * a * b)
        return Vector(P), Vector(N).normalized()

    def exact(self, x, phi):
        """exact skin hit at (x, phi deg)"""
        p = math.radians(phi)
        d = Vector((0.0, self.side * math.cos(p), math.sin(p)))
        o = Vector((x, self.side * AY, AZ)) + d * 20.0
        loc, nrm, idx, dist = self.skin.ray_cast(o, -d, 20.0)
        if loc is None:
            return None, None
        if nrm.dot(d) < 0:
            nrm = -nrm
        return loc, nrm
