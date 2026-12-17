"""HullMap with a choice of anchor line and a free mask shared between maps of the same chart (so one map's pieces
block the other's). anchor 'phi': every column anchored at phi_anchor, offset so s = 0 at phi = 0 on x_ref (zone 1's
map). anchor_j: a fractional chart row per column where s = 0 (the belly map: the keel centre line), s growing upward."""
import numpy as np
import bmesh
from hullmap import HullMap, WrapMixin, _in_poly


class HullMap2(HullMap):
    def __init__(self, chart, free, ds=0.01, phi_anchor=15.0, x_ref=-1.0, anchor_j=None):
        self.ch = chart
        self.xs, self.phd = chart.xs, chart.phd
        P, N, hit = chart.P, chart.N, chart.hit
        self.P, self.N, self.hit = P, N, hit
        self.free_mask = free
        nx, nj = hit.shape
        S = np.full((nx, nj), np.nan)
        ja = int(np.argmin(abs(self.phd - phi_anchor)))
        for i in range(nx):
            valid = np.nonzero(hit[i])[0]
            if len(valid) < 2:
                continue
            seg = np.linalg.norm(np.diff(P[i, valid], axis=0), axis=1)
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            if anchor_j is None:
                c0 = cum[int(np.argmin(abs(valid - ja)))]
            else:
                if np.isnan(anchor_j[i]):
                    continue
                c0 = np.interp(anchor_j[i], valid.astype(float), cum)
            S[i, valid] = c0 - cum
        if anchor_j is None:
            iref = int(np.argmin(abs(self.xs - x_ref)))
            j0 = int(np.argmin(abs(self.phd)))
            S -= S[iref, j0]
        self.S = S
        smin, smax = np.nanmin(S), np.nanmax(S)
        self.s0, self.ds = float(smin), ds
        ns = int((smax - smin) / ds) + 2
        sgrid = self.s0 + ds * np.arange(ns)
        J = np.full((nx, ns), np.nan)
        for i in range(nx):
            valid = np.nonzero(hit[i] & ~np.isnan(S[i]))[0]
            if len(valid) < 2:
                continue
            sv = S[i, valid]
            order = np.argsort(sv)
            J[i] = np.interp(sgrid, sv[order], valid[order].astype(float), left=np.nan, right=np.nan)
        self.J = J
        self.flip = None

    # ------------------------------------------------------------------ chart cells of (u, s) samples
    def cells(self, u, s):
        u = np.atleast_1d(np.asarray(u, float)); s = np.atleast_1d(np.asarray(s, float))
        fi = np.rint(np.interp(u, self.xs, np.arange(len(self.xs)), left=-1, right=-1)).astype(int)
        ph = self.phi_of(u, s)
        ok = ~np.isnan(ph) & (fi >= 0)
        fj = np.rint((np.where(np.isnan(ph), 0, ph) - self.phd[0]) / (self.phd[1] - self.phd[0])).astype(int)
        ok &= (fj >= 0) & (fj < len(self.phd))
        return fi, fj, ok

    def free_pts(self, u, s):
        fi, fj, ok = self.cells(u, s)
        out = np.zeros(len(fi), bool)
        out[ok] = self.free_mask[fi[ok], fj[ok]]
        return out

    def mark_used(self, poly, pad=0.04, step=0.02):
        """take a built piece's footprint (u, s polygon, padded) out of the shared free mask"""
        poly = np.asarray(poly, float)
        lo, hi = poly.min(0) - pad, poly.max(0) + pad
        us = np.arange(lo[0], hi[0] + 1e-9, step); ss = np.arange(lo[1], hi[1] + 1e-9, step)
        U, Ss = np.meshgrid(us, ss)
        fi, fj, ok = self.cells(U.ravel(), Ss.ravel())
        self.free_mask[fi[ok], fj[ok]] = False

    def s_line(self, phi):
        """s along the chart line phi, per station (NaN where the skin has no hit there)"""
        fj = (phi - self.phd[0]) / (self.phd[1] - self.phd[0])
        j0 = int(np.clip(np.floor(fj), 0, len(self.phd) - 2)); f = fj - j0
        return self.S[:, j0] * (1 - f) + self.S[:, j0 + 1] * f

    def u_line(self, phi, fill=True):
        """function u -> s on the chart line phi (gaps filled from the nearest stations)"""
        arr = self.s_line(phi)
        ok = ~np.isnan(arr)
        xs = self.xs[ok]; vals = arr[ok]
        return lambda u: np.interp(u, xs, vals)


def keel_anchor(chart, side):
    """fractional chart row per station where the hull crosses the centre line (y = 0)"""
    nx = len(chart.xs)
    a = np.full(nx, np.nan)
    for i in range(nx):
        y = side * chart.P[i, :, 1]
        ok = chart.hit[i]
        js = np.nonzero(ok & (y < 0))[0]
        if not len(js):
            continue
        j1 = js[0]
        if j1 == 0 or not ok[j1 - 1]:
            continue
        y0, y1 = y[j1 - 1], y[j1]
        a[i] = (j1 - 1) + y0 / (y0 - y1)
    return a
