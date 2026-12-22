# Enemy ink look - mesh maths for the texture bake (numpy, numba, scipy, embree; no Blender, no Unreal).
#
# A mesh is given as V (n, 3) positions in metres, F (m, 3) triangles over welded vertices, N (m, 3, 3) corner normals.
# raster() finds the surface point behind every texel, the *_distance functions measure how far each texel is from an ink
# line or a worn edge, and occlusion() how deep it sits. The UVs come from enemy_ink_uv.py.

import multiprocessing as mp
import os

import numpy as np
from numba import njit, prange
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

WORKERS = max(1, os.cpu_count() or 1)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def face_normals(V, F):
    return unit(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]).astype(np.float64)).astype(np.float32)


def face_areas(V, F):
    return 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]).astype(np.float64), axis=1)


def parts(F, vertex_count):
    """Connected piece id per triangle."""
    a = np.concatenate([F[:, 0], F[:, 1]])
    b = np.concatenate([F[:, 1], F[:, 2]])
    graph = coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(vertex_count, vertex_count))
    return connected_components(graph, directed=False)[1][F[:, 0]]


# ---------------------------------------------------------------------------------------------------------------------
# Ray casting on all cores: every worker process builds the embree scene once and handles slices of the job.

_job = None


def _scene(V, F):
    from embreex import rtcore_scene
    from embreex.mesh_construction import TriangleMesh
    scene = rtcore_scene.EmbreeScene()
    TriangleMesh(scene, V.astype(np.float32), F.astype(np.int32))
    return scene


def _worker(slices):
    fn, V, F, args, out = _job
    scene = _scene(V, F)
    for a, b in slices:
        out[a:b] = fn(scene, slice(a, b), *args)


def _parallel(fn, count, V, F, args, out_shape, dtype, chunk=200000):
    """out[a:b] = fn(scene, slice(a, b), *args) for all of count, spread over WORKERS processes."""
    global _job
    raw = mp.get_context("fork").RawArray("b", int(np.prod(out_shape)) * np.dtype(dtype).itemsize)
    out = np.frombuffer(raw, dtype).reshape(out_shape)
    _job = (fn, V, F, args, out)
    slices = [(a, min(a + chunk, count)) for a in range(0, count, chunk)]
    procs = [mp.get_context("fork").Process(target=_worker, args=(slices[i::WORKERS],)) for i in range(WORKERS)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    _job = None
    if any(p.exitcode for p in procs):
        raise RuntimeError("a ray casting worker failed")
    return out


def _frames(n):
    """Two unit vectors that span the plane under each normal."""
    a = np.where(np.abs(n[:, :1]) > 0.7, np.array([[0.0, 1.0, 0.0]], np.float32), np.array([[1.0, 0.0, 0.0]], np.float32))
    t = unit(np.cross(a, n)).astype(np.float32)
    return t, np.cross(n, t).astype(np.float32)


def _hash01(p, seed):
    """A repeatable 0..1 value per position."""
    q = np.floor(p * 20011.0).astype(np.int64)
    h = (q[:, 0] * 73856093) ^ (q[:, 1] * 19349663) ^ (q[:, 2] * 83492791) ^ (seed * 2654435761)
    h = (h ^ (h >> 13)) * 1274126177
    return ((h ^ (h >> 16)) & 0xFFFFF).astype(np.float32) / 1048575.0


def _hemisphere(count):
    """Cosine weighted directions around +Z (golden angle spiral)."""
    i = np.arange(count) + 0.5
    r, a = np.sqrt(i / count), i * np.pi * (3.0 - np.sqrt(5.0))
    return np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1.0 - r * r)], 1).astype(np.float32)


def _rays_occlusion(scene, s, P, N, reach, rays, lift):
    n = N[s]
    t, b = _frames(n)
    spin = _hash01(P[s], 5) * 2.0 * np.pi
    c, si = np.cos(spin)[:, None], np.sin(spin)[:, None]
    t, b = t * c + b * si, b * c - t * si
    o = P[s] + n * lift
    free = np.zeros(len(o), np.float32)
    dist = np.full(len(o), reach, np.float32)
    for x, y, z in _hemisphere(rays):
        d = (t * x + b * y + n * z).astype(np.float32)
        free += scene.run(o, d, dists=dist, query="OCCLUDED") < 0
    return free / rays


