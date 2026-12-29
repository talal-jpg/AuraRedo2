# Airship ink look - reads the ship's Unreal files into arrays, one file per texture page: hull, detail (plates and rivets of
# the hull), moving (the same on thrusters, turbines, rudder, lights) and props (cannons, helm, crates, both turrets).
#
#   python airship_ink_mesh.py [--ship FOLDER] [--turrets FOLDER] [--work FOLDER]       needs Blender's Python: pip install bpy
#
# The meshes themselves are not changed. The files are the airship's iteration 2 (SourceArt/Airship/i2); the turrets are
# round 3's (SourceArt/Airship/r3, Git LFS files: run 'git lfs pull' first).
import argparse
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "EnemyInk"))
import enemy_ink_geo as G  # noqa: E402

WORK = os.path.join(tempfile.gettempdir(), "airship_ink")
PAGES = ("hull", "detail", "moving", "props")
# metres in Blender's axes (Unreal's Y flipped): UAirshipSettings::TurretMounts, and the gun's pivot on its base
TURRET_MOUNTS = {"L": (21.0, 2.45, 6.55), "R": (21.0, -2.45, 6.55)}
TURRET_PIVOT = (0.0, 0.0, 1.5)


def arguments(text):
    p = argparse.ArgumentParser(description=text)
    p.add_argument("--work", default=WORK, help="folder for the intermediate files")
    return p


def load_page(work, name):
    with np.load(os.path.join(work, "mesh_%s.npz" % name)) as f:
        return {k: f[k] for k in f.files}


def uv_area(uv):
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    return 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])


def placed(uv):
    """Triangles with a place of their own in the atlas. The thousands of rivets have none: they all sit on one texel."""
    return uv_area(uv) * 4096 ** 2 > 0.05


def read_objects(path):
    """name -> arrays of every mesh in an FBX file: V, F, corner normals N, UV sets, palette slot, strongest bone per face."""
    import bpy
    with open(path, "rb") as f:
        if f.read(20).startswith(b"version https://git"):
            raise SystemExit("%s is a Git LFS pointer, not the file: run 'git lfs pull'." % path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=path, use_custom_normals=True, ignore_leaf_bones=False)
    out = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        me = ob.data
        me.calc_loop_triangles()

        def get(items, key, count, kind):
            a = np.empty(count, kind)
            items.foreach_get(key, a)
            return a
        count = len(me.loop_triangles)
        M = np.array(ob.matrix_world)
        V = (get(me.vertices, "co", len(me.vertices) * 3, np.float32).reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
        F = get(me.loop_triangles, "vertices", count * 3, np.int32).reshape(-1, 3)
        loops = get(me.loop_triangles, "loops", count * 3, np.int32)
        N = get(me.corner_normals, "vector", len(me.loops) * 3, np.float32).reshape(-1, 3) @ np.linalg.inv(M[:3, :3])
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        d = dict(V=V, F=F, N=N[loops].reshape(-1, 3, 3).astype(np.float32))
        for k, layer in enumerate(me.uv_layers):
            d["uv%d" % k] = get(layer.data, "uv", len(me.loops) * 2, np.float32).reshape(-1, 2)[loops].reshape(-1, 3, 2)
        d["slot"] = np.round(d["uv1"][:, 0, 0]).astype(np.int32)
        bone = np.array([max(v.groups, key=lambda g: g.weight).group if v.groups else -1 for v in me.vertices], np.int32)
        names = np.array([g.name for g in ob.vertex_groups] + [""])
        d["bone"] = names[bone[F[:, 0]]]
        out[ob.name] = d
    return out


def join(objects, uv="uv0"):
    """One page: the objects in a row, with their parts numbered."""
    V, F, base = [], [], 0
    for d in objects:
        V.append(d["V"])
        F.append(d["F"] + base)
        base += len(d["V"])
    put = lambda k: np.concatenate([d[k] for d in objects])  # noqa: E731
    out = dict(V=np.concatenate(V), F=np.concatenate(F).astype(np.int32), N=put("N"), uv=put(uv), uv0=put("uv0"), slot=put("slot"), bone=put("bone"))
    _, inverse = np.unique(np.round(out["V"] * 1e5).astype(np.int64), axis=0, return_inverse=True)
    welded = inverse.ravel()[out["F"]].astype(np.int32)
    out["part"] = G.parts(welded, welded.max() + 1).astype(np.int32)
    # four cannons and two turrets share one place in the texture: only the first of each is painted
    out["copy"] = np.array([("Cannon" in b and "L1" not in b) or b.startswith("TurretR") for b in out["bone"]])
    return out


def moved(d, by, bone):
    return dict(d, V=d["V"] + np.array(by, np.float32), bone=np.full(len(d["F"]), bone))


def main():
    p = arguments(__doc__ or "reads the ship's meshes")
    art = os.path.join(os.path.dirname(HERE), "Airship")
    p.add_argument("--ship", default=os.path.join(art, "i2"))
    p.add_argument("--turrets", default=os.path.join(art, "r3"))
    a = p.parse_args()
    os.makedirs(a.work, exist_ok=True)
    ship = read_objects(os.path.join(a.ship, "SK_Airship.fbx"))
    detail = read_objects(os.path.join(a.ship, "SM_AirshipR3_HullDetail.fbx"))
    base, gun = (next(iter(read_objects(os.path.join(a.turrets, "SM_AirshipTurret_%s.fbx" % n)).values())) for n in ("Base", "Gun"))
    turrets = []
    for side, mount in TURRET_MOUNTS.items():
        turrets += [moved(base, mount, "Turret%s_Base" % side), moved(gun, np.add(mount, TURRET_PIVOT), "Turret%s_Gun" % side)]
    pages = {
        "hull": join([ship["SM_Airship"]], "uv2"),
        "detail": join(list(detail.values())),
        "moving": join([ship["SM_AirshipR3Detail_Moving"]]),
        "props": join([ship[n] for n in sorted(ship) if n.startswith("SM_AirshipProp_")] + turrets),
    }
    for name, d in pages.items():
        np.savez(os.path.join(a.work, "mesh_%s.npz" % name), **d)
        print("%-7s %7d triangles, %5d parts" % (name, len(d["F"]), d["part"].max() + 1), flush=True)


if __name__ == "__main__":
    main()
