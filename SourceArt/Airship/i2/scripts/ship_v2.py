"""Iteration 2 kit pieces, built flat in hull coordinates (u along the ship, s up the hull, h out of the skin) and laid
on the hull by HullMap.wrap. Sizes in metres. Jetpack pieces come in through ShipKit.scaled (jetpack size x s)."""
import math
import bmesh
import numpy as np
from mathutils import Vector, Matrix
from kit import Kit, frame, look, TAU
from ship_kit import ShipKit
from hullmap import inset_poly, clip_poly


class Put:
    """collects wrapped pieces into one world-space ShipKit"""
    def __init__(self, hm):
        self.hm = hm
        self.W = ShipKit()
        self.n_ok = self.n_fail = 0

    def __call__(self, fn, tess=(0.3, 0.25)):
        k = ShipKit()
        fn(k)
        if not k.bm.verts:
            k.bm.free()
            return False
        if self.hm.wrap(k.bm, tess):
            self.W.merge(k, Matrix.Identity(4))
            self.n_ok += 1
            return True
        k.bm.free()
        self.n_fail += 1
        return False


def plate_flat(k, poly, thick, mat, sink=0.05, chamfer=0.025, border=0.10, gw=0.03, gd=0.014, bevel=0.010,
               groove=True):
    """armour plate: polygon prism from -sink to thick, chamfered top edge, inset panel groove"""
    t = Kit.prism_bm(poly, -sink, thick)
    top = [f for f in t.faces if f.normal.z > 0.9][0]
    if chamfer > 0:
        ring = set(top.verts)
        bmesh.ops.inset_region(t, faces=[top], thickness=chamfer, depth=0.0)
        for v in ring:
            v.co.z -= chamfer * 0.8
    if groove and border > 0:
        bmesh.ops.inset_region(t, faces=[top], thickness=border, depth=0.0)
        bmesh.ops.inset_region(t, faces=[top], thickness=gw, depth=-gd)
        bmesh.ops.inset_region(t, faces=[top], thickness=0.004, depth=gd)
    k.add(t, mat, None, bevel=bevel, seg=1, angle=40)


def edge_bolts(k, poly, h, inset=0.07, spacing=0.32, r=0.026, mat='metal', min_edge=0.22):
    """hex bolts along every edge of the polygon, inset from the border; corners left to the corner bolts"""
    ip = inset_poly(poly, inset)
    n = len(ip)
    for e in range(n):
        a, b = np.asarray(ip[e]), np.asarray(ip[(e + 1) % n])
        L = np.linalg.norm(b - a)
        if L < min_edge:
            continue
        m = max(1, int(round(L / spacing)))
        for q in range(m):
            p = a + (b - a) * (q + 0.5) / m
            k.bolt(Vector((p[0], p[1], h)), (0, 0, 1), r, r * 0.7, mat, seg=6)


def boss(k, u, s, h, R=0.22, mat='paint2', rot=0.0):
    """the mech's round plate with three raised bosses, at ship scale"""
    sc = R / 0.045
    M = Matrix.Translation((u, s, h)) @ Matrix.Rotation(rot, 4, 'Z')
    k.scaled(M, sc, lambda q: q.boss_plate(Matrix.Identity(4), R=0.045, mat=mat, thick=0.008))


def vent(k, u, s, h, w, hgt, n, scale=10.0, rot=0.0):
    """raised louvre vent (the jetpack louvre at ship scale): frame on the surface, dark inside, slanted slats"""
    depth = 0.009
    M = Matrix.Translation((u, s, h + depth * scale)) @ Matrix.Rotation(rot, 4, 'Z')
    k.scaled(M, scale, lambda q: q.louvre(Matrix.Identity(4), w / scale, hgt / scale, n, depth=depth))