def occlusion(V, F, P, N, reach, rays=48, lift=1e-4):
    """Share of the sky (within reach metres) each point sees: 1 in the open, 0 deep inside."""
    return _parallel(_rays_occlusion, len(P), V, F, (P, N, reach, rays, lift), (len(P),), np.float32)


def seen_faces(V, F, rays=40, lift=2e-4):
    """True for triangles from which at least one ray leaves the mesh: the ones a camera outside can see."""
    n = face_normals(V, F)
    c = V[F].mean(1)
    seen = occlusion(V, F, c, n, 1e3, rays, lift) > 0
    # long triangles can be half covered: also try near their corners
    for k in range(3):
        rest = np.flatnonzero(~seen)
        p = (c[rest] * 0.25 + V[F[rest, k]] * 0.75)
        seen[rest[occlusion(V, F, p, n[rest], 1e3, rays, lift) > 0]] = True
    return seen


def _rays_walls(scene, s, P, N, face, reach, azimuths, slope, lift):
    n, f = N[s], face[s]
    t, b = _frames(n)
    o = (P[s] + f * lift).astype(np.float32)
    best = np.full(len(o), reach, np.float32)
    flat, up = np.cos(slope), np.sin(slope)
    for k in range(azimuths):
        a = 2.0 * np.pi * k / azimuths
        d = (t * np.cos(a) + b * np.sin(a)) * flat + n * up
        # next to an edge with smooth shading the normal leans over: the ray must not run into its own triangle
        d = unit(d + f * np.maximum(up - (d * f).sum(1), 0.0)[:, None]).astype(np.float32)
        # shorten the rays as walls are found: later directions only look for closer ones
        h = scene.run(o, d, dists=best / np.float32(flat), query="DISTANCE")
        best = np.minimum(best, h * np.float32(flat))
    return best


def wall_distance(V, F, P, N, face, reach, azimuths=16, slope=np.radians(9.0), lift=2e-4):
    """Distance along the surface to the nearest thing that rises out of it: another part resting on it or passing
    through it, or the far side of an inner corner. That is where an ink line belongs. N: smooth normals, so the facets of a
    round surface don't count as corners; face: the normals of the triangles."""
    return _parallel(_rays_walls, len(P), V, F, (P, N, face, reach, azimuths, slope, lift), (len(P),), np.float32)


def _rays_buried(scene, s, P, face, normals, reach, lift):
    f = face[s]
    t, b = _frames(f)
    o = (P[s] + f * lift).astype(np.float32)
    inside = np.zeros(len(o), np.int32)
    for d in (f, unit(f + 1.2 * t), unit(f - 0.6 * t + 1.04 * b), unit(f - 0.6 * t - 1.04 * b)):
        hit = scene.run(o, d.astype(np.float32), dists=np.full(len(o), reach, np.float32), query="INTERSECT")
        inside += (hit >= 0) & ((normals[np.maximum(hit, 0)] * d).sum(1) > 0.0)
    return inside >= 3


def buried(V, F, P, face, reach, lift=2e-4):
    """True for points that lie inside another part: a look around from there meets the back of a surface first."""
    return _parallel(_rays_buried, len(P), V, F, (P, face, face_normals(V, F), reach, lift), (len(P),), bool)


# ---------------------------------------------------------------------------------------------------------------------
# Edges of the mesh

def _probe(scene, s, O, D, reach):
    return scene.run(O[s], D[s], dists=np.full(s.stop - s.start, reach, np.float32), query="INTERSECT")


