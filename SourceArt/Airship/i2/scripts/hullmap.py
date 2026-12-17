"""Flat-build-then-wrap for the airship hull.

Kit pieces are built flat in hull coordinates (u, s, h): u = x along the ship (metres, +bow), s = arc length up the
hull section from the chart's phi = 0 line (metres), h = height above the skin (metres). HullMap.wrap() then lays
every vertex on the skin: P(u, s) + N(u, s) * h, after cutting the piece into a grid so it can bend with the hull.
The map comes from a ship_chart.Chart (rays every 0.1 m in x and 0.5 deg in phi)."""
import math
import numpy as np
import bmesh
from mathutils import Vector


class WrapMixin:
    """needs self.at(u, s) -> P (n,3), N (n,3) and self.flip = None"""
    def _need_flip(self, u, s):
        if self.flip is None:
            P, N = self.at([u, u + 0.1, u], [s, s, s + 0.1])
            du, dv = P[1] - P[0], P[2] - P[0]
            self.flip = bool(np.dot(np.cross(du, dv), N[0]) < 0)
        return self.flip

    def wrap(self, t, tess=(0.3, 0.25), check=True):
        """lay a flat bmesh (u, s, h) on the skin. Returns False (and leaves t alone) when part of it has no skin."""
        vs = list(t.verts)
        if not vs:
            return False
        co = np.array([v.co for v in vs])
        lo, hi = co.min(0), co.max(0)
        if tess:
            for ax, step in ((0, tess[0]), (1, tess[1])):
                if step and hi[ax] - lo[ax] > step * 0.6:
                    n = int(math.ceil((hi[ax] - lo[ax]) / step))
                    for k in range(1, n):
                        c = lo[ax] + (hi[ax] - lo[ax]) * k / n
                        pc = [0.0, 0.0, 0.0]; pc[ax] = c
                        pn = [0.0, 0.0, 0.0]; pn[ax] = 1.0
                        geom = list(t.verts) + list(t.edges) + list(t.faces)
                        bmesh.ops.bisect_plane(t, geom=geom, dist=1e-6, plane_co=pc, plane_no=pn)
            vs = list(t.verts)
            co = np.array([v.co for v in vs])
        P, N = self.at(co[:, 0], co[:, 1])
        if np.isnan(P).any():
            return False
        new = P + N * co[:, 2:3]
        for v, p in zip(vs, new):
            v.co = Vector(p)
        if self._need_flip(float(co[:, 0].mean()), float(co[:, 1].mean())):
            bmesh.ops.reverse_faces(t, faces=list(t.faces))
        return True




