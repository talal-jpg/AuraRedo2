# Mech Sentinel head, high poly: near mesh (SM_MechSentinel_Head, with SOCKET_Tentacle_XX children) and far LOD
# (SM_MechSentinel_Far, simplified head + 8 baked trailing tentacles).
#
# An original design in the spirit of the swarm hunters of machine-world sci-fi: a smooth armoured squid-like head
# with a compound cluster of red eyes in a framed face, overlapping dorsal plates with a raised spine, hooked mandibles,
# glowing gill slats on the flanks, ribs and hoses under the belly and a ribbed collar carrying 8 tentacle ports.
# Built procedurally with bmesh (deterministic, no randomness): about 200k triangles, meant to be imported with Nanite.
#
# Same contract as the low-poly head (mech_sentinel_head.py): meters, nose = +X, up = +Z, origin = centre of the head
# body, length about 2.3 m, within 0.65 m of the X axis (hit capsule), material slots [Body, Eyes], sockets
# SOCKET_Tentacle_00..07 at the same places (get_socket_frames), so the Unreal side needs no change.

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

import mech_sentinel_common as C
import mech_sentinel_head as LP

HEAD_NAME = LP.HEAD_NAME
FAR_NAME = LP.FAR_NAME

MAT_BODY = 0
MAT_EYES = 1

get_socket_frames = LP.get_socket_frames

# Far LOD tentacles: twice the low-poly far mesh's 1.9 m, like the in-game chains (22 x 18 cm).
FAR_TENTACLE_LENGTH = 2.0 * LP.FAR_TENTACLE_LENGTH
FAR_TENTACLE_POINTS = 14
FAR_TENTACLE_SIDES = 5
FAR_TENTACLE_ROOT_RADIUS = LP.FAR_TENTACLE_ROOT_RADIUS
FAR_TENTACLE_TIP_RADIUS = LP.FAR_TENTACLE_TIP_RADIUS

SHARP_ANGLE_DEG = 38.0


# ---------------------------------------------------------------------------------------------------------------------
# The core surface: a surface of revolution around X with a squarish (superellipse) cross-section and a flatter belly.
# Parametrised by s, the arc length along the side profile from the nose (s = 0) to the tail, and theta, the angle
# around X (0 = +Y, 90 deg = top).

# Side profile, nose -> tail: (x, radius).
_PROFILE = [
    (1.170, 0.000),
    (1.158, 0.110),
    (1.122, 0.218),
    (1.062, 0.318),
    (0.975, 0.405),
    (0.850, 0.478),
    (0.680, 0.528),
    (0.470, 0.550),
    (0.220, 0.540),
    (-0.050, 0.505),
    (-0.320, 0.450),
    (-0.560, 0.392),
    (-0.760, 0.342),
    (-0.910, 0.312),
    (-1.000, 0.290),
    (-1.068, 0.232),
    (-1.115, 0.145),
    (-1.136, 0.000),
]
_SUPERELLIPSE = 2.1    # 2 = ellipse, higher = squarer
_BELLY = 0.84          # underside flattening


def _catmull_rom_2d(points, samples_per_span=64):
    """Centripetal Catmull-Rom through 2D points (no overshoot), returned as a dense polyline."""
    pts = [np.array(p, dtype=float) for p in points]
    ext = [pts[0] * 2.0 - pts[1]] + pts + [pts[-1] * 2.0 - pts[-2]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]

        def tj(ti, a, b):
            return ti + max(np.linalg.norm(b - a), 1e-6) ** 0.5

        t0 = 0.0
        t1 = tj(t0, p0, p1)
        t2 = tj(t1, p1, p2)
        t3 = tj(t2, p2, p3)
        for k in range(samples_per_span):
            t = t1 + (t2 - t1) * k / samples_per_span
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    out.append(pts[-1])
    return np.array(out)


class Core:
    """Dense lookup of the side profile by arc length, and the surface / normal functions built on it."""

    def __init__(self, profile=_PROFILE, superellipse=_SUPERELLIPSE, belly=_BELLY):
        dense = _catmull_rom_2d(profile)
        seg = np.linalg.norm(np.diff(dense, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])
        self.x = dense[:, 0]
        self.r = np.maximum(dense[:, 1], 0.0)
        self.length = float(self.s[-1])
        self.p = superellipse
        self.belly = belly
        # x is monotone (nose -> tail): s as a function of x for the parts placed by x
        order = np.argsort(self.x)
        self._x_sorted = self.x[order]
        self._s_by_x = self.s[order]

    def x_r(self, s):
        return float(np.interp(s, self.s, self.x)), float(np.interp(s, self.s, self.r))

    def s_at_x(self, x):
        return float(np.interp(x, self._x_sorted, self._s_by_x))

    def shape(self, theta):
        c, sn = math.cos(theta), math.sin(theta)
        e = 2.0 / self.p
        cy = math.copysign(abs(c) ** e, c)
        cz = math.copysign(abs(sn) ** e, sn)
        if sn < 0.0:
            cz *= self.belly
        return cy, cz

    def point(self, s, theta):
        x, r = self.x_r(s)
        cy, cz = self.shape(theta)
        return Vector((x, r * cy, r * cz))

    def normal(self, s, theta, eps=1e-4):
        s0, s1 = max(0.0, s - eps), min(self.length, s + eps)
        ds = self.point(s1, theta) - self.point(s0, theta)
        dt = self.point(s, theta + eps) - self.point(s, theta - eps)
        n = ds.cross(dt)
        if n.length < 1e-12:  # at the poles
            x, _r = self.x_r(s)
            return Vector((1.0 if s < self.length * 0.5 else -1.0, 0.0, 0.0))
        n.normalize()
        # outward: away from the axis, or along X at the domes
        x, _r = self.x_r(s)
        p = self.point(s, theta)
        out = Vector((0.0, p.y, p.z)) + Vector((x - 0.0, 0.0, 0.0)) * 0.0
        if out.length < 1e-6:
            out = Vector((1.0 if s < self.length * 0.5 else -1.0, 0.0, 0.0))
        if n.dot(out) < 0.0 and out.length > 1e-6:
            n = -n
        return n

    def offset(self, s, theta, d):
        return self.point(s, theta) + self.normal(s, theta) * d

    def s_tangent(self, s, theta, eps=1e-4):
        t = self.point(min(self.length, s + eps), theta) - self.point(max(0.0, s - eps), theta)
        return t.normalized()


