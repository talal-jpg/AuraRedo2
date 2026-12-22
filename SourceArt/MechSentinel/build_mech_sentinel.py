# Mech Sentinel source art - entry point.
# Builds every asset, gives them the comic look (../EnemyInk), exports one FBX per asset into <out>/Export and the head's
# textures into <out>/Textures, verifies the exports, saves <out>/MechSentinel.blend and renders the clay previews into
# <out>/Previews (render_mech_sentinel_ink.py draws the coloured ones).
#
#   <python with bpy> build_mech_sentinel.py --out SourceArt/MechSentinel [--no-render] [--no-verify] [--no-bake] [--quick]
#   (needs numpy, numba, scipy, opencv, xatlas, embreex and vhacdx next to bpy; see ../EnemyInk/README.md)
#
# Assets (Blender object name == FBX file name == Unreal asset name):
#   SM_MechSentinel_Head        near head, high poly (~520k triangles plus its outline shell, import with Nanite), sockets
#                               SOCKET_Tentacle_00..07 on the rear collar (tentacles are Niagara ribbons)
#   SM_MechSentinel_Far         far LOD: simplified head + 8 baked trailing tentacles (3.8 m)
#   SM_MechSentinel_Tentacle    one straight armored tentacle with its claw (reference look for the ribbon material)
#   SM_MechSentinel_TentacleTip claw alone (Niagara mesh renderer at every ribbon tip)

import argparse
import json
import math
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import bpy  # noqa: E402  (must come before bmesh / mathutils in the bpy module build)
import bmesh  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402
from mathutils.kdtree import KDTree  # noqa: E402

import mech_sentinel_common as C  # noqa: E402
import mech_sentinel_ink as I  # noqa: E402  (first: it adds ../EnemyInk to the path)
import mech_sentinel_head_hp as H  # noqa: E402  (high poly; mech_sentinel_head.py keeps the socket layout it shares)
import mech_sentinel_tentacle as T  # noqa: E402

# Contract limits checked after export (see the Unreal side: hit capsule radius 70 cm, half height 140 cm).
LIMITS = {
    H.HEAD_NAME: {"tris": (400000, 800000), "length": (2.0, 2.46),
                  "slots": [C.BODY_MATERIAL, C.EYES_MATERIAL, I.OUTLINE_MATERIAL], "sockets": 8},
    H.FAR_NAME: {"tris": (1200, 3500), "slots": [C.BODY_MATERIAL, C.EYES_MATERIAL], "sockets": 0},
    T.TENTACLE_NAME: {"tris": (600, 1600), "length": (4.0, 4.15), "sockets": 0},
    T.TENTACLE_TIP_NAME: {"tris": (1, 320), "slots": [C.BODY_MATERIAL, I.OUTLINE_MATERIAL], "sockets": 0},
}
HEAD_MAX_RADIUS = 0.65


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    parser = argparse.ArgumentParser(description="Build the Mech Sentinel source art.")
    parser.add_argument("--out", default=_HERE, help="Output folder (Export/, Previews/ and the .blend go here).")
    parser.add_argument("--no-render", action="store_true", help="Skip the clay previews.")
    parser.add_argument("--no-verify", action="store_true", help="Skip the FBX re-import check.")
    parser.add_argument("--no-bake", action="store_true", help="Keep the textures on disk (only if the head did not change).")
    parser.add_argument("--quick", action="store_true", help="Small, noisy clay previews.")
    parser.add_argument("--only", default="", help="Comma separated clay previews to render (default: all).")
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------------------------------------------------
# Mesh health