class HullMap(WrapMixin):
    def __init__(self, chart, free=None, ds=0.01, phi_anchor=15.0, x_ref=-1.0):
        self.ch = chart
        self.xs = chart.xs
        self.phd = chart.phd
        P, N, hit = chart.P, chart.N, chart.hit
        self.P, self.N, self.hit = P, N, hit
        self.free_mask = chart.free() if free is None else free
        nx, nj = hit.shape
        # arc length per column, + upward (phi grows), chords across holes. Every column is anchored at phi_anchor
        # (high on the flank, where the skin exists all along the zone); then one offset puts s = 0 at phi = 0 on
        # the reference station x_ref.
        ja = int(np.argmin(abs(self.phd - phi_anchor)))
        S = np.full((nx, nj), np.nan)
        for i in range(nx):
            valid = np.nonzero(hit[i])[0]
            if len(valid) < 2:
                continue
            seg = np.linalg.norm(np.diff(P[i, valid], axis=0), axis=1)
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            k0 = int(np.argmin(abs(valid - ja)))
            S[i, valid] = cum[k0] - cum          # phi descends with j -> s = cum(anchor) - cum(j)
        iref = int(np.argmin(abs(self.xs - x_ref)))
        j0 = int(np.argmin(abs(self.phd)))
        S -= S[iref, j0]
        self.S = S
        self.dsign = 1.0 if self.phd[0] > self.phd[-1] else -1.0
        smin, smax = np.nanmin(S), np.nanmax(S)
        self.s0, self.ds = float(smin), ds
        ns = int((smax - smin) / ds) + 2
        sgrid = self.s0 + ds * np.arange(ns)
        J = np.full((nx, ns), np.nan)
        for i in range(nx):
            valid = np.nonzero(hit[i])[0]
            if len(valid) < 2:
                continue
            sv = S[i, valid]           # descending with j
            order = np.argsort(sv)
            jj = np.interp(sgrid, sv[order], valid[order].astype(float), left=np.nan, right=np.nan)
            J[i] = jj
        self.J = J
        # port side: (u, s, h) is a left-handed frame on the skin -> wrapped faces need flipping
        self.flip = None

    # -------------------------------------------------------------- lookups
    def _jfrac(self, i, s):
        k = (s - self.s0) / self.ds
        k0 = np.clip(np.floor(k).astype(int), 0, self.J.shape[1] - 2)
        f = k - k0
        return self.J[i, k0] * (1 - f) + self.J[i, k0 + 1] * f

    def _col(self, A, i, j):
        j0 = np.clip(np.floor(j).astype(int), 0, A.shape[1] - 2)
        f = (j - j0)[:, None]
        return A[i, j0] * (1 - f) + A[i, j0 + 1] * f

    def at(self, u, s):
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        fi = np.interp(u, self.xs, np.arange(len(self.xs)), left=np.nan, right=np.nan)
        bad = np.isnan(fi)
        fi = np.where(bad, 0, fi)
        i0 = np.clip(np.floor(fi).astype(int), 0, len(self.xs) - 2)
        a = (fi - i0)[:, None]
        ja = self._jfrac(i0, s); jb = self._jfrac(i0 + 1, s)
        bad |= np.isnan(ja) | np.isnan(jb)
        ja = np.where(np.isnan(ja), 0, ja); jb = np.where(np.isnan(jb), 0, jb)
        Pa, Pb = self._col(self.P, i0, ja), self._col(self.P, i0 + 1, jb)
        Na, Nb = self._col(self.N, i0, ja), self._col(self.N, i0 + 1, jb)
        P = Pa * (1 - a) + Pb * a
        N = Na * (1 - a) + Nb * a
        N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]
        P[bad] = np.nan
        return P, N

    def phi_of(self, u, s):
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        i = np.clip(np.rint(np.interp(u, self.xs, np.arange(len(self.xs)))).astype(int), 0, len(self.xs) - 1)
        j = self._jfrac(i, s)
        return self.phd[0] + (self.phd[1] - self.phd[0]) * j

    def s_of(self, x, phi):
        """arc length at chart point (x, phi deg)"""
        i = int(np.clip(np.rint(np.interp(x, self.xs, np.arange(len(self.xs)))), 0, len(self.xs) - 1))
        fj = (phi - self.phd[0]) / (self.phd[1] - self.phd[0])
        j0 = int(np.clip(np.floor(fj), 0, len(self.phd) - 2)); f = fj - j0
        a, b = self.S[i, j0], self.S[i, j0 + 1]
        if np.isnan(a) or np.isnan(b):
            return float(a if not np.isnan(a) else b)
        return float(a * (1 - f) + b * f)

    def is_free(self, u, s, strict=True):
        """True where every sample is on free skin (no pipe, strake, prop or round 3 part within the chart's
        clearance) and the skin exists"""
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        fi = np.rint(np.interp(u, self.xs, np.arange(len(self.xs)), left=-1, right=-1)).astype(int)
        ph = self.phi_of(u, s)
        if np.isnan(ph).any() or (fi < 0).any():
            return False
        fj = np.rint((ph - self.phd[0]) / (self.phd[1] - self.phd[0])).astype(int)
        if ((fj < 0) | (fj >= len(self.phd))).any():
            return False
        ok = self.free_mask[fi, fj]
        return bool(ok.all()) if strict else float(ok.mean())

    def poly_free(self, poly, step=0.08, margin=0.0):
        """sample a 2D polygon (u, s) interior and border; True when all of it is free"""
        poly = np.asarray(poly, float)
        lo, hi = poly.min(0) - margin, poly.max(0) + margin
        us = np.arange(lo[0], hi[0] + 1e-9, step); ss = np.arange(lo[1], hi[1] + 1e-9, step)
        U, Ss = np.meshgrid(us, ss)
        U, Ss = U.ravel(), Ss.ravel()
        inside = _in_poly(U, Ss, poly) if margin == 0 else np.ones(len(U), bool)
        return self.is_free(U[inside], Ss[inside])

    def frame_at(self, u, s, h=0.0, xdir=(1.0, 0.0)):
        """4x4 frame on the skin at (u, s): Z = skin normal, X along the hull direction xdir (in u, s)"""
        from mathutils import Matrix
        P, N = self.at([u, u + 0.05 * xdir[0]], [s, s + 0.05 * xdir[1]])
        if np.isnan(P).any():
            return None
        n = Vector(N[0]); X = Vector(P[1] - P[0])
        X = (X - n * X.dot(n)).normalized()
        Y = n.cross(X)
        o = Vector(P[0]) + n * h
        return Matrix(((X.x, Y.x, n.x, o.x), (X.y, Y.y, n.y, o.y), (X.z, Y.z, n.z, o.z), (0, 0, 0, 1)))



