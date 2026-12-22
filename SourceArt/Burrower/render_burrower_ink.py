# Pictures of the Burrower's finished look, drawn from the exported FBX and textures with the game's own shader code
# (../EnemyInk/enemy_ink_preview.py). Not a screenshot: no fog, bloom, cast shadows or Lumen, and the pose is the bind pose.
#
#   <python with bpy> render_burrower_ink.py [--art SourceArt/Burrower] [--out Previews] [--only ink_hero,ink_maw] [--scale 1]

import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "EnemyInk"))

import bpy  # noqa: E402

import enemy_ink_blender as X  # noqa: E402
import enemy_ink_preview as R  # noqa: E402

# name: camera position, point it looks at (metres, head at +X), lens in mm. The approved concept pictures' cameras, but for
# the first: the creature stands straight here, and was turned towards the camera there.
SHOTS = {
    "ink_hero": ((18.6, 8.6, 2.2), (3.4, 0.55, 2.35), 43),
    "ink_maw": ((14.4, 5.6, 1.45), (9.0, 1.62, 2.12), 50),
    "ink_shoulder": ((6.9, 9.0, 3.3), (3.95, 1.0, 2.62), 50),
    "ink_hind": ((-0.6, 10.4, 4.2), (-3.35, 1.6, 3.05), 50),
}


def main():
    parser = argparse.ArgumentParser(description="Draw the Burrower's finished look.")
    parser.add_argument("--art", default=_HERE, help="folder with Burrower_Ink_UE.fbx and Textures")
    parser.add_argument("--out", default=os.path.join(_HERE, "Previews"))
    parser.add_argument("--only", default="")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--moon", type=float, default=56.0, help="where the moonlight comes from, see moon_from()")
    args = parser.parse_args()
    only = {s for s in args.only.split(",") if s}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = X.load(os.path.join(args.art, "Burrower_Ink_UE.fbx"))
    pages = R.load_pages(os.path.join(args.art, "Textures"), "T_Burrower")
    os.makedirs(args.out, exist_ok=True)
    for name, (eye, target, lens) in SHOTS.items():
        if only and name not in only:
            continue
        r = R.Renderer(int(1600 * args.scale), int(900 * args.scale))
        r.add(mesh, pages, outline_slot=mesh["slots"].index("MI_Burrower_Outline"))
        scene, cover = r.render(eye, target, R.lens_fov(lens), creature="burrower", moon=R.moon_from(args.moon))
        R.write(os.path.join(args.out, name + ".jpg"), r.picture(scene, cover, R.sky(*r.big)))
        print("wrote", name)


if __name__ == "__main__":
    main()
