"""Back jetpack: armoured core + two vectoring turbo-engines, mounted on the mech's back.
Coordinates: Blender metres in mech component space (X forward, Y left, Z up)."""
import math
from mathutils import Vector, Matrix
from kit import Kit, frame, look, TAU

ESC = 0.9                # engine scale
BACK_X = -0.262          # front face of the mount plate (mech back surface ~ -0.25)


def engine(k: Kit, M):
    """Turbo engine in local coords: Z from intake lip (0) down to nozzle exit (~0.49).
    Local +X points away from the core (armoured side), -X faces the core (exposed pipes)."""
    S = 48
    # round inner casing (mostly hidden by the faceted nacelle)
    k.lathe([(0.064, 0.060), (0.066, 0.030), (0.068, 0.012), (0.074, 0.002), (0.080, 0.0), (0.086, 0.004),
             (0.088, 0.014), (0.084, 0.022), (0.082, 0.040), (0.082, 0.300), (0.078, 0.304), (0.074, 0.308),
             (0.074, 0.378), (0.080, 0.381), (0.080, 0.400), (0.076, 0.404), (0.072, 0.408), (0.072, 0.418),
             (0.060, 0.420), (0.052, 0.424), (0.050, 0.428), (0.050, 0.436), (0.040, 0.437)],
            'paint2', M, seg=S)
    # intake: duct back wall, spinner, fan blades, guard ring + spokes
    k.lathe([(0.0, 0.064), (0.065, 0.064), (0.065, 0.068), (0.0, 0.068)], 'dark', M, seg=S)
    k.lathe([(0.0, 0.020), (0.008, 0.024), (0.016, 0.032), (0.021, 0.044), (0.023, 0.058), (0.0, 0.060)],
            'metal', M, seg=32)
    nb = 15
    for i in range(nb):
        a = TAU * i / nb
        Mb = M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.043, 0, 0.050)) @ \
            Matrix.Rotation(math.radians(38), 4, 'X')
        k.box((0.042, 0.016, 0.0016), 'metal', Mb, bevel=0.0004, seg=1)
    k.ring([(0.071, -0.005), (0.075, -0.005), (0.075, -0.001), (0.071, -0.001)], 'metal', M, seg=S)
    for i in range(6):
        a = TAU * i / 6 + 0.26
        k.cyl(M @ Vector((0.0, 0.0, 0.004)), M @ Vector((0.072 * math.cos(a), 0.072 * math.sin(a), -0.003)),
              0.0018, 'metal', seg=6, bevel=0)
    k.lathe([(0.0, 0.0), (0.012, 0.0), (0.012, 0.008), (0.0, 0.008)], 'metal', M, seg=20)
    # faceted armoured nacelle (8 flat facets, 6 of them; the core-facing side is left open)
    oct_prof = [(0.083, 0.018), (0.093, 0.018), (0.1005, 0.026), (0.1005, 0.140), (0.0975, 0.143),
                (0.0975, 0.149), (0.1005, 0.152), (0.1005, 0.262), (0.094, 0.282), (0.083, 0.282)]
    half = math.radians(135)
    k.add(Kit.sector_bm(oct_prof, -half, half, 6), 'paint', M, bevel=0.0018, angle=20)
    Mo = M
    for i in range(6):  # bolts on every facet, top and bottom, and a vent on the outer facets
        a = -half + (i + 0.5) * (2 * half / 6)
        n = (Mo.to_3x3() @ Vector((math.cos(a), math.sin(a), 0))).normalized()
        rr = 0.1005 * math.cos(math.radians(22.5)) + 0.0005
        for z in (0.034, 0.127, 0.165, 0.248):
            for da in (-0.20, 0.20):
                p = Mo @ Vector((rr * math.cos(a + da) / math.cos(da), rr * math.sin(a + da) / math.cos(da), z))
                k.bolt(p, n, 0.0026, 0.002)
        if i in (2, 3):
            c = Mo @ Vector((rr * math.cos(a), rr * math.sin(a), 0.205))
            up = (Mo.to_3x3() @ Vector((0, 0, -1))).normalized()
            xh = up.cross(n)
            k.louvre(frame(c + n * 0.001, n, xh), 0.040, 0.050, 5, depth=0.008)
        if i in (1, 4):
            c = Mo @ Vector((rr * math.cos(a), rr * math.sin(a), 0.205))
            k.boss_plate(frame(c, n, (Mo.to_3x3() @ Vector((0, 0, 1)))), R=0.030, mat='paint2', thick=0.006)
    # swept stabiliser blade on the outer facet
    Mf = M @ Matrix(((1, 0, 0, 0), (0, 0, -1, 0.004), (0, 1, 0, 0), (0, 0, 0, 1)))
    k.plate([(0.090, 0.028), (0.134, 0.012), (0.152, 0.020), (0.120, 0.120), (0.090, 0.215)], 0.008, 'paint', Mf,
            border=0.007, gw=0.0025, gd=0.001)
    for z in (0.05, 0.11, 0.17):
        k.bolt(M @ Vector((0.100, 0.0045, z)), M.to_3x3() @ Vector((0, 1, 0)), 0.0024, 0.0018)
        k.bolt(M @ Vector((0.100, -0.0045, z)), M.to_3x3() @ Vector((0, -1, 0)), 0.0024, 0.0018)
    # exposed inner side: pipes running along the casing with clamps
    for da in (-0.36, -0.12, 0.12, 0.36):
        a = math.pi + da
        pts = [M @ Vector((0.088 * math.cos(a), 0.088 * math.sin(a), z)) for z in (0.03, 0.12, 0.22, 0.30)]
        k.tube(pts, 0.0042, 'brass' if abs(da) < 0.2 else 'metal', seg=10)
    for z in (0.06, 0.17, 0.27):
        k.ring([(0.0915, z - 0.006), (0.0945, z - 0.005), (0.0945, z + 0.005), (0.0915, z + 0.006)], 'dark',
               M, seg=S)
    # heat-sink fins + tie ribs
    for i in range(7):
        z = 0.314 + i * 0.0095
        k.ring([(0.074, z), (0.097, z + 0.0008), (0.097, z + 0.0028), (0.074, z + 0.0036)], 'metal', M, seg=S)
    for i in range(8):
        a = TAU * i / 8 + 0.2
        k.box((0.016, 0.005, 0.072), 'paint2', M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.0905, 0, 0.343)),
              bevel=0.001)
    # nozzle petals (convergent flaps)
    import bmesh
    npet = 12
    for i in range(npet):
        a = TAU * i / npet
        off = 0.0016 if i % 2 else 0.0
        w = TAU / npet * 0.62
        segs = 4
        t = bmesh.new()
        rows = []
        for z, r in ((0.404, 0.0755 + off), (0.45, 0.0705 + off), (0.492, 0.0625 + off)):
            angs = [a - w + 2 * w * j / segs for j in range(segs + 1)]
            row_o = [t.verts.new(((r + 0.003) * math.cos(q), (r + 0.003) * math.sin(q), z)) for q in angs]
            row_i = [t.verts.new((r * math.cos(q), r * math.sin(q), z)) for q in angs]
            rows.append((row_o, row_i))
        for q in range(len(rows) - 1):
            (o0, i0), (o1, i1) = rows[q], rows[q + 1]
            for j in range(segs):
                t.faces.new([o0[j], o0[j + 1], o1[j + 1], o1[j]])
                t.faces.new([i0[j + 1], i0[j], i1[j], i1[j + 1]])
            t.faces.new([o0[0], o1[0], i1[0], i0[0]])
            t.faces.new([o1[-1], o0[-1], i0[-1], i1[-1]])
        (o0, i0), (o1, i1) = rows[0], rows[-1]
        for j in range(segs):
            t.faces.new([o0[j + 1], o0[j], i0[j], i0[j + 1]])
            t.faces.new([o1[j], o1[j + 1], i1[j + 1], i1[j]])
        bmesh.ops.recalc_face_normals(t, faces=t.faces)
        k.add(t, 'metal', M, bevel=0.0006, angle=50)
        hp = M @ Vector((0.0785 * math.cos(a), 0.0785 * math.sin(a), 0.406))
        tg = (M.to_3x3() @ Vector((-math.sin(a), math.cos(a), 0))).normalized()
        k.cyl(hp - tg * 0.008, hp + tg * 0.008, 0.0035, 'dark', seg=8, bevel=0)
    for i in range(4):  # nozzle actuators
        a = TAU * i / 4 + TAU / 16
        k.piston(M @ Vector((0.087 * math.cos(a), 0.087 * math.sin(a), 0.384)),
                 M @ Vector((0.077 * math.cos(a), 0.077 * math.sin(a), 0.462)), 0.0045)
    # exhaust core: glowing ring, stator vanes and centre cone
    k.ring([(0.020, 0.433), (0.049, 0.433), (0.049, 0.437), (0.020, 0.437)], 'glow', M, seg=S)
    k.lathe([(0.0, 0.430), (0.022, 0.430), (0.022, 0.438), (0.014, 0.455), (0.004, 0.468), (0.0, 0.469)],
            'dark', M, seg=32)
    for i in range(10):
        a = TAU * i / 10
        k.box((0.030, 0.0015, 0.008), 'dark', M @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.036, 0, 0.440)) @
              Matrix.Rotation(math.radians(25), 4, 'X'), bevel=0, seg=1)