# ---------------------------------------------------------------------------------------------------------------------
# bmesh helpers. Every part is built closed in its own bmesh, its normals recalculated, then merged into the head.

def _merge(dst, src):
    me = bpy.data.meshes.new("TMP_Merge")
    src.to_mesh(me)
    src.free()
    dst.from_mesh(me)
    bpy.data.meshes.remove(me)


def _finish_part(bm, bevel_edges=None, bevel_width=0.0, bevel_segments=2):
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bevel_edges and bevel_width > 0.0:
        edges = [e for e in bevel_edges if e.is_valid]
        if edges:
            bmesh.ops.bevel(bm, geom=edges, offset=bevel_width, offset_type='OFFSET', segments=bevel_segments,
                            profile=0.5, affect='EDGES', clamp_overlap=True)
    return bm


def _quad(bm, a, b, c, d, mat):
    f = bm.faces.new((a, b, c, d))
    f.material_index = mat
    return f


def _tri(bm, a, b, c, mat):
    f = bm.faces.new((a, b, c))
    f.material_index = mat
    return f


def _connect_rings(bm, ra, rb, mat, closed=True):
    n = len(ra)
    for i in range(n if closed else n - 1):
        j = (i + 1) % n
        _quad(bm, ra[i], ra[j], rb[j], rb[i], mat)


def _fan(bm, apex, ring, mat, closed=True):
    n = len(ring)
    for i in range(n if closed else n - 1):
        j = (i + 1) % n
        _tri(bm, apex, ring[i], ring[j], mat)


def _cap(bm, ring, mat):
    f = bm.faces.new(ring)
    f.material_index = mat
    return f


def _basis(axis, hint=None):
    w = Vector(axis).normalized()
    h = Vector(hint) if hint is not None else Vector((0.0, 0.0, 1.0))
    if abs(h.normalized().dot(w)) > 0.95:
        h = Vector((0.0, 1.0, 0.0)) if abs(w.y) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = h.cross(w).normalized()
    v = w.cross(u).normalized()
    return u, v, w


def _lathe(bm, center, axis, profile, sides, mat, phase=0.0, hint=None, mats=None):
    """Surface of revolution around `axis` through `center`. profile = [(radius, height)], bottom -> top. A radius of 0
    makes a pole. Open ends with a radius are capped. mats optionally gives a material per profile band."""
    u, v, w = _basis(axis, hint)
    c = Vector(center)
    angles = [phase + 2.0 * math.pi * k / sides for k in range(sides)]
    rings = []
    for (r, h) in profile:
        if r <= 1e-7:
            rings.append(bm.verts.new(c + w * h))
        else:
            rings.append([bm.verts.new(c + w * h + (u * math.cos(a) + v * math.sin(a)) * r) for a in angles])
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        m = mats[k] if mats else mat
        if isinstance(a, list) and isinstance(b, list):
            _connect_rings(bm, a, b, m)
        elif isinstance(a, list):
            _fan(bm, b, list(reversed(a)), m)
        elif isinstance(b, list):
            _fan(bm, a, b, m)
    if isinstance(rings[0], list):
        _cap(bm, list(reversed(rings[0])), mats[0] if mats else mat)
    if isinstance(rings[-1], list):
        _cap(bm, rings[-1], mats[-1] if mats else mat)
    return rings


def _frames_along(points, up_hints=None):
    """Tangent / up / side frames along a polyline. up_hints (per point) wins, else parallel transport from +Z."""
    pts = [Vector(p) for p in points]
    n = len(pts)
    tangents = []
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = (pts[i + 1] - pts[i - 1])
        tangents.append(t.normalized())
    frames = []
    up = None
    for i, t in enumerate(tangents):
        if up_hints is not None:
            h = Vector(up_hints[i])
            up = (h - t * h.dot(t)).normalized()
        else:
            if up is None:
                h = Vector((0.0, 0.0, 1.0))
                if abs(h.dot(t)) > 0.95:
                    h = Vector((0.0, 1.0, 0.0))
                up = (h - t * h.dot(t)).normalized()
            else:
                up = (up - t * up.dot(t)).normalized()
        side = t.cross(up).normalized()
        frames.append((t, up, side))
    return pts, frames


