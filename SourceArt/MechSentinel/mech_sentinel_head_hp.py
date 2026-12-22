# Mech Sentinel head, high poly: near mesh (SM_MechSentinel_Head, with SOCKET_Tentacle_XX children) and far LOD
# (SM_MechSentinel_Far, simplified head + 8 baked trailing tentacles).
#
# An original design in the spirit of the swarm hunters of machine-world sci-fi, at the detail level of the project's
# Burrower: an armoured carapace over the top (five chevron plates with panel lines, raised tiles, bolts, louvred
# vents, a raked crest and two clamped conduits), open flanks of synthetic muscle (fibre bundles, a crossing layer,
# bolted straps, long hydraulic pistons) behind an armoured flank plate with glowing gill vents, a mechanical face
# (sector-capped frame, heavy brow plate, chin plates, 13 ribbed lens barrels with iris rings, the 7 large ones hooded,
# sensor studs), a cheek casing with sensor eyes on each side, jaw muscles, jointed mandibles with chisel teeth and a
# piston, a belly keel of vertebrae with corrugated hoses and cables, a ventral sensor, a toothed collar with clamped
# tentacle ports and cables, and a glowing tail reactor. Built procedurally (deterministic, no randomness): about 520k
# triangles, meant to be imported with Nanite.
#
# Same contract as the low-poly head (mech_sentinel_head.py): meters, nose = +X, up = +Z, origin = centre of the head
# body, length about 2.4 m, within 0.65 m of the X axis (hit capsule), material slots [Body, Eyes], sockets
# SOCKET_Tentacle_00..07 at the same places (get_socket_frames), so the Unreal side needs no change.

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

import enemy_ink_blender as X
import mech_sentinel_common as C
import mech_sentinel_head as LP
import mech_sentinel_kit as K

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
        self._r_by_x = self.r[order]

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

    # Vectorised and parametrised by x (for the parts placed along the body, away from the two poles).
    def s_at_x_v(self, X):
        return np.interp(X, self._x_sorted, self._s_by_x)

    def x_at_s_v(self, S):
        return np.interp(S, self.s, self.x)

    def base_x(self, X, TH):
        X, TH = np.broadcast_arrays(np.asarray(X, float), np.asarray(TH, float))
        R = np.interp(X, self._x_sorted, self._r_by_x)
        c, sn = np.cos(TH), np.sin(TH)
        e = 2.0 / self.p
        cy = np.sign(c) * np.abs(c) ** e
        cz = np.sign(sn) * np.abs(sn) ** e
        cz = np.where(sn < 0.0, cz * self.belly, cz)
        return np.stack([X, R * cy, R * cz], -1)

    def nrm_x(self, X, TH, eps=1e-4):
        X, TH = np.broadcast_arrays(np.asarray(X, float), np.asarray(TH, float))
        dx = self.base_x(X + eps, TH) - self.base_x(X - eps, TH)
        dt = self.base_x(X, TH + eps) - self.base_x(X, TH - eps)
        n = K.nz(np.cross(dx, dt))
        out = self.base_x(X, TH) * np.array([0.0, 1.0, 1.0])
        flip = np.sum(n * out, -1) < 0.0
        return np.where(flip[..., None], -n, n)

    def pt(self, X, TH, OFF=0.0):
        """Points on the body (x, theta), pushed OFF along the outward normal. Arrays broadcast; returns (..., 3)."""
        X, TH, OFF = np.broadcast_arrays(np.asarray(X, float), np.asarray(TH, float), np.asarray(OFF, float))
        return self.base_x(X, TH) + self.nrm_x(X, TH) * OFF[..., None]

    def frame_x(self, x, th):
        """(point, along +x, around +theta, normal) at one surface point, as numpy vectors."""
        p = self.base_x(x, th)
        n = self.nrm_x(x, th)
        tx = K.nz(self.base_x(x + 1e-3, th) - self.base_x(x - 1e-3, th))
        ta = K.nz(np.cross(tx, n))  # toward increasing theta
        return p, tx, ta, n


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
# The carapace covers the top; the flanks below it are open: muscle, pistons, vents (see _part_muscles).
_PLATE_THETA = (math.radians(-12.0), math.radians(192.0))
_PLATE_LIFT_FRONT = 0.010
_PLATE_LIFT_REAR = 0.034
_PLATE_THICKNESS = 0.013
_PLATE_SPINE_HEIGHT = 0.028
_PLATE_SPINE_WIDTH = 0.040
# Panel lines: grooves along the plates at these angles, and one across the side panels half way along each plate.
_PLATE_GROOVES = [math.radians(a) for a in (90.0 - 46.0, 90.0 + 46.0)]
_PLATE_GROOVE_DEPTH = 0.0035
_PLATE_GROOVE_WIDTH = 0.0055
_PLATE_CROSS_GROOVE_FROM = math.radians(46.0)  # off the spine: the cross groove only cuts the side panels


def _plate_thetas(core, s_mid, n=180):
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


def _plate_relief(core, s, theta, u=0.5, length=0.0):
    _x, r = core.x_r(s)
    arc_spine = (theta - math.radians(90.0)) * r
    relief = _PLATE_SPINE_HEIGHT * math.exp(-(arc_spine / _PLATE_SPINE_WIDTH) ** 2)
    for g in _PLATE_GROOVES:
        arc = (theta - g) * r
        relief -= _PLATE_GROOVE_DEPTH * math.exp(-(arc / _PLATE_GROOVE_WIDTH) ** 2)
    if length > 0.0:
        side = float(K.smoothstep(_PLATE_CROSS_GROOVE_FROM, _PLATE_CROSS_GROOVE_FROM + math.radians(5.0),
                                  abs(theta - math.radians(90.0))))
        relief -= side * _PLATE_GROOVE_DEPTH * math.exp(-(((u - 0.5) * length) / _PLATE_GROOVE_WIDTH) ** 2)
    return relief


def _plate_relief_v(core, X, TH, U, length):
    """_plate_relief for arrays (x parametrised)."""
    R = np.interp(X, core._x_sorted, core._r_by_x)
    rel = _PLATE_SPINE_HEIGHT * np.exp(-(((TH - math.radians(90.0)) * R) / _PLATE_SPINE_WIDTH) ** 2)
    for g in _PLATE_GROOVES:
        rel = rel - _PLATE_GROOVE_DEPTH * np.exp(-(((TH - g) * R) / _PLATE_GROOVE_WIDTH) ** 2)
    side = K.smoothstep(_PLATE_CROSS_GROOVE_FROM, _PLATE_CROSS_GROOVE_FROM + math.radians(5.0),
                        np.abs(TH - math.radians(90.0)))
    return rel - side * _PLATE_GROOVE_DEPTH * np.exp(-(((U - 0.5) * length) / _PLATE_GROOVE_WIDTH) ** 2)


