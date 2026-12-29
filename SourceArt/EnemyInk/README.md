# Enemy ink look

The comic look of the sentinels and the Burrower: crimson, violet and amber plates with drawn ink lines, brush strokes
and light that falls in clean planes, made to sit next to the mech. This folder holds everything the two share.

![the Burrower](../Burrower/Previews/ink_hero.jpg)
![a sentinel](../MechSentinel/Previews/ink_hero.jpg)

These pictures are drawn from the exported meshes and textures with the materials' own shader code
(`enemy_ink_preview.py`). They are not Unreal screenshots: no bloom, fog, cast shadows or Lumen.

## How it is made

The recipe is the mech's, done by script:

1. Every part of the model is split into **convex pieces** (V-HACD, up to 20 per part), and each piece is reduced to a
   low-poly block of a few flat sides (`enemy_ink_light.py`).
2. The **normals of those blocks** go into the mesh normals and a normal map (`*_Light`). The shape of the model does
   not change; only the light uses the simple blocks.
3. The material computes the **stylised light** from them: three painted tones per colour, with the borders broken up by
   brush strokes, a hard highlight, cold sky light on the side away from the moon.
4. The bake draws the rest into two textures (`enemy_ink_bake.py`). `*_Ink`: distance to the nearest ink line, worn
   edges, depth of gaps, sky seen from above. `*_Paint`: brush strokes, tone per part, chips or cracks, snow. The lines
   are stored as distances, so the shader can draw them equally thick at any distance and any screen resolution.
5. The outer line is a slightly larger copy of the body turned inside out, on its own material slot.

The colour of a part is not in the textures: every triangle carries the number of its colour zone in the second UV set, and
the material has four tones for each of the twelve zones.

## Put it into the project

In the editor, with Play stopped and after `git lfs pull`:

**Tools > Execute Python Script... > `SourceArt/EnemyInk/ue_enemy_ink.py`**

It imports the meshes and textures of both creatures, builds the materials and assigns them. It copies the assets it
replaces to `Saved/EnemyInk/backup_<time>` first, checks sizes, slots, sockets and the skeleton after the import, and only
saves a creature when all of its steps worked. Running it again is safe and keeps the values you changed in the instances.

| Assets | What |
|---|---|
| `/Game/Assets/Enemies/EnemyInk/M_EnemyInk` | painted surfaces: switches `HasTextures` (off for the far sentinel and the claws) and `SwarmState` (health, hit flash and buffs from the swarm's custom data) |
| `.../M_EnemyInkEyes`, `.../M_EnemyInkOutline` | lenses; outer line (`SteadyWidth` keeps it equally thick on screen at any distance, off is a little faster) |
| `/Game/MechSentinel/Materials/MI_MechSentinel_{Head,Far,Claw,Eyes,Outline}` | the sentinels' instances. `M_MechSentinelTentacle` gets the new graph in place, so `NS_MechSentinelTentacles` needs no change |
| `/Game/Assets/Enemies/Burrower/MI_Burrower_{Body,Outline}` | the Burrower's. `SK_Burrower` keeps its skeleton, physics asset and settings; its 45 slots become 2 |

**State:** the script runs through against a stand-in for the editor, and the shader code compiles as HLSL (glslang). It has
not run in Unreal yet. After the first run compare `stat gpu` in a big swarm with the old materials, and look at both
creatures in StartupMap from close and from far away.

## Tune it

Change the material instances. Every setting has a tooltip; `enemy_ink_look.py` lists them all with both creatures' values.
The ones to try first:

| Setting | Effect |
|---|---|
| `BandShadow`, `BandLight` | where shadow, middle and light tone meet |
| `ShadeLift` | brightness in the dark; `LitMix` is the share that takes the level's own light |
| `InkPxNear`, `InkPxFar`, `ShellPx` | width of the drawn lines and of the outer line, in pixels at 1080p. They grow with the resolution |
| `EdgeAmount`, `StrokeAmount`, `ChipAmount`, `SnowAmount` | worn edges, dry strokes, chips, snow |
| `CrackGlow`, `HeatAmount`, `EyeBrightness` | glowing cracks, red heat in the gaps, lenses |
| `<Zone>_{Shadow,Mid,Light,High}` | the four tones of a colour zone |

The colours were solved for StartupMap's blue moon and its colour grading, so they look odd in a neutral editor viewport.
To aim for other screen colours, edit `SCREEN_COLORS` in `enemy_ink_look.py` and run
`enemy_ink_preview.py --solve`. It prints the values to put into `ZONE_COLORS`.

## Build it again

Only needed when a model, the bake or the outline changes. It takes about 10 minutes for each creature the first time; UVs
and light blocks are kept in the system's temp folder.

```
pip install bpy==5.0.1 numpy==1.26.4 numba scipy opencv-python-headless xatlas embreex vhacdx moderngl
python SourceArt/MechSentinel/build_mech_sentinel.py                       # meshes, textures, MechSentinel.blend
python SourceArt/MechSentinel/render_mech_sentinel_ink.py                  # pictures (needs OpenGL)
python SourceArt/Burrower/build_burrower_ink.py --blend Burrower_rigged.blend
python SourceArt/Burrower/render_burrower_ink.py
python SourceArt/EnemyInk/enemy_ink_bake.py                                # T_EnemyInk_Brush, for the tentacles
```

`Burrower_rigged.blend` (57 MB) is not in the repo; it is in the project's files under `Burrower/rig_v2`.

| File | What it does |
|---|---|
| `enemy_ink_look.py` | colours, settings and shader code. Plain Python, read by the bake, the preview and the editor script |
| `enemy_ink_build.py` | one mesh from start to finish: UVs, blocks, bake |
| `enemy_ink_geo.py`, `enemy_ink_uv.py`, `enemy_ink_light.py`, `enemy_ink_noise.py` | distances to lines and edges; UV atlas; convex blocks; brush, chip and crack patterns |
| `enemy_ink_bake.py` | the textures |
| `enemy_ink_blender.py` | reads and writes Blender meshes, builds the outline shell |
| `enemy_ink_preview.py` | draws the exported files with the materials' shader code (OpenGL) |
| `ue_enemy_ink.py` | the editor script |
| `ue_ink.py` | what the editor script shares with the airship's (`../AirshipInk/ue_airship_ink.py`): backups, textures, materials |
