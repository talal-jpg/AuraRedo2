# Enemy ink look - bakes the textures of one mesh (numpy, numba, embree; no Blender, no Unreal).
#
#   Ink    (8 bit linear RGBA)  R distance to the nearest ink line, from -INK_OUTSIDE (0) to INK_REACH or more (1). Texels just
#                                 outside a chart that ends in a line, or inside another part, hold negative distances:
#                                 filtered, the line then stays whole instead of breaking up into dashes
#                               G worn edges (1 on the edge, 0 further than EDGE_REACH away)
#                               B how open the surface is close by (0 deep in a gap)
#                               A how much of the sky above it sees (0 = in the shade of the body)
#   Paint  (8 bit linear RGBA)  R brush strokes, G tone of the part and its planes,
#                               B chips on hard plates (above 0.5, with a light lip near 0.12) or cracks on dark parts
#                                 (distance to the crack), A snow cover
#   Light  (normal map)         the light's normals: the simple blocks of enemy_ink_light.py, relative to the mesh normals
#
# Sizes are given as a share of `scale`, the pattern size of a creature in metres (sentinel 0.85, Burrower 3.0), so both
# get the same brush at their own size.

import os
import time

import numpy as np

import enemy_ink_geo as G
import enemy_ink_light as L
import enemy_ink_noise as X
from enemy_ink_look import ZONES

INK_REACH = 0.014  # InkDistMax in enemy_ink_look.py, in cm
INK_OUTSIDE = 0.003  # InkDistNeg
EDGE_REACH = 0.013
AO_REACH = 0.16
LINE_GAP = 0.012  # an outer corner gets no line of its own this close to another line
OUTER_LINE = 1.35  # how much thinner the lines on outer corners are
EDGE_STEP = 0.006  # how far from an edge its full turn is measured
LIGHT_BLEND = 0.005  # softening between two sides of a light block in the texture
LIGHT_BLEND_MESH = 0.012  # and in the mesh normals, which are only known at the corners of the triangles
CHIP_LIP = 0.007

_Z = {name: i for i, name in enumerate(ZONES)}
ORGANIC = [_Z[n] for n in ("muscle", "rubber", "quilt")]
CRACKED = [_Z[n] for n in ("quilt", "dark")]
NO_LINES = [_Z[n] for n in ("bolt", "glow")]


def _say(log, text, since):
    log("  %-28s %5.1f s" % (text, time.time() - since))
    return time.time()


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mesh_light_normals(V, F, zone, part, blocks, N, scale):
    """Normals to put on the mesh itself, per triangle corner: the blocks' on hard parts, the real ones on soft parts."""
    c = V[F]
    P = (c * 0.97 + c.mean(1, keepdims=True) * 0.03).reshape(-1, 3)
    face = np.repeat(G.face_normals(V, F), 3, 0)
    n = L.block_normals(blocks, P, face, np.repeat(part, 3), LIGHT_BLEND_MESH * scale, scale).reshape(-1, 3, 3)
    soft = np.isin(zone, ORGANIC + [_Z["glow"]])
    n[soft] = N[soft]
    return n


def _part_width(V, F, part):
    """The middle one of each part's three dimensions: the face of a plate, the thickness of a rail."""
    order = np.argsort(part, kind="stable")
    ids, first = np.unique(part[order], return_index=True)
    out = np.zeros(int(part.max()) + 1)
    for i, faces in zip(ids, np.split(F[order], first[1:])):
        p = V[np.unique(faces)].astype(np.float64)
        p = p - p.mean(0)
        axes = np.linalg.eigh(p.T @ p)[1]
        out[i] = np.sort(np.ptp(p @ axes, axis=0))[1]
    return out