def _plate_lift_v(U, TH):
    lift = _PLATE_LIFT_FRONT + (_PLATE_LIFT_REAR - _PLATE_LIFT_FRONT) * (np.asarray(U, float) ** 1.6)
    edge = np.minimum(TH - _PLATE_THETA[0], _PLATE_THETA[1] - TH)
    k = np.clip(1.0 - edge / _PLATE_FLARE_ANGLE, 0.0, 1.0)
    return lift + _PLATE_FLARE * k * k * (3.0 - 2.0 * k)


def plate_surface(core, index, U, TH, extra=0.0):
    """Top surface of dorsal plate `index` at (u along the plate 0..1, theta): (points, normals), arrays."""
    x_front, x_back = _PLATES[index]
    U, TH = np.broadcast_arrays(np.asarray(U, float), np.asarray(TH, float))
    half = max(abs(_PLATE_THETA[0] - math.radians(90.0)), abs(_PLATE_THETA[1] - math.radians(90.0)))
    sw = _PLATE_SWEEP * np.minimum(1.0, np.abs(TH - math.radians(90.0)) / half)
    rear_sw = sw * (_LAST_PLATE_REAR_SWEEP if index == len(_PLATES) - 1 else 1.0)
    s_f, s_b = core.s_at_x_v(x_front - sw), core.s_at_x_v(x_back - rear_sw)
    X = core.x_at_s_v(s_f + (s_b - s_f) * U)
    off = _plate_lift_v(U, TH) + _plate_relief_v(core, X, TH, U, x_front - x_back) + extra
    return core.pt(X, TH, off), core.nrm_x(X, TH)