def mesh_health(obj):
    """Loose verts, degenerate faces, non-manifold edges and the max distance from the X axis."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    loose = sum(1 for v in bm.verts if not v.link_faces)
    degenerate = sum(1 for f in bm.faces if f.calc_area() < 1e-9)
    non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
    radius = max((math.hypot(v.co.y, v.co.z) for v in bm.verts), default=0.0)
    bm.free()
    return {"loose_verts": loose, "degenerate_faces": degenerate, "non_manifold_edges": non_manifold,
            "max_radius_m": round(radius, 3)}


def _sees_outside(bvh, face, rays=40):
    """True if at least one ray from the face, spread over its hemisphere, leaves the mesh."""
    turn = face.normal.to_track_quat('Z', 'Y')
    start = face.calc_center_median() + face.normal * 2e-4
    for i in range(rays):
        z = 1.0 - (i + 0.5) / rays
        r, a = math.sqrt(1.0 - z * z), i * math.pi * (3.0 - math.sqrt(5.0))
        if bvh.ray_cast(start, turn @ Vector((math.cos(a) * r, math.sin(a) * r, z)))[0] is None:
            return True
    return False


def find_part_defects(obj, tolerance=0.05):
    """Mistakes that size and triangle count don't show: parts on one side only, and glow buried in the armour.

    A part is one connected piece of the mesh. Its partner is a piece of about the same size near the mirrored spot (the
    hoses and their clamps are not exact mirror images, hence the tolerance)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.index_update()
    part_of, sizes, centers = [-1] * len(bm.verts), [], []
    for seed in bm.verts:
        if part_of[seed.index] >= 0:
            continue
        part_of[seed.index] = len(sizes)
        stack, size, total = [seed], 0, Vector()
        while stack:
            v = stack.pop()
            size += 1
            total += v.co
            for edge in v.link_edges:
                other = edge.other_vert(v)
                if part_of[other.index] < 0:
                    part_of[other.index] = len(sizes)
                    stack.append(other)
        sizes.append(size)
        centers.append(total / size)

    tree = KDTree(len(centers))
    for i, c in enumerate(centers):
        tree.insert(c, i)
    tree.balance()
    lone = [i for i, c in enumerate(centers) if abs(c.y) > tolerance and not any(
        0.5 <= sizes[j] / sizes[i] <= 2.0 for _, j, _ in tree.find_range((c.x, -c.y, c.z), tolerance))]

    bvh = BVHTree.FromBMesh(bm)
    eyes_slot = obj.data.materials.find(C.EYES_MATERIAL)
    glow = {}
    for face in bm.faces:
        if face.material_index == eyes_slot:
            glow.setdefault(part_of[face.verts[0].index], []).append(face)
    buried = [i for i, faces in glow.items() if not any(_sees_outside(bvh, f) for f in faces)]
    bm.free()

    problems = []
    for parts, what in ((lone, "on one side only"), (buried, "glowing but hidden inside the mesh")):
        if parts:
            c = centers[max(parts, key=lambda i: sizes[i])]
            problems.append(f"{len(parts)} part(s) {what}, the largest at ({c.x:.2f}, {c.y:.2f}, {c.z:.2f})")
    return problems


def check_summary(summary, health):
    """Returns a list of contract violations for one exported asset."""
    problems = []
    for mesh in summary["meshes"]:
        limits = LIMITS.get(mesh["name"])
        if limits is None:
            problems.append(f"unexpected mesh {mesh['name']}")
            continue
        lo, hi = limits["tris"]
        if not lo <= mesh["triangles"] <= hi:
            problems.append(f"{mesh['name']}: {mesh['triangles']} triangles, expected {lo}-{hi}")
        if "length" in limits:
            lo, hi = limits["length"]
            if not lo <= mesh["dimensions_m"][0] <= hi:
                problems.append(f"{mesh['name']}: length {mesh['dimensions_m'][0]} m, expected {lo}-{hi}")
        if "slots" in limits and mesh["slots"] != limits["slots"]:
            problems.append(f"{mesh['name']}: slots {mesh['slots']}, expected {limits['slots']}")
        if len(summary["sockets"]) != limits["sockets"]:
            problems.append(f"{mesh['name']}: {len(summary['sockets'])} sockets, expected {limits['sockets']}")
    h = health
    if h["loose_verts"] or h["degenerate_faces"]:
        problems.append(f"loose verts {h['loose_verts']}, degenerate faces {h['degenerate_faces']}")
    return problems


def write_expected(assets, path):
    """Size, slots and sockets of the meshes in Unreal's axes (centimetres, Y flipped): ue_import_mech_sentinel.py checks its
    import against them."""
    out = {}
    for obj in assets:
        lo, hi = [[f(v.co[k] for v in obj.data.vertices) * 100.0 for k in range(3)] for f in (min, max)]
        out[obj.name] = {
            "min": [round(v, 2) for v in (lo[0], -hi[1], lo[2])],
            "max": [round(v, 2) for v in (hi[0], -lo[1], hi[2])],
            "slots": [m.name for m in obj.data.materials],
            "sockets": {c.name[len("SOCKET_"):]: [round(v, 2) for v in (c.location.x * 100.0, -c.location.y * 100.0, c.location.z * 100.0)]
                        for c in obj.children if c.name.startswith("SOCKET_")}}
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")


# ---------------------------------------------------------------------------------------------------------------------
# Clay previews (one grey material, like a sculpt review): they show the modelled detail without the paint

CLAY_SHOTS = {
    # name: (camera location, camera target, lens, light target)
    "clay_threequarter": ((2.7, -2.9, 1.25), (0.05, 0.0, -0.05), 50.0, (0, 0, 0)),
    "clay_flank": ((0.9, -2.7, -1.0), (0.0, 0.0, -0.15), 42.0, (0, 0, 0)),
    "clay_front": ((4.3, -1.75, 0.75), (0.45, 0.0, -0.05), 50.0, (0.6, 0, 0)),
    "clay_rear": ((-2.6, 2.4, 1.3), (-0.2, 0.0, -0.05), 50.0, (0, 0, 0)),
}


