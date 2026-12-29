# The Burrower's comic look (../EnemyInk): UVs, light normals, zones, outline shell and textures for the rigged model.
#
#   <python with bpy> build_burrower_ink.py --blend Burrower_rigged.blend --out SourceArt/Burrower [--no-bake]
#   (Burrower_rigged.blend is the rig v2 source from the project files, Burrower/rig_v2; packages: ../EnemyInk/README.md)
#
# Writes <out>/Burrower_Ink_UE.fbx and <out>/Textures/T_Burrower_{Ink,Paint,Light}.png. Geometry, skeleton, bone names and
# skin weights are those of Burrower_UE.fbx. What changes: the 45 meshes are one mesh with two material slots, Body and
# Outline, it has two UV sets, and its normals are those of the simple shapes the light is computed from.

import argparse
import math
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "EnemyInk"))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix  # noqa: E402

import enemy_ink_blender as X  # noqa: E402
import enemy_ink_build as E  # noqa: E402
import enemy_ink_geo as G  # noqa: E402
from enemy_ink_look import ZONE_INDEX  # noqa: E402

SCALE = 3.0
MESH_NAME = "Burrower"
BODY_MATERIAL, OUTLINE_MATERIAL = "MI_Burrower_Body", "MI_Burrower_Outline"
TEXTURES = "T_Burrower"
OUTLINE_PUSH = 0.016  # metres (ShellBuilt in enemy_ink_look.py)
DETAIL = {"muscle": 0.6, "rubber": 0.6, "dark": 0.5, "bolt": 0.45}  # 20 metres on one page: the plates come first

# The look of each of the 45 segments (Burrower_rig_info.json has their names).
SEGMENT_ZONES = {
    "1.1.1": "steel", "1.1.2": "accent", "1.2.1": "armor", "1.2.2": "armor", "1.2.3": "armor", "1.3.1": "bone", "1.3.2": "steel",
    "1.4.1": "muscle", "1.4.2": "muscle", "2.1.1": "armor", "2.1.2": "steel", "2.2.1": "armor", "2.2.2": "armor", "2.3.1": "steel",
    "2.3.2": "steel", "2.4.1": "muscle", "2.4.2": "muscle", "3.1.1": "armor2", "3.1.2": "armor2", "3.1.3": "steel", "3.2.1": "dark",
    "3.2.2": "steel", "3.3.1": "rubber", "3.3.2": "rubber", "3.4.1": "armor", "3.4.2": "steel", "4.1.1": "muscle", "4.1.2": "muscle",
    "4.2.1": "muscle", "4.2.2": "muscle", "4.3.1": "bone", "4.3.2": "rubber", "5.1.1": "quilt", "5.1.2": "quilt", "5.2.1": "muscle",
    "5.2.2": "dark", "6.1.1": "muscle", "6.1.2": "armor", "6.2.1": "armor2", "6.2.2": "armor2", "6.2.3": "steel", "7.1.1": "bone",
    "7.1.2": "bone", "7.2.1": "armor2", "7.2.2": "armor2"}
PLATE_LIKE = {"armor", "accent", "armor2", "steel", "quilt", "dark"}  # their smallest pieces are bolts and rivets
PANELLED = {"1.2.1", "1.2.2", "2.1.1", "2.2.2", "6.2.1", "6.2.2"}  # plates with separate panels: some get another colour
BOLT_SIZE = 0.17  # metres


def segment_zones(obj):
    """Zone per polygon: the segment's own, with bolts and some panels in another colour."""
    me = obj.data
    segment = obj["segment_id"]
    zone = SEGMENT_ZONES[segment]
    me.calc_loop_triangles()
    F = X._get(me.loop_triangles, "vertices", len(me.loop_triangles) * 3, np.int32).reshape(-1, 3)
    poly = X._get(me.loop_triangles, "polygon_index", len(me.loop_triangles), np.int32)
    V = X._get(me.vertices, "co", len(me.vertices) * 3, np.float32).reshape(-1, 3)
    part = G.parts(F, len(V))
    lo = np.full((part.max() + 1, 3), np.inf)
    hi = -lo
    for k in range(3):
        np.minimum.at(lo, part, V[F[:, k]])
        np.maximum.at(hi, part, V[F[:, k]])
    size = np.linalg.norm(hi - lo, axis=1)
    of_part = np.full(len(size), ZONE_INDEX[zone])
    if zone in PLATE_LIKE:
        of_part[size < BOLT_SIZE] = ZONE_INDEX["steel" if segment == "1.1.1" else "bolt"]
    if segment == "1.1.1":  # the rotor's hub and disc are dark, its teeth steel
        of_part[size > 1.2] = ZONE_INDEX["dark"]
    if segment in PANELLED:
        # the same panels as in the approved picture: numbered by their first vertex, drawn with a fixed seed
        first = np.full(len(size), len(V))
        np.minimum.at(first, part, F.min(1))
        order = np.argsort(np.argsort(first))
        r = np.random.default_rng(int(segment.replace(".", ""))).random(len(size))[order]
        other = "armor" if zone == "armor2" else "armor2"
        of_part[(r < 0.22) & (size > 0.3) & (size < 1.3)] = ZONE_INDEX["accent"]
        of_part[(r > 0.62) & (size >= BOLT_SIZE) & (size < 2.0)] = ZONE_INDEX[other]
    out = np.empty(len(me.polygons), np.int32)
    out[poly] = of_part[part]
    return out


