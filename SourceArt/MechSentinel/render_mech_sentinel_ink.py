# Mech Sentinel source art - pictures of the finished look, drawn from the exported FBX files and textures with the
# game's own shader code (../EnemyInk/enemy_ink_preview.py). Not a screenshot: no fog, bloom, cast shadows or Lumen.
#
#   <python with bpy> render_mech_sentinel_ink.py [--out Previews] [--only ink_hero,ink_swarm] [--scale 1]

import argparse
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import mech_sentinel_ink as I  # noqa: E402  (first: it adds ../EnemyInk to the path)
import cv2  # noqa: E402
import numpy as np  # noqa: E402

import enemy_ink_bake as B  # noqa: E402
import enemy_ink_blender as X  # noqa: E402
import enemy_ink_preview as R  # noqa: E402
import mech_sentinel_common as C  # noqa: E402
import mech_sentinel_head as LP  # noqa: E402

# name: camera position, point it looks at (metres, the sentinel looks along +X), lens in mm. The approved concept pictures'
# cameras.
SHOTS = {
    "ink_hero": ((3.15, 1.95, -0.42), (-0.86, -0.02, 0.10), 32),
    "ink_face": ((2.65, 0.95, 0.12), (0.80, 0.10, 0.02), 58),
    "ink_back": ((-1.45, 1.55, 1.55), (-0.42, 0.05, 0.16), 46),
}
HEAD, FAR, TIP = "SM_MechSentinel_Head", "SM_MechSentinel_Far", "SM_MechSentinel_TentacleTip"
# State, health, hit flash, attack glow, armor / speed / damage buff: the seven custom data floats of the swarm.
STATES = (("Seeking", (0, 1, 0, 0, 0, 0, 0)), ("Attacking", (1, 1, 0, 0.6, 0, 0, 0)), ("Hit", (0, 0.7, 0.8, 0, 0, 0, 0)), ("Nearly dead", (0, 0.05, 0, 0, 0, 0, 0)),
          ("Armor buff", (0, 1, 0, 0, 1, 0, 0)), ("Speed buff", (0, 1, 0, 0, 0, 1, 0)), ("Damage buff", (0, 1, 0, 0, 0, 0, 1)), ("Dead", (3, 0, 0, 0, 0, 0, 0)))


def tentacle_chains(seed=3):
    """Eight tentacles as the game's chains hang behind a moving sentinel: 23 points, 18 cm apart."""
    rng = np.random.default_rng(seed)
    chains = []
    for loc, d in LP.get_socket_frames():
        p, d = np.array(loc, float), np.array(d, float)
        flow = np.array([-1.0, 0.45 * d[1], 0.45 * d[2]])
        flow /= np.linalg.norm(flow)
        side = np.cross(flow, d)
        side /= np.linalg.norm(side)
        up = np.cross(side, flow)
        a, b = rng.uniform(0.35, 0.6), rng.uniform(0.25, 0.5)
        u, v, curl = rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0.9, 1.9) * rng.choice([-1.0, 1.0])
        points = [p - d * 0.05]
        for k in range(C.TENTACLE_SEGMENTS):
            s = k / C.TENTACLE_SEGMENTS
            w = min(s / 0.28, 1.0) ** 2 * (3.0 - 2.0 * min(s / 0.28, 1.0))
            t = d * (1.0 - w) + flow * w + (up * a * math.sin(u + 6.4 * s) + side * b * math.sin(v + 5.2 * s)) * min(s / 0.35, 1.0)
            c = max(s - 0.62, 0.0) / 0.38 * curl
            t = t + up * math.sin(c) - flow * (1.0 - math.cos(c))
            points.append(points[-1] + t / np.linalg.norm(t) * C.TENTACLE_SEGMENT_LENGTH)
        chains.append(np.array(points))
    return chains


def place(location, yaw=0.0, pitch=0.0, roll=0.0):
    from mathutils import Euler, Matrix, Vector
    return np.array(Matrix.Translation(Vector(location)) @ Euler([math.radians(v) for v in (roll, pitch, yaw)], "XYZ").to_matrix().to_4x4())