def _part_plate(core, x_front, x_back, n_u=30):
    bm = bmesh.new()
    s_f, s_b = core.s_at_x(x_front), core.s_at_x(x_back)
    thetas = _plate_thetas(core, 0.5 * (s_f + s_b))
    length = x_front - x_back
    us = sorted(set(list(np.linspace(0.0, 1.0, n_u)) + [0.5 + f * _PLATE_GROOVE_WIDTH / length
                                                         for f in (-2.0, -1.2, -0.6, 0.0, 0.6, 1.2, 2.0)]))
    outer, inner = [], []
    for u in us:
        ss = [_plate_s(core, x_front, x_back, u, t) for t in thetas]
        outer.append([bm.verts.new(core.offset(s, t, _plate_lift(u, t) + _plate_relief(core, s, t, u, length)))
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
        lift = _plate_lift(u, t) + _plate_relief(core, s, t, u, x_front - x_back)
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


# Cheek sensors on the cheek casing, +Y side: (x, theta in deg, lens radius).
# The -Y side is the mirror image (theta -> 180 - theta).
_CHEEK_EYES = [(0.915, -27.0, 0.024), (0.872, -29.0, 0.019), (0.885, -19.5, 0.016)]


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


# ---------------------------------------------------------------------------------------------------------------------
# Detail parts: built with the kit (numpy grids -> one object per part), mirrored where symmetric.

_DEG = math.radians
_TILE_BOLT_R = 0.0055


def _oriented_grid(P, normal_hint):
    """Flips a grid's v order if its faces would point against normal_hint (so solidify goes inward)."""
    i, j = P.shape[0] // 2, P.shape[1] // 2
    du = P[i + 1, j] - P[i, j]
    dv = P[i, j + 1] - P[i, j]
    if np.dot(np.cross(du, dv), normal_hint) < 0.0:
        return P[:, ::-1]
    return P


def _shell(name, P, normal_hint, thick, bevel=0.003, bevel_segments=2, mat=K.MAT_BODY):
    mb = K.MB()
    mb.grid(_oriented_grid(np.asarray(P, float), normal_hint), mat=mat)
    ob = mb.obj(name, fix_normals=False)
    if thick:
        K.solidify(ob, thick)
    if bevel:
        K.bevel_mod(ob, bevel, bevel_segments, 30.0)
    return ob


def _body_shell(core, name, x0, x1, th0, th1, off0, off1, thick, nu=16, nv=16, bevel=0.003, xfun=None):
    """Body-conforming armour piece over x0..x1, th0..th1 with offset off0 (at x0) -> off1 (at x1)."""
    u = np.linspace(0.0, 1.0, nu + 1)[:, None] * np.ones((1, nv + 1))
    v = np.ones((nu + 1, 1)) * np.linspace(0.0, 1.0, nv + 1)[None, :]
    X = xfun(u, v) if xfun is not None else x0 + (x1 - x0) * u
    TH = th0 + (th1 - th0) * v
    OFF = off0 + (off1 - off0) * u
    P = core.pt(X, TH, OFF)
    hint = core.nrm_x(X[nu // 2, nv // 2], TH[nu // 2, nv // 2])
    return _shell(name, P, hint, thick, bevel)


def _part_plate_tiles(core):
    """Raised armour tiles with corner bolts on the plates, either side of the spine and on the flanks, and louvred
    vents on the flanks of plates 1 and 3."""
    objs = []
    bolts = K.MB()
    vents = K.MB()
    for i in range(len(_PLATES)):
        tiles = [((0.14, 0.76), (96.0, 128.0)), ((0.14, 0.76), (52.0, 84.0))]
        flank = [((0.12, 0.40), (148.0, 184.0)), ((0.12, 0.40), (-4.0, 32.0)),
                 ((0.60, 0.86), (148.0, 184.0)), ((0.60, 0.86), (-4.0, 32.0))]
        if i in (0, 2, 4):
            tiles += flank
        for (u0, u1), (t0, t1) in tiles:
            U = np.linspace(u0, u1, 13)[:, None] * np.ones((1, 17))
            TH = np.ones((13, 1)) * np.linspace(_DEG(t0), _DEG(t1), 17)[None, :]
            P, N = plate_surface(core, i, U, TH, extra=0.0075)
            objs.append(_shell(f"TMP_Tile_{i}", P, N[6, 8], 0.010, bevel=0.0025))
            cu = np.array([u0 + 0.05 * (u1 - u0) + 0.03, u1 - 0.03])
            ct = np.array([_DEG(t0) + _DEG(2.6), _DEG(t1) - _DEG(2.6)])
            CU, CT = np.meshgrid(cu, ct, indexing='ij')
            BP, BN = plate_surface(core, i, CU, CT, extra=0.0075)
            K.bolts_into(bolts, BP.reshape(-1, 3), BN.reshape(-1, 3), r=_TILE_BOLT_R, h=0.005)
        if i in (1, 3):
            for t_c in (14.0, 166.0):
                P0, N0 = plate_surface(core, i, 0.46, _DEG(t_c), extra=-0.003)
                Pa, _ = plate_surface(core, i, 0.46, _DEG(t_c + 1.0))
                Pu, _ = plate_surface(core, i, 0.52, _DEG(t_c))
                ex = K.nz(Pa - P0)
                ey = K.nz(Pu - P0)
                ey = K.nz(ey - N0 * np.dot(ey, N0))
                ex = K.nz(np.cross(ey, N0))
                K.grille_into(vents, P0, ex, ey, N0, 0.11, 0.105, slats=8, frame=0.009, depth=0.014, tilt=-38.0)
    objs.append(bolts.obj("TMP_TileBolts"))
    objs.append(vents.obj("TMP_PlateVents"))
    return objs


def _part_crest(core):
    """A raked fin on the spine of every plate (lower toward the front, inside the hit capsule) with a socket block."""
    mb = K.MB()
    bolts = K.MB()
    for i in range(len(_PLATES)):
        P0, N0 = plate_surface(core, i, 0.16, _DEG(90.0), extra=-0.012)
        P1, N1 = plate_surface(core, i, 0.86, _DEG(90.0), extra=-0.012)
        ex = K.nz(P1 - P0)              # backward along the plate
        up = K.nz(N0 + N1)
        ey = K.nz(up - ex * np.dot(up, ex))
        ez = np.cross(ex, ey)
        length = float(np.linalg.norm(P1 - P0))
        r_top = max(math.hypot(P0[1], P0[2]), math.hypot(P1[1], P1[2])) + 0.03
        h = float(np.clip(0.636 - r_top, 0.022, 0.075))
        outline = [(0.0, 0.0), (length, 0.0), (length + 0.03, 0.012 + 0.2 * h), (length * 0.97 + 0.05, h),
                   (length * 0.62, 0.58 * h + 0.012), (length * 0.18, 0.16 * h + 0.012)]
        K.prism_into(mb, P0, ex, ey, ez, outline, 0.011)
        # socket block the fin stands in
        K.box_into(mb, P0 + ex * (length * 0.5) + ey * 0.014, ex, ez, ey, length * 0.96, 0.03, 0.022)
        bp = [P0 + ex * (length * f) + ey * 0.025 + ez * (0.0095 * sgn) for f in (0.08, 0.92) for sgn in (-1, 1)]
        K.bolts_into(bolts, bp, [ey] * 4, r=0.004, h=0.0035)
    ob = K.bevel_mod(mb.obj("TMP_Crest", smooth=False), 0.0018, 1, 30.0)
    return K.join([_zoned(ob), _zoned(bolts.obj("TMP_CrestBolts"))], "TMP_Crest")


def _part_conduits(core):
    """Two armoured conduits per side running over the carapace from under the brow to the collar, held to the
    plates by bracket clamps with bolts."""
    mb = K.MB()
    for th_deg in (38.0, 142.0):
        th = _DEG(th_deg)
        X = np.linspace(0.90, -0.74, 140)
        TH = np.full_like(X, th) + _DEG(1.2) * np.sin(X * 7.0)
        off = 0.047 + 0.004 * np.sin(X * 3.0)
        off = np.where(X > 0.84, off - (X - 0.84) / 0.06 * 0.05, off)     # dives under the brow
        off = np.where(X < -0.68, off - (-0.68 - X) / 0.06 * 0.05, off)   # and into the collar
        P = core.pt(X, TH, off)
        N = core.nrm_x(X, TH)
        K.tube_into(mb, P, N, 0.0155, sides=18, radial=K.ribs(count=90, amp=0.1, sharp=2.0))
        for k in range(10, len(X) - 10, 17):
            p, tx, ta, n = core.frame_x(float(X[k]), float(TH[k]))
            K.box_into(mb, p + n * (off[k] * 0.5 + 0.004), tx, ta, n, 0.026, 0.03, off[k] + 0.006, taper=0.8)
            K.lathe_into(mb, [(0.0, -0.011), (0.0205, -0.011), (0.0215, -0.005), (0.0215, 0.005), (0.0205, 0.011),
                              (0.0, 0.011)], P[k], P[k + 1] - P[k - 1], steps=18)
    return mb.obj("TMP_Conduits")


def _bundle_path(core, x0, th0, x1, th1, r0, n=56, wave=0.0, phase=0.0, sink=0.55):
    t = np.linspace(0.0, 1.0, n)
    X = x0 + (x1 - x0) * t
    TH = _DEG(th0) + (_DEG(th1) - _DEG(th0)) * t + _DEG(wave) * np.sin(2.0 * math.pi * 1.3 * t + phase)
    R = r0 * (0.32 + 0.68 * K.spindle(t, 0.45))
    P = core.pt(X, TH, R * sink)
    N = core.nrm_x(X, TH)
    return P, N, R


# Lateral muscle braid on the open flank, +Y side: (x0, th0, x1, th1, radius, wave deg). Deep bundles run along the
# body under the carapace edge; the crossing layer runs diagonally over them.
_BUNDLES_DEEP = [(0.42, -15.0, -0.80, -19.0, 0.034, 1.5), (0.41, -23.0, -0.80, -27.0, 0.036, 2.0),
                 (0.40, -31.0, -0.79, -35.0, 0.036, 2.5), (0.40, -39.0, -0.78, -43.0, 0.035, 2.0),
                 (0.66, -48.0, -0.76, -51.0, 0.034, 2.5), (0.66, -56.0, -0.73, -58.0, 0.031, 2.0),
                 (0.62, -63.0, -0.70, -65.0, 0.027, 1.5)]
_BUNDLES_CROSS = [(0.30, -60.0, -0.22, -18.0, 0.022, 1.0), (-0.06, -62.0, -0.62, -20.0, 0.022, 1.0),
                  (0.32, -20.0, -0.16, -60.0, 0.019, 1.0), (-0.12, -18.0, -0.70, -58.0, 0.019, 1.0)]
# Jaw muscles from under the cheek casing back and down into the flank.
_BUNDLES_JAW = [(0.94, -40.0, 0.58, -64.0, 0.03, 1.0), (0.93, -47.0, 0.56, -71.0, 0.03, 1.0),
                (0.91, -54.0, 0.58, -78.0, 0.027, 1.0)]
# Armoured flank plate (pauldron) in front of the muscle: x front, x rear, theta top, theta bottom.
_PAULDRON = (0.76, 0.36, -10.0, -45.0)
_STRAPS_X = (0.10, -0.26, -0.58)
# Hydraulic pistons over the muscle: (x0, th0, x1, th1) anchors on the body.
_FLANK_PISTONS = [(0.34, -24.0, -0.46, -30.0), (0.27, -50.0, -0.52, -56.0)]


def _part_muscles(core):
    """The open flank under the carapace: deep fibre bundles, a crossing layer, binding straps with bolts, two long
    hydraulic pistons on brackets, and glowing louvred gill vents in front. Built on +Y and mirrored."""
    mb = K.MB()
    for k, (x0, t0, x1, t1, r0, wave) in enumerate(_BUNDLES_DEEP):
        P, N, R = _bundle_path(core, x0, t0, x1, t1, r0, n=72, wave=wave, phase=0.9 * k, sink=0.4)
        K.tube_into(mb, P, N, R, sides=24, radial=K.fibres(k=18, amp=0.12), wscale=1.35)
    for k, (x0, t0, x1, t1, r0, wave) in enumerate(_BUNDLES_CROSS):
        P, N, R = _bundle_path(core, x0, t0, x1, t1, r0, n=56, wave=wave, phase=1.7 * k, sink=1.7)
        K.tube_into(mb, P, N, R, sides=18, radial=K.fibres(k=12, amp=0.12), wscale=1.1)
    for k, (x0, t0, x1, t1, r0, wave) in enumerate(_BUNDLES_JAW):
        P, N, R = _bundle_path(core, x0, t0, x1, t1, r0, n=48, wave=wave, phase=2.3 * k, sink=0.45)
        K.tube_into(mb, P, N, R, sides=22, radial=K.fibres(k=16, amp=0.12), wscale=1.3)
    hard = K.MB()
    for x in _STRAPS_X:
        th = np.linspace(_DEG(-4.0), _DEG(-70.0), 48)
        X = np.full_like(th, x)
        P = core.pt(X, th, 0.058)
        N = core.nrm_x(X, th)
        sec = [(0.004, -0.016), (0.009, -0.013), (0.009, 0.013), (0.004, 0.016), (-0.004, 0.016), (-0.004, -0.016)]
        # sink both ends: under the carapace edge and into the belly
        P[:6] -= N[:6] * np.linspace(0.05, 0.0, 6)[:, None]
        P[-5:] -= N[-5:] * np.linspace(0.0, 0.05, 5)[:, None]
        hard.grid(K.loft_rows(P, N, [sec] * len(P)), close_v=True, caps=True)
        K.bolts_into(hard, [P[9] + N[9] * 0.009, P[-8] + N[-8] * 0.009], [N[9], N[-8]], r=0.006, h=0.005)
    for (x0, t0, x1, t1) in _FLANK_PISTONS:
        a, ta_, _tb, na = core.frame_x(x0, _DEG(t0))
        b, tb_, _tb2, nb = core.frame_x(x1, _DEG(t1))
        pa = a + na * 0.075
        pb = b + nb * 0.075
        for p, n, tx in ((a, na, ta_), (b, nb, tb_)):
            side = np.cross(n, tx)
            K.box_into(hard, p + n * 0.04, tx, side, n, 0.05, 0.034, 0.08, taper=0.7)
            K.bolts_into(hard, [p + n * 0.012 + tx * 0.032 * sg for sg in (-1, 1)], [n, n], r=0.006, h=0.005)
        K.piston_into(hard, pa, pb, K.nz(na + nb), r0=0.02, r1=0.011, split=0.52, sides=18)
    # pauldron: a thick flank plate with a raised inner tile, two glowing gill vents set into it, bolts
    xf, xr, tt, tb = _PAULDRON
    plates = [_body_shell(core, "TMP_Pauldron", xf, xr, _DEG(tt), _DEG(tb), 0.03, 0.042, 0.026, nu=20, nv=18,
                          bevel=0.0045)]
    plates.append(_body_shell(core, "TMP_PauldronTile", xf - 0.03, xr + 0.05, _DEG(tt - 4.0), _DEG(tt - 13.0),
                              0.04, 0.052, 0.012, nu=14, nv=8, bevel=0.003))
    for xc in (0.63, 0.50):
        p, tx, ta, n = core.frame_x(xc, _DEG(-31.0))
        off = 0.03 + 0.012 * (xf - xc) / (xf - xr)
        # stands on the pauldron's outer face (at off): any lower and the plate hides the slats and the glow
        K.grille_into(hard, p + n * (off + 0.0005), ta, tx, n, 0.085, 0.1, slats=9, frame=0.009, depth=0.013,
                      tilt=40.0, glow=True)
    bp, bn = [], []
    for x in (xf - 0.025, xr + 0.025):
        for t in (tt - 3.0, tb + 3.0):
            off = 0.03 + 0.012 * (xf - x) / (xf - xr)
            q, _a, _b, qn = core.frame_x(x, _DEG(t))
            bp.append(q + qn * off)
            bn.append(qn)
    K.bolts_into(hard, bp, bn, r=0.0075, h=0.0065)
    ob = K.join([_zoned(p) for p in [mb.obj("TMP_Muscles"), hard.obj("TMP_FlankHardware", smooth=False)] + plates],
                "TMP_MuscleSide")
    return K.mirror_y(ob)


def _part_belly(core):
    """Under the body: a keel of armoured vertebrae with a ridge, corrugated hoses with clamps, cable runs with clips,
    and a ventral sensor pod."""
    mb = K.MB()
    bolts = K.MB()
    xs = np.linspace(0.40, -0.66, 9)
    for x in xs:
        p, tx, ta, n = core.frame_x(float(x), _DEG(270.0))
        K.box_into(mb, p + n * 0.008, tx, ta, n, 0.095, 0.09, 0.032, taper=0.82)
        K.box_into(mb, p + n * 0.03, tx, ta, n, 0.07, 0.024, 0.02, taper=0.7)
        K.bolts_into(bolts, [p + n * 0.024 + ta * 0.034 * sgn for sgn in (-1, 1)], [n, n], r=0.006, h=0.005)
    keel = K.bevel_mod(mb.obj("TMP_Keel", smooth=False), 0.003, 1, 30.0)
    soft = K.MB()
    for th_deg in (-81.0, 261.0):
        th = _DEG(th_deg)
        X = np.linspace(0.70, -0.84, 120)
        ramp = np.minimum(1.0, np.minimum((X - -0.84) / 0.12, (0.70 - X) / 0.12))
        ramp = ramp * ramp * (3.0 - 2.0 * ramp)
        TH = th + _DEG(1.6) * np.sin(X * 9.0)
        P = core.pt(X, TH, 0.034 * ramp - 0.012 * (1.0 - ramp))
        N = core.nrm_x(X, TH)
        K.tube_into(soft, P, N, 0.0155, sides=16, radial=K.ribs(count=64, amp=0.2))
        for k in range(12, len(X) - 12, 18):
            K.lathe_into(soft, [(0.0, -0.007), (0.021, -0.007), (0.023, -0.004), (0.023, 0.004), (0.021, 0.007),
                                (0.0, 0.007)], P[k], P[k + 1] - P[k - 1], steps=16)
        # thin cables between the hose and the muscle, held by clips
        for dth, rc in ((4.5, 0.0055), (7.5, 0.0065)):
            sgn = 1.0 if th_deg < 0 else -1.0
            TH2 = th + sgn * _DEG(dth) + _DEG(0.8) * np.sin(X * 6.0 + dth)
            P2 = core.pt(X, TH2, rc + 0.002 + 0.006 * ramp)
            N2 = core.nrm_x(X, TH2)
            K.tube_into(soft, P2, N2, rc, sides=10)
        for k in range(20, len(X) - 20, 26):
            p, tx, ta, n = core.frame_x(float(X[k]), th + sgn * _DEG(6.0))
            K.box_into(soft, p + n * 0.012, tx, ta, n, 0.014, 0.05, 0.012)
    p, tx, ta, n = core.frame_x(0.54, _DEG(270.0))
    K.lathe_into(soft, [(0.0, -0.03), (0.05, -0.03), (0.052, 0.0), (0.046, 0.016), (0.036, 0.022), (0.03, 0.022),
                        (0.0, 0.022)], p, n, steps=40)
    K.lathe_into(soft, [(0.0, 0.016)] + [(0.027 * math.cos(a), 0.016 + 0.02 * math.sin(a))
                                          for a in np.linspace(0.0, math.pi / 2, 8)[:-1]] + [(0.0, 0.036)],
                 p, n, steps=40, mat=K.MAT_EYES)
    return [keel, bolts.obj("TMP_KeelBolts"), soft.obj("TMP_BellySoft")]


def _part_face(core):
    """Mechanical face: armoured sector caps on the face frame, a heavy brow plate over the top eyes, chin plates, and
    the eyes as ribbed lens barrels with iris rings and bolts (hoods on the large ones), plus small sensor studs
    between them."""
    objs = []
    # sector caps on the face frame bead (bead: width 0.05, height 0.03, brow 1.2)
    caps = K.MB()
    for k in range(12):
        a0 = _DEG(30.0 * k + 2.0)
        a1 = _DEG(30.0 * k + 28.0)
        mid = 0.5 * (a0 + a1)
        kk = max(0.0, math.sin(mid)) ** 1.5
        h = 0.03 * (1.0 + 1.2 * kk) + 0.004
        w = 0.05 * (1.0 + 0.6 * kk) * 0.42
        objs.append(_body_shell(core, f"TMP_Sector_{k}", 0.990 + w, 0.990 - w, a0, a1, h, h, 0.012, nu=6, nv=10,
                                bevel=0.0025))
        p, tx, ta, n = core.frame_x(0.990, mid)
        K.bolts_into(caps, [p + n * h], [n], r=0.006, h=0.005)
    # brow plate over the top of the face, and two chin plates under it
    objs.append(_body_shell(core, "TMP_Brow", 1.062, 0.925, _DEG(50.0), _DEG(130.0), 0.072, 0.07, 0.018, nu=14,
                            nv=26, bevel=0.004))
    for k, a in enumerate(np.linspace(_DEG(64.0), _DEG(116.0), 5)):
        p, tx, ta, n = core.frame_x(0.95, float(a))
        K.bolts_into(caps, [p + n * 0.07], [n], r=0.0065, h=0.006)
    for xa, xb, offa, offb, t0, t1 in ((1.035, 0.93, 0.032, 0.022, 238.0, 302.0),
                                       (0.955, 0.865, 0.024, 0.016, 244.0, 296.0)):
        objs.append(_body_shell(core, "TMP_Chin", xa, xb, _DEG(t0), _DEG(t1), offa, offb, 0.016, nu=10, nv=20,
                                bevel=0.0035))
    objs.append(caps.obj("TMP_FaceBolts"))
    # eyes
    eyes = K.MB()
    for idx, (y, z, r) in enumerate(_eye_layout()):
        s, theta = _face_spot(core, y, z)
        n = core.normal(s, theta)
        axis = (n * 0.55 + Vector((1.0, 0.0, 0.0)) * 0.45).normalized()
        stand = 0.006 + 0.03 * max(0.0, 1.0 - math.hypot(y, z) / 0.3)
        base = np.array(core.point(s, theta) + axis * stand)
        ax = np.array(axis)
        _eye_barrel(eyes, base, ax, r, stand, big=r > 0.04)
    for k in range(6):
        a = _DEG(120.0 + 60.0 * k)
        y, z = 0.238 * math.cos(a), 0.238 * math.sin(a)
        s, theta = _face_spot(core, y, z)
        n = np.array(core.normal(s, theta))
        p = np.array(core.point(s, theta))
        K.lathe_into(eyes, [(0.0, -0.01), (0.013, -0.01), (0.013, 0.006), (0.011, 0.009), (0.0, 0.009)], p, n,
                     steps=16)
        K.lathe_into(eyes, [(0.0, 0.008), (0.0085, 0.008), (0.006, 0.012), (0.0, 0.0135)], p, n, steps=16,
                     mat=K.MAT_EYES)
    for (x, theta, r) in _cheek_eyes():
        p, tx, ta, n = core.frame_x(x, theta)
        _eye_barrel(eyes, p + n * 0.02, n, r, 0.02, big=False)  # on the cheek casing
    objs.append(eyes.obj("TMP_Eyes", weld=True))
    return objs


def _eye_barrel(mb, base, axis, r, stand, big):
    """One eye: a lens barrel with ribs (and a hood on the big ones), an iris ring, the glowing lens dome, bolts."""
    rh = r * 1.32
    depth = 0.05 + stand
    prof = [(0.0, -depth), (rh * 0.96, -depth), (rh, -0.012), (rh, 0.0)]
    # three ribs up the barrel
    for k in range(3):
        h0 = 0.0015 + 0.0058 * k
        prof += [(rh * 1.04, h0), (rh * 1.04, h0 + 0.0028), (rh, h0 + 0.0036)]
    prof += [(rh, 0.019), (rh * 0.95, 0.0215), (r * 1.2, 0.0215), (r * 1.14, 0.017), (r * 1.08, 0.004),
             (r * 1.02, -0.002), (0.0, -0.002)]
    sides = 44 if big else 30
    K.lathe_into(mb, prof, base, axis, steps=sides)
    # iris ring: a dark annulus just under the lens rim
    K.lathe_into(mb, [(r * 1.02, -0.001), (r * 1.06, 0.004), (r * 0.9, 0.0055), (r * 0.84, 0.002)], base, axis,
                 steps=sides)
    lens = [(r * 0.86, 0.0)] + [(r * 0.86 * math.cos(a), 0.002 + r * 0.62 * math.sin(a))
                                for a in np.linspace(0.0, math.pi / 2, 9)[1:-1]] + [(0.0, 0.002 + r * 0.62)]
    K.lathe_into(mb, lens, base, axis, steps=sides, caps=False, mat=K.MAT_EYES)
    e1, e2 = K.perp_basis(axis)
    if big:
        # hood: a partial shroud over the top of the barrel
        up = np.array([0.0, 0.0, 1.0])
        hood_dir = K.nz(up - axis * np.dot(up, axis))
        ang = np.linspace(-1.25, 1.25, 17)
        side = np.cross(axis, hood_dir)
        rows = []
        for hh, rr in ((0.019, rh * 1.0), (0.034, rh * 1.02), (0.040, rh * 0.98)):
            rows.append([base + axis * hh + (hood_dir * math.cos(a) + side * math.sin(a)) * rr for a in ang])
        rows_in = [[base + axis * hh + (hood_dir * math.cos(a) + side * math.sin(a)) * (rr - 0.004) for a in ang]
                   for hh, rr in ((0.040, rh * 0.98), (0.034, rh * 1.02), (0.019, rh * 1.0))]
        mb.grid(np.array(rows + rows_in), close_u=True)
    k = 4 if big else 3
    pts = [base + axis * 0.0215 + (e1 * math.cos(a) + e2 * math.sin(a)) * (rh * 0.9 + r * 1.2) * 0.5
           for a in np.linspace(0.0, 2.0 * math.pi, k + 1)[:-1] + 0.5]
    K.bolts_into(mb, pts, [axis] * k, r=0.0042 if big else 0.003, h=0.0035)


def _part_cheeks(core):
    """Armoured cheek casing on each side of the face, cut along plate 0's chevron, with strakes, a small vent and
    bolts; a hydraulic piston from its lower edge drives the big mandible."""
    objs = []
    plate0_front = _PLATES[0][0]
    half = max(abs(_PLATE_THETA[0] - _DEG(90.0)), abs(_PLATE_THETA[1] - _DEG(90.0)))

    def xfun(u, v):
        th = _DEG(-34.0) + (_DEG(28.0) - _DEG(-34.0)) * v
        x_rear = plate0_front - _PLATE_SWEEP * np.minimum(1.0, np.abs(th - _DEG(90.0)) / half) + 0.006
        return 0.966 + (x_rear - 0.966) * u

    objs.append(_body_shell(core, "TMP_Cheek", 0.966, 0.75, _DEG(-34.0), _DEG(28.0), 0.016, 0.016, 0.022, nu=18,
                            nv=24, bevel=0.0035, xfun=xfun))
    mb = K.MB()
    for th_deg in (-12.5, 14.0):
        X = np.linspace(0.955, 0.80 if th_deg > 0 else 0.74, 20)
        TH = np.full_like(X, _DEG(th_deg))
        P = core.pt(X, TH, 0.0205)
        N = core.nrm_x(X, TH)
        sec = [(-0.004, -0.007), (0.004, -0.009), (0.004, 0.009), (-0.004, 0.007)]
        mb.grid(K.loft_rows(P, N, [sec] * len(P)), close_v=True, caps=True)
    p, tx, ta, n = core.frame_x(0.88, _DEG(-4.0))
    K.grille_into(mb, p + n * 0.013, tx, ta, n, 0.07, 0.075, slats=6, frame=0.007, depth=0.01, tilt=35.0)
    bp, bn = [], []
    for x in (0.95, 0.80):
        for th_deg in (-32.5, 24.0):
            q, _tx, _ta, qn = core.frame_x(x, _DEG(th_deg))
            bp.append(q + qn * 0.0165)
            bn.append(qn)
    K.bolts_into(mb, bp, bn, r=0.0065, h=0.006)
    objs.append(mb.obj("TMP_CheekDetail", smooth=False))
    return [K.mirror_y(ob) for ob in objs]


_MANDIBLES = [
    # (control points on +Y, root radius, knuckle at, teeth, hub radius)
    ([(0.80, 0.205, -0.225), (0.96, 0.245, -0.335), (1.10, 0.222, -0.418), (1.19, 0.150, -0.440),
      (1.235, 0.075, -0.405)], 0.050, 0.40, 5, 0.052),
    ([(0.84, 0.085, -0.285), (0.97, 0.100, -0.372), (1.08, 0.078, -0.420), (1.14, 0.030, -0.402)],
     0.032, 0.42, 3, 0.034),
]


def _part_mandibles(core):
    """Jointed mandibles: an armoured upper segment, a knuckle hub, a hooked blade with chisel teeth on its inner
    edge, a hinge hub with bolts at the root, and a piston from the cheek to the big pair. +Y, mirrored."""
    mb = K.MB()
    for m_i, (ctrl, r0, split, n_teeth, hub_r) in enumerate(_MANDIBLES):
        pts = K.catmull_rom(ctrl, 64)
        n = len(pts)
        t = np.linspace(0.0, 1.0, n)
        T = K.tangents(pts)
        inward = np.array([0.0, -1.0, 0.25])
        ups = K.nz(np.cross(T, inward))          # the blade's flat side faces up/out
        k_split = int(split * (n - 1))
        # upper segment: octagonal armour, slightly flared at the knuckle
        secs = []
        for k in range(k_split + 1):
            tt = t[k] / max(split, 1e-6)
            s_ = r0 * (1.0 - 0.18 * tt) * (1.0 + 0.12 * math.exp(-((tt - 1.0) / 0.12) ** 2))
            secs.append(K.oct_sec(s_ * 0.72, s_, 0.3))
        mb.grid(K.loft_rows(pts[:k_split + 1], ups[:k_split + 1], secs), close_v=True, caps=True)
        # ridge on top of the upper segment
        ridge = [K.oct_sec(r0 * 0.18, r0 * 0.12, 0.3) for _ in range(k_split - 3)]
        mb.grid(K.loft_rows(pts[2:k_split - 1] + ups[2:k_split - 1] * r0 * 0.78, T[2:k_split - 1] * 0.0 + inward,
                            ridge), close_v=True, caps=True)
        # blade: tapering octagon to the tip
        secs = []
        for k in range(k_split, n):
            tt = (t[k] - split) / (1.0 - split)
            w = r0 * 0.82 * (1.0 - tt) ** 0.9 + 0.0015
            secs.append(K.oct_sec(w * 0.55, w, 0.38))
        mb.grid(K.loft_rows(pts[k_split:], ups[k_split:], secs), close_v=True, caps=True)
        # knuckle and root hubs
        side_axis = K.nz(np.cross(T[k_split], ups[k_split]))
        for p, rr, w in ((pts[k_split], hub_r * 0.82, r0 * 0.95), (pts[0], hub_r * 1.25, r0 * 1.3)):
            K.lathe_into(mb, [(0.0, -w), (rr * 0.9, -w), (rr, -w * 0.8), (rr, w * 0.8), (rr * 0.9, w), (0.0, w)],
                         p, side_axis, steps=28)
            K.lathe_into(mb, [(0.0, w), (rr * 0.45, w), (rr * 0.42, w + 0.006), (0.0, w + 0.006)], p, side_axis,
                         steps=6)
            e1, e2 = K.perp_basis(side_axis)
            K.bolts_into(mb, [p + side_axis * w + (e1 * math.cos(a) + e2 * math.sin(a)) * rr * 0.72
                              for a in np.linspace(0.0, 2.0 * math.pi, 7)[:-1]], [side_axis] * 6, r=0.004, h=0.004)
        # chisel teeth along the inner edge of the blade, pointing inward and back
        for j in range(n_teeth):
            k = k_split + 4 + int((n - k_split - 10) * j / max(n_teeth - 1, 1))
            w = r0 * 0.82 * (1.0 - (t[k] - split) / (1.0 - split)) ** 0.9
            inner = K.nz(np.cross(ups[k], T[k]))
            if np.dot(inner, np.array([0.0, -1.0, 0.0])) < 0.0:
                inner = -inner
            K.tooth_into(mb, pts[k] + inner * w * 0.3, K.nz(inner - T[k] * 0.35), T[k], 0.018 + w * 0.5,
                         w * 0.7, w * 0.45, hook=0.2)
        if m_i == 0:
            q, _tx, _ta, qn = core.frame_x(0.80, _DEG(-36.0))
            K.piston_into(mb, q + qn * 0.02, pts[int(0.25 * (n - 1))] + ups[int(0.25 * (n - 1))] * r0 * 0.4,
                          np.array([0.0, 1.0, 0.0]), r0=0.014, r1=0.008)
    ob = mb.obj("TMP_Mandibles")
    return K.mirror_y(ob)


def _port_frames():
    return [(np.array(loc), np.array(d)) for loc, d in get_socket_frames()]


def _part_collar_ports(core):
    """Around each tentacle port: a toothed outer ring, clamp brackets and bolts; two cables per port running from
    the body over the collar into the port; clamp blocks across the collar ribs between the ports."""
    mb = K.MB()
    cables = K.MB()
    port_thetas = []
    for loc, d in _port_frames():
        e1, e2 = K.perp_basis(d)
        teeth = lambda phi, h: 1.0 + 0.045 * (np.cos(phi * 18.0) > 0.3)
        K.lathe_into(mb, [(0.0, -0.035), (0.112, -0.035), (0.121, -0.016), (0.121, 0.003), (0.113, 0.011),
                          (0.106, 0.011), (0.104, 0.004), (0.0, 0.004)], loc, d, steps=72, radial=teeth)
        front = K.nz(np.array([1.0, 0.0, 0.0]) - d * np.dot(d, [1.0, 0.0, 0.0]))
        side = np.cross(d, front)
        for a in (math.radians(45.0), math.radians(135.0), math.radians(225.0), math.radians(315.0)):
            dirv = front * math.cos(a) + side * math.sin(a)
            c = loc + dirv * 0.128 - d * 0.004
            K.box_into(mb, c, dirv, np.cross(d, dirv), d, 0.03, 0.026, 0.028, taper=0.8)
            K.bolts_into(mb, [c + d * 0.014], [d], r=0.0055, h=0.005)
        port_thetas.append(math.atan2(loc[2], loc[1]))
        # two cables from the body into the port's front side
        for sgn in (-1.0, 1.0):
            th = port_thetas[-1] + sgn * _DEG(6.5)
            a = core.pt(-0.60, th, -0.004)
            b = core.pt(-0.70, th, 0.016)
            c = core.pt(-0.865, th, 0.04)
            rim = loc + (front * math.cos(sgn * 0.45) + side * math.sin(sgn * 0.45)) * 0.112 + d * 0.012
            inside = loc + (front * math.cos(sgn * 0.45) + side * math.sin(sgn * 0.45)) * 0.07 - d * 0.03
            path = K.catmull_rom([a, b, c, rim, inside], 40)
            ups = core.nrm_x(np.clip(path[:, 0], -0.95, 0.9), th)
            K.tube_into(cables, path, ups, 0.0075, sides=12)
            for f in (0.3, 0.55):
                k = int(f * 39)
                K.lathe_into(cables, [(0.0, -0.005), (0.0105, -0.005), (0.0115, 0.0), (0.0105, 0.005), (0.0, 0.005)],
                             path[k], path[k + 1] - path[k - 1], steps=12)
    # clamp blocks across the collar ribs, half way between neighbouring ports
    ths = sorted(port_thetas)
    for i in range(len(ths)):
        a, b = ths[i], ths[(i + 1) % len(ths)] + (2.0 * math.pi if i == len(ths) - 1 else 0.0)
        mid = 0.5 * (a + b)
        p, tx, ta, n = core.frame_x(-0.865, mid)
        K.box_into(mb, p + n * 0.03, tx, ta, n, 0.15, 0.034, 0.02, taper=0.85)
        K.bolts_into(mb, [p + n * 0.04 + tx * 0.05 * s for s in (-1, 1)], [n, n], r=0.006, h=0.005)
    return [mb.obj("TMP_PortRings", smooth=True), cables.obj("TMP_Cables")]


def _part_reactor(core):
    """Tail exhaust: flanged nozzle with ribs, glowing core behind radial vanes, bolts round the flange."""
    mb = K.MB()
    x_tail = core.x[-1]
    o = np.array([x_tail + 0.012, 0.0, -0.02])
    ax = np.array([-1.0, 0.0, 0.0])
    K.lathe_into(mb, [(0.0, -0.06), (0.13, -0.06), (0.136, -0.02), (0.134, -0.004), (0.124, 0.004),
                      (0.112, 0.004), (0.108, 0.012), (0.112, 0.016), (0.112, 0.022), (0.104, 0.026),
                      (0.108, 0.03), (0.108, 0.036), (0.098, 0.04), (0.084, 0.04), (0.08, 0.034), (0.08, 0.004),
                      (0.0, 0.004)], o, ax, steps=64)
    K.lathe_into(mb, [(0.0, 0.006), (0.078, 0.006), (0.078, 0.009), (0.0, 0.009)], o, ax, steps=48,
                 mat=K.MAT_EYES)
    e1, e2 = K.perp_basis(ax)
    for k in range(8):
        a = 2.0 * math.pi * k / 8.0
        dirv = e1 * math.cos(a) + e2 * math.sin(a)
        K.box_into(mb, o + ax * 0.022 + dirv * 0.05, dirv, np.cross(ax, dirv), ax, 0.062, 0.006, 0.026)
    K.lathe_into(mb, [(0.0, 0.006), (0.024, 0.006), (0.026, 0.03), (0.018, 0.04), (0.0, 0.042)], o, ax, steps=24)
    K.bolts_into(mb, [o + ax * 0.0 + (e1 * math.cos(a) + e2 * math.sin(a)) * 0.122
                      for a in np.linspace(0.0, 2.0 * math.pi, 13)[:-1]], [ax] * 12, r=0.0055, h=0.005)
    return [mb.obj("TMP_Reactor", weld=True)]


# ---------------------------------------------------------------------------------------------------------------------
# Near head

# The look of every part (zones of SourceArt/EnemyInk/enemy_ink_look.py): the first entry the part's name starts with wins,
# and faces with the eye material are always "glow".
PART_ZONES = (
    ("TMP_Core", "dark"), ("TMP_PlateRivets", "bolt"), ("TMP_PlateVents", "steel"), ("TMP_Plate_", "armor"),
    ("TMP_FaceFrame", "armor2"), ("TMP_CollarRib", "dark"), ("TMP_Ports", "dark"), ("TMP_TileBolts", "bolt"),
    ("TMP_Tile_", "armor2"), ("TMP_CrestBolts", "bolt"), ("TMP_Crest", "accent"), ("TMP_Conduits", "brass"),
    ("TMP_Muscles", "muscle"), ("TMP_FlankHardware", "steel"), ("TMP_PauldronTile", "armor2"), ("TMP_Pauldron", "accent"),
    ("TMP_KeelBolts", "bolt"), ("TMP_Keel", "armor"), ("TMP_BellySoft", "rubber"), ("TMP_Sector", "dark"),
    ("TMP_Brow", "armor"), ("TMP_Chin", "armor2"), ("TMP_FaceBolts", "bolt"), ("TMP_Eyes", "steel"),
    ("TMP_CheekDetail", "steel"), ("TMP_Cheek", "armor2"), ("TMP_Mandibles", "bone"), ("TMP_PortRings", "steel"),
    ("TMP_Cables", "rubber"), ("TMP_Reactor", "steel"),
)


def _zoned(obj):
    """Marks the part's faces with its zone, unless they already have one (parts that were joined on the way)."""
    if obj.data.attributes.get(X.ZONE_ATTRIBUTE):
        return obj
    for start, zone in PART_ZONES:
        if obj.name.startswith(start):
            return X.stamp(obj, zone, glow_slot=MAT_EYES)
    raise ValueError(f"no zone for part {obj.name}: add it to PART_ZONES")


def _base_part(bm, name):
    _smooth_and_sharpen(bm)
    obj = C.mesh_object_from_bmesh(name, bm, None)
    C.assign_slots(obj, with_eyes=True)
    return obj


def build_head(collection=None):
    """Near head mesh 'SM_MechSentinel_Head' (no tentacles) with SOCKET_Tentacle_00..07 children, slots [Body, Eyes] and a
    zone per face; build_mech_sentinel.py adds the UVs. Object sits at the origin with identity transform."""
    core = Core()
    parts = [_base_part(_part_core(core), "TMP_Core")]
    for i, (xf, xb) in enumerate(_PLATES):
        parts.append(_base_part(_part_plate(core, xf, xb), f"TMP_Plate_{i}"))
        parts.append(_base_part(_part_plate_rivets(core, xf, xb), f"TMP_PlateRivets_{i}"))
    parts.append(_base_part(_part_closed_bead(core, 0.990, 0.05, 0.03, d=0.002, brow=1.2), "TMP_FaceFrame"))  # heavy brow
    for i, x in enumerate((-0.810, -0.865, -0.920)):                                                          # collar ribs
        parts.append(_base_part(_part_closed_bead(core, x, 0.036, 0.022), f"TMP_CollarRib_{i}"))
    parts.append(_base_part(_part_ports(), "TMP_Ports"))

    parts += _part_plate_tiles(core)
    parts += [_part_crest(core), _part_conduits(core), _part_muscles(core)]
    parts += _part_belly(core)
    parts += _part_face(core)
    parts += _part_cheeks(core)
    parts.append(_part_mandibles(core))
    parts += _part_collar_ports(core)
    parts += _part_reactor(core)
    obj = K.join([_zoned(p) for p in parts], HEAD_NAME)
    obj.data.set_sharp_from_angle(angle=math.radians(SHARP_ANGLE_DEG))
    if collection is not None:
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        collection.objects.link(obj)
    C.apply_transforms(obj)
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