def _sweep(bm, points, profile, mat, closed_path=False, up_hints=None, scales=None, cap=True, point_tip=False):
    """Sweeps a closed 2D profile [(side, up)] along a polyline. scales[i] scales the profile at point i (0 -> tip)."""
    pts, frames = _frames_along(points, up_hints)
    rings = []
    tip = None
    for i, (p, (t, up, side)) in enumerate(zip(pts, frames)):
        sc = scales[i] if scales is not None else 1.0
        if point_tip and i == len(pts) - 1 and not isinstance(sc, tuple) and sc <= 1e-6:
            tip = bm.verts.new(p)
            break
        if isinstance(sc, tuple):
            sx, sy = sc
        else:
            sx = sy = sc
        rings.append([bm.verts.new(p + side * (a * sx) + up * (b * sy)) for (a, b) in profile])
    for ra, rb in zip(rings[:-1], rings[1:]):
        _connect_rings(bm, ra, rb, mat)
    if closed_path:
        _connect_rings(bm, rings[-1], rings[0], mat)
    elif cap:
        _cap(bm, list(reversed(rings[0])), mat)
        if tip is not None:
            _fan(bm, tip, rings[-1], mat)
        else:
            _cap(bm, rings[-1], mat)
    return rings


def _circle(r, n, phase=0.0, squash=1.0):
    return [(r * math.cos(phase + 2.0 * math.pi * k / n), r * squash * math.sin(phase + 2.0 * math.pi * k / n))
            for k in range(n)]


def _rounded_profile(width, height, round_r, n_corner=3, under=0.004):
    """Closed profile of a rounded bead sitting on a surface: (side, up), base slightly below the surface."""
    w2 = width * 0.5
    pts = [(-w2, -under)]
    for cx, a0, a1 in ((-w2 + round_r, math.pi, math.pi * 0.5), (w2 - round_r, math.pi * 0.5, 0.0)):
        for k in range(n_corner + 1):
            a = a0 + (a1 - a0) * k / n_corner
            pts.append((cx + round_r * math.cos(a), height - round_r + round_r * math.sin(a)))
    pts.append((w2, -under))
    return pts


def _bead_profile(width, height, n=10, under=0.006):
    """Half-round bead (closed): an arc over the surface and a flat base under it."""
    pts = []
    for k in range(n + 1):
        a = math.pi - math.pi * k / n
        pts.append((width * 0.5 * math.cos(a), height * math.sin(a)))
    pts.append((0.0, -under))
    return pts


def _dome(bm, base, normal, radius, height, sides=10, rings=3, mat=MAT_BODY):
    prof = [(radius * 1.02, -0.004)]
    for k in range(rings + 1):
        a = 0.5 * math.pi * k / rings
        prof.append((radius * math.cos(a), height * math.sin(a)))
    prof[-1] = (0.0, height)
    _lathe(bm, base, normal, prof, sides, mat)


def _smooth_and_sharpen(bm, angle_deg=SHARP_ANGLE_DEG):
    limit = math.radians(angle_deg)
    for f in bm.faces:
        f.smooth = True
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) < limit
        else:
            e.smooth = False


# ---------------------------------------------------------------------------------------------------------------------
# Parts

def _part_core(core, n_s=150, n_t=128):
    bm = bmesh.new()
    ss = np.linspace(0.0, core.length, n_s + 2)[1:-1]  # first and last rings off the poles: no sliver fans
    thetas = [2.0 * math.pi * k / n_t for k in range(n_t)]
    rings = [[bm.verts.new(core.point(s, t)) for t in thetas] for s in ss]
    for ra, rb in zip(rings[:-1], rings[1:]):
        _connect_rings(bm, ra, rb, MAT_BODY)
    nose = bm.verts.new((core.x[0], 0.0, 0.0))
    tail = bm.verts.new((core.x[-1], 0.0, 0.0))
    _fan(bm, nose, list(reversed(rings[0])), MAT_BODY)
    _fan(bm, tail, rings[-1], MAT_BODY)
    return _finish_part(bm)


# Dorsal plates, front -> back: (x front edge, x rear edge). Each rear lip overhangs the next plate.
# On the spine; toward the flanks every edge sweeps back by up to _PLATE_SWEEP (chevron plates, like a carapace).
_PLATES = [(0.955, 0.575), (0.615, 0.245), (0.285, -0.075), (-0.040, -0.335), (-0.295, -0.560)]
_PLATE_SWEEP = 0.28
_LAST_PLATE_REAR_SWEEP = 0.45  # the last plate's rear edge sweeps less: it stays clear of the collar ribs
_PLATE_THETA = (math.radians(-38.0), math.radians(218.0))
_PLATE_LIFT_FRONT = 0.010
_PLATE_LIFT_REAR = 0.034
_PLATE_THICKNESS = 0.013
_PLATE_SPINE_HEIGHT = 0.028
_PLATE_SPINE_WIDTH = 0.040
_PLATE_GROOVES = [math.radians(a) for a in (90.0 - 46.0, 90.0 + 46.0)]
_PLATE_GROOVE_DEPTH = 0.0035
_PLATE_GROOVE_WIDTH = 0.0055


