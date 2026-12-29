# Enemy ink look - the simple shapes the light falls on (numpy, numba, vhacdx; no Blender, no Unreal).
#
# Same method as the mech: every part is split into convex pieces, every piece is reduced to a low-poly block with a few
# flat sides, and the stylised light is computed from the normals of those blocks instead of the detailed surface. The
# light then falls in large clean planes, however much detail the model has.
#
# A block is stored as the planes of its convex hull (outward normal, distance) plus the main side each hull face belongs
# to, which is all the light needs: a point of the detailed surface takes the normal of the side it lies on, softened over
# `blend` metres where two sides meet. Faces where the split cut through the part are kept, but never used for the light.
#
#   blocks = build_blocks(V, F, part, scale)            # V metres, F triangles, part id per triangle, scale = pattern size
#   n = block_normals(blocks, P, N, part_of_P, blend)   # lighting normal per point
#   save_blocks_obj / block_meshes                      # the same blocks as real low-poly geometry, to look at or re-bake

import multiprocessing as mp
import os

import numpy as np
from numba import njit, prange

# Part size (diagonal / scale) -> (most pieces, sides per piece, voxels for the split).
SIZE_RULES = ((0.06, 1, 6, 0), (0.22, 2, 8, 40000), (0.65, 6, 10, 120000), (1e9, 20, 12, 700000))
HULL_POINTS = 40  # corners of a piece before its faces are gathered into sides
SPLIT_ERROR_PERCENT = 5.0  # a piece is split again while it leaves more empty volume than this
MERGE_ANGLE = np.radians(16.0)  # sides closer than this become one
THIN = 0.012  # up to this thickness (/ scale) the real normal picks the side of a block


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _cluster_normals(n, weight, sides):
    """Up to `sides` main directions of the normals n, weighted by area (k-means on the sphere, fixed start)."""
    centers = [_unit((n * weight[:, None]).sum(0) + 1e-9)]
    centers[0] = n[np.argmax((n @ centers[0]) * np.sqrt(weight))]
    for _ in range(sides - 1):
        near = np.max(np.stack([n @ c for c in centers]), 0)
        score = (1.0 - near) * weight
        if np.sqrt((score > 0).sum()) == 0 or near.min() > np.cos(MERGE_ANGLE):
            break
        # take the direction of the largest uncovered area, not a stray triangle
        k = np.argmax(score * (near < np.cos(MERGE_ANGLE)))
        group = n @ n[k] > np.cos(np.radians(25.0))
        centers.append(_unit((n[group] * score[group, None]).sum(0)) if score[group].sum() > 0 else n[k])
    c = np.array(centers)
    for _ in range(12):
        owner = np.argmax(n @ c.T, 1)
        total = np.stack([np.bincount(owner, n[:, k] * weight, len(c)) for k in range(3)], 1)
        keep = np.linalg.norm(total, axis=1) > 1e-12
        c = _unit(total[keep])
    # merge sides that ended up almost parallel, the bigger one wins
    area = np.bincount(np.argmax(n @ c.T, 1), weight, len(c))
    out = []
    for k in np.argsort(-area):
        if all(c[k] @ o < np.cos(MERGE_ANGLE) for o in out):
            out.append(c[k])
    return np.array(out)


def _hull(points):
    """Planes (n, 3), (n,) and face areas of the convex hull; flat parts are given a little thickness first."""
    from scipy.spatial import ConvexHull, QhullError
    try:
        h = ConvexHull(points)
    except (QhullError, ValueError):
        ext = points.max(0) - points.min(0)
        jitter = np.random.default_rng(0).normal(size=points.shape) * max(ext.max() * 1e-3, 1e-6)
        h = ConvexHull(np.concatenate([points + jitter, points - jitter]))
    tri = h.points[h.simplices]
    return h.equations[:, :3], -h.equations[:, 3], 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)


def _split(points, faces, pieces, voxels):
    """Convex pieces of one part (V-HACD), each as the points of its hull."""
    import vhacdx
    hulls = vhacdx.compute_vhacd(points, faces.astype(np.uint32), maxConvexHulls=pieces, resolution=voxels,
                                 minimumVolumePercentErrorAllowed=SPLIT_ERROR_PERCENT, maxRecursionDepth=8, shrinkWrap=True,
                                 fillMode="flood", maxNumVerticesPerCH=HULL_POINTS, asyncACD=False, minEdgeLength=2, findBestPlane=False)
    return [np.asarray(v) for v, _ in hulls]