def _sound(V, F):
    """The triangles that have an area, with the corners that share one place of a part joined, and their index in F. The
    middle of a turned part's cap is a ring of collapsed triangles: they would pass for corners between their neighbours."""
    place = np.concatenate([np.round(V * 1e6).astype(np.int64), np.zeros((len(V), 1), np.int64)], 1)
    place[F.ravel(), 3] = np.repeat(parts(F, len(V)), 3)
    _, first, same = np.unique(place, axis=0, return_index=True, return_inverse=True)
    joined = first[same.ravel()][F]
    good = np.flatnonzero((joined[:, 0] != joined[:, 1]) & (joined[:, 1] != joined[:, 2]) & (joined[:, 2] != joined[:, 0]) & (face_areas(V, F) > 1e-12))
    return joined[good], good


def hard_edges(V, F, step):
    """Edges where the surface turns. Returns (edge vertex pairs, face pairs, turn in radians, convex flag, normal).

    The turn is measured between the surfaces a step (metres) away on both sides, so a rounded or chamfered edge counts
    with its full angle and not with the small angle between two of its strips. Two more kinds count as full inner corners:
    an outer corner with another part right in front of it (within a step), and an edge where the surface simply ends."""
    F, index = _sound(V, F)
    n = face_normals(V, F)
    e = np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    owner = np.tile(np.arange(len(F)), 3)
    key = e[:, 0].astype(np.int64) * len(V) + e[:, 1]
    order = np.argsort(key, kind="stable")
    key, owner, e = key[order], owner[order], e[order]
    first = np.flatnonzero(np.concatenate([[True], key[1:] != key[:-1]]))
    count = np.diff(np.concatenate([first, [len(key)]]))
    end, end_face = e[first[count == 1]], owner[first[count == 1]]
    # two parts that end along the same edge go on into each other: no corner
    place = np.sort(np.unique(np.round(V[end.ravel()] * 1e5).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1, 2), axis=1)
    _, twin, times = np.unique(place, axis=0, return_inverse=True, return_counts=True)
    alone = times[twin.ravel()] == 1
    end, end_face = end[alone], end_face[alone]
    first = first[count == 2]
    e, fa, fb = e[first], owner[first], owner[first + 1]
    turn = np.arccos(np.clip((n[fa] * n[fb]).sum(1), -1, 1))
    pick = turn > np.radians(8.0)
    e, fa, fb = e[pick], fa[pick], fb[pick]
    ca, cb = V[F[fa]].mean(1), V[F[fb]].mean(1)
    mid = 0.5 * (V[e[:, 0]] + V[e[:, 1]])
    along = unit(V[e[:, 1]] - V[e[:, 0]])
    convex = ((cb - mid) * n[fa]).sum(1) < 0
    far, leans = [], np.zeros(len(e), bool)
    for f, c in ((fa, ca), (fb, cb)):
        side = np.cross(n[f], along)
        side *= np.sign(((c - mid) * side).sum(1))[:, None]
        out = np.flatnonzero(convex)
        start = (mid[out] + n[f[out]] * 2e-4).astype(np.float32)
        leans[out] |= _parallel(_probe, len(out), V, F, (start, -side[out].astype(np.float32), step), (len(out),), np.int32) >= 0
        start = (mid + side * step + n[f] * step * 0.6).astype(np.float32)
        hit = _parallel(_probe, len(start), V, F, (start, -n[f], step * 2.5), (len(start),), np.int32)
        far.append(np.where((hit >= 0)[:, None], n[np.maximum(hit, 0)], n[f]))
    turn = np.maximum(np.arccos(np.clip((far[0] * far[1]).sum(1), -1, 1)), np.arccos(np.clip((n[fa] * n[fb]).sum(1), -1, 1)))
    leans &= turn > np.radians(45.0)
    turn[leans], convex[leans] = np.pi, False
    return (np.concatenate([e, end]), index[np.concatenate([np.stack([fa, fb], 1), np.stack([end_face, end_face], 1)])],
            np.concatenate([turn, np.full(len(end), np.pi)]), np.concatenate([convex, np.zeros(len(end), bool)]),
            np.concatenate([unit(n[fa] + n[fb]), n[end_face]]).astype(np.float32))


