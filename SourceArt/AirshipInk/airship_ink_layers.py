# Airship ink look - what the paint needs to know about the surface behind every texel: position, normals, how open it is,
# how much sky it sees, how close the next sharp edge is. Run airship_ink_mesh.py first.
#
#   python airship_ink_layers.py [hull detail moving props] [--work FOLDER]
import os
import sys
import time

import numpy as np

import airship_ink_mesh as M
import enemy_ink_bake as B
import enemy_ink_geo as G

SIZE = {"hull": 4096, "detail": 2048, "moving": 2048, "props": 2048}   # texels per page: about 4 cm on the ship at 4096 / 2048
EDGE_REACH = 0.10   # metres: how far worn paint reaches in from an edge, less on small parts


def occluders(work):
    """Everything that can stand in the way of light, without the thousands of rivets."""
    V, F, base = [], [], 0
    for n in M.PAGES:
        g = M.load_page(work, n)
        V.append(g["V"])
        F.append((g["F"][M.placed(g["uv"])] if n in ("detail", "moving") else g["F"]) + base)
        base += len(g["V"])
    return np.concatenate(V), np.concatenate(F)


def worn_edges(V, F, part, P, tri):
    """1 on a sharp outer edge of the same part, falling to 0 at EDGE_REACH from it."""
    keep = np.unique(F)
    order = np.full(len(V), -1, np.int32)
    order[keep] = np.arange(len(keep))
    V, F = V[keep], order[F]
    edges, faces, turn, convex, _ = G.hard_edges(V, F, 0.03)
    span = np.minimum(EDGE_REACH, 0.22 * B._part_width(V, F, part))[part[tri]].astype(np.float32)
    worn = np.zeros(len(P), np.float32)
    for low, high, share in ((28.0, 45.0, 0.62), (45.0, 181.0, 1.0)):
        pick = convex & (turn > np.radians(low)) & (turn <= np.radians(high))
        points, of = G.edge_points(V, edges[pick], 0.02)
        near = G.point_distance(points, P, EDGE_REACH * share, part[faces[pick, 0]][of], part[tri])
        worn = np.maximum(worn, 1.0 - near / np.maximum(span * share, 1e-4))
    return np.clip(worn, 0, 1).astype(np.float32)


def layers(work, name, log=print):
    start, size = time.time(), SIZE[name]
    g = M.load_page(work, name)
    index = np.flatnonzero(M.placed(g["uv"]) & ~g["copy"])
    V, F, N, uv, part = g["V"], g["F"][index], g["N"][index], g["uv"][index], g["part"][index]
    y, x, tri, w = G.raster(uv, size)
    P, n, _ = G.surface(V, F, N, tri, w)
    fn = G.face_normals(V, F)[tri]
    wrong = (n * fn).sum(1) < 0.3    # the ship's hull has a few normals that point inwards
    n[wrong] = fn[wrong]
    SV, SF = occluders(work)
    ao = G.occlusion(SV, SF, P, fn, 0.55, 32, 2e-3)
    wide = G.occlusion(SV, SF, P, fn, 3.0, 24, 4e-3)
    sky = B._sky(SV, SF, P, fn, 6.0, lift=1e-3)
    worn = worn_edges(V, F, part, P, tri)
    mask = np.zeros((size, size), bool)
    mask[y, x] = True

    def soft(v, r):
        page = np.zeros((size, size), np.float32)
        page[y, x] = v
        return G.smooth_page(page, mask, r)[y, x]
    np.savez(os.path.join(work, "layers_%s.npz" % name), y=y.astype(np.int16), x=x.astype(np.int16), tri=index[tri].astype(np.int32), w=w, P=P, n=n, fn=fn,
             ao=soft(ao, 1), wide=soft(wide, 1), sky=soft(sky, 2), worn=worn)
    log("%-7s layers for %d texels, %.0f s" % (name, len(y), time.time() - start))


def main():
    p = M.arguments("measures the surface behind every texel")
    p.add_argument("pages", nargs="*", default=M.PAGES)
    a = p.parse_args()
    for n in a.pages:
        layers(a.work, n, lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main())