def porthole_flat(k, u, s, h, r=0.30, mat='dark', glass='glass'):
    """round window: flange, bolt ring, recessed glass, two bars (ShipKit.porthole) on a backing ring"""
    M = Matrix.Translation((u, s, h))
    R = r * 1.45
    k.ring([(r * 0.92, -0.03), (R, -0.03), (R, 0.035), (R * 0.95, 0.06), (r * 1.08, 0.06), (r, 0.03),
            (r * 0.92, 0.03)], mat, M, seg=40)
    k.lathe([(0, -0.01), (r * 0.95, -0.01), (r * 0.95, 0.008), (0, 0.008)], glass, M, seg=32)
    k.bolt_ring(M, (R + r * 1.08) / 2, 10, r=0.024, h=0.018, mat='metal', z=0.06)
    for a in (math.pi / 4, 3 * math.pi / 4):
        ax = Vector((math.cos(a), math.sin(a), 0))
        k.cyl(M @ (ax * -r * 0.98 + Vector((0, 0, 0.012))), M @ (ax * r * 0.98 + Vector((0, 0, 0.012))),
              0.02, 'metal', seg=8, xhint=(0, 0, 1))
    k.lathe([(0, 0.0), (r * 0.16, 0.0), (r * 0.16, 0.035), (r * 0.1, 0.045), (0, 0.045)], 'metal', M, seg=16)


def hatch_flat(k, u0, s0, u1, s1, h, mat='rust'):
    """maintenance hatch on top of a plate: clipped plate, piano hinge on top, two dog latches, grab handle"""
    poly = clip_poly([(u0, s0), (u1, s0), (u1, s1), (u0, s1)], (0.08, 0.08, 0.08, 0.08))
    k.add(_raised(poly, h, 0.05), mat, None, bevel=0.008, seg=1, angle=40)
    top = h + 0.05
    sh = s1 - 0.07
    k.cyl((u0 + 0.12, sh, top + 0.035), (u1 - 0.12, sh, top + 0.035), 0.032, 'metal', seg=12, bevel=0.004)
    for f in (0.08, 0.5, 0.92):
        uu = u0 + 0.12 + (u1 - u0 - 0.24) * f
        k.box((0.13, 0.11, 0.07), 'dark', Matrix.Translation((uu, sh, top + 0.03)), bevel=0.01)
    for f in (0.22, 0.78):
        uu = u0 + (u1 - u0) * f
        k.box((0.11, 0.15, 0.05), 'dark', Matrix.Translation((uu, s0 + 0.1, top + 0.025)), bevel=0.008)
        k.cyl((uu - 0.075, s0 + 0.1, top + 0.06), (uu + 0.075, s0 + 0.1, top + 0.06), 0.02, 'metal', seg=8)
    hc = (s0 + s1) / 2 - 0.05
    k.tube([(u0 + (u1 - u0) * 0.3, hc, top - 0.005), (u0 + (u1 - u0) * 0.32, hc, top + 0.09),
            (u0 + (u1 - u0) * 0.68, hc, top + 0.09), (u0 + (u1 - u0) * 0.7, hc, top - 0.005)], 0.02, 'metal', seg=8)
    edge_bolts(k, poly, top, inset=0.05, spacing=0.26, r=0.02)


def _raised(poly, h0, thick, chamfer=0.02):
    t = Kit.prism_bm(poly, h0 - 0.02, h0 + thick)
    top = [f for f in t.faces if f.normal.z > 0.9][0]
    ring = set(top.verts)
    bmesh.ops.inset_region(t, faces=[top], thickness=chamfer, depth=0.0)
    for v in ring:
        v.co.z -= chamfer * 0.7
    return t


def valve_wheel(k, M, R=0.16, mat='brass'):
    """hand wheel: rim, five spokes, hub (like the jetpack's valve wheels)"""
    k.ring([(R * 0.82, -0.02), (R, -0.02), (R, 0.02), (R * 0.82, 0.02)], mat, M, seg=32)
    for i in range(5):
        a = TAU * i / 5
        Ms = M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((R * 0.45, 0, 0))
        k.box((R * 0.8, 0.035, 0.022), mat, Ms, bevel=0.004)
    k.lathe([(0, -0.03), (R * 0.22, -0.03), (R * 0.22, 0.03), (R * 0.14, 0.05), (0, 0.05)], 'dark', M, seg=20)