def edge_points(V, edges, spacing):
    """Points every spacing metres along the edges, and the edge each one came from."""
    a, b = V[edges[:, 0]], V[edges[:, 1]]
    count = np.maximum(1, np.ceil(np.linalg.norm(b - a, axis=1) / spacing).astype(int)) + 1
    owner = np.repeat(np.arange(len(edges)), count)
    k = np.arange(len(owner)) - np.repeat(np.cumsum(count) - count, count)
    t = (k / (np.repeat(count, count) - 1))[:, None]
    return (a[owner] * (1 - t) + b[owner] * t).astype(np.float32), owner


def point_distance(points, P, reach, owner=None, asker=None):
    """Distance from every P to the nearest of points, at most reach. With part ids for both, only points of P's own part
    count."""
    if len(points) == 0:
        return np.full(len(P), reach, np.float32)
    if owner is not None:  # a fourth coordinate keeps the parts out of each other's reach
        points = np.concatenate([points, owner[:, None] * (4.0 * reach)], 1)
        P = np.concatenate([P, asker[:, None] * (4.0 * reach)], 1)
    return nearest(points, P, reach)[0]


def nearest(points, P, reach):
    """Distance from every P to the nearest of points, at most reach, and which one it is (0 if none is within reach)."""
    if len(points) == 0:
        return np.full(len(P), reach, np.float32), np.zeros(len(P), np.int64)
    d, k = cKDTree(points).query(P, distance_upper_bound=reach, workers=WORKERS)
    return np.minimum(d, reach).astype(np.float32), np.where(k < len(points), k, 0)


def spread(d, y, x, P, resolution, rounds):
    """Makes a distance per texel continuous: next to a texel at distance d, no texel is further away than d plus the way
    between the two, rounds texels far."""
    index = np.full((resolution, resolution), -1, np.int32)
    index[y, x] = np.arange(len(y))
    for _ in range(rounds):
        d = _spread(index, d.astype(np.float32), P)
    return d


@njit(cache=True, parallel=True)
def _spread(index, d, P):
    out = d.copy()
    h, w = index.shape
    for j in prange(h):
        for i in range(w):
            k = index[j, i]
            if k < 0:
                continue
            for a in range(max(j - 1, 0), min(j + 2, h)):
                for b in range(max(i - 1, 0), min(i + 2, w)):
                    m = index[a, b]
                    if m >= 0 and d[m] < out[k]:
                        way = np.sqrt((P[k, 0] - P[m, 0]) ** 2 + (P[k, 1] - P[m, 1]) ** 2 + (P[k, 2] - P[m, 2]) ** 2)
                        out[k] = min(out[k], d[m] + way)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Texture pages

@njit(cache=True)
def _raster(uv, res, margin):
    """Triangle and barycentric weights behind every texel. Texels just outside a chart are kept too (margin texels), with
    weights that run past the edge, so filtering across a seam reads the right values."""
    tri = np.full((res, res), -1, np.int32)
    miss = np.full((res, res), 1e9, np.float32)
    wa = np.zeros((res, res), np.float32)
    wb = np.zeros((res, res), np.float32)
    for t in range(len(uv)):
        x0, y0 = uv[t, 0, 0] * res - 0.5, uv[t, 0, 1] * res - 0.5
        x1, y1 = uv[t, 1, 0] * res - 0.5, uv[t, 1, 1] * res - 0.5
        x2, y2 = uv[t, 2, 0] * res - 0.5, uv[t, 2, 1] * res - 0.5
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        inv = 1.0 / area
        # height of the triangle over each side in texels: turns a weight into a distance
        h0 = abs(area) / max(np.hypot(x2 - x1, y2 - y1), 1e-6)
        h1 = abs(area) / max(np.hypot(x0 - x2, y0 - y2), 1e-6)
        h2 = abs(area) / max(np.hypot(x1 - x0, y1 - y0), 1e-6)
        lo_x, hi_x = int(np.floor(min(x0, x1, x2) - margin)), int(np.ceil(max(x0, x1, x2) + margin))
        lo_y, hi_y = int(np.floor(min(y0, y1, y2) - margin)), int(np.ceil(max(y0, y1, y2) + margin))
        for y in range(max(lo_y, 0), min(hi_y, res - 1) + 1):
            for x in range(max(lo_x, 0), min(hi_x, res - 1) + 1):
                a = ((x1 - x) * (y2 - y) - (x2 - x) * (y1 - y)) * inv
                b = ((x2 - x) * (y0 - y) - (x0 - x) * (y2 - y)) * inv
                c = 1.0 - a - b
                out = max(-a * h0, -b * h1, -c * h2, 0.0)
                if out <= margin and out < miss[y, x]:
                    miss[y, x] = out
                    tri[y, x] = t
                    wa[y, x] = a
                    wb[y, x] = b
    return tri, wa, wb


