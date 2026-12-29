# Airship ink look

The airship painted like the mech: every surface is broken into angular blocks that catch the light on their own, with hard
borders between shadow and light, dark angular cuts, brush strokes, worn edges, steel deck plates and blue light strips.

![the ship from the side](Previews/yellow_rust_mid.jpg)
![the turret deck](Previews/yellow_rust_turret.jpg)

The model stays the one of the airship's second round of details (`SourceArt/Airship/i2`, pull request 32), with the same UVs and
the same ink lines. New are three texture pages per part of the ship and one material.

These pictures are drawn from those meshes and pages with the material's own shader code (`airship_ink_preview.py`). They are
not Unreal screenshots: no bloom, fog, cast shadows or Lumen.

## Three looks

They share the textures and differ in colours and a few settings.

| Look | Idea |
|---|---|
| `yellow_rust`, on the ship | The ship's own yellow, orange and rust, more worn. Picked because it stands out most of the three from the night sky, and because the mech in its yellow-green stays visible in front of it: next to nothing of the ship has the mech's armour colour, against about a quarter with `mech_paint` |
| `mech_paint` | The mech's own paint: yellow-green armour, dark teal plates, black machinery |
| `shield_plates` | The mech's shields: dark teal and slate, cleaner, with yellow fans and amber pipes |

| `mech_paint` | `shield_plates` |
|---|---|
| ![mech paint](Previews/mech_paint_mid.jpg) | ![shield plates](Previews/shield_plates_mid.jpg) |

## Put it on the ship

Import the airship's second round of details first (`Docs/Airship/scripts/ue/as_90`, `as_91`, `as_91b`). Then, in the editor with Play
stopped:

**Tools > Execute Python Script... > `SourceArt/AirshipInk/ue_airship_ink.py`**

It imports the pages, builds the material and puts it on the hull, its details, the moving parts, the props and the turrets. It copies
the assets it changes to `Saved/AirshipInk/backup_<time>` first, and stops without changing anything if the second round of details
is not in the project. Running it again is safe and keeps the values you changed in the instances. Importing the ship itself again
puts the old materials back on it, so run this script once more after that.

| In `/Game/Assets/MyShip/Drivable/Materials` | What |
|---|---|
| `M_AirshipInk` | the material. The script rebuilds its code, so don't edit it |
| `MI_AirshipInk_YellowRust`, `_MechPaint`, `_ShieldPlates` | one look each: 13 colour zones with four painted tones, and all settings. **Tune the look here** |
| `MI_AirshipInk_Look` | its Parent is the look the ship wears. **To try another look, pick another Parent here** |
| `MI_AirshipInk_Hull`, `_Detail`, `_Moving`, `_Props` | the textures, on the ship's material slots |

The old look stays in the project. `LOOK = "today"` at the top of the script puts it back on the ship.

**State:** the script runs through against a stand-in for the editor, and the material's code compiles as HLSL (glslang). It has not
run in Unreal yet. After the first run compare `stat gpu` with the old material and look at the ship in StartupMap from the ice,
from the deck and from far away. The ship's own checks in `Docs/Airship/scripts/ue` (`as_93_r3_verify.py`, `as_96_r3_pie_mp.py`) accept
the old and the new look, as long as the whole ship wears the same one.

## Tune it

Every setting has a tooltip. The ones to try first:

| Setting | Effect |
|---|---|
| `<Zone>_{Shadow,Mid,Light,High}` | the four tones of a colour zone: `Hull`, `Hull2`, `Plate`, `Plate2`, `Fan`, `Frame`, `Machine`, `Steel`, `Pipe`, `Brass`, `Wood`, `Deck`, `Glow` |
| `BandShadow`, `BandLight` | where shadow, middle and light tone meet |
| `CutAmount`, `BlockAmount` | the dark angular cuts, and how much neighbouring blocks differ: lower is calmer |
| `StripAmount`, `GlowAmount` | the blue light strips, and how bright all lamps are (above 1 they bloom) |
| `EdgeAmount`, `EdgeWidth`, `ChipSize`, `StrokeAmount` | wear and brush strokes |
| `InkPxNear`, `InkPxFar`, `SilWidthPx` | width of the lines and of the outline, in pixels at 1080p |
| `BounceFill`, `SkyFill` | how readable the ship is from below and on the side away from the moon |

The colours were solved for StartupMap's blue moon and its colour grading, so they look odd in a neutral editor viewport. To aim for
other screen colours, edit `LOOKS` in `airship_ink_look.py` and run `airship_ink_preview.py --solve`; it writes `airship_ink_colors.json`, which
the editor script reads.

## Paint it again

Only needed when the ship's model or the paint itself changes. It needs the files of pull request 32 in `SourceArt/Airship` (`git lfs
pull`) and the Python packages listed in `../EnemyInk/README.md`, and takes about five minutes on four cores.

```
python SourceArt/AirshipInk/airship_ink_mesh.py          # the ship's meshes as arrays, one per page
python SourceArt/AirshipInk/airship_ink_layers.py        # what every texel sees: gaps, sky, edges
python SourceArt/AirshipInk/airship_ink_paint.py         # the pages in Textures/
python SourceArt/AirshipInk/airship_ink_preview.py       # pictures (needs OpenGL)
```

| Page | Size | Used on |
|---|---|---|
| `T_AirshipInk_Hull_*` | 4096 | the hull, on its third UV set |
| `T_AirshipInk_Detail_*` | 2048 | plates, pipes and frames on the hull (`SM_AirshipR3_HullDetail`) |
| `T_AirshipInk_Moving_*` | 2048 | the same on thrusters, turbines, rudder and lights |
| `T_AirshipInk_Props_*` | 2048 | cannons, helm, crates and both turrets |

`*_Paint`: brush strokes, tone per block, chips and seams, worn edges. `*_Light`: normal of the simple block the light uses (red, green)
and the dark cuts (blue). `*_Shade`: gaps, sky, openness, light strips. Together about 112 MB of video memory when all of them are
loaded at full size.

| File | What it does |
|---|---|
| `airship_ink_look.py` | colour zones, the three looks, settings and shader code. Plain Python, read by the preview and the editor script |
| `airship_ink_mesh.py`, `airship_ink_layers.py`, `airship_ink_paint.py` | the three steps above; geometry and noise functions come from `../EnemyInk` |
| `airship_ink_preview.py` | draws the ship with the material's shader code, and solves the colours |
| `ue_airship_ink.py` | the editor script. What it shares with the enemies' script is in `../EnemyInk/ue_ink.py` |
