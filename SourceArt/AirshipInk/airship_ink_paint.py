# Airship ink look - paints the ship's texture pages the way the mech is painted: every surface broken into angular blocks
# that catch the light on their own, dark cuts, brush strokes, chips, worn edges, steel deck plates and blue light strips.
# Run airship_ink_mesh.py and airship_ink_layers.py first.
#
#   python airship_ink_paint.py [hull detail moving props] [--work FOLDER] [--out FOLDER]
#
# Writes T_AirshipInk_<Page>_<Paint, Light, Shade>.png. airship_ink_look.py says what every channel holds. The colours are
# not in the textures: the material picks them per palette slot, so all looks share these pages.
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from numba import njit, prange

import airship_ink_layers as S
import airship_ink_mesh as M
import enemy_ink_bake as B
import enemy_ink_geo as G
import enemy_ink_noise as X

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = ("Paint", "Light", "Shade")
# metres
BLOCK = np.array([3.2, 2.2, 1.7], np.float32)    # light blocks on the big surfaces
PATCH = np.array([1.9, 1.2, 0.95], np.float32)   # tone patches inside them
CHIP = np.array([0.10, 0.08, 0.07], np.float32)
PLATE = (3.1, 1.55)                              # deck plates
PAINTED, IRON, DECK = (0, 1, 2, 3, 4, 12, 16), (5, 6, 14), 13   # palette slots
CLOSE = (13, 11, 17, 18, 19)                     # slots the player stands next to: finer strokes


# ---------------------------------------------------------------------------------------------------------------------
# Angular cells

@njit(cache=True)
def _nearest(x, y, z, jitter, salt, out):
    """Two nearest feature points of a jittered brick lattice: out = squared distances, points and lattice numbers of both."""
    out[0] = out[1] = 1e9
    bz = int(np.floor(z))
    for k in range(bz - 1, bz + 2):
        oy = 0.5 * (k & 1)
        by = int(np.floor(y - oy))
        for j in range(by - 1, by + 2):
            ox = 0.5 * ((j + k) & 1)
            bx = int(np.floor(x - ox))
            for m in range(bx - 1, bx + 2):
                a, b, c = X._cell_point(m + salt, j, k)
                px = m + 0.5 + ox + jitter * (a - 0.5)
                py = j + 0.5 + oy + jitter * (b - 0.5)
                pz = k + 0.5 + jitter * (c - 0.5)
                d = (px - x) ** 2 + (py - y) ** 2 + (pz - z) ** 2
                if d < out[0]:
                    out[1] = out[0]
                    out[8:14] = out[2:8]
                    out[0] = d
                    out[2:8] = np.array([px, py, pz, float(m), float(j), float(k)])
                elif d < out[1]:
                    out[1] = d
                    out[8:14] = np.array([px, py, pz, float(m), float(j), float(k)])


@njit(cache=True, parallel=True)
def cells(q, jitter):
    """Voronoi cell of every position: a random number per cell and the cell's feature point."""
    ident, centre = np.empty(len(q), np.int64), np.empty_like(q)
    for i in prange(len(q)):
        s = np.empty(14)
        _nearest(q[i, 0], q[i, 1], q[i, 2], jitter, 0, s)
        ident[i] = np.int64(X._hash3(int(s[5]) + 5, int(s[6]) - 9, int(s[7]) + 31))
        centre[i, 0], centre[i, 1], centre[i, 2] = s[2], s[3], s[4]
    return ident, centre


@njit(cache=True, inline="always")
def _rand(h, k):
    return X._hash3(np.int64(h) & 0x7FFFFFFF, k * 7919 + 13, k ^ 5) / 4294967295.0


