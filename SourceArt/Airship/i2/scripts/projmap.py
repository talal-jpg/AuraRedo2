"""Projected surface map for the flat-ish parts (bow block, keel block, wedge, transom, rudder, gantry beams, fan
housings' flat faces): a frame (O, U, V, N); every grid point (u, s) is cast along -N onto the target surface, so plates
built flat in (u, s, h) follow the real surface (lumps included). Free where the surface is hit, faces roughly along
N, has no step to its neighbours, and nothing else stands within `clear` of it."""
import math
import numpy as np
from mathutils import Vector
from scipy import ndimage
from hullmap import WrapMixin


def frame_from_normal(n, prefer_u=(1.0, 0.0, 0.0), up=(0.0, 0.0, 1.0)):
    n = np.asarray(n, float); n = n / np.linalg.norm(n)
    u = np.asarray(prefer_u, float); u = u - n * (u @ n)
    if np.linalg.norm(u) < 1e-3:
        u = np.asarray(up, float); u = u - n * (u @ n)
    u = u / np.linalg.norm(u)
    v = np.cross(n, u)
    if v @ np.asarray(up, float) < -1e-6:
        u, v = -u, -v
    return u, v, n


class ProjMap(WrapMixin):
    def __init__(self, O, U, V, N, urange, srange, surf, obst, d0=0.5, step=0.025, clear=0.30, max_tilt=32.0,
                 max_step=0.03, erode=2, surf_ok=None):
        self.O, self.U, self.V, self.N = (np.asarray(a, float) for a in (O, U, V, N))
        self.us = np.arange(urange[0], urange[1] + 1e-9, step)
        self.ss = np.arange(srange[0], srange[1] + 1e-9, step)
        nu, ns = len(self.us), len(self.ss)
        self.P = np.full((nu, ns, 3), np.nan); self.Nn = np.full((nu, ns, 3), np.nan)
        hit = np.zeros((nu, ns), bool); cov = np.zeros((nu, ns), bool)
        Nv = Vector(self.N)
        cosmax = math.cos(math.radians(max_tilt))
        for i, u in enumerate(self.us):
            for j, s in enumerate(self.ss):
                p = self.O + u * self.U + s * self.V
                o = Vector(p + self.N * d0)
                loc, nrm, idx, dist = surf.ray_cast(o, -Nv, 2 * d0)
                if loc is None:
                    continue
                if surf_ok is not None and not surf_ok(idx):
                    continue
                if nrm.dot(Nv) < 0:
                    nrm = -nrm
                if nrm.dot(Nv) < cosmax:
                    continue
                hit[i, j] = True
                self.P[i, j] = loc; self.Nn[i, j] = nrm
                lo, no, io, do = obst.ray_cast(o, -Nv, 2 * d0)
                if lo is not None and do < dist + 0.002:
                    cov[i, j] = True
                    continue
                l2, n2, i2, d2 = obst.ray_cast(loc + nrm * 0.004, nrm, clear)
                if l2 is not None:
                    cov[i, j] = True
        # steps: depth jumps between neighbours
        depth = np.where(hit, (self.P - self.O) @ self.N, np.nan)
        jump = np.zeros_like(hit)
        for ax in (0, 1):
            d = np.abs(np.diff(depth, axis=ax))
            bad = ~(d <= max_step)
            if ax == 0:
                jump[:-1] |= bad & hit[:-1] & hit[1:]; jump[1:] |= bad & hit[:-1] & hit[1:]
            else:
                jump[:, :-1] |= bad & hit[:, :-1] & hit[:, 1:]; jump[:, 1:] |= bad & hit[:, :-1] & hit[:, 1:]
        self.hit = hit
        free = hit & ~cov & ~jump
        if erode:
            free = ndimage.binary_erosion(free, iterations=erode)
        self.free_mask = free
        self.flip = None
        self.step = step
        # fill holes in P / N for interpolation near edges (nearest valid)
        if hit.any():
            idx = ndimage.distance_transform_edt(~hit, return_distances=False, return_indices=True)
            self.Pf = self.P[idx[0], idx[1]]; self.Nf = self.Nn[idx[0], idx[1]]
        else:
            self.Pf, self.Nf = self.P, self.Nn

    def _fij(self, u, s):
        fi = (np.asarray(u, float) - self.us[0]) / self.step
        fj = (np.asarray(s, float) - self.ss[0]) / self.step
        return fi, fj

    def at(self, u, s):
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        fi, fj = self._fij(u, s)
        bad = (fi < -0.5) | (fj < -0.5) | (fi > len(self.us) - 0.5) | (fj > len(self.ss) - 0.5)
        fi = np.clip(fi, 0, len(self.us) - 1.001); fj = np.clip(fj, 0, len(self.ss) - 1.001)
        i0 = np.floor(fi).astype(int); j0 = np.floor(fj).astype(int)
        a = (fi - i0)[:, None]; b = (fj - j0)[:, None]
        def bil(A):
            return (A[i0, j0] * (1 - a) * (1 - b) + A[i0 + 1, j0] * a * (1 - b) + A[i0, j0 + 1] * (1 - a) * b +
                    A[i0 + 1, j0 + 1] * a * b)
        P = bil(self.Pf); N = bil(self.Nf)
        N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]
        P[bad] = np.nan
        return P, N

    def free_pts(self, u, s):
        fi, fj = self._fij(u, s)
        i = np.rint(fi).astype(int); j = np.rint(fj).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < len(self.us)) & (j < len(self.ss))
        out = np.zeros(len(i), bool)
        out[ok] = self.free_mask[i[ok], j[ok]]
        return out

    def mark_used(self, poly, pad=0.04, step=None):
        poly = np.asarray(poly, float)
        lo, hi = poly.min(0) - pad, poly.max(0) + pad
        i0, j0 = self._fij(lo[0], lo[1]); i1, j1 = self._fij(hi[0], hi[1])
        i0, j0 = max(0, int(np.floor(i0))), max(0, int(np.floor(j0)))
        i1, j1 = min(len(self.us) - 1, int(np.ceil(i1))), min(len(self.ss) - 1, int(np.ceil(j1)))
        if i1 >= i0 and j1 >= j0:
            self.free_mask[i0:i1 + 1, j0:j1 + 1] = False

    def extent(self):
        """(u0, u1, s0, s1) of the free area"""
        ii, jj = np.nonzero(self.free_mask)
        if not len(ii):
            return None
        return self.us[ii.min()], self.us[ii.max()], self.ss[jj.min()], self.ss[jj.max()]

    def free_area(self):
        return float(self.free_mask.sum()) * self.step ** 2