def overlap(uv, part, resolution):
    """Share of the charts' area that another part's chart covers too (0 in a good layout)."""
    tri, _, _ = _raster(uv.astype(np.float64), resolution, 0.0)
    e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    size = 0.5 * np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) * resolution ** 2
    c = np.clip((uv.mean(1) * resolution).astype(int), 0, resolution - 1)
    owner = tri[c[:, 1], c[:, 0]]
    big = (size > 12.0) & (owner >= 0)
    return float(size[big & (part[owner] != part)].sum() / max(size[big].sum(), 1e-9))


def crowding(uv, part, resolution, gap=2.0):
    """Share of the texels up to gap outside a chart that already belong to another part: padding that is too small."""
    inside, _, _ = _raster(uv.astype(np.float64), resolution, 0.0)
    around, _, _ = _raster(uv.astype(np.float64)[::-1], resolution, gap)
    around = np.where(around >= 0, len(uv) - 1 - around, -1)
    both = (inside >= 0) & (around >= 0)
    return float((part[inside[both]] != part[around[both]]).mean())


def raster(uv, resolution, margin=1.6):
    """Returns (rows, columns, triangle, weights) of the texels that belong to the mesh."""
    tri, wa, wb = _raster(uv.astype(np.float64), resolution, margin)
    y, x = np.nonzero(tri >= 0)
    a, b = wa[y, x], wb[y, x]
    return y, x, tri[y, x], np.stack([a, b, 1.0 - a - b], 1).astype(np.float32)


def surface(V, F, N, tri, w):
    """Position and smooth normal at the texels of raster(), and how far (in metres) a texel lies outside its chart:
    those take the nearest point on the chart, so nothing is measured off the surface."""
    wc = np.clip(w, 0.0, 1.0)
    wc /= wc.sum(1, keepdims=True)
    corner = V[F[tri]]
    P = np.einsum("nk,nkd->nd", wc, corner, optimize=True)
    outside = np.linalg.norm(np.einsum("nk,nkd->nd", w - wc, corner, optimize=True), axis=1)
    return P.astype(np.float32), unit(np.einsum("nk,nkd->nd", wc, N[tri], optimize=True)).astype(np.float32), outside.astype(np.float32)


def fill_page(values, y, x, resolution, background=0.0):
    """A square page with values at (y, x); every other texel copies the nearest one, so mip levels stay clean."""
    import cv2
    page = np.full((resolution, resolution) + values.shape[1:], background, values.dtype)
    page[y, x] = values
    empty = np.ones((resolution, resolution), np.uint8)
    empty[y, x] = 0
    if len(y) == 0:
        return page
    _, label = cv2.distanceTransformWithLabels(empty, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
    of_label = np.zeros(label.max() + 1, np.int64)
    of_label[label[y, x]] = np.arange(len(y))
    return values[of_label[label]]


@njit(cache=True, parallel=True)
def smooth_page(page, mask, radius):
    """Box blur that only mixes texels of the mesh (mask), radius in texels."""
    h, w = page.shape
    out = page.copy()
    for y in prange(h):
        for x in range(w):
            if not mask[y, x]:
                continue
            total, count = 0.0, 0
            for j in range(max(0, y - radius), min(h, y + radius + 1)):
                for i in range(max(0, x - radius), min(w, x + radius + 1)):
                    if mask[j, i]:
                        total += page[j, i]
                        count += 1
            out[y, x] = total / count
    return out