def corner_tangents(V, F, N, uv):
    """Tangent and handedness per corner, from the direction U grows in; averaged where neighbours share the seam-free
    corner, like Unreal does it."""
    e1, e2 = V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    det = a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]
    sign = np.where(det < 0, -1.0, 1.0).astype(np.float32)
    t = (e1 * b[:, 1:2] - e2 * a[:, 1:2]) * sign[:, None]
    t = np.where(np.abs(det)[:, None] > 1e-14, t, e1)
    t = np.repeat(G.unit(t.astype(np.float64)), 3, 0)
    key = np.concatenate([np.round(V[F].reshape(-1, 3) * 1e5), np.round(N.reshape(-1, 3) * 200), np.round(uv.reshape(-1, 2) * 1e6),
                          np.repeat(sign, 3)[:, None]], 1).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    total = np.stack([np.bincount(inv, t[:, k]) for k in range(3)], 1)[inv]
    n = N.reshape(-1, 3)
    total = total - n * (total * n).sum(1, keepdims=True)
    return G.unit(total).astype(np.float32).reshape(-1, 3, 3), sign


def _ink_lines(V, F, zone, y, x, P, n, face, z, outside, edges, scale, size, coarse):
    """The R channel of the Ink page: distance to the nearest line for every texel, 0..1 as described at the top. coarse: how
    much larger than usual the texel is."""
    edges, faces, turn, convex, normal = edges
    reach, below, spacing = INK_REACH * scale, INK_OUTSIDE * scale, 0.0009 * scale
    za, zb = zone[faces[:, 0]], zone[faces[:, 1]]
    soft = np.isin(za, ORGANIC)
    drawn = ~np.isin(za, NO_LINES) & ~np.isin(zb, NO_LINES)
    drawn &= ~(soft & (turn > 3.14))  # muscle strands are open below and lean on each other everywhere: no corners

    def near(pick, weight=1.0, others=None):
        """Distance to the picked edges, counted weight times: a thinner line. Not where one of others (points) is close."""
        pts, of = G.edge_points(V, edges[pick], spacing)
        if others is not None:
            alone = G.nearest(others, pts, LINE_GAP * scale)[0] >= LINE_GAP * scale
            pts, of = pts[alone], of[alone]
        d, k = G.nearest(pts, P, reach / weight)
        # an edge on the far side of a thin plate doesn't show through
        seen = (normal[pick][of[k]] * n).sum(1) > -0.2 if len(pts) else np.zeros(len(P), bool)
        return np.where(seen, weight * d, reach)

    # where something rises out of the surface: another part, or the inside of a corner. Bolts and rivets don't count
    solid = ~np.isin(zone, NO_LINES)
    line = np.full(len(P), reach, np.float32)
    want = np.flatnonzero(~np.isin(z, NO_LINES))
    line[want] = G.wall_distance(V, F[solid], P[want], G.unit(n[want]).astype(np.float32), face[want], reach)
    # the rays above miss a corner from texels that fall on its bevel, so inner corners also count by their edges
    for lo, hi, weight in ((25.0, 40.0, 1.45), (40.0, 60.0, 1.2), (60.0, 181.0, 1.0)):
        line = np.minimum(line, near(drawn & ~convex & (turn > np.radians(lo)) & (turn <= np.radians(hi)) & (~soft | (lo >= 60.0)), weight))
    line = np.minimum(line, near(drawn & (za != zb)))  # borders between two materials
    # a line at the foot of a low step ends at its upper edge: without a smooth transition that edge comes out in stairs
    line = G.spread(line, y, x, P, size, rounds=5)
    # sharp outer corners get a thinner line. The edge of a plate has one at its foot already: a second would run right next to it
    thin = near(drawn & convex & (turn > np.where(soft, np.radians(75.0), np.radians(52.0))), OUTER_LINE, P[line < 0.0025 * scale])
    # where a chart ends in a line, its texels outside carry on to negative distances
    behind = np.where(line < 1.4 * spacing, outside, np.where(thin < 1.4 * spacing, OUTER_LINE * outside, 0.0))
    line = np.minimum(line, thin) - behind
    # and so do the ones just inside another part: a line that is only positive on both sides breaks up between two texels
    close = np.flatnonzero((line > 0.0) & (line < 0.008 * scale))
    close = close[G.buried(V, F, P[close], face[close], 2.0 * scale)]
    line[close] = -line[close]
    line -= 0.5 * coarse  # wider lines there, or they would fall between two texels
    line[np.isin(z, NO_LINES)] = reach
    return (np.maximum(line, -below) + below) / (reach + below)


