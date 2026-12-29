# Enemy ink look - the UV atlas of one mesh (numpy, numba, xatlas; no Blender, no Unreal).
#
# unwrap() cuts the mesh into charts and packs them. It is a file of its own because its result is kept between builds
# (enemy_ink_build.py) until something in here changes.

import numpy as np
from numba import njit
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from enemy_ink_geo import face_areas


def speck(resolution):
    """UVs of a tiny triangle, three texels wide: for surfaces that all show the same texel. Not a single point, because
    tangents are built from the UVs."""
    d = 1.5 / resolution
    return np.array([[-d, -d], [d, -d], [0.0, d]], np.float32)


def unwrap(V, F, share, resolution, padding=4):
    """UV per triangle corner (m, 3, 2) in 0..1, and a report. padding: free texels around every chart.

    share(face_ids, area) -> how many texels a chart gets, relative to the others: 1 = full, 0 = none, for surfaces that need
    no texture (all of them then point at one small neutral patch, report["neutral"]). It is asked once per chart, so hidden
    surfaces can be dropped without cutting visible ones apart. xatlas cuts the charts; packing them is done here, because
    its packer puts rescaled charts on top of each other."""
    import xatlas
    atlas = xatlas.Atlas()
    atlas.add_mesh(V.astype(np.float32), F.astype(np.uint32))
    chart, pack = xatlas.ChartOptions(), xatlas.PackOptions()
    chart.max_iterations = 1
    chart.max_cost = 6.0  # larger charts, with hardly more stretching
    pack.padding = 0
    pack.texels_per_unit = 100.0
    atlas.generate(chart, pack, verbose=False)
    _, idx, uv = atlas[0]
    uv = uv.astype(np.float64) * (atlas.width, atlas.height) / pack.texels_per_unit  # back to metres
    graph = coo_matrix((np.ones(2 * len(idx), np.int8), (idx[:, [0, 1]].ravel(), idx[:, [1, 2]].ravel())), shape=(len(uv),) * 2)
    of_face = connected_components(graph, directed=False)[1][idx[:, 0]]
    corner = uv[idx]
    area = face_areas(V, F)
    order = np.argsort(of_face, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(of_face[order])) + 1)
    kept, shapes = [], []
    for g in groups:
        size = share(g, area[g])
        if size > 0:
            kept.append(g)
            shapes.append(_upright(corner[g]) * size)
    out = np.zeros((len(F), 3, 2), np.float32)
    cell = max(2, padding)
    density, places, neutral, used = _pack(shapes, resolution, padding, cell)
    for g, shape, (x, y, turned) in zip(kept, shapes, places):
        q = shape * density
        if turned:  # a quarter turn, not a flip: the texture must not be mirrored
            q = np.stack([_span(shape[..., 1].max(), density, padding, cell) * cell - 2 * padding - q[..., 1], q[..., 0]], -1)
        out[g] = (q + (x, y)) / resolution
    hidden = np.ones(len(F), bool)
    if kept:
        hidden[np.concatenate(kept)] = False
    out[hidden] = np.array(neutral, np.float32) + speck(resolution)
    return out, dict(charts=len(kept), neutral=[float(v) for v in neutral], texels_per_metre=round(density, 1), page_used=round(used, 3))


def _upright(uv):
    """A chart turned so its box is as small as possible, with its corner at 0, 0."""
    from scipy.spatial import ConvexHull, QhullError
    p = uv.reshape(-1, 2)
    try:
        h = p[ConvexHull(p).vertices]
        e = np.roll(h, -1, 0) - h
        angles = np.unique(np.round(np.mod(np.arctan2(e[:, 1], e[:, 0]), np.pi / 2), 4))
        c, s = np.cos(angles), np.sin(angles)
        x, y = h[:, :1] * c + h[:, 1:] * s, h[:, 1:] * c - h[:, :1] * s
        k = np.argmin(np.ptp(x, axis=0) * np.ptp(y, axis=0))
        p = np.stack([p[:, 0] * c[k] + p[:, 1] * s[k], p[:, 1] * c[k] - p[:, 0] * s[k]], 1)
    except (QhullError, ValueError):
        pass  # a sliver: leave it as it is
    return (p - p.min(0)).reshape(uv.shape)


PATCH = 16  # texels: the neutral patch in the page's first corner


