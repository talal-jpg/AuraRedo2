# Airship iteration 2: the jetpack detail kit on the whole ship

Round 3's airship with its shape, rig and materials kept, detailed all over with the kit made for the mech jetpacks
(`SourceArt/MechJetpack/scripts/kit.py`): panel courses, rust and yellow plates, vents, fin banks, junction boxes,
conduits, bolt bosses and rivets on the flanks and belly, the four gun pods and their nozzles, the bow block, the keel,
the gantry, the transom, the rudder and both fans. Colours: yellow and rust (the lead's pick). Round 3's stairs, fan
exhaust, rotor caps, lights, winches, chains and truss gussets are kept, and so are the portholes and the hatch of the
approved zone 1 sample.

Everything is baked for Unreal: no procedural Blender material is used. The detail meshes carry the same two UV sets
as round 3 (UV0 = an ink atlas, UV1 = a palette index) and draw through round 3's `M_AirshipR3` and its instances.

## What changed against round 3

| Asset | Round 3 | Iteration 2 |
|---|---|---|
| `SK_Airship` triangles, LOD0 / 1 / 2 | 238,430 / 186,492 / 164,688 | 288,766 / 232,938 / 185,966 |
| of which `SM_AirshipR3Detail_Moving` (thrusters, nozzles, rudder, fans) | 134,904 | 185,240 |
| `SM_AirshipR3_HullDetail` triangles, LOD0 / 1 / 2 (Nanite) | 258,238 / 170,538 / 119,664 | 452,992 / 296,624 / 208,692 |
| `T_AirshipR3_DetailInk_H` / `_M` (4096) | 70.1 / 118.7 texels per m | re-baked: 86.8 / 143.6 texels per m (decks 130 / 215) |
| `T_AirshipR3_HullInk` (4096) | | round 3's lines; rivet dots (G) re-stamped for the new rivets that sit on the hull |
| `T_AirshipR3_PropsInk`, `T_AirshipR3_HullComicMask` | | unchanged (copied) |
| Palette slot 20 `spare_20` | spare (magenta) | the kit's glow colour, linear (1.0, 0.70, 0.28) |

Unchanged and checked identical: `SM_Airship` (Talal's hull with round 3's base edits), the 30 props, the skeleton
(118 bones), both turrets (byte-identical files, still read from `SourceArt/Airship/r3`), the physics asset, the
material graph and every knob on `MI_AirshipR3_Look`. The slot keeps its name `spare_20`, so `M_AirshipR3`'s parameter
`Pal_20_spare_20` already exists and only its colour changes.

## Bring it into Unreal

The round 3 editor scripts read this folder now (`Docs/Airship/scripts/ue/as_9x_r3lib.py`, `R3_SET`): when
`SourceArt/Airship/i2/i2_unreal_inputs.json` is in the project they take the FBX files from `SourceArt/Airship/i2`
and the textures from `SourceArt/Airship/textures/i2`, and every file is md5-checked against that json. Same steps as
`Docs/Airship/round3/EDITOR_STAGE_R3.md` section 2, in a clone editor with no PIE running:

1. `inbox.sh 90 Docs/Airship/scripts/ue/as_90_r3_textures_material.py 600`: re-imports the five textures (they come
   from another folder now, so this happens without `AS90_REIMPORT_TEXTURES`) and sets palette slot 20 in place.
   Expect `export set i2` and `staged inputs (13 files) = i2_unreal_inputs.json`.
2. `inbox.sh 91 Docs/Airship/scripts/ue/as_91_r3_reimport.py 1200`: re-imports `SK_Airship` and its two LODs.
   Expect `source triangles 288766 / 232938 / 185966`, the skeleton unchanged, `PA_Airship` kept.
3. `inbox.sh 91b Docs/Airship/scripts/ue/as_91b_r3_hull_detail.py 900`: re-imports `SM_AirshipR3_HullDetail` and its
   LODs. Expect `source triangles 452992 / 296624 / 208692` and bounds within 1 cm.
4. Restart the editor, then `inbox.sh 93 Docs/Airship/scripts/ue/as_93_r3_verify.py 600` (read only).

`as_91c` (turrets) and `as_92` (stair collision) need not run again: neither input changed. Each script backs up what it
replaces in `Saved/Airship/backup_r3/` first. To go back to round 3, run the same steps with `AIRSHIP_SET = 'r3'` set in
the inbox namespace before each script (it is not reset between scripts), or restore those backups with the editor
closed.

## Checks done in the cloud session

No Unreal could run there, so the files were checked in Blender (`scripts/i2_fbx_check.py`, `out/checks/fbx_check.json`):

* 0 defects. The `SK_Airship` files carry round 3's FBX global settings and the hull detail files sit on an identity
  node as round 3's did. `SM_Airship` and the 30 props are identical to round 3 in all three LOD files (positions within
  0.0003 cm, UVs exact, skin and materials the same).