def read_all(meshes):
    """One surface for all segments, plus the skin weights: (surface, [(bone name, vertex ids, weights)])."""
    V, F, N, Z, start = [], [], [], [], 0
    weights = {}
    for obj in meshes:
        X.set_zones(obj, segment_zones(obj))
        s = X.read(obj)
        names = [g.name for g in obj.vertex_groups]
        for v in obj.data.vertices:
            for g in v.groups:
                if g.weight > 0.0:
                    ids, w = weights.setdefault(names[g.group], ([], []))
                    ids.append(v.index + start)
                    w.append(g.weight)
        V.append(s.V)
        F.append(s.F + start)
        N.append(s.N)
        Z.append(s.zone)
        start += len(s.V)
    return E.Surface(np.concatenate(V), np.concatenate(F), np.concatenate(N), np.concatenate(Z)), {
        name: (np.array(ids, np.int32), np.array(w, np.float32)) for name, (ids, w) in weights.items()}


def extend_weights(weights, V, shell_V):
    """The shell moves with the body: every shell vertex takes the weights of the nearest body vertex."""
    from scipy.spatial import cKDTree
    _, near = cKDTree(V).query(shell_V, workers=-1)
    out = {}
    for name, (ids, w) in weights.items():
        dense = np.zeros(len(V), np.float32)
        dense[ids] = w
        extra = dense[near]
        more = np.flatnonzero(extra > 0)
        out[name] = (np.concatenate([ids, more + len(V)]), np.concatenate([w, extra[more]]))
    return out


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    return mat


def export(path, arm, obj):
    """Same file layout as the rig's export_ue.py: centimetres, Y up, identity node transforms, armature null 'Armature'."""
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in (arm, obj):
        o.hide_set(False)
        o.hide_viewport = False
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    for bone in arm.pose.bones:
        bone.location, bone.rotation_quaternion, bone.rotation_euler, bone.scale = (0, 0, 0), (1, 0, 0, 0), (0, 0, 0), (1, 1, 1)
    arm.animation_data_clear()
    to_cm = Matrix.Scale(100.0, 4)
    y_up = Matrix.Rotation(math.radians(90), 4, "X")
    arm.data.transform(y_up.inverted() @ to_cm @ arm.matrix_world)
    arm.matrix_world = y_up
    obj.data.transform(y_up.inverted() @ to_cm @ obj.matrix_world)
    obj.parent = arm
    obj.matrix_parent_inverse.identity()
    obj.matrix_world = y_up
    units = bpy.context.scene.unit_settings
    units.system, units.scale_length = "METRIC", 0.01
    arm.name = arm.data.name = "Armature"
    bpy.context.view_layer.update()
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={"ARMATURE", "MESH"}, global_scale=1.0, apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_UNITS", use_space_transform=True, bake_space_transform=False, axis_forward="-Z", axis_up="Y",
        use_mesh_modifiers=True, mesh_smooth_type="FACE", use_tspace=False, use_triangles=False, use_custom_props=False,
        add_leaf_bones=False, primary_bone_axis="Y", secondary_bone_axis="X", use_armature_deform_only=False,
        armature_nodetype="NULL", path_mode="STRIP", embed_textures=False, bake_anim=False)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Give the rigged Burrower its comic look.")
    parser.add_argument("--blend", required=True, help="Burrower_rigged.blend (rig v2)")
    parser.add_argument("--out", default=_HERE)
    parser.add_argument("--no-bake", action="store_true", help="Keep the textures on disk (only if the model did not change).")
    args = parser.parse_args(argv)
    t0 = time.time()
    bpy.ops.wm.open_mainfile(filepath=args.blend, load_ui=False, use_scripts=False)
    arm = bpy.data.objects["Burrower_Rig"]
    meshes = sorted((o for o in bpy.data.objects if o.type == "MESH" and o.get("segment_id", "") in SEGMENT_ZONES), key=lambda o: o.name)
    if len(meshes) != len(SEGMENT_ZONES):
        raise SystemExit("expected %d segments, found %d" % (len(SEGMENT_ZONES), len(meshes)))
    surface, weights = read_all(meshes)
    print("read %d segments, %d triangles, %d bones with weights (%.0f s)" % (len(meshes), len(surface.F), len(weights), time.time() - t0))

    dressed = E.dress(surface, SCALE, os.path.join(args.out, "Textures"), TEXTURES, ink_size=4096, paint_size=4096, padding=2,
                      detail=DETAIL, bake=not args.no_bake)
    outline = X.shell(surface, OUTLINE_PUSH, share=0.18, smallest=0.18)
    print("outline shell: %d triangles (%.0f s)" % (len(outline[1]), time.time() - t0))

    obj = bpy.data.objects.new(MESH_NAME, bpy.data.meshes.new(MESH_NAME))
    bpy.context.scene.collection.objects.link(obj)
    X.apply(obj, surface, dressed.uv0, dressed.uv1, dressed.normals, np.zeros(len(surface.F), np.int32),
            [material(BODY_MATERIAL, (0.5, 0.05, 0.08)), material(OUTLINE_MATERIAL, (0.01, 0.01, 0.02))], outline)
    for name, (ids, w) in extend_weights(weights, surface.V, outline[0]).items():
        group = obj.vertex_groups.new(name=name)
        for value in np.unique(w):
            group.add(ids[w == value].tolist(), float(value), "REPLACE")
    obj.modifiers.new("Armature", "ARMATURE").object = arm
    path = os.path.join(args.out, "Burrower_Ink_UE.fbx")
    export(path, arm, obj)
    print("wrote %s (%.1f MB) in %.0f s" % (path, os.path.getsize(path) / 1e6, time.time() - t0))


if __name__ == "__main__":
    main()