def _pack(shapes, resolution, padding, cell):
    """The highest density (texels per metre) at which all charts fit the page, tried in cells of so many texels. Returns
    (density, [(x, y, turned)] in texels, centre of the neutral patch in 0..1, share of the page used)."""
    total = sum(float(np.abs(np.cross(s[:, 1] - s[:, 0], s[:, 2] - s[:, 0])).sum()) * 0.5 for s in shapes)
    flat = np.concatenate(shapes).astype(np.float64)
    first = np.concatenate([[0], np.cumsum([len(s) for s in shapes])]).astype(np.int64)
    boxes = np.array([np.ptp(s.reshape(-1, 2), axis=0) for s in shapes])
    high = np.sqrt(0.92 / total) * resolution
    # a first guess that leaves room for the padding: many small charts need much more of it than a few large ones
    for _ in range(20):
        if ((boxes[:, 0] * high + 2 * padding + cell) * (boxes[:, 1] * high + 2 * padding + cell)).sum() < 1.05 * resolution ** 2:
            break
        high *= 0.94
    low, best, guess = 0.0, None, 0.85 * high
    for _ in range(7):
        ok, where = _place(flat, first, guess, resolution // cell, padding, cell)
        if ok:
            low, best = guess, (guess, where)
        else:
            high = guess
        if best is not None and high / low < 1.03:
            break
        guess = 0.5 * (low + high) if best is not None else guess * 0.88
    if best is None:
        raise RuntimeError("the UV charts do not fit the page")
    density, where = best
    neutral = (0.5 * PATCH / resolution,) * 2
    # charts start padding texels inside their first cell
    return density, [(x * cell + padding, y * cell + padding, bool(t)) for x, y, t in where], neutral, total * density ** 2 / resolution ** 2


@njit(cache=True)
def _span(length, density, pad, cell):
    """Cells a chart of this length needs, pad texels on both sides included."""
    return int(np.ceil((length * density + 2 * pad) / cell)) + 1


@njit(cache=True)
def _cells(tri, density, pad, cell, w, h):
    """Which cells a chart touches, pad texels around it included."""
    out = np.zeros((h, w), np.bool_)
    reach = pad + 0.71 * cell
    for t in range(len(tri)):
        x, y = tri[t, :, 0] * density + pad, tri[t, :, 1] * density + pad
        for j in range(max(0, int((y.min() - reach) / cell)), min(h, int((y.max() + reach) / cell) + 1)):
            for i in range(max(0, int((x.min() - reach) / cell)), min(w, int((x.max() + reach) / cell) + 1)):
                if out[j, i]:
                    continue
                px, py = (i + 0.5) * cell, (j + 0.5) * cell
                near, side, inside = 1e18, 0, True
                for k in range(3):
                    n = (k + 1) % 3
                    ex, ey, dx, dy = x[n] - x[k], y[n] - y[k], px - x[k], py - y[k]
                    s = min(max((dx * ex + dy * ey) / max(ex * ex + ey * ey, 1e-12), 0.0), 1.0)
                    near = min(near, (dx - ex * s) ** 2 + (dy - ey * s) ** 2)
                    turn = 1 if ex * dy - ey * dx > 0 else -1
                    inside = inside and (side == 0 or turn == side)
                    side = turn
                if inside or near <= reach * reach:
                    out[j, i] = True
    return out


@njit(cache=True)
def _bits(mask):
    """Rows of a mask as 64 bit words, so 64 cells are compared at once."""
    h, w = mask.shape
    out = np.zeros((h, (w + 63) // 64), np.uint64)
    for j in range(h):
        for i in range(w):
            if mask[j, i]:
                out[j, i >> 6] |= np.uint64(1) << np.uint64(i & 63)
    return out


@njit(cache=True)
def _free(page, bits, x, y):
    """Whether a chart's cells are all empty at (x, y)."""
    h, words = bits.shape
    word, shift = x >> 6, np.uint64(x & 63)
    back = np.uint64(64) - shift
    for r in range(h):
        j = (r + h // 2) % h  # the middle row says no most often
        for k in range(words):
            b = bits[j, k]
            if page[y + j, word + k] & (b << shift):
                return False
            if shift > np.uint64(0) and page[y + j, word + k + 1] & (b >> back):
                return False
    return True


@njit(cache=True)
def _place(tri, first, density, cells, pad, cell):
    """First fit of all charts, largest first, on a page of cells x cells."""
    n = len(first) - 1
    where = np.zeros((n, 3), np.int64)
    page = np.zeros((cells, cells // 64 + 2), np.uint64)
    empty = np.full(cells, cells)
    for j in range(PATCH // cell + 1):
        page[j, 0] |= (np.uint64(1) << np.uint64(PATCH // cell + 1)) - np.uint64(1)
        empty[j] -= PATCH // cell + 1
    w, h, size = np.zeros(n, np.int64), np.zeros(n, np.int64), np.zeros(n)
    for c in range(n):
        q = tri[first[c]:first[c + 1]]
        w[c] = _span(q[:, :, 0].max(), density, pad, cell)
        h[c] = _span(q[:, :, 1].max(), density, pad, cell)
        size[c] = max(w[c], h[c]) * 1000.0 + min(w[c], h[c])
        if max(w[c], h[c]) > cells:
            return False, where
    hints = np.zeros((65, 65), np.int64)  # small charts of a size go on searching where the last one was put
    for c in np.argsort(-size):
        mask = _cells(tri[first[c]:first[c + 1]], density, pad, cell, w[c], h[c])
        done = False
        for turned in range(2):
            m = mask
            if turned == 1:
                m = np.zeros((w[c], h[c]), np.bool_)  # (x, y) -> (height - y, x)
                for j in range(h[c]):
                    for i in range(w[c]):
                        m[i, h[c] - 1 - j] = mask[j, i]
            mh, mw = m.shape
            bits, count = _bits(m), np.zeros(mh, np.int64)
            for j in range(mh):
                count[j] = m[j].sum()
            small = mh <= 64 and mw <= 64
            for y in range(hints[mh, mw] if small else 0, cells - mh + 1):
                if empty[y + mh // 2] < count[mh // 2] or empty[y] < count[0]:
                    continue
                for x in range(cells - mw + 1):
                    if _free(page, bits, x, y):
                        word, shift = x >> 6, np.uint64(x & 63)
                        for j in range(mh):
                            empty[y + j] -= count[j]
                            for k in range(bits.shape[1]):
                                page[y + j, word + k] |= bits[j, k] << shift
                                if shift > np.uint64(0):
                                    page[y + j, word + k + 1] |= bits[j, k] >> (np.uint64(64) - shift)
                        where[c] = (x, y, turned)
                        done = True
                        break
                if done:
                    if small:
                        hints[mh, mw] = y
                    break
            if done:
                break
        if not done:
            return False, where
    return True, where