def _plate_thetas(core, s_mid, n=120):
    t0, t1 = _PLATE_THETA
    base = list(np.linspace(t0, t1, n))
    _x, r = core.x_r(s_mid)
    extra = []
    for g in _PLATE_GROOVES + [math.radians(90.0)]:
        width = (_PLATE_GROOVE_WIDTH if g != math.radians(90.0) else _PLATE_SPINE_WIDTH * 0.4) / max(r, 0.1)
        for f in (-2.0, -1.2, -0.6, 0.0, 0.6, 1.2, 2.0):
            extra.append(g + f * width)
    return sorted(set(round(t, 6) for t in base + extra if t0 <= t <= t1))


def _plate_sweep(theta):
    half = max(abs(_PLATE_THETA[0] - math.radians(90.0)), abs(_PLATE_THETA[1] - math.radians(90.0)))
    return _PLATE_SWEEP * min(1.0, abs(theta - math.radians(90.0)) / half)


def _plate_s(core, x_front, x_back, u, theta):
    sw = _plate_sweep(theta)
    rear_sw = sw * (_LAST_PLATE_REAR_SWEEP if x_back <= _PLATES[-1][1] else 1.0)
    s_f, s_b = core.s_at_x(x_front - sw), core.s_at_x(x_back - rear_sw)
    return s_f + (s_b - s_f) * u


_PLATE_FLARE = 0.016           # the side edges stand off the body a bit more: the plates read as separate shells
_PLATE_FLARE_ANGLE = math.radians(30.0)


def _plate_lift(u, theta=math.radians(90.0)):
    lift = _PLATE_LIFT_FRONT + (_PLATE_LIFT_REAR - _PLATE_LIFT_FRONT) * (u ** 1.6)
    edge = min(theta - _PLATE_THETA[0], _PLATE_THETA[1] - theta)
    k = max(0.0, 1.0 - edge / _PLATE_FLARE_ANGLE)
    return lift + _PLATE_FLARE * k * k * (3.0 - 2.0 * k)


def _plate_relief(core, s, theta):
    _x, r = core.x_r(s)
    arc_spine = (theta - math.radians(90.0)) * r
    relief = _PLATE_SPINE_HEIGHT * math.exp(-(arc_spine / _PLATE_SPINE_WIDTH) ** 2)
    for g in _PLATE_GROOVES:
        arc = (theta - g) * r
        relief -= _PLATE_GROOVE_DEPTH * math.exp(-(arc / _PLATE_GROOVE_WIDTH) ** 2)
    return relief


def _part_plate(core, x_front, x_back, n_u=20):
    bm = bmesh.new()
    s_f, s_b = core.s_at_x(x_front), core.s_at_x(x_back)
    thetas = _plate_thetas(core, 0.5 * (s_f + s_b))
    us = list(np.linspace(0.0, 1.0, n_u))
    outer, inner = [], []
    for u in us:
        ss = [_plate_s(core, x_front, x_back, u, t) for t in thetas]
        outer.append([bm.verts.new(core.offset(s, t, _plate_lift(u, t) + _plate_relief(core, s, t)))
                      for s, t in zip(ss, thetas)])
        inner.append([bm.verts.new(core.offset(s, t, _plate_lift(u, t) - _PLATE_THICKNESS)) for s, t in zip(ss, thetas)])
    nu, nt = len(us), len(thetas)
    for i in range(nu - 1):
        for j in range(nt - 1):
            _quad(bm, outer[i][j], outer[i][j + 1], outer[i + 1][j + 1], outer[i + 1][j], MAT_BODY)
            _quad(bm, inner[i][j], inner[i + 1][j], inner[i + 1][j + 1], inner[i][j + 1], MAT_BODY)
    outline = []
    for j in range(nt - 1):  # front and rear edges
        outline.append(_quad(bm, outer[0][j], inner[0][j], inner[0][j + 1], outer[0][j + 1], MAT_BODY))
        outline.append(_quad(bm, outer[-1][j], outer[-1][j + 1], inner[-1][j + 1], inner[-1][j], MAT_BODY))
    for i in range(nu - 1):  # side edges
        outline.append(_quad(bm, outer[i][0], outer[i + 1][0], inner[i + 1][0], inner[i][0], MAT_BODY))
        outline.append(_quad(bm, outer[i][-1], inner[i][-1], inner[i + 1][-1], outer[i + 1][-1], MAT_BODY))
    bm.edges.ensure_lookup_table()
    rim = set()
    for f in outline:
        for e in f.edges:
            if any(lf not in outline for lf in e.link_faces):
                rim.add(e)
    _finish_part(bm, list(rim), bevel_width=0.0032, bevel_segments=2)
    return bm