@njit(cache=True, inline="always")
def _slanted(h, vx, vy, vz, c0, c2):
    """Distance to the nearer of two slanted cuts, positive on the kept side: the first roughly across the ship, the second along it."""
    s1 = 1.0 if _rand(h, 2) > 0.5 else -1.0
    t1 = (_rand(h, 3) - 0.5) * 1.5
    d = (s1 * vx + t1 * vz + t1 * vy) / np.sqrt(1.0 + 2 * t1 * t1) + (0.55 * _rand(h, 4) - 0.08) * c0
    s2 = 1.0 if _rand(h, 5) > 0.5 else -1.0
    s3 = 1.0 if _rand(h, 8) > 0.5 else -1.0
    t2 = (_rand(h, 6) - 0.5) * 0.9
    return min(d, (s2 * vz + s3 * vy + t2 * vx) / np.sqrt(2.0 + t2 * t2) * 1.2 + (0.55 * _rand(h, 7) - 0.08) * c2)


@njit(cache=True, parallel=True)
def cuts(P, cell, jitter, chance, salt):
    """The mech's dark angular patches: some cells of a lattice, trimmed by two slanted cuts. Distance to the patch's border in
    metres, positive inside. Both nearest cells are looked at, so the distance does not jump at the border between them."""
    out, small = np.empty(len(P), np.float32), min(cell)
    for i in prange(len(P)):
        s = np.empty(14)
        x, y, z = P[i, 0] / cell[0], P[i, 1] / cell[1], P[i, 2] / cell[2]
        _nearest(x, y, z, jitter, salt, s)
        gap = np.sqrt((s[2] - s[8]) ** 2 + (s[3] - s[9]) ** 2 + (s[4] - s[10]) ** 2)
        e, d = 0.5 * (s[1] - s[0]) / max(gap, 1e-6) * small, -1.0
        h = int(X._hash3(int(s[5]) + 11 + salt, int(s[6]) - 3, int(s[7]) + 57))
        if _rand(h, 1) <= chance:
            d = min(e, _slanted(h, (x - s[2]) * cell[0], (y - s[3]) * cell[1], (z - s[4]) * cell[2], cell[0], cell[2]))
        h = int(X._hash3(int(s[11]) + 11 + salt, int(s[12]) - 3, int(s[13]) + 57))
        if _rand(h, 1) <= chance:
            d = max(d, min(-e, _slanted(h, (x - s[8]) * cell[0], (y - s[9]) * cell[1], (z - s[10]) * cell[2], cell[0], cell[2])))
        out[i] = d
    return out


@njit(cache=True, parallel=True)
def slots(P, n, cell, chance, salt):
    """Short dark slots, alone or three in a row. Distance to their border, positive inside."""
    out = np.empty(len(P), np.float32)
    for i in prange(len(P)):
        flat = abs(n[i, 2]) > 0.72
        u, v = P[i, 0], (P[i, 1] if flat else P[i, 2])
        side = 3 if flat else (1 if n[i, 1] > 0 else 2)
        if abs(n[i, 0]) > 0.72:
            u, v, side = P[i, 1], P[i, 2], 4
        cj = int(np.floor(v / cell[1]))
        shift = 0.5 * (cj & 1)
        ci = int(np.floor(u / cell[0] - shift))
        h, d = int(X._hash3(ci + salt, cj, side)), -1.0
        if _rand(h, 1) < chance:
            hu, hv = 0.10 + 0.20 * _rand(h, 2), 0.030 + 0.025 * _rand(h, 3)
            pu = u - (ci + 0.5 + shift) * cell[0] - 0.25 * cell[0] * (_rand(h, 4) - 0.5)
            pv = v - (cj + 0.5) * cell[1] - 0.2 * cell[1] * (_rand(h, 5) - 0.5)
            if _rand(h, 6) < 0.35:
                pu, pv = pv, pu
            if _rand(h, 7) < 0.45:
                pv -= 0.15 * min(max(np.round(pv / 0.15), -1.0), 1.0)
            pu += 0.35 * pv
            d = min(hu - abs(pu), hv - abs(pv))
        out[i] = d
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Light blocks