def _in_poly(x, y, poly):
    """even-odd point in polygon (vectorised)"""
    inside = np.zeros(len(x), bool)
    n = len(poly)
    for k in range(n):
        x1, y1 = poly[k]; x2, y2 = poly[(k + 1) % n]
        cond = ((y1 > y) != (y2 > y))
        with np.errstate(divide='ignore', invalid='ignore'):
            xi = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
        inside ^= cond & (x < xi)
    return inside


def clipped_rect(u0, s0, u1, s1, clips=(0, 0, 0, 0)):
    """rectangle (u0, s0)-(u1, s1), CCW (u right, s up), corners BL, BR, TR, TL cut at 45 deg by clips[k]"""
    bl, br, tr, tl = clips
    pts = []
    pts += [(u0, s0 + bl), (u0 + bl, s0)] if bl else [(u0, s0)]
    pts += [(u1 - br, s0), (u1, s0 + br)] if br else [(u1, s0)]
    pts += [(u1, s1 - tr), (u1 - tr, s1)] if tr else [(u1, s1)]
    pts += [(u0 + tl, s1), (u0, s1 - tl)] if tl else [(u0, s1)]
    return pts


def free_at(hm, u, s):
    """per sample: free skin at (u, s)"""
    u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
    fi = np.rint(np.interp(u, hm.xs, np.arange(len(hm.xs)), left=-1, right=-1)).astype(int)
    ph = hm.phi_of(u, s)
    ok = ~np.isnan(ph) & (fi >= 0)
    fj = np.rint((np.where(np.isnan(ph), 0, ph) - hm.phd[0]) / (hm.phd[1] - hm.phd[0])).astype(int)
    ok &= (fj >= 0) & (fj < len(hm.phd))
    out = np.zeros(len(u), bool)
    out[ok] = hm.free_mask[fi[ok], fj[ok]]
    return out


def clip_poly(poly, clips):
    """cut each corner k of a convex polygon by clips[k] along both of its edges"""
    out = []
    n = len(poly)
    for k in range(n):
        c = clips[k] if k < len(clips) else 0
        p = np.asarray(poly[k], float)
        if not c:
            out.append(tuple(p))
            continue
        a = np.asarray(poly[k - 1], float); b = np.asarray(poly[(k + 1) % n], float)
        da = (a - p) / np.linalg.norm(a - p); db = (b - p) / np.linalg.norm(b - p)
        out.append(tuple(p + da * c)); out.append(tuple(p + db * c))
    return out


def inset_poly(poly, d):
    """offset a convex CCW polygon inward by d (edge lines moved in, consecutive lines intersected)"""
    P = np.asarray(poly, float)
    n = len(P)
    lines = []
    for k in range(n):
        a, b = P[k], P[(k + 1) % n]
        t = (b - a) / np.linalg.norm(b - a)
        nrm = np.array([-t[1], t[0]])          # left normal = inward for CCW
        lines.append((a + nrm * d, t))
    out = []
    for k in range(n):
        (p1, t1), (p2, t2) = lines[k - 1], lines[k]
        M = np.array([t1, -t2]).T
        try:
            ab = np.linalg.solve(M, p2 - p1)
            out.append(tuple(p1 + t1 * ab[0]))
        except np.linalg.LinAlgError:
            out.append(tuple(p2))
    return out


class CylMap(WrapMixin):
    """the same (u, s, h) frame on a cylinder: u = arc length round the axis from e1 toward e2 (radius R),
    s = up the axis (against A, which points down), h = out of the surface"""
    def __init__(self, T0, A, R, e1):
        self.T0 = np.asarray(T0, float)
        self.A = np.asarray(A, float) / np.linalg.norm(A)
        e1 = np.asarray(e1, float)
        e1 = e1 - self.A * (e1 @ self.A)
        self.e1 = e1 / np.linalg.norm(e1)
        self.e2 = np.cross(self.A, self.e1)
        self.R = R
        self.flip = None

    def at(self, u, s):
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        th = u / self.R
        rad = np.outer(np.cos(th), self.e1) + np.outer(np.sin(th), self.e2)
        P = self.T0 + np.outer(-s, self.A) + rad * self.R
        return P, rad
