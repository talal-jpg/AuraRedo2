# Enemy ink look - gives one mesh its look: light blocks, UVs, textures and the values its materials read from the mesh.
#
#   surface = Surface(V, F, N, zone)          triangles in metres, corner normals, ZONES index per triangle
#   dressed = dress(surface, scale, folder, "T_MechSentinel_Head", ink_size=4096, paint_size=2048)
#
# Afterwards the mesh needs: dressed.uv0 (textures), dressed.uv1 (U = zone, V = random per part), dressed.normals (the
# light blocks' normals) and nothing else. enemy_ink_blender.py puts them on a Blender mesh.

import hashlib
import os
import tempfile
import time
from collections import namedtuple

import numpy as np

import enemy_ink_bake as B
import enemy_ink_geo as G
import enemy_ink_light as L
import enemy_ink_uv as U
from enemy_ink_look import ZONE_INDEX, ZONES

Surface = namedtuple("Surface", "V F N zone")
Dressed = namedtuple("Dressed", "uv0 uv1 normals part blocks report pages")

# Texture resolution of a zone compared to the big plates. Lenses are drawn without textures.
DETAIL = {"steel": 0.9, "rubber": 0.7, "dark": 0.65, "bolt": 0.6, "glow": 0.0, "muscle": 0.8}


def part_values(part, seed=11):
    """A random 0..1 value per part, for each triangle."""
    return np.random.default_rng(seed).random(int(part.max()) + 1)[part].astype(np.float32)


def plain_uv1(zone, part):
    """UV1 of a mesh: U = zone, V = random per part."""
    uv = np.stack([zone.astype(np.float32), part_values(part)], 1)
    return np.repeat(uv[:, None], 3, 1)


def _cached(name, modules, inputs, make):
    """make()'s dict of arrays, kept in the temporary folder: light blocks and UVs take minutes and only change when the
    model, the settings or their code does."""
    key = hashlib.sha256()
    for m in modules:
        with open(m.__file__, "rb") as f:
            key.update(f.read())
    for v in inputs:
        key.update(np.ascontiguousarray(v).tobytes())
    path = os.path.join(tempfile.gettempdir(), "enemy_ink", "%s_%s.npz" % (name, key.hexdigest()[:20]))
    if os.path.exists(path):
        with np.load(path) as f:
            return {k: f[k] for k in f.files}
    out = make()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    np.savez(path, **out)
    return out


def dress(surface, scale, folder, prefix, ink_size=4096, paint_size=2048, snow_scale=1.0, padding=4, detail=None, bake=True, log=print):
    """padding: free texels around every chart. Less makes the texture finer, more keeps the charts apart from far away.
    detail: changes to DETAIL for this creature."""
    V, F, N, zone = surface
    t0 = time.time()
    part = G.parts(F, len(V))
    log("%s: %d triangles in %d parts" % (prefix, len(F), part.max() + 1))
    blocks = _cached(prefix + "_blocks", (L,), (V, F, np.array(scale)), lambda: L.build_blocks(V, F, part, scale))
    log("  %d light blocks for %d parts (%.0f s)" % (len(blocks["thickness"]), part.max() + 1, time.time() - t0))
    normals = B.mesh_light_normals(V, F, zone, part, blocks, N, scale)

    seen = _cached(prefix + "_seen", (), (V, F), lambda: dict(seen=G.seen_faces(V, F)))["seen"]
    detail = np.array([dict(DETAIL, **(detail or {})).get(name, 1.0) for name in ZONES])[zone]

    def share(faces, area):
        visible = float(area[seen[faces]].sum() / max(area.sum(), 1e-12))
        if visible < 0.02:
            return 0.0
        return float((detail[faces] * area).sum() / area.sum()) * float(np.clip(np.sqrt(1.5 * visible), 0.35, 1.0))

    def layout():
        uv, report = U.unwrap(V, F, share, ink_size, padding)
        double = G.overlap(uv, part, ink_size)
        if double > 0.002:
            raise RuntimeError("%s: %.1f %% of the UV charts overlap" % (prefix, 100.0 * double))
        return dict(uv=uv, **{k: np.array(v) for k, v in report.items()})

    report = _cached(prefix + "_uv", (U,), (V, F, seen, detail, np.array((ink_size, padding))), layout)
    uv = report.pop("uv")
    report = {k: v.tolist() for k, v in report.items()}
    report.update(triangles=int(len(F)), parts=int(part.max()) + 1, blocks=int(len(blocks["thickness"])), cm_per_texel=round(100.0 / report["texels_per_metre"], 3))
    log("  UVs: %d charts, %.2f cm per texel at %d (%.0f s)" % (report["charts"], report["cm_per_texel"], ink_size, time.time() - t0))
    pages = None
    if bake:
        pages = B.bake(V, F, N, zone, part, uv, blocks, normals, report["neutral"], scale, 1.0 / report["texels_per_metre"], ink_size, paint_size,
                       snow_scale, log)
        report["files"] = {k: os.path.basename(v) for k, v in B.save_pages(pages, folder, prefix, log).items()}
    log("%s: done in %.0f s" % (prefix, time.time() - t0))
    return Dressed(uv, plain_uv1(zone, part), normals, part, blocks, report, pages)


def nearest_zones(P, surface, ignore=("bolt", "glow", "steel", "brass")):
    """Zone of the closest triangle of a detailed surface, for a simplified version of the same creature."""
    from scipy.spatial import cKDTree
    keep = ~np.isin(surface.zone, [ZONE_INDEX[n] for n in ignore])
    centers = surface.V[surface.F[keep]].mean(1)
    # several neighbours vote, so a single seam or strap doesn't colour a whole facet
    _, near = cKDTree(centers).query(P, k=64)
    votes = surface.zone[keep][near]
    area = G.face_areas(surface.V, surface.F[keep])[near]
    count = np.stack([(area * (votes == z)).sum(1) for z in range(len(ZONES))], 1)
    return count.argmax(1).astype(np.int32)