def build(k: Kit):
    sockets = {}
    # ---------------------------------------------------------------- core body
    def sec(z, sx, sy, dx=0.0):
        pts = [(-0.282, 0.105), (-0.410, 0.115), (-0.455, 0.070), (-0.455, -0.070), (-0.410, -0.115),
               (-0.282, -0.105)]
        cx = -0.36
        return [Vector((cx + (x - cx) * sx + dx, y * sy, z)) for x, y in reversed(pts)]
    # upper armoured reactor housing
    k.add(Kit.loft_bm([sec(1.095, 0.95, 0.93), sec(1.118, 1.0, 1.0), sec(1.285, 1.0, 1.0),
                       sec(1.338, 0.78, 0.70, 0.01)]), 'paint2', None, bevel=0.004, angle=25)
        # lower open frame: base plate, corner rails, X-braces, fuel cells and manifold
    k.add(Kit.loft_bm([sec(0.862, 0.72, 0.62, 0.012), sec(0.885, 0.92, 0.9), sec(0.902, 0.92, 0.9)]),
          'paint2', None, bevel=0.003, angle=25)
    rails = [(-0.441, 0.060), (-0.441, -0.060), (-0.300, 0.090), (-0.300, -0.090), (-0.405, 0.098), (-0.405, -0.098)]
    for (x, y) in rails:
        k.box((0.016, 0.016, 0.196), 'paint', Matrix.Translation((x, y, 0.999)), bevel=0.002)
    for s in (1, -1):   # rear X-brace bars
        p0 = Vector((-0.449, 0.058 * s, 0.912)); p1 = Vector((-0.449, -0.058 * s, 1.086))
        M = look(p0, p1, (-1, 0, 0))
        k.box((0.006, 0.013, (p1 - p0).length), 'paint', M @ Matrix.Translation((0, 0, (p1 - p0).length / 2)), bevel=0.0015)
    k.boss_plate(frame((-0.452, 0, 0.999), (-1, 0, 0), (0, 0, 1)), R=0.026, mat='paint2', thick=0.006)
    for s in (1, -1):   # side diagonal braces + pylon hardpoint plates
        k.strut((-0.302, 0.094 * s, 0.912), (-0.438, 0.064 * s, 1.085), 0.010, lug=False)
        Mh = frame((-0.35, 0.101 * s, 1.02), (0, s, 0), (1, 0, 0))
        k.plate([(-0.055, -0.05), (0.055, -0.05), (0.055, 0.05), (-0.055, 0.05)], 0.008, 'paint2', Mh,
                border=0.008, gw=0.003)
    for s in (1, -1):   # fuel cells
        Mc = frame((-0.372, 0.043 * s, 0.902), (0, 0, 1))
        prof = [(0.0, 0.0), (0.020, 0.0), (0.024, 0.004), (0.024, 0.010), (0.034, 0.012), (0.036, 0.016)]
        z = 0.016
        while z < 0.17:
            prof += [(0.036, z + 0.014), (0.0385, z + 0.016), (0.0385, z + 0.022), (0.036, z + 0.024)]
            z += 0.030
        prof += [(0.036, 0.180), (0.034, 0.184), (0.024, 0.186), (0.024, 0.193), (0.0, 0.193)]
        k.lathe(prof, 'paint', Mc, seg=36)
        for zc in (0.0, 0.186):
            k.ring([(0.016, zc - 0.001), (0.026, zc - 0.001), (0.026, zc + 0.008), (0.016, zc + 0.008)], 'brass', Mc, seg=24)
        # gauge on each cell
        g = Vector((-0.372 - 0.037, 0.043 * s, 1.05))
        k.lathe([(0, 0), (0.010, 0), (0.010, 0.006), (0.008, 0.008), (0, 0.008)], 'metal', frame(g, (-1, 0, 0)), seg=16)
        k.lathe([(0, 0.006), (0.0065, 0.006), (0.0065, 0.0075), (0, 0.0075)], 'glow', frame(g, (-1, 0, 0)), seg=16)
    # central manifold with valves feeding both cells
    k.cyl((-0.405, 0, 0.902), (-0.405, 0, 1.095), 0.010, 'metal', seg=16)
    for z in (0.94, 1.04):
        k.lathe([(0, 0), (0.016, 0), (0.016, 0.018), (0, 0.018)], 'brass', frame((-0.405, 0, z - 0.009), (0, 0, 1)), seg=12)
        for s in (1, -1):
            k.tube([(-0.405, 0, z), (-0.405, 0.02 * s, z + 0.004), (-0.39, 0.034 * s, z + 0.008)], 0.0045, 'metal', seg=8)
        k.cyl((-0.421, 0, z), (-0.432, 0, z), 0.006, 'dark', seg=8)
        k.lathe([(0, 0), (0.011, 0), (0.011, 0.003), (0, 0.003)], 'brass', frame((-0.432, 0, z), (-1, 0, 0)), seg=6)

    R = lambda o: frame(o, (-1, 0, 0), (0, -1, 0))        # facing backwards, local Y up
    # housing rear face: upper chevron armour plate
    up = [(-0.064, -0.030), (0.064, -0.030), (0.064, 0.012), (0.030, 0.034), (-0.030, 0.034), (-0.064, 0.012)]
    k.plate(up, 0.012, 'paint', R((-0.455, 0, 1.252)), border=0.008, gw=0.003, chamfer=0.004)
    for y in (-0.054, 0.054):
        k.bolt((-0.468, y, 1.232), (-1, 0, 0), 0.0032, 0.0025)
    # housing rear face: reactor porthole (round, like the mech's round plates)
    Mp = R((-0.455, 0, 1.166))
    k.lathe([(0.0, 0.0), (0.050, 0.0), (0.050, 0.006), (0.046, 0.012), (0.039, 0.013), (0.035, 0.008),
             (0.035, 0.002), (0.0, 0.002)], 'metal', Mp, seg=48)
    k.lathe([(0.0, -0.004), (0.035, -0.004), (0.035, 0.0), (0.0, 0.0)], 'glow', Mp, seg=40)
    k.lathe([(0.0, 0.0), (0.011, 0.0), (0.011, 0.010), (0.007, 0.013), (0.0, 0.013)], 'metal', Mp, seg=24)
    for i in range(6):
        a = TAU * i / 6
        k.box((0.026, 0.004, 0.004), 'metal', Mp @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((0.023, 0, 0.007)),
              bevel=0.0008)
    k.bolt_ring(Mp @ Matrix.Translation((0, 0, 0.006)), 0.0435, 10, 0.0024, 0.002)
    for y in (-0.058, 0.058):   # small louvres either side of the porthole
        k.louvre(R((-0.4552, y, 1.166)), 0.016, 0.070, 6, depth=0.008)
    # diagonal rear faces of the housing: plates, bolts, glow strip
    for s in (1, -1):
        p0 = Vector((-0.410, 0.115 * s, 0)); p1 = Vector((-0.455, 0.070 * s, 0))
        mid = (p0 + p1) / 2
        n = Vector((-(p1 - p0).y, (p1 - p0).x, 0)).normalized()
        if n.x > 0:
            n = -n
        xh = (p1 - p0).normalized()
        Md = frame((mid.x, mid.y, 1.20), n, xh)
        k.plate([(-0.026, -0.078), (0.026, -0.078), (0.026, 0.066), (0.010, 0.082), (-0.026, 0.082)], 0.008, 'paint',
                Md, border=0.008, gw=0.003)
        for z in (1.14, 1.27):
            k.bolt(Md @ Vector((0.018, z - 1.20, 0.008)), n, 0.0026, 0.002)
        Mg = frame(Vector((mid.x, mid.y, 1.20)) + n * 0.0085, n, xh)
        k.box((0.010, 0.11, 0.004), 'metal', Mg @ Matrix.Translation((-0.010, 0, 0.0)), bevel=0.0008)
        k.box((0.005, 0.10, 0.002), 'glow', Mg @ Matrix.Translation((-0.010, 0, 0.002)), bevel=0)
    # sides of the core: plates + side canisters
    for s in (1, -1):
        Ms = frame((-0.35, 0.111 * s, 1.20), (0, s, 0), (1, 0, 0))
        poly = [(-0.05, -0.075), (0.05, -0.075), (0.05, 0.075), (-0.05, 0.075)]
        k.plate(poly, 0.006, 'paint', Ms, border=0.008, gw=0.003)
    # top cap: dorsal vent, handle, antenna, marker lights
    Mt = frame((-0.37, 0, 1.338), (0, 0, 1), (1, 0, 0))
    k.louvre(Mt, 0.070, 0.090, 7, depth=0.010, tilt=40)
    k.tube([(-0.30, 0.055, 1.33), (-0.295, 0.055, 1.37), (-0.30, 0.0, 1.385), (-0.295, -0.055, 1.37),
            (-0.30, -0.055, 1.33)], 0.0055, 'metal', seg=12)
    for y in (0.055, -0.055):
        k.cyl((-0.30, y, 1.322), (-0.30, y, 1.338), 0.010, 'paint2', seg=16)
    k.cyl((-0.43, 0.045, 1.32), (-0.43, 0.045, 1.47), 0.0025, 'metal', seg=8)
    k.lathe([(0, 0), (0.006, 0), (0.006, 0.012), (0, 0.012)], 'paint2', frame((-0.43, 0.045, 1.315), (0, 0, 1)), seg=12)
    k.lathe([(0, 0), (0.0045, 0), (0.0045, 0.006), (0, 0.009)], 'glow', frame((-0.43, 0.045, 1.47), (0, 0, 1)), seg=12)
    for y in (0.03, -0.03):
        k.lathe([(0, 0), (0.008, 0), (0.008, 0.004), (0.006, 0.008), (0, 0.009)], 'glow',
                frame((-0.445, y, 1.325), (-0.4, 0, 1)), seg=16)
    # bottom: auxiliary vent + cable bundle into the back
    k.lathe([(0.0, 0.0), (0.026, 0.0), (0.026, 0.020), (0.020, 0.026), (0.012, 0.026), (0.012, 0.010), (0.0, 0.010)],
            'metal', frame((-0.37, 0, 0.865), (0, 0, -1)), seg=32)
    k.lathe([(0.0, 0.009), (0.012, 0.009), (0.012, 0.012), (0.0, 0.012)], 'glow', frame((-0.37, 0, 0.865), (0, 0, -1)),
            seg=24)
    for i, y in enumerate((-0.03, 0.0, 0.03)):
        k.tube([(-0.33, y, 0.875), (-0.31, y * 1.3, 0.84), (-0.27, y * 1.6, 0.85), (-0.245, y * 1.8, 0.88)],
               0.006, 'dark', seg=10, ribs=0.18, pitch=0.010)

    # ------------------------------------------------------------- mount plate
    poly = [(-0.17, -0.08), (-0.12, -0.20), (0.12, -0.20), (0.17, -0.08), (0.17, 0.10), (0.11, 0.19),
            (-0.11, 0.19), (-0.17, 0.10)]
    Mm = frame((BACK_X - 0.022, 0, 1.115), (-1, 0, 0), (0, -1, 0))
    k.plate(poly, 0.022, 'paint2', Mm, border=0.014, gw=0.004, chamfer=0.003)
    for s in (1, -1):   # the mech's 3-boss round plates on the mount wings
        k.boss_plate(frame((BACK_X - 0.022, 0.135 * s, 1.17), (-1, 0, 0), (0, 0, 1)), R=0.042, mat='paint')
        k.bolt_row((BACK_X - 0.022, 0.155 * s, 0.94), (BACK_X - 0.022, 0.155 * s, 1.06), 3, (-1, 0, 0), 0.0035, 0.0028)
    # struts from the mount plate up into the mech's shoulder frame
    for s in (1, -1):
        k.strut((BACK_X - 0.010, 0.10 * s, 1.29), (-0.205, 0.13 * s, 1.335), 0.014)
        k.strut((BACK_X - 0.010, 0.13 * s, 0.93), (-0.235, 0.17 * s, 0.90), 0.012)

    # ------------------------------------------------------------------ engines
    for s in (1, -1):
        T = Vector((-0.395, 0.218 * s, 1.335))
        B = T + Vector((-0.075, 0.055 * s, -0.44))
        M = look(T, B, (0, s, 0)) @ Matrix.Scale(ESC, 4)    # local +X points outwards (away from the core)
        engine(k, M)
        exit_c = M @ Vector((0, 0, 0.492))
        sockets['Nozzle_L' if s > 0 else 'Nozzle_R'] = (exit_c, (B - T).normalized())
        # pylon between core side and engine
        zc = [1.02, 1.24]
        for zi, zz in enumerate(zc):
            f = (T.z - zz) / (T.z - B.z)
            ax = T.lerp(B, f)
            inner = Vector((ax.x, ax.y - 0.072 * s, zz))
            sec0 = [Vector((x, 0.108 * s, z)) for x, z in ((-0.30, zz - 0.045), (-0.40, zz - 0.04), (-0.40, zz + 0.04),
                                                            (-0.30, zz + 0.05))]
            sec1 = [Vector((x, inner.y + 0.004 * s, z)) for x, z in ((ax.x + 0.06, zz - 0.035), (ax.x - 0.045, zz - 0.03),
                                                                      (ax.x - 0.045, zz + 0.03), (ax.x + 0.06, zz + 0.04))]
            if s < 0:
                sec0, sec1 = [list(reversed(sec0)), list(reversed(sec1))]
            k.add(Kit.loft_bm([sec0, sec1]), 'paint', None, bevel=0.003, angle=25)
        # brace piston from the core bottom to the engine
        pb = T.lerp(B, 0.80)
        k.piston((-0.34, 0.10 * s, 0.915), (pb.x + 0.02, pb.y - 0.068 * s, pb.z), 0.008, xhint=(0, 0, 1))
        # ribbed feed hoses: core top -> intake band, core rear -> engine body
        p_int = M @ Vector((-0.086, 0.0, 0.035))
        k.tube([(-0.33, 0.085 * s, 1.336), (-0.34, 0.12 * s, 1.37), (p_int.x + 0.01, p_int.y - 0.01 * s, p_int.z + 0.03),
                p_int], 0.0105, 'dark', seg=14, ribs=0.16, pitch=0.011)
        p_mid = M @ Vector((-0.075, -0.05, 0.31))
        k.tube([(-0.40, 0.072 * s, 0.97), (-0.43, 0.12 * s, 0.95), (p_mid.x - 0.02, p_mid.y, p_mid.z - 0.02), p_mid],
               0.008, 'dark', seg=12, ribs=0.16, pitch=0.010)
        for p in ((-0.33, 0.085 * s, 1.336), p_int, (-0.40, 0.072 * s, 0.97), p_mid):
            k.lathe([(0, 0), (0.0135, 0), (0.0135, 0.008), (0.011, 0.011), (0, 0.011)], 'brass',
                    frame(p, (0, 0, 1)), seg=12)
    return sockets