def tip_places(chains):
    """Matrices that put a claw on the end of every chain."""
    out = []
    for chain in chains:
        x = chain[-1] - chain[-2]
        x /= np.linalg.norm(x)
        y = np.cross([0.0, 0.0, 1.0], x)
        y /= np.linalg.norm(y)
        m = np.eye(4)
        m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, np.cross(x, y), chain[-1]
        out.append(m)
    return out


def main():
    parser = argparse.ArgumentParser(description="Draw the sentinel's finished look.")
    parser.add_argument("--art", default=_HERE, help="folder with Export and Textures")
    parser.add_argument("--out", default=os.path.join(_HERE, "Previews"))
    parser.add_argument("--only", default="")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--moon", type=float, default=56.0, help="where the moonlight comes from, see moon_from()")
    args = parser.parse_args()
    only = {s for s in args.only.split(",") if s}
    C.reset_scene()
    meshes = {n: X.load(os.path.join(args.art, "Export", n + ".fbx")) for n in (HEAD, FAR, TIP)}
    pages, brush = R.load_pages(os.path.join(args.art, "Textures"), I.HEAD_TEXTURES), B.brush_page()
    chains = tentacle_chains()
    moon = R.moon_from(args.moon)
    os.makedirs(args.out, exist_ok=True)

    def renderer(width, height, near=True, far=False, ribbons=True):
        r = R.Renderer(int(width * args.scale), int(height * args.scale))
        if near:
            r.add(meshes[HEAD], pages, outline_slot=meshes[HEAD]["slots"].index(I.OUTLINE_MATERIAL))
        if near and ribbons:
            r.add(meshes[TIP], None, outline_slot=meshes[TIP]["slots"].index(I.OUTLINE_MATERIAL))
            r.add_ribbons(chains, brush, group="ribbons")
        if far:
            r.add(meshes[FAR], None)
        return r

    def save(name, r, eye, target, fov, places, **kw):
        scene, cover = r.render(eye, target, fov, moon=moon, places=places, **kw)
        picture = r.picture(scene, cover, R.sky(*r.big))
        if name:
            R.write(os.path.join(args.out, name + ".jpg"), picture)
            print("wrote", name)
        return picture

    one = {TIP: tip_places(chains)}
    for name, (eye, target, lens) in SHOTS.items():
        if not only or name in only:
            save(name, renderer(1600, 900), eye, target, R.lens_fov(lens), one)
    if not only or "ink_swarm" in only:
        near = [place(p, y, t) for p, y, t in (((0, 0, 0), 0, 0), ((-5.5, -5.5, 1.9), -18, -6), ((-2.5, -9.5, -1.8), 14, 8))]
        rng = np.random.default_rng(4)
        far = [place((-rng.uniform(12, 60), -rng.uniform(4, 60) - 6, rng.uniform(-9, 14)), rng.uniform(-35, 35), rng.uniform(-10, 10)) for _ in range(46)]
        save("ink_swarm", renderer(1600, 900, far=True), (4.6, 5.6, 1.3), (-5.0, -5.0, 0.2), 60,
             {HEAD: near, "ribbons": near, TIP: [n @ t for n in near for t in one[TIP]], FAR: far})
    if not only or "ink_states" in only:
        r = renderer(480, 360, ribbons=False)
        tiles = []
        for label, state in STATES:
            tile = np.clip(save("", r, (2.9, 2.3, 0.7), (0.1, 0.0, 0.0), 42, None, state=[float(v) for v in state]), 0, 1).copy()
            cv2.putText(tile, label, (int(14 * args.scale), int(30 * args.scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * args.scale, (1, 1, 1), max(1, round(1.6 * args.scale)), cv2.LINE_AA)
            tiles.append(tile)
        R.write(os.path.join(args.out, "ink_states.jpg"), np.concatenate([np.concatenate(tiles[i:i + 4], 1) for i in (0, 4)], 0))
        print("wrote ink_states")


if __name__ == "__main__":
    main()