def _part_plate_rivets(core, x_front, x_back):
    """A row of rivets along each plate's rear lip, following the chevron."""
    bm = bmesh.new()
    u = 0.9
    _x, r = core.x_r(_plate_s(core, x_front, x_back, u, math.radians(90.0)))
    t0, t1 = _PLATE_THETA
    count = int((t1 - t0) * r / 0.085)
    for k in range(count):
        t = t0 + (t1 - t0) * (k + 0.5) / count
        if any(abs((t - g) * r) < 0.02 for g in _PLATE_GROOVES + [math.radians(90.0)]):
            continue
        s = _plate_s(core, x_front, x_back, u, t)
        lift = _plate_lift(u, t) + _plate_relief(core, s, t)
        _dome(bm, core.offset(s, t, lift - 0.0015), core.normal(s, t), 0.0075, 0.0045, sides=10, rings=3)
    return _finish_part(bm)


def _part_closed_bead(core, x, width, height, d=0.0, n_t=160, brow=0.0):
    """A bead running all the way around the body at x (face frame, collar ribs). brow > 0 thickens it over the top
    (the face frame's heavy brow over the eyes)."""
    bm = bmesh.new()
    s = core.s_at_x(x)
    thetas = [2.0 * math.pi * k / n_t for k in range(n_t)]
    pts = [core.offset(s, t, d) for t in thetas]
    ups = [core.normal(s, t) for t in thetas]
    scales = None
    if brow > 0.0:
        scales = []
        for t in thetas:
            k = max(0.0, math.sin(t)) ** 1.5
            scales.append((1.0 + 0.5 * brow * k, 1.0 + brow * k))
    _sweep(bm, pts, _bead_profile(width, height, n=10), MAT_BODY, closed_path=True, up_hints=ups, scales=scales)
    return _finish_part(bm)


def _part_belly_ribs(core):
    bm = bmesh.new()
    t0, t1 = math.radians(212.0), math.radians(328.0)
    profile = _rounded_profile(0.024, 0.014, 0.005, n_corner=3)
    for x in np.linspace(0.62, -0.60, 11):
        s = core.s_at_x(float(x))
        thetas = list(np.linspace(t0, t1, 44))
        pts = [core.offset(s, t, 0.0) for t in thetas]
        ups = [core.normal(s, t) for t in thetas]
        # profile 'side' runs along the path tangent's side = along the body here
        _sweep(bm, pts, profile, MAT_BODY, up_hints=ups)
    return _finish_part(bm)


def _part_hoses(core):
    bm = bmesh.new()
    for theta_deg in (250.0, 290.0):
        t = math.radians(theta_deg)
        xs = list(np.linspace(0.74, -0.86, 96))
        pts, ups = [], []
        for k, x in enumerate(xs):
            s = core.s_at_x(float(x))
            ramp = min(1.0, k / 10.0, (len(xs) - 1 - k) / 10.0)
            ramp = ramp * ramp * (3.0 - 2.0 * ramp)
            wobble = 0.012 * math.sin(k * 0.21 + theta_deg)
            pts.append(core.offset(s, t + wobble / 0.45, 0.034 * ramp - 0.012 * (1.0 - ramp)))
            ups.append(core.normal(s, t))
        _sweep(bm, pts, _circle(0.017, 16), MAT_BODY, up_hints=ups)
        # clamps
        for k in range(14, len(xs) - 14, 16):
            seg = pts[k - 1:k + 2]
            _sweep(bm, seg, _circle(0.0235, 16), MAT_BODY, up_hints=ups[k - 1:k + 2])
    return _finish_part(bm)


def _part_gills(core):
    """Swept-back gill slats on both flanks with a red glow strip (eyes material) behind each slat."""
    bm = bmesh.new()
    for theta_c in (math.radians(-54.0), math.radians(234.0)):
        for x in np.linspace(0.44, 0.02, 6):
            s = core.s_at_x(float(x))
            half = math.radians(11.0)
            thetas = list(np.linspace(theta_c - half, theta_c + half, 18))
            pts = [core.offset(s, t, 0.0) for t in thetas]
            ups = [core.normal(s, t) for t in thetas]
            # fin leaning toward the tail: the frame's side axis runs along the body (+s = toward the tail)
            fin = [(-0.004, -0.004), (0.004, -0.004), (0.004 + 0.016, 0.026), (-0.004 + 0.016, 0.028)]
            tangent_side = core.s_tangent(s, theta_c)
            # make sure +side of the sweep frame points to the tail
            pts_f, frames = _frames_along(pts, ups)
            sign = 1.0 if frames[len(frames) // 2][2].dot(tangent_side) > 0.0 else -1.0
            prof = [(a * sign, b) for (a, b) in fin]
            if sign < 0.0:
                prof = list(reversed(prof))
            _sweep(bm, pts, prof, MAT_BODY, up_hints=ups)
            # glow strip behind the slat
            sub = bmesh.new()
            s0 = s + 0.012
            s1 = s + 0.05
            rows = []
            for ss in np.linspace(s0, s1, 3):
                rows.append([sub.verts.new(core.offset(float(ss), t, 0.0015)) for t in thetas[1:-1]])
            for i in range(len(rows) - 1):
                for j in range(len(rows[0]) - 1):
                    f = _quad(sub, rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j], MAT_EYES)
                    f.normal_update()
                    mid = 0.5 * (float(np.linspace(s0, s1, 3)[i]) + float(np.linspace(s0, s1, 3)[i + 1]))
                    if f.normal.dot(core.normal(mid, theta_c)) < 0.0:
                        f.normal_flip()
            _merge(bm, sub)
    bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if f.material_index == MAT_BODY])
    return bm