def _part_blocks(job):
    points, faces, scale = job
    size = np.linalg.norm(points.max(0) - points.min(0))
    _, pieces, sides, voxels = next(r for r in SIZE_RULES if size / scale < r[0])
    a, b, c = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
    normal = np.cross(b - a, c - a)
    area = 0.5 * np.linalg.norm(normal, axis=1)
    normal, center = _unit(normal), (a + b + c) / 3.0
    clouds = [points]
    if pieces > 1:
        try:
            clouds = _split(points, faces, pieces, voxels) or [points]
        except Exception:  # a flat or broken sliver: one block is fine
            pass
    hulls = [_hull(v) for v in clouds]
    owner = np.argmin(np.stack([(center @ n.T - d).max(1) for n, d, _ in hulls], 1), 1) if len(hulls) > 1 else np.zeros(len(faces), int)
    out = []
    for k, (n, d, hull_area) in enumerate(hulls):
        pick = owner == k
        ext = np.sort(clouds[k].max(0) - clouds[k].min(0))
        # a hull face counts as a side of the part if real surface lies along it, facing the same way
        real = np.zeros(len(n))
        if pick.any():
            fit = center[pick] @ n.T - d + 0.05 * size * (normal[pick] @ n.T - 1.0)
            best = np.argmax(fit, 1)
            faces_it = (normal[pick] * n[best]).sum(1) > 0.5
            np.add.at(real, best[faces_it], area[pick][faces_it])
        group = n @ n.T > np.cos(np.radians(12.0))
        used = group @ real > 0.08 * (group @ hull_area)
        if not used.any():
            used[:] = True
        side = _cluster_normals(n[used], np.maximum(hull_area[used], 1e-12), sides)
        light = side[np.argmax(n @ side.T, 1)]
        out.append((np.concatenate([n, d[:, None], light, used[:, None]], 1), 0.5 * ext[0]))
    return out


def build_blocks(V, F, part, scale):
    """dict of flat arrays: plane (p, 8: normal, distance, side normal, used), piece_start, thickness per piece and
    part_start per part."""
    order = np.argsort(part, kind="stable")
    ids, first = np.unique(part[order], return_index=True)
    jobs = []
    for i, a in enumerate(first):
        faces = F[order[a:first[i + 1] if i + 1 < len(first) else None]]
        used, f = np.unique(faces, return_inverse=True)
        jobs.append((V[used].astype(np.float64), f.reshape(-1, 3), scale))
    big_first = sorted(range(len(jobs)), key=lambda i: -np.ptp(jobs[i][0], 0).max())
    result = [None] * len(jobs)
    with mp.get_context("fork").Pool(os.cpu_count() or 1) as pool:
        for i, r in zip(big_first, pool.imap(_part_blocks, [jobs[i] for i in big_first], chunksize=2)):
            result[i] = r
    plane, piece_start, thickness, part_start = [], [0], [], np.zeros(int(ids.max()) + 2, np.int64)
    for i, pid in enumerate(ids):
        for planes, thick in result[i]:
            plane.append(planes)
            piece_start.append(piece_start[-1] + len(planes))
            thickness.append(thick)
        part_start[pid + 1:] = len(thickness)
    return dict(plane=np.concatenate(plane).astype(np.float32), piece_start=np.array(piece_start, np.int64),
                thickness=np.array(thickness, np.float32), part_start=part_start)


@njit(cache=True)
def _reach(plane, first, last, P):
    """How far P sticks out of a piece (negative inside)."""
    m = -1e9
    for k in range(first, last):
        m = max(m, plane[k, 0] * P[0] + plane[k, 1] * P[1] + plane[k, 2] * P[2] - plane[k, 3])
    return m