* The skeleton matches round 3's: 118 bones, the same names, order and parents; joints within 0.00015 cm (float32
  rounding in the FBX writer).
* `SM_AirshipR3Detail_Moving` is rigidly skinned to 25 bones with no vertex on the wrong bone; its palette indices match
  the manifest. Triangle counts match the manifest per LOD; `SK_Airship`'s bounds equal round 3's.
* Unreal build risks as round 3 measured them: corner pairs that Unreal would weld at the default UV threshold
  (Moving 10, HullDetail 20, `SM_Airship` 240 as before) are kept apart by full-precision UVs and ThresholdUV 1/65536,
  which `as_91` / `as_91b` set.
* The bake is deterministic (a second run gave the same md5 for every page). 4,615 rivet pieces, 4,277 with a dot.
* Round trip: `scripts/i2_preview.py` renders the exported FBX files with the baked textures through a Blender copy of
  `M_AirshipR3` (palette, dots, ink width by pixel depth, and the material's silhouette outline). `previews/` holds the
  comparison sheets against the review renders.

## Known issues

* Up close, plate outlines are thinner than in the Blender review renders: the material draws a 2.2 px line inside each
  plate's face, and a plate's side faces show their colour until a line would be wider than 1.5 cm (round 3's rule).
  Same as round 3. `InkPxNear` on `MI_AirshipR3_Look` makes every line bolder, live.
* Small bolt bosses (about 15 cm across) look a little scratchy in extreme close-ups: about 13 texels across.
* From Talal's base mesh, not from this pass: 17 `SM_Airship` polygons (10.2 m2) have a corner normal more than 90
  degrees from their face, so the silhouette outline draws a stray line across them, for example a rectangle below the
  middle rust plate of each flank (x about -3.4 m). Round 3's files show the same line. Recalculating the normals of
  those faces in the base mesh would remove it.
* Cost: `SK_Airship` (skinned, not Nanite) has 21 % more triangles than round 3, the Nanite hull detail 75 % more. Not
  measured in Unreal yet (round 3's numbers: `Docs/Airship/round3/r3_perf.json`).

## Files

| Path | What |
|---|---|
| `i2/*.fbx` | `SK_Airship` (+ `_LOD1`, `_LOD2`), `SM_AirshipR3_HullDetail` (+ `_LOD1`, `_LOD2`) |
| `i2/i2_unreal_inputs.json` | md5 of every input and what the Unreal scripts check against (r3_unreal_inputs.json's schema) |
| `textures/i2/*.png` | the five textures (8-bit linear: R = ink distance, G = rivet dots) |
| `i2/source/ship_i2.blend` | the Blender source: round 3's cleaned ship plus the `I2_*` kit objects, one per bone |
| `i2/previews/` | review sheets: whole ship before and after, close-ups, and the Unreal round-trip comparisons |
| `i2/scripts/` | the scripts that built, exported and checked it (below) |

The folders store their binaries as plain git blobs: the session that made them could not reach the Git LFS server.

## Rebuilding

Python 3.13 with Blender as a module (`pip install bpy`), numpy, scipy and Pillow; headless EEVEE needs
`EGL_PLATFORM=surfaceless`. Scratch files go to `Saved/AirshipI2` (`I2_WORK` overrides). From `SourceArt/Airship/i2/scripts`:

```
python3 make_base.py          # round 3's SK + hull detail in world metres -> base_full.blend
python3 run_charts.py         # removes the round 3 detail the kit replaces -> base_clean.blend, hull charts
python3 build_all.py          # the kit on every part -> ship_i2.blend (copy it to ../source to commit)
python3 render_i2.py -- --shots side,q34 --scale 0.5 --tag v1      # review renders (Freestyle)
python3 i2_prep.py            # clean-up, faces sorted for ink, UV atlases, LODs -> export/out/i2_export.blend
python3 i2_bake.py            # ink and rivet textures
python3 i2_export.py          # FBX files (round 3's settings)
python3 i2_fbx_check.py       # the checks above
python3 i2_preview.py && python3 i2_sheet.py     # round-trip renders and sheets
python3 -B i2_stage.py        # copies into SourceArt/Airship/i2 and textures/i2, writes i2_unreal_inputs.json
```

`ship_kit.py` extends the jetpack kit for the ship (two more materials, `rust2` and `mach`); `flank_side.py`,
`regions.py`, `filler.py`, `pod_v2.py` and the hull map modules place the pieces; `i2_clean.py` picks the round 3
detail that stays. The ink bake uses round 3's own modules from `SourceArt/Airship/scripts` (`r3_raster.py`, `r3_sdf.py`,
`r3_common.py`).