def junction_box(k, u, s, h, w=0.55, hh=0.42, d=0.22, mat='dark', wheel=True):
    """valve junction box on the hull: chamfered box, valve wheel on its face, two pipe stubs into the hull"""
    M = Matrix.Translation((u, s, h + d / 2))
    k.box((w, hh, d), mat, M, bevel=0.03, seg=2)
    k.box((w * 0.8, hh * 0.75, 0.03), 'metal', M @ Matrix.Translation((0, 0, d / 2)), bevel=0.008)
    if wheel:
        k.cyl((u, s, h + d + 0.015), (u, s, h + d + 0.09), 0.025, 'metal', seg=10)
        valve_wheel(k, Matrix.Translation((u, s, h + d + 0.10)), R=0.15)
    for du in (-w * 0.32, w * 0.32):
        k.lathe([(0, 0), (0.06, 0), (0.06, 0.05), (0.05, 0.06), (0, 0.06)], 'brass',
                Matrix.Translation((u + du, s - hh / 2 - 0.0, h + 0.02)) @ Matrix.Rotation(math.pi / 2, 4, 'X'),
                seg=14)
    for du in (-w / 2 + 0.06, w / 2 - 0.06):
        for ds in (-hh / 2 + 0.06, hh / 2 - 0.06):
            k.bolt(Vector((u + du, s + ds, h + d)), (0, 0, 1), 0.022, 0.016)


def marker(k, u, s, h, r=0.07, glow='glow'):
    """small marker light: housing + glow dome + cage"""
    k.marker_light(Matrix.Translation((u, s, h)), r=r, glow=glow)


def xbrace_bay(k, u0, s0, u1, s1, h):
    """the jetpack core's open frame at ship scale: dark inset panel, frame rails, X braces, boss plate at the cross"""
    poly = clip_poly([(u0, s0), (u1, s0), (u1, s1), (u0, s1)], (0.09, 0.09, 0.09, 0.09))
    k.add(_raised(poly, h, 0.012, chamfer=0.0), 'dark', None)
    fw, ft = 0.09, 0.075
    uc, sc = (u0 + u1) / 2, (s0 + s1) / 2
    W, H = u1 - u0, s1 - s0
    for (cx, cy, sx, sy) in ((uc, s0 + fw / 2, W, fw), (uc, s1 - fw / 2, W, fw),
                             (u0 + fw / 2, sc, fw, H - 2 * fw), (u1 - fw / 2, sc, fw, H - 2 * fw)):
        k.box((sx, sy, ft), 'paint2', Matrix.Translation((cx, cy, h + ft / 2)), bevel=0.012)
    zb = h + 0.05
    a = Vector((u0 + fw, s0 + fw, zb)); b = Vector((u1 - fw, s1 - fw, zb))
    c = Vector((u0 + fw, s1 - fw, zb)); d = Vector((u1 - fw, s0 + fw, zb))
    for p0, p1 in ((a, b), (c, d)):
        L = (p1 - p0).length
        M = look(p0, p1, (0, 0, 1))
        t = Kit.box_bm(0.05, 0.085, L)
        bmesh.ops.translate(t, vec=(0, 0, L / 2), verts=t.verts)
        k.add(t, 'paint', M, bevel=0.01, seg=1)
    boss(k, uc, sc, zb + 0.045, R=0.17, mat='paint2')
    for (cx, cy) in ((u0 + fw / 2, s0 + fw / 2), (u1 - fw / 2, s0 + fw / 2), (u1 - fw / 2, s1 - fw / 2),
                     (u0 + fw / 2, s1 - fw / 2)):
        k.bolt(Vector((cx, cy, h + ft)), (0, 0, 1), 0.026, 0.018)