# Eye cluster in the face, seen from the front: (y, z, lens radius).
def _eye_layout():
    eyes = [(0.0, 0.0, 0.074)]
    for k in range(6):
        a = math.radians(90.0 + 60.0 * k)
        eyes.append((0.176 * math.cos(a), 0.176 * math.sin(a), 0.048))
    for a_deg in (36.0, 68.0, 112.0, 144.0):
        a = math.radians(a_deg)
        eyes.append((0.292 * math.cos(a), 0.292 * math.sin(a), 0.031))
    for a_deg in (215.0, 325.0):
        a = math.radians(a_deg)
        eyes.append((0.282 * math.cos(a), 0.282 * math.sin(a), 0.030))
    return eyes


# Cheek sensors behind the face frame, under the plates' side edge, +Y side: (x, theta in deg, lens radius).
# The -Y side is the mirror image (theta -> 180 - theta).
_CHEEK_EYES = [(0.905, -50.0, 0.027), (0.858, -42.0, 0.021), (0.850, -60.0, 0.018)]


def _cheek_eyes():
    """(x, theta, r) of the cheek eyes on both flanks."""
    out = []
    for x, t_deg, r in _CHEEK_EYES:
        out.append((x, math.radians(t_deg), r))
        out.append((x, math.radians(180.0 - t_deg), r))
    return out


def _face_spot(core, y, z):
    """(s, theta) of the face dome point seen at (y, z) from the front."""
    theta = math.atan2(z, y) if (abs(y) + abs(z)) > 1e-6 else math.radians(90.0)
    cy, cz = core.shape(theta)
    m = math.hypot(cy, cz)
    rho = math.hypot(y, z)
    target = rho / max(m, 1e-6)
    s_front = core.s_at_x(0.9)  # the dome is in front of this
    ss = np.linspace(1e-4, s_front, 400)
    rs = np.array([core.x_r(float(s))[1] for s in ss])
    s = float(np.interp(target, rs, ss))
    return s, theta


def _part_eyes(core):
    bm = bmesh.new()
    for (y, z, r) in _eye_layout():
        s, theta = _face_spot(core, y, z)
        n = core.normal(s, theta)
        axis = (n * 0.55 + Vector((1.0, 0.0, 0.0)) * 0.45).normalized()
        # the centre eye stands out furthest, the outer ones sit nearly flush: a domed compound eye
        stand = 0.006 + 0.03 * max(0.0, 1.0 - math.hypot(y, z) / 0.3)
        base = core.point(s, theta) + axis * stand
        rh = r * 1.32
        sides = 40 if r > 0.06 else 32
        housing = [
            (0.0, -0.05 - stand),
            (rh * 0.96, -0.05 - stand),
            (rh, -0.012),
            (rh, 0.006),
            (rh * 0.985, 0.0125),
            (rh * 0.94, 0.0175),
            (rh * 0.86, 0.0195),
            (r * 1.14, 0.0195),
            (r * 1.08, 0.016),
            (r * 1.05, 0.004),
            (r * 1.02, -0.002),
            (0.0, -0.002),
        ]
        _lathe(bm, base, axis, housing, sides, MAT_BODY)
        # lens dome (eyes material) and a dark pupil ring
        lens = [(r * 1.035, -0.004)]
        for k in range(1, 9):
            a = 0.5 * math.pi * k / 8.0
            lens.append((r * math.cos(a), r * 0.72 * math.sin(a)))
        lens[-1] = (0.0, r * 0.72)
        _lathe(bm, base, axis, lens, sides, MAT_EYES)
        _eye_bolts(bm, base, axis, r, rh)
    for (x, theta, r) in _cheek_eyes():
        s = core.s_at_x(x)
        axis = core.normal(s, theta)
        base = core.point(s, theta) + axis * 0.004
        rh = r * 1.4
        housing = [(0.0, -0.04), (rh, -0.04), (rh, 0.008), (rh * 0.9, 0.013), (r * 1.1, 0.013), (r * 1.04, 0.0),
                   (0.0, 0.0)]
        _lathe(bm, base, axis, housing, 28, MAT_BODY)
        lens = [(r * 1.04, -0.003)] + [(r * math.cos(0.5 * math.pi * k / 6.0), r * 0.7 * math.sin(0.5 * math.pi * k / 6.0))
                                       for k in range(1, 6)] + [(0.0, r * 0.7)]
        _lathe(bm, base, axis, lens, 28, MAT_EYES)
    return _finish_part(bm)


def _eye_bolts(bm, base, axis, r, rh):
    """Three small bolts around an eye housing's rim."""
    u, v, w = _basis(axis)
    for k in range(3):
        a = math.radians(30.0 + 120.0 * k)
        p = base + w * 0.0175 + (u * math.cos(a) + v * math.sin(a)) * (rh * 0.9 + r * 1.14) * 0.5
        _dome(bm, p, w, 0.0045 if r > 0.04 else 0.0032, 0.0028, sides=8, rings=2)


