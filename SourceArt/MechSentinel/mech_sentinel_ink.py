# Mech Sentinel source art - the comic look (SourceArt/EnemyInk) on the sentinel's meshes: light normals, UVs, zones, the
# outline shell and the head's textures. Called by build_mech_sentinel.py after the meshes are modelled.

import math
import os
import sys

import bpy
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_INK = os.path.join(os.path.dirname(_HERE), "EnemyInk")
for _path in (_HERE, _INK):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import enemy_ink_blender as X  # noqa: E402
import enemy_ink_build as E  # noqa: E402
import enemy_ink_geo as G  # noqa: E402
import mech_sentinel_common as C  # noqa: E402
from enemy_ink_look import ZONE_INDEX  # noqa: E402

SCALE = 0.85  # size of the brush strokes, line reach and wear, in metres (the Burrower uses 3.0)
OUTLINE_MATERIAL = "MI_MechSentinel_Outline"
OUTLINE_PUSH = 0.0045  # metres the outline shell lies outside the body (ShellBuilt in enemy_ink_look.py)
HEAD_TEXTURES = "T_MechSentinel_Head"
BAND = 5  # every fifth sleeve of a tentacle is amber, counted from the third


def outline_material():
    mat = bpy.data.materials.get(OUTLINE_MATERIAL)
    if mat is None:
        mat = bpy.data.materials.new(OUTLINE_MATERIAL)
        mat.use_nodes = True
        mat.use_backface_culling = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.004, 0.004, 0.008, 1.0)
        bsdf.inputs["Roughness"].default_value = 1.0
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _slots(surface, with_eyes=True):
    return ((surface.zone == ZONE_INDEX["glow"]) & with_eyes).astype(np.int32)


def dress_head(head, folder, bake=True):
    """Finishes the near head: slots [Body, Eyes, Outline], textures in folder. Returns (its surface, report)."""
    surface = X.read(head)
    dressed = E.dress(surface, SCALE, folder, HEAD_TEXTURES, ink_size=4096, paint_size=2048, bake=bake)
    outline = X.shell(surface, OUTLINE_PUSH, share=0.25, smallest=0.05)
    X.apply(head, surface, dressed.uv0, dressed.uv1, dressed.normals, _slots(surface),
            [C.get_body_material(), C.get_eyes_material(), outline_material()], outline)
    print("  outline shell: %d triangles" % len(outline[1]))
    return surface, dressed.report


def _sleeve_zones(center, root, along, length, sleeves):
    """Violet sleeves with amber bands, by how far along the tentacle a triangle is."""
    k = np.floor((center - root) @ along / length * sleeves)
    return np.where((k % BAND == 2) & (k < sleeves - 1), ZONE_INDEX["accent"], ZONE_INDEX["armor2"]).astype(np.int32)


def dress_tentacle(tentacle):
    """The straight reference tentacle: sleeves along +X, then the claw."""
    X.stamp(tentacle, "armor2", glow_slot=1)
    surface = X.read(tentacle)
    center = surface.V[surface.F].mean(1)
    length = C.TENTACLE_SEGMENTS * C.TENTACLE_SEGMENT_LENGTH
    zone = _sleeve_zones(center, np.zeros(3), np.array([1.0, 0.0, 0.0]), length, C.TENTACLE_SEGMENTS)
    zone[center[:, 0] > length] = ZONE_INDEX["bone"]
    zone[surface.zone == ZONE_INDEX["glow"]] = ZONE_INDEX["glow"]
    surface = surface._replace(zone=zone)
    X.apply(tentacle, surface, X.uv(tentacle), E.plain_uv1(zone, G.parts(surface.F, len(surface.V))), surface.N, _slots(surface),
            [C.get_body_material(), C.get_eyes_material()])


def dress_tip(tip):
    """The claw at the end of every ribbon, with its own outline: slots [Body, Outline]. Its U starts at 2, which is how the
    ribbon material knows a claw from a sleeve when the Niagara system draws both with it (InkTentacle)."""
    X.stamp(tip, "bone")
    surface = X.read(tip)
    outline = X.shell(surface, 0.0025, share=1.0)
    X.apply(tip, surface, X.uv(tip) + np.array([2.0, 0.0], np.float32), E.plain_uv1(surface.zone, G.parts(surface.F, len(surface.V))), surface.N,
            np.zeros(len(surface.F), np.int32), [C.get_body_material(), outline_material()], outline)


def dress_far(far, head, sockets):
    """The far version takes the zones of the detailed head's nearest parts; it is drawn without textures or outline.
    head: the detailed head's surface. sockets: [(location, direction)] of the tentacle roots."""
    X.stamp(far, "dark", glow_slot=1)
    surface = X.read(far)
    glow = surface.zone == ZONE_INDEX["glow"]
    center = surface.V[surface.F].mean(1)
    zone = E.nearest_zones(center, head)
    part = G.parts(surface.F, len(surface.V))
    # a tentacle is a part that reaches far behind the head: colour it by the distance to its root
    reach = np.full(part.max() + 1, np.inf)
    np.minimum.at(reach, part, center[:, 0])
    roots = np.array([np.array(loc, float) for loc, _ in sockets])
    for p in np.flatnonzero(reach < -1.6):
        mine = part == p
        c = center[mine]
        root = roots[np.argmin(np.linalg.norm(roots[:, None] - c[None], axis=2).min(1))]
        k = np.floor(np.linalg.norm(c - root, axis=1) / 0.30)
        zone[mine] = np.where(k % 4 == 1, ZONE_INDEX["accent"], ZONE_INDEX["armor2"])
    zone[glow] = ZONE_INDEX["glow"]
    surface = surface._replace(zone=zone)
    flat = np.repeat(G.face_normals(surface.V, surface.F)[:, None], 3, 1)
    X.apply(far, surface, X.uv(far), E.plain_uv1(zone, part), np.where(glow[:, None, None], surface.N, flat), _slots(surface),
            [C.get_body_material(), C.get_eyes_material()])


def light_moves(head):
    """Mean angle between a triangle and the normals it is lit with, for the build log."""
    s = X.read(head)
    n = G.face_normals(s.V, s.F)
    return math.degrees(float(np.arccos(np.clip((s.N * n[:, None]).sum(-1), -1, 1)).mean()))