def bake(V, F, N, zone, part, uv, blocks, mesh_normals, neutral, scale, texel, ink_size=4096, paint_size=2048, snow_scale=1.0, log=print):
    """Returns dict(Ink, Paint, Light) of uint8 pages, first row = V 0. texel: size of a texel of the Ink page on parts that
    got the full detail, in metres."""
    t = time.time()
    fn = G.face_normals(V, F)
    # parts that are mostly out of sight have larger texels
    across = np.sqrt(G.face_areas(V, F) / np.maximum(0.5 * np.abs(np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])), 1e-16)) / ink_size
    pages = {}

    # ----------------------------------------------------------------------------------------------- lines and edges
    y, x, tri, w = G.raster(uv, ink_size)
    P, n, outside = G.surface(V, F, N, tri, w)
    z = zone[tri]
    t = _say(log, "surface at %d" % ink_size, t)

    edges = G.hard_edges(V, F, EDGE_STEP * scale)
    t = _say(log, "edges (%d hard)" % len(edges[0]), t)
    line = _ink_lines(V, F, zone, y, x, P, n, fn[tri], z, outside, edges, scale, ink_size, np.maximum(across[tri] - texel, 0.0))
    t = _say(log, "ink lines", t)
    edges, faces, turn, convex, _ = edges
    soft = np.isin(zone[faces[:, 0]], ORGANIC)

    # on a rail or a slat the wear stays narrow, or the whole part would turn into one highlight
    span = np.minimum(EDGE_REACH * scale, 0.20 * _part_width(V, F, part))[part[tri]].astype(np.float32)
    far = EDGE_REACH * scale
    worn = np.zeros(len(P), np.float32)
    for lo, hi, strength in ((28.0, 45.0, 0.62), (45.0, 181.0, 1.0)):
        pick = convex & (turn > np.radians(lo)) & (turn <= np.radians(hi)) & ~soft
        pts, of = G.edge_points(V, edges[pick], 0.003 * scale)
        near = G.point_distance(pts, P, far * strength, part[faces[pick, 0]][of], part[tri])
        worn = np.maximum(worn, 1.0 - near / (span * strength))
    t = _say(log, "worn edges", t)

    # ------------------------------------------------------------------------------------------- shade, at half size
    y2, x2, tri2, w2 = G.raster(uv, paint_size)
    P2, n2, _ = G.surface(V, F, N, tri2, w2)
    f2 = fn[tri2]
    z2 = zone[tri2]
    mask = np.zeros((paint_size, paint_size), bool)
    mask[y2, x2] = True
    ao = G.occlusion(V, F, P2, f2, AO_REACH * scale, 40, 3e-4 * scale)
    sky = _sky(V, F, P2, f2, scale)
    shade = []
    for values, radius in ((ao, 1), (sky, 2)):
        page = np.zeros((paint_size, paint_size), np.float32)
        page[y2, x2] = values
        shade.append(G.smooth_page(page, mask, radius)[y2, x2])
    ao, sky = shade
    t = _say(log, "openness and sky", t)

    worn_page = G.fill_page(worn, y, x, ink_size)
    step = ink_size // paint_size
    worn2 = worn_page[np.minimum(y2 * step + step // 2, ink_size - 1), np.minimum(x2 * step + step // 2, ink_size - 1)]

    # ----------------------------------------------------------------------------------------------------- brush work
    def strokes(p):
        q = X.warp(p, 5.0, 0.10)
        a = X.fbm(X.mapped(q, (3.0, 3.0, 26.0), (0.5, 0.35, 0.2)), 2.0, 4, 0.6)
        b = X.fbm(X.mapped(q, (24.0, 3.0, 4.0), (0.2, -0.4, 0.7)), 2.0, 4, 0.6)
        return np.maximum(a, b), X.fbm(q, 9.0, 3, 0.5), q

    p = (P2 / scale).astype(np.float32)
    strk, chip, q = strokes(p)
    soft2 = np.isin(z2, ORGANIC)
    per_part = np.random.default_rng(7).random(int(part.max()) + 1)[part[tri2]]
    planes = np.floor(X.voronoi_cell(q, 5.0) * 3.0) / 2.0 - 0.5
    tone = 0.5 + 0.5 * ((per_part - 0.5) + np.where(soft2, 0.0, 0.65 * planes))

    def chips(s, c):
        return np.maximum(np.minimum(s - 0.655, c - 0.50), np.minimum(np.minimum(s - 0.60, worn2 - 0.35), c - 0.58))

    bare = chips(strk, chip)
    above, chip_above, _ = strokes(p + np.array([0.0, 0.3, 1.0], np.float32) * CHIP_LIP)
    lip = (chips(above, chip_above) > 0.0) & (bare <= 0.0)
    mark = np.where(lip, 0.12, np.clip(0.5 + 6.0 * bare, 0.32, 1.0))
    for name, wobble, wobble_scale, web in (("quilt", 0.22, 3.0, 2.7), ("dark", 0.16, 4.0, 3.6)):
        pick = z2 == _Z[name]
        if pick.any():
            # zero for half a texel on both sides, so a thin crack can't fall between two texels
            half = 0.5 * across[tri2[pick]] * (ink_size / paint_size) / scale * web
            mark[pick] = np.clip(4.0 * (X.voronoi_edge(X.warp(p[pick], wobble_scale, wobble), web) - half), 0.0, 1.0)
    snow = 0.95 * X.fbm(p * snow_scale, 3.4, 6, 0.6) + 0.22 * X.fbm(p * snow_scale, 17.0, 4, 0.6)
    cover = n2[:, 2] + (snow - 0.58) * 1.25
    t = _say(log, "brush strokes, chips, snow", t)

    # ------------------------------------------------------------------------------------------------- light normals
    light = L.block_normals(blocks, P2, f2, part[tri2], LIGHT_BLEND * scale, scale)
    plain = np.isin(z2, ORGANIC + [_Z["glow"]])
    light[plain] = n2[plain]
    T, sign = corner_tangents(V, F, mesh_normals, uv)
    _, nm, _ = G.surface(V, F, mesh_normals, tri2, w2)
    tm = np.einsum("nk,nkd->nd", np.clip(w2, 0, 1), T[tri2], optimize=True)
    tm = G.unit(tm - nm * (tm * nm).sum(1, keepdims=True))
    bm = np.cross(nm, tm) * sign[tri2][:, None]
    local = np.stack([(light * tm).sum(1), (light * bm).sum(1), (light * nm).sum(1)], 1)
    local[:, 2] = np.maximum(local[:, 2], 0.25)  # a normal map can't point backwards; the mesh normals carry the big turns
    local = G.unit(local)
    t = _say(log, "light normals", t)

    # -------------------------------------------------------------------------------------------------------- pages
    import cv2
    # neighbouring texels of these pages belong to other parts: spread every chart outwards before anything is resized
    big = [cv2.resize(G.fill_page(v.astype(np.float32), y2, x2, paint_size), (ink_size, ink_size), interpolation=cv2.INTER_LINEAR)
           for v in (ao, sky)]
    ink = np.stack([G.fill_page(line, y, x, ink_size), worn_page] + big, -1)
    paint = np.stack([G.fill_page(v.astype(np.float32), y2, x2, paint_size) for v in (strk, tone, mark, np.clip((cover + 1.0) * 0.4, 0, 1))], -1)
    normal = G.fill_page(local.astype(np.float32), y2, x2, paint_size) * 0.5 + 0.5
    for page, value in ((ink, (1.0, 0.0, 0.6, 0.5)), (paint, (0.5, 0.5, 0.4, 0.0)), (normal, (0.5, 0.5, 1.0))):
        s = len(page)
        r = max(3, round(9 * s / ink_size))
        cy, cx = int(neutral[1] * s), int(neutral[0] * s)
        page[max(cy - r, 0):cy + r, max(cx - r, 0):cx + r] = value
    pages["Ink"], pages["Paint"], pages["Light"] = [np.clip(np.rint(p * 255.0), 0, 255).astype(np.uint8) for p in (ink, paint, normal)]
    _say(log, "pages", t)
    return pages


def _sky(V, F, P, N, scale, rings=((38.0, 6), (55.0, 9), (74.0, 5)), lift=1e-3):
    """Share of the directions a high moon can shine from that are free."""
    d = []
    for elevation, count in rings:
        e = np.radians(elevation)
        for k in range(count):
            a = 2.0 * np.pi * (k + 0.5) / count
            d.append((np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)))
    d = np.array(d, np.float32)
    free = G._parallel(_rays_fixed, len(P), V, F, (P, N, d, 4.0 * scale, lift * scale), (len(P),), np.float32)
    return free


def _rays_fixed(scene, s, P, N, dirs, reach, lift):
    o = (P[s] + N[s] * lift).astype(np.float32)
    far = np.full(len(o), reach, np.float32)
    free, asked = np.zeros(len(o), np.float32), np.zeros(len(o), np.float32)
    for d in dirs:
        facing = N[s] @ d > 0.02
        hit = np.zeros(len(o), bool)
        if facing.any():
            hit[facing] = scene.run(o[facing], np.tile(d, (int(facing.sum()), 1)).astype(np.float32), dists=far[facing], query="OCCLUDED") < 0
        free += hit
        asked += facing
    # only directions the surface faces count: the light's angle already darkens the others
    return np.where(asked > 0, free / np.maximum(asked, 1), 0.5)


def save_pages(pages, folder, prefix, log=print):
    """Writes <prefix>_Ink.png, _Paint.png and _Light.png, V 0 at the bottom like Blender and FBX expect.

    The light page is a DirectX style normal map (green down), which is what Unreal expects."""
    import cv2
    os.makedirs(folder, exist_ok=True)
    out = {}
    for name, page in pages.items():
        img = page[::-1].copy()
        if name == "Light":
            img[..., 1] = 255 - img[..., 1]
        path = os.path.join(folder, "%s_%s.png" % (prefix, name))
        code = cv2.COLOR_RGBA2BGRA if img.shape[-1] == 4 else cv2.COLOR_RGB2BGR
        cv2.imwrite(path, cv2.cvtColor(img, code), [cv2.IMWRITE_PNG_COMPRESSION, 7])
        out[name] = path
        log("  wrote %s (%d px, %.1f MB)" % (os.path.basename(path), img.shape[0], os.path.getsize(path) / 1e6))
    return out


def brush_page(size=512, seed=5):
    """A small repeating texture with the same brush strokes, for the tentacle ribbons (R strokes, G tone, B chips).

    U runs along the tentacle (one repeat = three sleeves, 54 cm), V once around it."""
    rng = np.random.default_rng(seed)
    f = np.fft.fftfreq(size) * size
    v, u = np.meshgrid(f, f, indexing="ij")

    def noise(waves_u, waves_v, octaves=4, rough=0.6):
        """Repeating noise with about so many waves over the page, brought to the spread of the noise on the body."""
        total = 0.0
        for k in range(octaves):
            r2 = (u / (waves_u * 2 ** k)) ** 2 + (v / (waves_v * 2 ** k)) ** 2
            part = np.fft.ifft2(np.fft.fft2(rng.normal(size=(size, size))) * r2 * np.exp(-r2)).real
            total = total + part / part.std() * rough ** k
        return 0.5 + 0.078 * (total - total.mean()) / total.std()

    strokes = np.maximum(noise(24.0, 2.0), noise(3.0, 16.0))
    tone = np.clip(0.5 + 2.2 * (noise(5.0, 3.0, 2) - 0.5), 0.0, 1.0)
    bare = np.minimum(strokes - 0.70, noise(9.0, 6.0, 3) - 0.52)
    page = np.stack([strokes, tone, np.clip(0.5 + 6.0 * bare, 0.0, 1.0)], -1)
    return np.clip(np.rint(page * 255.0), 0, 255).astype(np.uint8)


if __name__ == "__main__":  # the brush texture does not depend on a model: python enemy_ink_bake.py writes it
    import cv2
    _folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Textures")
    os.makedirs(_folder, exist_ok=True)
    cv2.imwrite(os.path.join(_folder, "T_EnemyInk_Brush.png"), cv2.cvtColor(brush_page(), cv2.COLOR_RGB2BGR))