def _catmull_rom_3d(points, n):
    """Uniform Catmull-Rom through 3D points, resampled to n points evenly spaced by arc length."""
    pts = [np.array(p, dtype=float) for p in points]
    ext = [pts[0] * 2.0 - pts[1]] + pts + [pts[-1] * 2.0 - pts[-2]]
    dense = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(48):
            t = k / 48.0
            t2, t3 = t * t, t * t * t
            dense.append(0.5 * ((2.0 * p1) + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3))
    dense.append(pts[-1])
    dense = np.array(dense)
    seg = np.linalg.norm(np.diff(dense, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    out = []
    for k in range(n):
        target = cum[-1] * k / (n - 1)
        out.append(Vector([float(np.interp(target, cum, dense[:, c])) for c in range(3)]))
    return out


def _part_mandibles():
    bm = bmesh.new()
    claws = [
        # (control points, base radius, length samples, squash)
        ([(0.80, 0.205, -0.225), (0.96, 0.245, -0.335), (1.10, 0.222, -0.418), (1.19, 0.150, -0.440),
          (1.235, 0.075, -0.405)], 0.058, 56, 0.62),
        ([(0.84, 0.085, -0.285), (0.97, 0.100, -0.372), (1.08, 0.078, -0.420), (1.14, 0.030, -0.402)],
         0.036, 40, 0.66),
    ]
    for side in (1.0, -1.0):
        for ctrl, r0, n, squash in claws:
            pts = _catmull_rom_3d([(x, y * side, z) for (x, y, z) in ctrl], n)
            scales = []
            for k in range(n):
                t = k / (n - 1)
                taper = (1.0 - t) ** 0.85
                knuckle = 0.0
                for c in (0.30, 0.62):
                    knuckle += 0.22 * math.exp(-((t - c) / 0.035) ** 2)
                scales.append(r0 * (taper * (1.0 + knuckle)) if k < n - 1 else 0.0)
            prof = _circle(1.0, 20, phase=0.0, squash=1.0)
            # flatten sideways (blade) and give it a sharper inner edge
            prof = [(a * squash, b * (1.0 if b >= 0.0 else 0.85)) for (a, b) in prof]
            ups = [Vector((0.0, -0.35 * side, 1.0)).normalized()] * n
            _sweep(bm, pts, prof, MAT_BODY, up_hints=ups, scales=scales, point_tip=True)
            # hinge ball at the root
            _lathe(bm, pts[0], (pts[1] - pts[0]), [(0.0, -r0 * 1.25)] +
                   [(r0 * 1.25 * math.sin(math.pi * k / 10.0), -r0 * 1.25 * math.cos(math.pi * k / 10.0))
                    for k in range(1, 10)] + [(0.0, r0 * 1.25)], 20, MAT_BODY)
    return _finish_part(bm)


def _part_ports():
    bm = bmesh.new()
    for loc, d in get_socket_frames():
        prof = [
            (0.0, -0.15),
            (0.094, -0.15),
            (0.101, -0.045),
            (0.104, -0.016),
            (0.104, -0.006),
            (0.1, 0.0),
            (0.092, 0.0045),
            (0.076, 0.0045),
            (0.07, 0.0),
            (0.067, -0.03),
            (0.058, -0.04),
            (0.0, -0.04),
        ]
        _lathe(bm, loc, d, prof, 32, MAT_BODY)
        # a ring of sleeve bands down the port
        for h in (-0.03, -0.075):
            u, v, w = _basis(d)
            _lathe(bm, Vector(loc) + w * h, d, [(0.0, -0.006), (0.106, -0.006), (0.11, -0.002), (0.11, 0.002),
                                               (0.106, 0.006), (0.0, 0.006)], 32, MAT_BODY)
        u, v, w = _basis(d)
        for k in range(4):
            a = math.radians(45.0 + 90.0 * k)
            p = Vector(loc) + w * 0.0045 + (u * math.cos(a) + v * math.sin(a)) * 0.084
            _dome(bm, p, w, 0.0055, 0.0032, sides=8, rings=2)
    return _finish_part(bm)


def _part_tail_boss(core):
    bm = bmesh.new()
    x_tail = core.x[-1]
    prof = [(0.0, -0.06), (0.1, -0.06), (0.105, -0.01), (0.098, 0.004), (0.082, 0.012), (0.05, 0.016),
            (0.044, 0.008), (0.0, 0.008)]
    _lathe(bm, (x_tail + 0.01, 0.0, -0.02), (-1.0, 0.0, 0.0), prof, 40, MAT_BODY)
    _lathe(bm, (x_tail + 0.018, 0.0, -0.02), (-1.0, 0.0, 0.0), [(0.0, -0.01), (0.032, -0.01), (0.03, 0.006),
                                                                 (0.0, 0.012)], 24, MAT_EYES)
    return _finish_part(bm)


# ---------------------------------------------------------------------------------------------------------------------
# Near head

def build_head(collection=None):
    """Near head mesh 'SM_MechSentinel_Head' (no tentacles) with SOCKET_Tentacle_00..07 children, UV0, slots
    [Body, Eyes]. Object sits at the origin with identity transform."""
    core = Core()
    bm = bmesh.new()
    _merge(bm, _part_core(core))
    for (xf, xb) in _PLATES:
        _merge(bm, _part_plate(core, xf, xb))
        _merge(bm, _part_plate_rivets(core, xf, xb))
    _merge(bm, _part_closed_bead(core, 0.990, 0.05, 0.03, d=0.002, brow=1.2))  # face frame, heavy brow
    for x in (-0.810, -0.865, -0.920):                                          # collar ribs
        _merge(bm, _part_closed_bead(core, x, 0.036, 0.022))
    _merge(bm, _part_belly_ribs(core))
    _merge(bm, _part_hoses(core))
    _merge(bm, _part_gills(core))
    _merge(bm, _part_eyes(core))
    _merge(bm, _part_mandibles())
    _merge(bm, _part_ports())
    _merge(bm, _part_tail_boss(core))
    _smooth_and_sharpen(bm)
    obj = C.mesh_object_from_bmesh(HEAD_NAME, bm, collection)
    C.assign_slots(obj, with_eyes=True)
    C.apply_transforms(obj)
    C.smart_uv(obj, angle_deg=50.0, margin=0.004)
    for i, (loc, d) in enumerate(get_socket_frames()):
        C.add_socket(obj, i, loc, d, collection)
    return obj


# ---------------------------------------------------------------------------------------------------------------------
# Far LOD: the same silhouette at low resolution (the plates as one raised band), the eyes as glowing studs, the
# mandibles, and 8 baked trailing tentacles at the in-game length.

def _far_core(core, n_s=22, n_t=14):
    bm = bmesh.new()
    ss = np.linspace(1e-3, core.length - 1e-3, n_s)
    thetas = [2.0 * math.pi * k / n_t + math.pi / n_t for k in range(n_t)]
    s_plates_f, s_plates_b = core.s_at_x(0.93), core.s_at_x(-0.66)

    def lift(s, t):
        if not (s_plates_f <= s <= s_plates_b):
            return 0.0
        t_norm = (t - math.radians(90.0) + math.pi) % (2.0 * math.pi) - math.pi
        return 0.02 if abs(t_norm) <= math.radians(128.0) else 0.0

    rings = [[bm.verts.new(core.offset(float(s), t, lift(float(s), t))) for t in thetas] for s in ss]
    for ra, rb in zip(rings[:-1], rings[1:]):
        _connect_rings(bm, ra, rb, MAT_BODY)
    _fan(bm, bm.verts.new((core.x[0], 0.0, 0.0)), list(reversed(rings[0])), MAT_BODY)
    _fan(bm, bm.verts.new((core.x[-1], 0.0, 0.0)), rings[-1], MAT_BODY)
    _finish_part(bm)
    for (y, z, r) in _eye_layout():
        s, theta = _face_spot(core, y, z)
        base = core.point(s, theta)
        axis = (core.normal(s, theta) * 0.55 + Vector((1.0, 0.0, 0.0)) * 0.45).normalized()
        stud = bmesh.new()
        _lathe(stud, base, axis, [(r * 1.15, -0.02), (r * 1.1, 0.01), (0.0, 0.01 + r * 0.6)], 6, MAT_EYES)
        _finish_part(stud)
        _merge(bm, stud)
    for side in (1.0, -1.0):
        ctrl = [(0.80, 0.205 * side, -0.225), (1.02, 0.24 * side, -0.38), (1.19, 0.15 * side, -0.44),
                (1.235, 0.075 * side, -0.405)]
        pts = _catmull_rom_3d(ctrl, 6)
        claw = bmesh.new()
        _sweep(claw, pts, _circle(1.0, 4, phase=math.pi / 4.0), MAT_BODY,
               scales=[0.055, 0.045, 0.035, 0.022, 0.012, 0.0], point_tip=True)
        _finish_part(claw)
        _merge(bm, claw)
    return bm


def build_far_lod(tentacle_sweep_fn, collection=None):
    """Far LOD 'SM_MechSentinel_Far': low-resolution head + 8 trailing tentacles (FAR_TENTACLE_LENGTH) swept with
    tentacle_sweep_fn(points, root_radius, tip_radius, sides, name) -> mesh object. Slots [Body, Eyes]."""
    core = Core()
    bm = _far_core(core)
    frames = get_socket_frames()
    temp_objects = []
    for i, (loc, d) in enumerate(frames):
        pts = LP.trailing_tentacle_points(i, length=FAR_TENTACLE_LENGTH, count=FAR_TENTACLE_POINTS, frames=frames)
        pts[0] = pts[0] - d * 0.06  # root sinks into the port: no visible gap
        obj = tentacle_sweep_fn(pts, FAR_TENTACLE_ROOT_RADIUS, FAR_TENTACLE_TIP_RADIUS, FAR_TENTACLE_SIDES,
                                f"TMP_FarTentacle_{i:02d}")
        temp_objects.append(obj)
    bpy.context.view_layer.update()
    for obj in temp_objects:
        LP._append_object_mesh(bm, obj, MAT_BODY)
    for obj in temp_objects:
        me = obj.data if obj.type == 'MESH' else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    for f in bm.faces:
        f.smooth = False
    far = C.mesh_object_from_bmesh(FAR_NAME, bm, collection)
    C.assign_slots(far, with_eyes=True)
    C.apply_transforms(far)
    C.smart_uv(far, angle_deg=55.0, margin=0.006)
    return far