@njit(cache=True, parallel=True)
def _block_normals(plane, piece_start, bias, part_start, P, N, part, blend):
    out = np.empty_like(N)
    for i in prange(len(P)):
        a, b = part_start[part[i]], part_start[part[i] + 1]
        least = 1e9  # the piece the point belongs to is the one it sticks out of least
        for h in range(a, b):
            least = min(least, _reach(plane, piece_start[h], piece_start[h + 1], P[i]))
        x = y = z = 0.0
        for h in range(a, b):
            away = _reach(plane, piece_start[h], piece_start[h + 1], P[i]) - least if b - a > 1 else 0.0
            if away > 5.0 * blend:
                continue
            share = np.exp(-away / blend)
            m, km = -1e9, -1
            for k in range(piece_start[h], piece_start[h + 1]):
                if plane[k, 7] > 0.5:
                    s = plane[k, 0] * P[i, 0] + plane[k, 1] * P[i, 1] + plane[k, 2] * P[i, 2] - plane[k, 3]
                    s += bias[h] * (plane[k, 0] * N[i, 0] + plane[k, 1] * N[i, 1] + plane[k, 2] * N[i, 2])
                    if s > m:
                        m, km = s, k
            if km < 0:
                continue
            # soften the border to the neighbouring side over the blend width, whatever the angle between the two
            for k in range(piece_start[h], piece_start[h + 1]):
                if plane[k, 7] > 0.5:
                    s = plane[k, 0] * P[i, 0] + plane[k, 1] * P[i, 1] + plane[k, 2] * P[i, 2] - plane[k, 3]
                    s += bias[h] * (plane[k, 0] * N[i, 0] + plane[k, 1] * N[i, 1] + plane[k, 2] * N[i, 2])
                    turn = np.sqrt((plane[km, 0] - plane[k, 0]) ** 2 + (plane[km, 1] - plane[k, 1]) ** 2 + (plane[km, 2] - plane[k, 2]) ** 2)
                    gap = (m - s) / max(turn, 0.02)
                    if gap < 5.0 * blend:
                        w = share * np.exp(-gap / blend)
                        x += w * plane[k, 4]
                        y += w * plane[k, 5]
                        z += w * plane[k, 6]
        q = np.sqrt(x * x + y * y + z * z)
        if q > 1e-6:
            out[i, 0], out[i, 1], out[i, 2] = x / q, y / q, z / q
        else:
            out[i] = N[i]
    return out


def block_normals(blocks, P, N, part, blend, scale):
    """Lighting normal at the points P (real normals N, part ids). Inside holes and hollows, where the block has no side
    that faces the same way, the real normal is kept."""
    # on a thin plate the real normal decides between its two faces; on a big block only the position counts
    bias = np.minimum(blocks["thickness"], THIN * scale)
    n = _block_normals(blocks["plane"], blocks["piece_start"], bias, blocks["part_start"], P.astype(np.float32),
                       N.astype(np.float32), part.astype(np.int64), np.float32(blend))
    keep = np.clip(((n * N).sum(-1, keepdims=True) - 0.10) / 0.35, 0.0, 1.0)
    return _unit(n * keep + N * (1.0 - keep)).astype(np.float32)


def block_meshes(blocks, V, F, part):
    """The blocks as real geometry: list of (vertices, faces) polyhedra, one per convex piece."""
    from scipy.spatial import ConvexHull, HalfspaceIntersection, QhullError
    out = []
    lo, hi = V.min(0) - 1.0, V.max(0) + 1.0
    box = np.array([[1, 0, 0, -hi[0]], [-1, 0, 0, lo[0]], [0, 1, 0, -hi[1]], [0, -1, 0, lo[1]], [0, 0, 1, -hi[2]], [0, 0, -1, lo[2]]])
    for h in range(len(blocks["thickness"])):
        p = blocks["plane"][blocks["piece_start"][h]:blocks["piece_start"][h + 1]].astype(np.float64)
        half = np.concatenate([np.concatenate([p[:, :3], -p[:, 3:]], 1), box])
        inner = _inner_point(half)
        if inner is None:
            continue
        try:
            pts = HalfspaceIntersection(half, inner).intersections
            hull = ConvexHull(pts)
        except (QhullError, ValueError):
            continue
        out.append((pts, hull.simplices))
    return out


def _inner_point(half):
    """A point well inside all half spaces a.x + b <= 0 (the centre of the largest ball), or None."""
    from scipy.optimize import linprog
    norm = np.linalg.norm(half[:, :3], axis=1)
    r = linprog([0, 0, 0, -1], A_ub=np.concatenate([half[:, :3], norm[:, None]], 1), b_ub=-half[:, 3],
                bounds=[(None, None)] * 3 + [(0, None)], method="highs")
    return r.x[:3] if r.success and r.x[3] > 1e-5 else None