def render_clay(scene, folder, quick=False, only=()):
    """Renders every mesh in the scene that is not hidden."""
    rig = C.ensure_collection("PV_Rig")
    key, rim = C.add_preview_lights(scene, rig)
    fill_data = bpy.data.lights.new("Fill", type='AREA')  # soft light from the camera side: the open flanks read
    fill_data.energy = 220.0
    fill_data.size = 4.0
    fill_data.color = (0.8, 0.85, 1.0)
    fill = bpy.data.objects.new("Fill", fill_data)
    rig.objects.link(fill)
    cam = C.add_camera(scene, (3, -3, 1), (0, 0, 0), collection=rig)
    C.setup_render(scene, (640, 360) if quick else (1280, 720), 12 if quick else 40)
    clay = bpy.data.materials.new("PV_Clay")
    clay.use_nodes = True
    clay_bsdf = clay.node_tree.nodes.get("Principled BSDF")
    clay_bsdf.inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1.0)
    clay_bsdf.inputs["Roughness"].default_value = 0.55
    bpy.context.view_layer.material_override = clay
    scene.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (0.33, 0.34, 0.36, 1.0)
    key.data.spot_size = math.radians(38.0)
    key.data.energy = 9000.0
    rim.data.energy = 350.0
    rim.data.size = 3.0
    for name, (cam_loc, cam_target, lens, light_target) in CLAY_SHOTS.items():
        if only and name not in only:
            continue
        cam.location = Vector(cam_loc)
        cam.data.lens = lens
        C._look_at(cam, Vector(cam_target))
        lt = Vector(light_target)
        key.location = lt + Vector((0.6, -0.4, 7.0))
        C._look_at(key, lt)
        rim.location = lt + Vector((-4.0, 3.0, 1.5))
        C._look_at(rim, lt)
        fill.location = Vector(cam_loc) * 1.2 + Vector((0.0, 0.0, -0.6))
        C._look_at(fill, Vector(cam_target))
        t = time.time()
        C.render_to(scene, os.path.join(folder, f"{name}.png"))
        print("rendered %-20s %.1fs" % (name, time.time() - t))


# ---------------------------------------------------------------------------------------------------------------------

def main():
    args = parse_args()
    out_dir = os.path.abspath(args.out)
    export_dir = os.path.join(out_dir, "Export")
    t0 = time.time()

    scene = C.reset_scene()
    c_head = C.ensure_collection("Head")
    c_far = C.ensure_collection("FarLOD")
    c_tentacle = C.ensure_collection("Tentacle")

    head = H.build_head(c_head)
    tentacle = T.build_tentacle(c_tentacle)
    tip = T.build_tentacle_tip(c_tentacle)
    far = H.build_far_lod(
        lambda pts, r0, r1, sides, name: T.sweep_tentacle(pts, r0, r1, sides, name, c_far, armored=False,
                                                          cap_root=False, uv=False),
        c_far)
    assets = [head, far, tentacle, tip]

    # The outline shell is an inside-out second skin, so the meshes are checked (and rendered in clay) without it.
    health = {obj.name: mesh_health(obj) for obj in assets}
    defects = [] if args.no_verify else find_part_defects(head)
    if not args.no_render:
        for obj in (far, tentacle, tip):
            obj.hide_render = True
        render_clay(scene, os.path.join(out_dir, "Previews"), args.quick, {s.strip() for s in args.only.split(",") if s.strip()})
        for obj in assets:
            obj.hide_render = False
        bpy.context.view_layer.material_override = None
        rig = bpy.data.collections["PV_Rig"]
        for obj in list(rig.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(rig)

    head_surface, _ = I.dress_head(head, os.path.join(out_dir, "Textures"), bake=not args.no_bake)
    I.dress_far(far, head_surface, H.get_socket_frames())
    I.dress_tentacle(tentacle)
    I.dress_tip(tip)
    exported = {obj.name: C.export_fbx(obj, os.path.join(export_dir, f"{obj.name}.fbx")) for obj in assets}
    write_expected(assets, os.path.join(export_dir, "meshes.json"))

    # Verification table ------------------------------------------------------------------------------------------
    failures = []
    if not args.no_verify:
        print("\n%-28s %8s  %-22s %-60s %s" % ("asset", "tris", "dimensions (m)", "slots", "health (without the outline)"))
        print("-" * 150)
        for obj in assets:
            summary = C.verify_fbx(exported[obj.name])
            for mesh in summary["meshes"]:
                print("%-28s %8d  %-22s %-60s %s" % (mesh["name"], mesh["triangles"], mesh["dimensions_m"],
                                                     mesh["slots"], health[obj.name]))
            for name, loc in summary["sockets"]:
                print("    %-24s %s" % (name, loc))
            problems = check_summary(summary, health[obj.name])
            if obj is head:
                if health[obj.name]["max_radius_m"] > HEAD_MAX_RADIUS:
                    problems.append(f"head reaches {health[obj.name]['max_radius_m']} m from the X axis (max {HEAD_MAX_RADIUS})")
                problems += defects
            for p in problems:
                print("    !! " + p)
            failures += problems
        print("-" * 150)
        print("verify: %s\n" % ("OK" if not failures else f"{len(failures)} problem(s)"))

    # Spread the assets out in the saved file so they do not overlap when opened (export already happened).
    far.location = (0.0, 4.0, 0.0)
    tentacle.location = (0.0, -2.5, 0.0)
    tip.location = (0.0, -3.2, 0.0)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out_dir, "MechSentinel.blend"), check_existing=False, compress=True)
    print("done in %.1fs -> %s" % (time.time() - t0, out_dir))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