@njit(cache=True)
def _directions(n, start, cosmerge, rounds, most):
    """Main directions of the normals of every group (rows start[g]:start[g+1]): direction number per row, and the directions."""
    label, dirs = np.zeros(len(n), np.int32), np.zeros((len(start) - 1, most, 3), np.float64)
    for g in range(len(start) - 1):
        a, b = start[g], start[g + 1]
        if b <= a:
            continue
        c, step, mean = np.zeros((most, 3)), max(1, (b - a) // 4000), np.zeros(3)
        for i in range(a, b, step):
            mean += n[i]
        best, at = -9.0, a
        for i in range(a, b, step):
            s = n[i, 0] * mean[0] + n[i, 1] * mean[1] + n[i, 2] * mean[2]
            if s > best:
                best, at = s, i
        c[0], k = n[at], 1
        while k < most:   # whatever is far from all directions so far starts a new one
            low, li = 2.0, -1
            for i in range(a, b, step):
                s = -2.0
                for j in range(k):
                    s = max(s, n[i, 0] * c[j, 0] + n[i, 1] * c[j, 1] + n[i, 2] * c[j, 2])
                if s < low:
                    low, li = s, i
            if low > cosmerge:
                break
            c[k] = n[li]
            k += 1
        for r in range(rounds + 1):
            last, t = r == rounds, np.zeros((k, 3))
            for i in range(a, b, 1 if last else step):
                s, sj = -2.0, 0
                for j in range(k):
                    d = n[i, 0] * c[j, 0] + n[i, 1] * c[j, 1] + n[i, 2] * c[j, 2]
                    if d > s:
                        s, sj = d, j
                t[sj] += n[i]
                if last:
                    label[i] = sj
            for j in range(0 if last else k):
                q = np.sqrt((t[j] ** 2).sum())
                if q > 1e-9:
                    c[j] = t[j] / q
        dirs[g, :k] = c[:k]
    return label, dirs


def part_sizes(V, F, part):
    """Longest, middle and shortest dimension per part."""
    order = np.argsort(part, kind="stable")
    ids, first = np.unique(part[order], return_index=True)
    out = np.zeros((int(part.max()) + 1, 3), np.float32)
    for i, f in zip(ids, np.split(F[order], first[1:])):
        p = V[np.unique(f)].astype(np.float64)
        p = p - p.mean(0)
        out[i] = np.sort(np.ptp(p @ np.linalg.eigh(p.T @ p)[1], axis=0))[::-1]
    return out


def light_blocks(P, n, part, sizes, seed=3, tilt_big=15.0, tilt_small=8.0, sides=24.0):
    """The mech's trick: simple blocks with a few flat sides stand in for the real surface when the light is worked out. Small
    parts are one block, big ones a pattern of them, and each side leans a little at random. Returns normal, side, is-big."""
    big = (sizes[part, 0] > 4.5) & (sizes[part, 1] > 1.1)
    long = (sizes[part, 0] > 4.5) & ~big
    block = np.zeros(len(P), np.int64)
    block[big] = cells((P[big] / BLOCK).astype(np.float32), 0.75)[0]
    block[long] = np.floor(P[long, 0] / 2.6 + 0.37 * np.floor(P[long, 1])).astype(np.int64) + 1000
    _, g = np.unique(np.stack([part.astype(np.int64), block], 1), axis=0, return_inverse=True)
    g, most = g.ravel(), 14
    order, start = np.argsort(g, kind="stable"), np.concatenate([[0], np.cumsum(np.bincount(g))])
    label, dirs = _directions(n[order].astype(np.float64), start, np.cos(np.radians(sides)), 6, most)
    side = np.empty(len(P), np.int64)
    side[order] = label
    side += g * most
    d = dirs.reshape(-1, 3)[side]
    lean = np.random.default_rng(seed).normal(size=(len(start) - 1, most, 3)).reshape(-1, 3)[side]
    lean -= d * (lean * d).sum(1, keepdims=True)
    amount = np.tan(np.radians(np.where(big, tilt_big, np.where(long, 3.0, tilt_small))))[:, None]
    return G.unit(d + 0.62 * lean * amount).astype(np.float32), side, big


# ---------------------------------------------------------------------------------------------------------------------
# Paint

def strokes(P, n, u):
    """Dry brush strokes: every patch of about a metre is brushed in one direction, the next patch in another."""
    pick = ((cells((P / np.array([1.5, 1.0, 0.8], np.float32)).astype(np.float32), 0.9)[0] * 40503) >> 5) % 6
    angle = np.radians(np.array([-32.0, 14.0, 58.0, 104.0, 141.0, -9.0]))[pick]
    c, s = np.cos(angle).astype(np.float32), np.sin(angle).astype(np.float32)
    top, end = np.abs(n[:, 2]) > 0.72, np.abs(n[:, 0]) > 0.72
    p = np.where(end, u[:, 1], u[:, 0])
    q = np.where(top, u[:, 1], u[:, 2])
    r = np.where(top, u[:, 2], np.where(end, u[:, 0], u[:, 1]))
    return X.fbm(np.stack([2.6 * (c * p + s * q), 17.0 * (c * q - s * p), 4.0 * r + 3.7 * pick], 1).astype(np.float32), 2.0, 4, 0.6)


def patches(P, cell, wave, seed=0.0):
    """0..1 noise in patches about wave metres wide whose borders follow small angular cells."""
    c = np.array(cell, np.float32)
    q = cells((P / c).astype(np.float32), 0.9)[1] * c
    return np.clip(0.5 + 2.6 * (X.fbm((q / np.float32(wave) + np.float32(seed)).astype(np.float32), 1.0, 3, 0.62) - 0.5), 0, 1)


def deck_plates(P, up):
    """Steel plates in rows, seen from above: edge, bolt and grip bar distances (metres, positive inside), five random numbers per
    plate, distance from the plate's edge."""
    long, wide = PLATE
    row = np.floor(P[:, 1] / wide)
    x = P[:, 0] + np.modf(np.abs(row) * 0.381)[0] * long
    col = np.floor(x / long)
    fx, fy = x - col * long, P[:, 1] - row * wide
    ex, ey = np.minimum(fx, long - fx), np.minimum(fy, wide - fy)
    d = np.minimum(np.minimum(ex, ey), (ex + ey - 0.20) * 0.7071)   # the corners are cut off
    rand = [np.modf(np.abs(np.sin(col * 12.9898 + row * 78.233 + k * 37.719) * 43758.5453))[0].astype(np.float32) for k in range(4)]
    bolt = 0.040 - np.hypot(ex - 0.20, ey - 0.20)
    s = fx - 0.5 * long + 0.55 * (fy - 0.5 * wide)
    grip = np.minimum(0.040 - np.abs(np.mod(s, 0.27) - 0.135), np.minimum(0.95 - np.abs(s), 0.40 - np.abs(fy - 0.5 * wide)))
    grip[rand[1] > 0.24] = -1.0
    lean = np.tan(np.radians(3.0 + 9.0 * rand[3]))
    tilt = np.stack([np.cos(2 * np.pi * rand[2]) * lean, np.sin(2 * np.pi * rand[2]) * lean, np.ones_like(lean)], 1) * up[:, None]
    return np.maximum(np.maximum(0.026 - d, bolt), grip), rand[0], d, G.unit(tilt).astype(np.float32)


def part_at(part, where, what):
    """Number of the part that covers most of the chosen texels: numbers change with every export, places do not."""
    if not where.any():
        raise SystemExit("%s was not found on the ship" % what)
    return np.bincount(part[where]).argmax()


def walkways(P, fn, part, slot):
    """The steel decks: texels to paint as plates, and how far their plate rows are moved across the ship so that no thin strip is
    left at the edge. The main deck has its own palette slot, the gantry with the turrets and the bow platform have not."""
    top, shift = fn[:, 2] > 0.8, np.zeros(len(P), np.float32)
    gantry = top & (part == part_at(part, top & (np.abs(P[:, 0] - 21.0) < 2.0) & (np.abs(P[:, 2] - 6.55) < 0.1), "the gantry's deck"))
    bow = top & (part == part_at(part, top & (np.abs(P[:, 0] - 27.5) < 2.0) & (np.abs(P[:, 2] - 7.35) < 0.1), "the platform at the bow"))
    shift[gantry] = 0.5 * PLATE[1]
    return ((slot == DECK) & (np.abs(fn[:, 2]) > 0.8)) | gantry | bow, shift


def light_strips(P, fn, part, slot):
    """Blue light strips like the ones on the mech: dashes along the dark strake below the deck's edge, along the gantry, and small
    guide lights on the deck half a metre inside the rail. 0.5 = the edge of a strip, higher inside."""
    out = np.zeros(len(P), np.float32)
    bins = lambda x: np.floor((x + 40.0) / 0.25).astype(int)  # noqa: E731
    middle = lambda at: (at + 0.5) * 0.25 - 40.0  # noqa: E731

    def dash(along, across, half, on, every):
        return np.clip(0.5 - np.maximum(np.abs(np.mod(along, every) - 0.5 * every) - 0.5 * on, np.abs(across) - half) / 0.16, 0, 1)
    upright = np.abs(fn[:, 2]) < 0.6
    for sign in (-1.0, 1.0):
        outer = upright & (fn[:, 1] * sign > 0.1)
        m = outer & (part == part_at(part, outer & (slot == 5) & (np.abs(P[:, 0]) < 1.0) & (P[:, 1] * sign > 6.5) & (np.abs(P[:, 2] - 2.04) < 0.30),
                                    "the dark strake below the deck's edge"))
        x, z = P[m, 0], P[m, 2]
        low, high = np.full(400, 1e9), np.full(400, -1e9)
        np.minimum.at(low, bins(x), z)
        np.maximum.at(high, bins(x), z)
        at = np.flatnonzero(high > low)
        out[m] = dash(x, z - np.interp(x, middle(at), 0.5 * (low[at] + high[at])), 0.050, 1.7, 2.7) * ((x > -13.0) & (x < 19.0))
    outer = np.abs(fn[:, 1]) > 0.7
    m = outer & (part == part_at(part, outer & (np.abs(P[:, 0] - 24.0) < 3.0) & (np.abs(P[:, 2] - 6.3) < 0.3) & (np.abs(P[:, 1]) > 2.0), "the gantry's deck"))
    out[m] = dash(P[m, 0], P[m, 2] - 0.5 * (P[m, 2].min() + P[m, 2].max()), 0.045, 1.1, 2.1) * (P[m, 0] < 30.6)
    m = (slot == DECK) & (part == np.bincount(part).argmax()) & (fn[:, 2] > 0.8) & (P[:, 0] > -13.5) & (P[:, 0] < 9.5)
    x, y = P[m, 0], np.abs(P[m, 1])
    edge = np.zeros(400)
    np.maximum.at(edge, bins(x), y)
    at = np.flatnonzero(edge > 0)
    out[m] = np.maximum(out[m], dash(x, np.interp(x, middle(at), edge[at]) - y - 0.62, 0.035, 0.75, 2.7))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Pages

def paint(work, name, log=print):
    """The three pages of one part of the ship as uint8 arrays, first row V 0, green up."""
    start, size = time.time(), S.SIZE[name]
    g = M.load_page(work, name)
    with np.load(os.path.join(work, "layers_%s.npz" % name)) as f:
        L = {k: f[k] for k in f.files}
    y, x, tri, P, n, fn = L["y"].astype(int), L["x"].astype(int), L["tri"], L["P"], L["n"], L["fn"]
    part, slot, worn = g["part"][tri], g["slot"][tri], L["worn"]
    used = np.unique(tri)
    count = int(g["part"].max()) + 1
    light, side, big = light_blocks(P, n, part, part_sizes(g["V"], g["F"][used], g["part"][used]))

    near = np.isin(slot, CLOSE) | (name == "props")
    scale = np.where(near, 2.2, 4.2).astype(np.float32)[:, None]
    fine = np.where(near, 0.6, 1.0).astype(np.float32)[:, None]
    strk = strokes(P, n, X.warp((P / scale).astype(np.float32), 5.0, 0.10))
    # tone: every block, and every patch in it, a little lighter or darker than the next
    pick = (((cells((P / fine / PATCH).astype(np.float32), 0.9)[0] * 2654435761) >> 7) & 0xFFFF) / 65535.0
    mixed = 0.58 * pick + 0.28 * patches(P / fine, (1.7, 1.05, 0.85), 2.2) + 0.14 * patches(P / fine, (0.62, 0.45, 0.38), 0.8, 31.7)
    mixed = np.clip(0.5 + 1.15 * (mixed - 0.5), 0, 1)
    per_part, per_side = np.random.default_rng(7).random(count)[part], np.random.default_rng(8).random(int(side.max()) + 1)[side]
    tone = np.where(big, 0.32 * per_side + 0.68 * mixed, 0.45 * per_part + 0.2 * per_side + 0.35 * mixed)
    tone = np.clip(0.5 + 1.25 * (tone - 0.5), 0, 1)
    # chips: small angular flakes, most of them near worn edges
    flake = (cells((P / (CHIP * fine)).astype(np.float32), 0.9)[1] * CHIP * fine / scale).astype(np.float32)
    region, grain = X.fbm(flake, 9.0, 3, 0.5) - 0.53, X.fbm(flake, 26.0, 2, 0.5)
    mark = np.clip(0.5 + 6.0 * np.maximum(np.minimum(grain - 0.70, region), np.minimum(np.minimum(grain - 0.54, worn - 0.38), region)), 0.0, 1.0)
    # the mech's dark cuts and slots
    shift = (np.random.default_rng(21).random((count, 3)) * 40.0)[part].astype(np.float32)
    shift[big] = 0.0
    Q, cut = (P + shift).astype(np.float32), np.full(len(P), -1.0, np.float32)
    m = np.isin(slot, PAINTED)
    cut[m] = np.maximum(cuts(Q[m], (1.9, 1.2, 1.0), 0.8, 0.50, 0), cuts(Q[m], (0.85, 0.55, 0.45), 0.8, 0.34, 900))
    m &= big
    cut[m] = np.maximum(cut[m], np.minimum(slots(P[m], light[m], (1.5, 0.95), 0.30, 5), -cut[m] - 0.09))   # slots stop short of the cuts
    m = np.isin(slot, IRON)
    cut[m] = cuts(Q[m], (1.3, 0.8, 0.7), 0.8, 0.30, 300)
    # the decks
    if name == "hull":
        m, shift = walkways(P, fn, part, slot)
        dark, own, inside, light[m] = deck_plates(P[m] + np.stack([0 * shift[m], shift[m], 0 * shift[m]], 1), np.sign(fn[m, 2]))
        mark[m] = np.maximum(mark[m], np.clip(0.5 + dark / 0.20, 0, 1))
        tone[m] = np.clip(0.62 * own + 0.38 * tone[m], 0, 1)
        worn[m] = np.maximum(worn[m], np.clip(1.0 - np.abs(inside - 0.07) / 0.12, 0, 1) * 0.62)
        cut[m] = np.maximum(cuts(P[m], (1.7, 1.1, 1.0), 0.8, 0.30, 40), cuts(P[m], (0.8, 0.55, 0.5), 0.8, 0.16, 70))

    # into tangent space, with the tangents the engine builds from the first UV set
    F, w = g["F"], np.clip(L["w"], 0, 1)
    w = (w / w.sum(1, keepdims=True)).astype(np.float32)
    T, sign = B.corner_tangents(g["V"], F, g["N"], g["uv0"])
    blend = lambda c: np.einsum("nk,nkd->nd", w, c[tri], optimize=True)  # noqa: E731
    normal = G.unit(blend(g["N"]))
    tangent = blend(T)
    tangent = G.unit(tangent - normal * (tangent * normal).sum(1, keepdims=True))
    bitangent = np.cross(normal, tangent) * sign[tri][:, None]
    local = np.stack([(light * a).sum(1) for a in (tangent, bitangent, normal)], 1)
    local[:, 2] = np.maximum(local[:, 2], 0.2)
    local = G.unit(local)

    mask = np.zeros((size, size), bool)
    mask[y, x] = True

    def soft(v):    # one texel of blur: the hard borders between blocks stay straight when the shader reads between texels
        page = np.zeros((size, size), np.float32)
        page[y, x] = v
        return G.smooth_page(page, mask, 1)[y, x]
    strip = light_strips(P, fn, part, slot) if name == "hull" else np.zeros(len(P), np.float32)
    pages = {
        "Paint": np.stack([strk, soft(tone), mark, worn], 1),
        "Light": np.stack([soft(local[:, 0]) * 0.5 + 0.5, soft(local[:, 1]) * 0.5 + 0.5, np.clip(0.5 + cut / 0.24, 0, 1)], 1),
        "Shade": np.stack([L["ao"], L["sky"], L["wide"], strip], 1),
    }
    pages = {k: np.clip(np.rint(G.fill_page(v.astype(np.float32), y, x, size) * 255), 0, 255).astype(np.uint8) for k, v in pages.items()}
    # the rivets all sit on one free texel of the atlas: plain paint there
    rivets = g["uv"][~M.placed(g["uv"])].reshape(-1, 2)
    spots = np.unique(np.round(rivets * size).astype(int), axis=0)
    if name != "hull" and 0 < len(spots) <= 64:
        free = np.zeros((size, size), bool)
        for u, v in spots:
            free[max(v - 6, 0):v + 6, max(u - 6, 0):u + 6] = True
        free &= ~mask
        for k, v in dict(Paint=(128, 128, 90, 0), Light=(128, 128, 0), Shade=(235, 225, 235, 0)).items():
            pages[k][free] = v
    log("%-7s painted, %.0f s" % (name, time.time() - start))
    return pages


def file_name(name, kind):
    return "T_AirshipInk_%s_%s" % (name.capitalize(), kind)


def save(pages, name, folder, log=print):
    """PNG files for Unreal: first row V 1, the light page as a DirectX style normal map (green down). Paint and Shade keep 6 bits per
    channel: nobody can see the difference, and the files are a third smaller."""
    os.makedirs(folder, exist_ok=True)

    def write(kind, page):
        page = page[::-1].copy()
        if kind == "Light":
            page[..., 1] = 255 - page[..., 1]
        else:
            page = np.minimum((page.astype(np.int32) + 2) // 4 * 4, 255).astype(np.uint8)
        path = os.path.join(folder, file_name(name, kind) + ".png")
        cv2.imwrite(path, cv2.cvtColor(page, cv2.COLOR_RGBA2BGRA if page.shape[2] == 4 else cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 9])
        log("%s, %d px, %.1f MB" % (os.path.basename(path), len(page), os.path.getsize(path) / 1e6))
    with ThreadPoolExecutor(3) as pool:   # compressing takes longer than painting
        list(pool.map(write, *zip(*pages.items())))


def load(folder, name):
    """The pages back from their files, first row V 0, green up."""
    out = {}
    for kind in KINDS:
        page = cv2.imread(os.path.join(folder, file_name(name, kind) + ".png"), cv2.IMREAD_UNCHANGED)
        page = cv2.cvtColor(page, cv2.COLOR_BGRA2RGBA if page.shape[2] == 4 else cv2.COLOR_BGR2RGB)[::-1].copy()
        if kind == "Light":
            page[..., 1] = 255 - page[..., 1]
        out[kind] = page
    return out


def main():
    p = M.arguments("paints the ship's texture pages")
    p.add_argument("pages", nargs="*", default=M.PAGES)
    p.add_argument("--out", default=os.path.join(HERE, "Textures"))
    a = p.parse_args()
    say = lambda s: print(s, flush=True)  # noqa: E731
    for n in a.pages:
        save(paint(a.work, n, say), n, a.out, say)


if __name__ == "__main__":
    sys.exit(main())
