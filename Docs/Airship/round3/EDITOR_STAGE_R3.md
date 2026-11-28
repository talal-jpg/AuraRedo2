# Airship round 3: the editor stage (Unreal)

The steps that put the detailed ship into the game: the yellow and rust palette, the navy ink, 238k skinned triangles
with two LODs, the Hull-bone details as one Nanite static mesh, the recoloured props and turrets, and the stair
collision. Run them in the airship clone (`/mnt/new_partition/UnrealProjects/_AirshipWork`) **after PR B's editor tests
are finished**.

**Status (2026-11-29): all of it ran.** The import (section 2) on 2026-11-28, the solo and listen-server PIE runs
(section 4) on 2026-11-28 / 29, then the editor-stage fixes and their re-runs (section 8) on 2026-11-29. The prints in
section 2 are the ones these runs gave. Results for Talal: `RESULTS_R3.md`; numbers: `r3_perf.json`, `r3_pie_solo.json`,
`r3_pie_mp.json`; evidence: `EXPORT_R3.md` 15.9 and 15.10; captures: `media/ue/`.

* **Inputs:** `SourceArt/Airship/r3/` (8 FBX files and `r3_unreal_inputs.json`) and `SourceArt/Airship/textures/r3/`
  (5 PNG files). `SourceArt/Airship/scripts/r3_export_all.sh` stages them, and every script checks their md5 against
  `r3_unreal_inputs.json`. What they are and how they were checked: `EXPORT_R3.md` section 14.
* **Scripts:** `Docs/Airship/scripts/ue/as_90_r3_textures_material.py`, `as_91_r3_reimport.py`,
  `as_91b_r3_hull_detail.py`, `as_91c_r3_turrets.py`, `as_92_r3_pa_stairs.py`, `as_93_r3_verify.py` and the shared
  `as_9x_r3lib.py` (import and checks); `as_94_r3_views.py` (PIE views, frame times, live look tuning),
  `as_95_r3_pie_solo.py` (solo PIE) and `as_96_r3_pie_mp.py` (listen-server PIE), with the shell runners
  `Docs/Airship/scripts/harness/run_r3_pie_solo.sh`, `run_as95_insession.sh` and `run_r3_pie_mp.sh` (section 4.0).
* **Review fixes (2026-11-28):** the scripts below are the reviewed versions; section 7 lists what changed and why
  (EXPORT_R3.md section 15 has the evidence). The material is **M_AirshipR3 v3** since the editor-stage fixes of
  2026-11-29 (section 8: thin-part silhouette mask, palette knob, stairs lip, the PIE runners as_94 / as_95 / as_96). The ship is now judged **in
  StartupMap** (the match level), not only in L_AirshipTest: StartupMap's blue moon and cyan sky light turned the plain
  lit yellow green.
* **Rules every script keeps:**
  * it refuses to run during PIE;
  * it backs up the assets it changes into `Saved/Airship/backup_r3/<stamp>_<script>/` (with `backup.json`: sha256 and
    the restore note) and refuses an asset that has unsaved changes;
  * it saves only its own assets, by explicit path, never a map;
  * it saves nothing when any line is a FAIL;
  * it checks that Talal's `/Game/Assets/MyShip/M_Airship`, `T_Airship_ComicLines`, `T_Airship_ComicMask` and
    `SM_Airship` are untouched;
  * it writes `Saved/Airship/<script>.json` and ends with `RESULT: PASS {...}` or `RESULT: FAIL {...}`.

## 1. Before you start

1. Stop PR B's PIE runs. No PIE may be running. Close the editors of SK_Airship, SKEL_Airship, PA_Airship, CR_Airship,
   ABP_Airship, BP_AirshipPawn and BP_AirshipTurret (the scripts close them too).
2. Start a fresh clone editor (`Docs/Airship/scripts/harness/launch.sh`). Check memory with `free -g` (PC memory notes:
   the editor runs in its capped scope).
3. **Frame-time baseline (before anything changes):** run the PIE perf capture of section 4.1.5 once on today's ship and
   write the numbers down. Without that, "frame time vs before" cannot be answered. (Done 2026-11-28: `as_94` run
   `base_perf` on the round 2 ship, `r3_perf.json` `before`. The round 2 assets are gone now, so it cannot be repeated.)
4. Do not run these afterwards:
   * `as_56_reimport_airship.py`: it would re-import round 2's FBX over the new SK;
   * `as_10_import.py`: it checks for 2 slots and 104,730 triangles.
   * `as_11_physics_asset.py` rebuilds PA_Airship without the stair boxes. If it ever runs, run `as_92` again after it.
   * `as_61_hull_ink.py`: it writes M_AirshipDrivable back onto SK slot 0 (as_61 lines 271-291).
   * `as_53_turret_import.py` on its own: it would re-import round 2's turret FBX with M_AirshipProps (as_91c runs it
     patched, with the r3 source files).
   * `as_02_textures_material.py`: round 2's props textures and material set-up.
5. **Budget notes for the baseline** (write them next to the numbers of point 3):
   * Texture memory: about 80 MiB for the ship's textures, shared by all 4 ships (3 x 21.3 MiB BC7 4096 + 5.3 MiB props +
     10.7 MiB comic mask; round 2 about 16 MiB). With HasComic off (v2 default) the comic mask is not sampled, so it is not
     streamed in beyond its smallest mips. `DetailInk_M` at 2048 would save 16 MiB (59 texels/m instead of 119).
   * SK LOD2 floor: 164.7k triangles, about 208k render vertices; SM_Airship and the props are in every LOD and there is no
     LOD beyond 80 m. With no skin cache every far ship is skinned at 1.6 times round 2's whole ship in each pass. If the
     4-ship GPU numbers are tight, an LOD3 at about 200 m is the next step.
   * LOD distances: at runtime the SK picks LODs from its component bounds, which come from the physics asset when bodies
     exist (USkinnedMeshComponent::CalcMeshBound), not from the imported bounds: the 30 / 80 m switches can shift a little.
     `ShowFlag.LODColoration 1` shows where they really are.
   * Lumen: the clone has `r.DynamicGlobalIlluminationMethod=0`; Talal's redo3 tree has 1 (Lumen, uncommitted in his
     DefaultEngine.ini). The clone's baseline does not include Lumen, and only HullDetail (a static mesh) enters the
     Lumen scene. Measured 2026-11-29 (`r3_perf.json` `lumen`): `r.DynamicGlobalIlluminationMethod 1` alone runs **no**
     Lumen pass in this game. `MyGameUserSettings.cpp` (`LumenAllowedForLevel`) sets `r.Lumen.DiffuseIndirect.Allow` /
     `r.Lumen.Reflections.Allow` to 1 only at GI / reflection quality >= 2, and DefaultEngine.ini and Talal's saved
     GameUserSettings.ini have quality 1. To measure with Lumen, send in PIE: `sg.GlobalIlluminationQuality 2`,
     `sg.ReflectionQuality 2`, `r.DynamicGlobalIlluminationMethod 1`, `r.ReflectionMethod 1`,
     `r.Lumen.DiffuseIndirect.Allow 1`, `r.Lumen.Reflections.Allow 1` (= the settings menu's GI "High"), then wait for
     the shader compiler (`as_94` step `('shaders', 2400)`). Lumen costs +1.3 to 1.7 ms GPU here. HullDetail's distance
     fields are off since then (`as_91b` `AS91B_AFFECT_DF`).

## 2. The steps, in order

Each step is one inbox call (`Docs/Airship/scripts/harness/inbox.sh <n> <script> <timeout s>`). If a step ends in
FAIL after it changed something in memory, quit the editor without saving (`quit_keep_lock.sh`), start it again and
re-run that step. All steps can be re-run. To undo a step that saved, quit the editor and copy that step's backup folder
(`Saved/Airship/backup_r3/<stamp>_<script>/Content/...`) back over `Content/`.

| # | Command | Changes and saves | Must print (besides `RESULT: PASS`) |
|---|---|---|---|
| 1 | `inbox.sh 90 Docs/Airship/scripts/ue/as_90_r3_textures_material.py 600` | `Drivable/Textures/T_AirshipR3_HullInk`, `_DetailInk_H`, `_DetailInk_M`, `_PropsInk`, `_HullComicMask`; `Drivable/Materials/M_AirshipR3`, `MI_AirshipR3_Look`, `MI_AirshipR3_Hull`, `_Moving`, `_HullDetail`, `_Props` | `staged inputs (13 files) = r3_unreal_inputs.json`; `palette overrides 16 slot(s) [...]` (v3: `AS90_PALETTE_TUNED`, the StartupMap tuning of 2026-11-29); `staged look {...0.5, 0.55, 1.3...} = the offline calibration` (PASS) plus the INFO line `look defaults used: {'LitMix': 0.35, 'ShadeLift': 0.95, 'LiftSat': 1.4, 'LiftLock': 1.0}` (the StartupMap-tuned values); one PASS per texture with `[4096, 4096]` (Props `[2048, 2048]`), `srgb False`, `TC_BC7` (comic mask `TC_MASKS`), `TA_CLAMP`, ink pages `filter TF_TRILINEAR`; `palette: 24 slots (paint_yellow ... spare_23), keel_block {'index': 16, ... 'linear': [0.3266, 0.1734, 0.1457]}`; on a first build `built ... M_AirshipR3` (comment `as_90 M_AirshipR3 v3 (2026-11-29 thin-part silhouette mask, palette knob)`); `M_AirshipR3 compiles`; `M_AirshipR3 statistics {... 'num_pixel_shader_instructions': 569 ...}`; `usage MATUSAGE_SKELETAL_MESH` / `MATUSAGE_NANITE`; `master defaults: 24 palette colours + 26 scalars as the inputs`; `MI_AirshipR3_Look: look {...}, switches {'HasSilhouette': True}` (on since 2026-11-28; `AS90_SILHOUETTE = False` turns it off); `MI_AirshipR3_Look silhouette {... 'SilSkipMask': 896.0, 'SilThinStart': 0.35, 'SilThinEnd': 0.6} (no line on slots [7, 8, 9])`; on a re-run with M_AirshipR3 v3 in place: `exists with this version: not rebuilt; parameter defaults set in place` and `in place: 24 palette + 26 scalar parameter defaults set`; existing textures are kept (INFO, `AS90_REIMPORT_TEXTURES` False) and not re-saved; four MI lines (`MI_AirshipR3_Hull: parent .../MI_AirshipR3_Look, InkTex .../T_AirshipR3_HullInk, switches {InkOnUV2: True, HasDots: True, HasComic: False}, two sided True`, and so on); `MI_AirshipR3_Hull sees the palette of MI_AirshipR3_Look (24 slots, keel block [0.3266, 0.1734, 0.1457])` (= the tuned rust_red; the export's was [0.5, 0.2, 0.12]); `saved` lines: 10 on a first build, 6 (M_AirshipR3 and the 5 MIs) with the textures kept; `Talal's assets untouched`. Last run 2026-11-29 03:44: **PASS 30 / 0 FAIL / 0 WARN** (v3 in place; the v2 build of 2026-11-28 was 32 / 0 / 0). A FAIL that saved nothing may be re-run in the same session with `AS90_RERUN_SAME_SESSION = True` |
| 2 | `inbox.sh 91 Docs/Airship/scripts/ue/as_91_r3_reimport.py 1200` | `SK_Airship` (and `SKEL_Airship` only if the import touched it) | `before: 118 bones, ... slots ['M_Airship', 'M_AirshipProps'] ...`; `stored Interchange pipeline: [...use_full_precision_u_vs ... True, ... threshold_uv ... 1.52e-05]`; `SK_Airship re-imported through the Interchange manager ...: True`; `no new skeleton / physics asset`; `skeleton .../SKEL_Airship`; `skeleton unchanged: 118 bones, names / order True, parents True, rest positions within 0.0000 cm`; `sockets unchanged`; `PA_Airship kept: ... file unchanged, dirty False`; `material slots [...3 names...]`; `LOD0/1/2 build settings {use_full_precision_u_vs: True, threshold_uv: 1.52e-05, recompute_normals: False ...}`; `LOD1 imported`, `LOD2 imported`; `3 LODs`; `mesh reference skeleton unchanged: 118 bones ...`; `LOD screen sizes now [2.4, 1.93, 0.72]` (PASS, or WARN with the two numbers to type in by hand; a FAIL if the JSON route changed any other SourceModels field: then restart without saving and run with `AS91_SKIP_SCREEN_SIZES = True`); per LOD `3 sections ... source triangles 238430 / 186492 / 164688 ... UV channels 3 (want 3)`; `slots [('M_Airship', .../MI_AirshipR3_Hull), ('M_AirshipProps', .../MI_AirshipR3_Props), ('M_AirshipR3_Detail', .../MI_AirshipR3_Moving)]`; `LODn sections -> slots [0, 1, 2]`; `saved .../SK_Airship`; `PA_Airship file unchanged after the save`. Ran once, 2026-11-28: **PASS 31 / 0 FAIL / 1 WARN** (GeometryScript, expected); screen sizes [2.428, 1.928, 0.723]. Each re-save of SK_Airship adds a 160 MB LFS object: run it again only when the FBX changes |
| 3 | `inbox.sh 91b Docs/Airship/scripts/ue/as_91b_r3_hull_detail.py 900` | `Drivable/SM_AirshipR3_HullDetail`, `BP_AirshipPawn` | `imported SM_AirshipR3_HullDetail.fbx`; `LOD0/1/2 build settings {use_full_precision_u_vs: True ...}`; `3 LODs`; `Nanite True, fallback {... PERCENT_TRIANGLES ..., 1.0}`; `LOD screen sizes [2.25, 1.75, 0.66]`; `material slots [.../MI_AirshipR3_HullDetail]`; `bounds ... vs the export ...: 0.0x cm`; per LOD `source triangles 258238 / 170538 / 119664, UV channels 2`; `added a StaticMeshComponent under Mesh, renamed HullDetail: True` (or `reusing`); `HullDetail attached to Mesh`; `BP_AirshipPawn compiled: BS_UP_TO_DATE`; `BP_AirshipPawn.HullDetail {... NO_COLLISION ..., 'cast_shadow': True, 'affect_distance_field_lighting': False, attached_to_mesh: True ...}` (off since 2026-11-29: `AS91B_AFFECT_DF`, default False); `Hull bone rest at the component origin, no rotation`; `Mesh component material overrides []`; 2 `saved` lines. The INFO line about the parent socket is expected (14.3 point 4). With `AS91B_COMPONENT_ONLY = True` (component flags only, no FBX re-import): `AS91B_COMPONENT_ONLY: .../SM_AirshipR3_HullDetail kept as it is (no re-import)`, `reusing the existing HullDetail component` (INFO) and 1 `saved` line (BP_AirshipPawn). Runs: 2026-11-28 full import **PASS 26 / 0 / 0**; 2026-11-29 component only **PASS 10 / 0 / 0** |
| 4 | `inbox.sh 91c Docs/Airship/scripts/ue/as_91c_r3_turrets.py 300` | `Drivable/Turret/SM_AirshipTurret_Base`, `_Gun` | per turret `source file .../SourceArt/Airship/SM_AirshipTurret_*.fbx -> .../SourceArt/Airship/r3/SM_AirshipTurret_*.fbx` (the review fix: as_53 re-imports the stored source); as_53's own lines: `re-importing over ... (was from .../r3/...)`, `materials [.../MI_AirshipR3_Props...]`, `Nanite False`, the `turret_dims.json` bounds checks; `---- as_53 counts {... 'FAIL': 0 ...}`; since 2026-11-28 the INFO line of patch 7: turrets that carry Interchange import data go through as_53's legacy FbxFactory route (the Interchange re-import with the stored pipeline turned them 90 deg about X), so the turrets now carry FbxStaticMeshImportData (a re-run therefore prints `SM_AirshipTurret_* import data FbxStaticMeshImportData: as_53 imports the patched path .../r3/... directly` instead of the source-file line); per mesh `full-precision UVs True, UV channels 2, slots [.../MI_AirshipR3_Props], bounds vs the export 0.00 cm, render vertices 4301` (Gun 4376) `... source file .../r3/... (r3: True)`; `BP_AirshipTurret components ... no overrides`; 2 `saved` lines. Runs 2026-11-28: 2 FAIL (turrets rotated 90 deg about X, nothing saved), then patch 7: **PASS 11 / 0 / 0** |
| 5 | `inbox.sh 92 Docs/Airship/scripts/ue/as_92_r3_pa_stairs.py 300` (after as_90: it loads SK_Airship and so the MIs) | `PA_Airship` | `stairs_collision.json: 16 boxes, unique names [...]`; `json corners = centre + size + FRotator(pitch, yaw, roll): worst 0.098 cm` (since the 2026-11-29 lip fix); `Hull bone rest [0.0, 0.0, 0.0], no rotation`; `before: 35 bodies, 143 shapes, 103 on Hull (0 Stairs_* ...)` (a re-run: `159 shapes, 119 on Hull (16 Stairs_* from an earlier run)`); `bodies unchanged (35)`; `16 stair boxes on Hull, corners within 0.xxx cm of the json`; `every other shape unchanged`; `Hull body physics mode ... Kinematic`; `0 constraints`; `35 bodies / 159 shapes / 119 on Hull`; `saved .../PA_Airship`. Runs: 2026-11-28 **PASS 12 / 0 / 0**; 2026-11-29 after the lip fix **PASS 12 / 0 / 0** (the inbox call timed out at 300 s that time and the run finished minutes later: M_AirshipR3 was out of Content, so the MIs compiled their shaders without a parent; section 8) |
| 6 | restart the editor, then `inbox.sh 93 Docs/Airship/scripts/ue/as_93_r3_verify.py 600` | nothing (read-only) | PASS lines for the 5 textures (with `filter TF_TRILINEAR` on the ink pages), the material, `MI_AirshipR3_Look palette = as_90's (... 16 overridden by AS90_PALETTE ...)`, `MI_AirshipR3_Look look ... (the editor-tuned values ...) HasSilhouette True`, `MI_AirshipR3_Look silhouette ... = as_90's ... (no line on palette slots [7, 8, 9])` (as_93 reads the tuned palette, look and silhouette knobs from as_90's report since 2026-11-29) and its 4 MIs (hull `HasComic: False`), `118 bones = bones_ue.csv`, `SK_Airship's own reference skeleton ... = bones_ue.csv`, per LOD `UV channels 3`, `Nanite fallback ... PERCENT_TRIANGLES 1.0`, both turrets `source ... (r3 True)`, `sockets = as_91's record`, `3 LODs`, per LOD `3 sections`, slots, `SM_AirshipR3_HullDetail: Nanite True, 3 LODs ...`, `BP_AirshipPawn.HullDetail ...`, `BP_AirshipPawn.HullDetail affect distance field lighting False (as_91b report: False ...)`, both turrets, `PA_Airship 35 bodies / 159 shapes / 119 on Hull`, `16 stair boxes ...`, and `... unchanged vs HEAD` for Talal's 4 assets, M_AirshipDrivable, M_AirshipProps, CR_Airship, ABP_Airship, A_Airship_TestSweep and IMC_Airship. Last run 2026-11-29 04:19 (fresh editor, second run): **PASS 52 / 0 FAIL / 0 WARN** |

Expected FAILs and WARNs:
* **Ink textures at 32 x 32 right after an editor start** (as_93, and as_90's size check): a freshly loaded texture
  reports its build placeholder for about a minute. as_93's first run in a fresh editor on 2026-11-29 failed 5 texture
  lines this way and passed 52 / 0 / 0 a minute later. Re-run; the check itself is not loosened. (UE 5.8 Python exposes
  no texture-compile wait.)
* GeometryScript missing: then the triangle counts are not checked, and the other checks still hold.
* The screen-size JSON route refused in step 2: type the two numbers into the SK editor (LOD1 / LOD2 -> LOD Info ->
  Screen Size), save SK_Airship, and as_93 then passes them.
* `CR_Airship` / `ABP_Airship` dirty in memory after a load (seen in round 2; never save them from this session).

After step 5, `as_58_verify_round2.py` reports FAILs that are expected:
* the SK slots are no longer M_AirshipDrivable / M_AirshipProps;
* the turret material is MI_AirshipR3_Props;
* PA_Airship has 143 -> 159 boxes, and the stair ramps are rotated boxes.

`as_93` is the check for round 3.

## 3. Knobs in the editor

| What | Where | Default |
|---|---|---|
| the 24 palette colours (yellow, ochre, orange, rust, keel block slot 16 = rust ...) | `MI_AirshipR3_Look`, group Palette (`Pal_00_paint_yellow` ... `Pal_23_spare_23`); kept across as_90 re-runs only through `as_90`'s `AS90_PALETTE_TUNED` / `AS90_PALETTE` (slot name -> linear RGB) | since 2026-11-29: 16 slots tuned in StartupMap toward the approved renders (EXPORT_R3 15.10), the other 8 the export's (linear = Blender's values) |
| line width near / far and where it changes | `MI_AirshipR3_Look`: `InkPxNear` 2.2, `InkPxFar` 1.2, `InkFarStart` 4000, `InkFarEnd` 12000 cm, `InkMinHalfWidth` 0.2 cm | as the previews |
| ink colour, opacity | `InkColor` (#1C2230), `InkOpacity` 1 | |
| Talal's comic ink on the hull | `HasComic` switch on `MI_AirshipR3_Hull` **and** `ComicAmount` | off, 0 (v2: the switch is off, so the mask is not sampled; turn both on only after the mask's local re-bake at the base edits) |
| **look in the level's light** (v2; now 0.35 / 0.95 / 1.4 / 1, tuned in StartupMap 2026-11-28) | `MI_AirshipR3_Look`, group Look: `LitMix` (share of the base colour that takes the level's light), `ShadeLift` (emissive floor of the palette colour, the same on screen in any level: `LiftLock` 1 = through EyeAdaptationInverse), `LiftSat` (saturation of that floor: StartupMap's grade desaturates highlights to 0.72); kept across as_90 re-runs through `as_90`'s `AS90_LOOK_DEFAULT` | 0.35, 0.95, 1.4, 1 (tuned in StartupMap 2026-11-28, section 4.1.8; the offline calibration was 0.5, 0.55, 1.3, 1 = `AS90_LOOK_CALIB`; `LitMix 1, ShadeLift 0` = the v1 plain lit look) |
| **silhouette lines** (v2, the lead's call ON; Talal may still say no) | `MI_AirshipR3_Look`: switch `HasSilhouette`, `SilWidthPx`, `SilFadeStart` / `SilFadeEnd` (cm); v3: `SilSkipMask` (bit i = palette slot i gets no line; `as_90` `AS90_SIL_SKIP_SLOTS`), `SilThinStart` / `SilThinEnd` (no line where N.V changes faster than that per pixel: parts a few pixels across; `AS90_SIL_THIN`) | on (2026-11-28); 1.4 px, faded out from 6000 to 12000 cm; no line on steel 7 (stair hand rails), copper 8 and brass 9 (pipes); thin gate 0.35 .. 0.6 |
| far ink fade (v2) | `InkFadeStart` / `InkFadeEnd` (cm), `InkOpacityFar` | 20000 / 40000, 1 (= no fade; lower it if far ships crawl, section 4.1.3) |
| ink decode (must match the bake) | `InkDistMax` 12, `InkDistNeg` 2 | do not change without a re-bake |
| roughness / specular / metallic | `Roughness` 0.9 (M_Airship's), `Specular` 0.5, `Metallic` 0 | |
| props and turrets recoloured (Talal: yes, like the renders; `media/export/props_option.jpg`) | SK slot 1 and both turret meshes: `MI_AirshipR3_Props` (palette slots 17-19 = `prop_wood` / `prop_metal` / `prop_gun`, since 2026-11-29 the same colours as `wood` / `dark_metal` / `machinery`); back to paper: `AS91_KEEP_PROPS_MATERIAL = True` / `AS91C_KEEP_PROPS_MATERIAL = True` before the exec (as_93 then accepts M_AirshipProps; it reads the knob from their reports), or set slot 1 to `M_AirshipProps` by hand | recoloured |
| HullDetail distance fields (v3, perf) | `BP_AirshipPawn` -> `HullDetail` -> Affect Distance Field Lighting; `as_91b` `AS91B_AFFECT_DF` (run with `AS91B_COMPONENT_ONLY = True` to change only the component) | off (2026-11-29: -0.51 ms GPU on deck with 4 ships and Lumen GI on, -0.10 ms without Lumen; colours change by at most 5 / 255) |
| LOD distances | SK: LOD1 1.93 (30 m), LOD2 0.72 (80 m); HullDetail (only without Nanite) 1.75 / 0.66 | `AS91_LOD_DIST_M` |
| Nanite on HullDetail | `AS91B_NANITE = False` before the exec of as_91b | on |
| ink texture compression | `AS90_INK_COMPRESSION = 'TC_VECTOR_DISPLACEMENTMAP'` (8-bit uncompressed, 4 times the memory) if BC7 blocks show on the lines | `TC_BC7` |
| ink texture filtering (v2) | `AS90_INK_FILTER`: `TF_TRILINEAR` (blended mips, no anisotropy). Better if the lead adds a project group: in `Config/DefaultDeviceProfiles.ini` under `[GlobalDefaults DeviceProfile]` the line `+TextureLODGroups=(Group=TEXTUREGROUP_Project01,MinLODSize=1,MaxLODSize=16384,LODBias=0,MinMagFilter=aniso,MipFilter=linear,MipGenSettings=TMGS_SimpleAverage)`, then `AS90_INK_FILTER = 'TF_DEFAULT'`, `AS90_INK_LOD_GROUP = 'TEXTUREGROUP_PROJECT01'` (anisotropic and blended). Compare both in the chase shot | `TF_TRILINEAR` |

A value changed by hand on `MI_AirshipR3_Look` (or on M_AirshipR3's defaults) shows at once, also in PIE, and stays
until the next `as_90` run: as_90 writes every value it owns again from its knobs. To keep a change, put it into `as_90`
as well (`AS90_PALETTE_TUNED` for colours, `AS90_LOOK_DEFAULT` for the look, `AS90_SCALARS` / `AS90_SIL_SKIP_SLOTS` /
`AS90_SIL_THIN` / `AS90_SILHOUETTE` for lines), then run as_90 and as_93 (as_93 reads the expected values from as_90's
report). Palette slot numbers (for `SilSkipMask`: the sum of 2^slot): 0 paint_yellow, 1 paint_ochre, 2 paint_orange,
3 rust_red, 4 rust_dark, 5 dark_metal, 6 machinery, 7 steel, 8 copper, 9 brass, 10 bolt, 11 wood, 12 hull_paint, 13 deck,
14 recess, 15 glass, 16 keel_block, 17 prop_wood, 18 prop_metal, 19 prop_gun, 20-23 spare.

## 4. PIE checks (lean: one solo run and one listen-server run; Talal 11-27)

**What ran (2026-11-28 / 29).** Every point below ran through a runner, except where it says "by hand". The round 2 /
PR B harnesses `as_59_pie_round2.py` and `as_60_pie_mp_round2.py` are not changed: `as_95` and `as_96` exec their run
classes unchanged and add the round 3 phases. Game time runs at a fixed 30 fps (as_59 / as_60 set it), except in the
frame-time windows. Window grabs only with `xgrab_loop.sh` / `xgrab_mp.sh` (never HighResShot or Slate viewport
screenshots in this editor).

### 4.0 Runners and inbox scripts

Before any of them: the clone C++ built (`_AirshipWork_logs/build_r2.sh`, editor closed), the round 3 assets imported
(section 2), the shared lock held by airship (`_AirshipWork_logs/lock.sh take "<what>"`), no PIE, and for the shell
runners no clone editor running. The shell runners neither take nor release the lock. Before each launch they check that
no other UnrealEditor runs (Talal's: wait up to 30 min, then exit 6) and that `free -g` shows at least 9 GB available
(else exit 7). After the launch the editor's main window must be viewable (`xwininfo` "IsViewable"; else quit, relaunch
once, then exit 8). They quit with `quit_keep_lock.sh`. They write their generated wrapper files into
`_AirshipWork_logs/scratch/r3ue/` (`run_as95_insession.sh`: `scratch/r3fix/`), so that folder must exist. Start them in the
background with a log, e.g. `Docs/Airship/scripts/harness/run_r3_pie_mp.sh > _AirshipWork_logs/run_r3_pie_mp_<ts>.log 2>&1`.

| Runner (`Docs/Airship/scripts/harness/`) | What it does | Knobs (environment) | Results |
|---|---|---|---|
| `run_r3_pie_solo.sh` | sets the ini to standalone if needed; stage A: launches L_AirshipTest, `xgrab_loop.sh`, arms as_95, polls `as_59s_status.py` every 30 s (40 min cap, then `as_59x_stop.py`), quits; stage B: launches StartupMap and runs as_94 run `sm_fly_<TAG>` (board, the ship's chase camera, throttle 0.5, zoom 45 / 65 / 90 / 120 m, grabs, one perf window) | `STAGES` (default `"A B"`), `AS95_ONLY` (space-separated phase names), `TAG` | `Saved/Airship/round3_pie/` (older results are moved to `round3_pie_prev_<ts>/` first), copies in `_AirshipWork_logs/scratch/r3ue/pie_<TAG>/`; `Saved/Airship/r3views/sm_fly_<TAG>/` |
| `run_as95_insession.sh` | as_95 in an editor that already runs with L_AirshipTest open and no PIE: no launch, quit or lock handling | `AS95_ONLY` | `Saved/Airship/round3_pie/` |
| `run_r3_pie_mp.sh` | sets the ini to listen 2 (the editor must be closed), launches L_AirshipTest, `xgrab_mp.sh`, arms as_96, polls `as_60s_status.py` every 30 s (60 min cap, then `as_60x_stop.py`), quits and sets the ini back to standalone (an exit trap) | `AS96_ONLY`, `TAG` | `Saved/Airship/round3_mp/` |

These three are copies of the runners that ran (`_AirshipWork_logs/scratch/r3ue/` and `r3fix/`).

**as_95_r3_pie_solo.py** (solo, one standalone PIE in L_AirshipTest). Wrapper: `AS59_ONLY = ()`, `AS59_SCHEME = 3`,
`AS59_AIM_SCHEME = 0`, `AS59_DRIFT_SCHEMES = (3, 1, 0)`, `AS95_ONLY = (...)`, then `exec` the file;
`inbox.sh 59 <wrapper> 180` must print `RESULT: ARMED`. Status `inbox.sh 59s Docs/Airship/scripts/ue/as_59s_status.py 60`,
stop `inbox.sh 59x Docs/Airship/scripts/ue/as_59x_stop.py 60`. Phases in order: `settle`, `spawn2`, `board`, `t1_port`,
`r3_exit`, `t5_cannon`, `t6_hit`, `t6_turret`, `t6_own`, `t5_turret`, `r3_dismount`, `t3_bullets`, `t8_helm`, `t8_walk`,
`r3_stairs`, `r3_stairs_fly`, `r3_fanback`, `r3_flyperf` (about 165 game s). `AS95_ONLY` keeps settle / spawn2 / board and
the phases it names. For the stairs and the fan backs: `AS95_ONLY='r3_dismount r3_stairs r3_stairs_fly r3_fanback'`
(r3_dismount first: it puts the player on the start platform). Report `Saved/Airship/round3_pie/r2_report.txt` and
`r2_result.json` (per-frame stair tracks under `r3`); grabs `round3_pie/xgrab/`.

**as_96_r3_pie_mp.py** (listen server, 2 players in one process, L_AirshipTest). Wrapper: `AS60_ONLY = ()`,
`AS60_LAG_MS = 100.0` (not used: as_60's g2_ lag phases are not in this subset), `AS60_SCHEME = 3`, `AS60_AIM_SCHEME = 0`,
`AS60_CRUISE_THROTTLE = 1.0`, `AS96_ONLY = (...)`, `AS96_NO_GRABS = False`, then `exec` the file; `inbox.sh 60 <wrapper> 180`.
Status / stop: `as_60s_status.py` / `as_60x_stop.py` (the run object is `AS60_RUN`; an active as_60 run is never
replaced). Phases: `settle`, `spawn2`, `g1_board`, `g1_mount`, `g1_aim`, `g1_fire`, `r3_cannongrab`, `g1_exit`,
`g1_turret`, `r3_gungrab`, `r3_look`, `r3_stairs_fly`, `g4_setup`, `g4_hull`, `g4_bullet` (about 172 game s).
`AS96_ONLY` keeps settle / spawn2 (plus g1_board or g4_setup when a phase of that group is named). The fix round ran
`AS96_ONLY='r3_look r3_stairs_fly'`. Report `Saved/Airship/round3_mp/r2mp_report.txt` and `r2mp_result.json`; grabs
`round3_mp/xgrab/` (host `x_*_main.png`, client `x_*_client.png`).

**as_94_r3_views.py** (fixed views, frame times, look tuning). A config .py sets `R3V_CFG = {'run': '<name>', 'steps':
[...], ...}` and execs as_94; `inbox.sh 94 <config> 120` returns at once. Status `Saved/Airship/r3views/<run>/status.txt`,
report `report.json`, a `done` file at the end; `touch .../<run>/abort` stops it (PIE ends, TEMP actors removed). Run
`xgrab_loop.sh Saved/Airship/r3views/xgrab` in the background for `grab` steps. Steps: `('view', label, spec)`,
`('wait', s)`, `('grab', label)`, `('perf', label, s)` (csvprofile with `r.GPUCsvStatsEnabled 1`), `('fleet', [[x, y, z,
dyaw], ...])`, `('mi', {name: value or [r, g, b]})`, `('mifile', path, timeout)`, `('idpass', label)` (palette ID grabs),
`('comp', name, {prop: value})`, `('cmd', text)`, `('board',)`, `('chase',)`, `('zoom', cm)`, `('shaders', max_s)` (waits
until no ShaderCompileWorker ran for 8 s). Config keys: `main_near`, `spawn_main`, `main_at` (`'yaw': 'moon'` turns the
bow toward the moon), `warm`, `clear_widgets`, `hide_pawn`, `hide_debug_lines` (MyPlayerController2 draws a yellow debug
arrow every frame), `pin_main` (StartupMap: an unpiloted spawned ship drops to the lane and cruises off), `cam_in_pie`
(the TEMP camera is summoned in the PIE world, so the editor level stays clean and maps can be switched with
`load_level`). The views used for every frame-time number (hull cm; az 0 = bow, 180 = stern, -90 = port):

```
V_CHASE65 = {'target': [0, 0, 900], 'az': 180, 'el': 15, 'dist': 6500, 'fov': 85}
V_DECK_EYE = {'cam': [-250, -63, 400], 'look': [850, -63, 470], 'fov': 75}
FLEET = [[2500, -3000, 0, 0], [2500, 3000, 0, 0], [6000, 0, 1500, 0]]     # 3 more ships, hull-space offsets
steps = [('view', 'chase65', V_CHASE65), ('shaders', 600), ('wait', 8), ('perf', 'chase65_solo', 12), ...]
```

The run configs, `views_common.py` / `views_fix.py`, the CSV summary `csvsum.py` and the palette decoder `idsplit.py`
are scratch tools in `_AirshipWork_logs/scratch/r3ue/` and `r3fix/` (not in the repo). Frame-time method: csvprofile 12 s
per view, the first 2 s dropped, medians; PIE viewport 2987 x 1190, TSR. Console variables set inside PIE stay set in the
editor afterwards: reset them (or restart) before a "without" measurement.

**L_AirshipTest positions** (for runs that fly; as_59 / as_60 constants): ship 1 spawns at SPAWN (0, 2500, 1600); ship 2
parks at PARK2 (0, 40000, 1600). The cannon walls span x -3000 .. 3000: the port wall near y -9500 (its face, T2.2's aim
point, at y -9300) and `AS_CannonWall_Stbd` at y 14300 .. 14700. A ship that leaves SPAWN heading +X and turns hard runs
into them (listen run 2 hit the starboard wall at 61 m/s, then ship 2). So as_96 starts the stairs flight heading -X
(`FLY_YAW 180`), stops each turn after 90 deg (`TURN_CAP_DEG`) and puts ship 2 for the look views at LOOK2
(-15000, 6000, 1600). The map is empty toward -X of the walls.

### 4.1 Solo (Standalone, 1 player, `L_AirshipTest`)

Final result (`r3_pie_solo.json`): **38 PASS / 0 FAIL / 4 INFO** (the latest run of each check: run 1 full, re-run 1
for T3.3, re-run 3 after the lip fix for R3.1-R3.9).

1. **Regression subset (as_95, as_59's own phase code):** `t1_port`, `t5_cannon`, `t6_hit`, `t6_turret`, `t6_own`,
   `t5_turret`, `t3_bullets`, `t8_helm`, `t8_walk`. `t6_hit` and `t6_own` are in because `t6_turret` and `t5_turret`
   depend on them. Two glue phases stand in for full-run phases this subset leaves out: `r3_exit` (the pilot leaves the
   helm) and `r3_dismount` (the gunner leaves the turret and is put on the start platform). Expected: PASS for T6.1,
   ship 2 set-up, boarding, T1.1, T2.1, T2.2, T5.9a, T5.14, T5.9, T5.10, T5.8, T6.4, T6.8, T6.9, T6.5, T5.6, T5.7,
   T3.1-T3.3, T8.2-T8.9, T10.1; INFO T1.3, T5.16a, T5.16b. Ran: 29 PASS + 3 INFO in run 1; T3.3 failed on the harness
   (the player still rode ship 1 when t3_bullets teleported it) and passed in re-run 1 after r3_dismount was fixed. This
   is what proves the skeleton, sockets and PA survived. (Running `as_59` alone with a subset `AS59_ONLY` misses the
   t6_hit / t6_own / exit dependencies: use as_95.)
2. **Stairs (as_95 `r3_stairs` parked, `r3_stairs_fly` flying at 30-50 m/s):** the player walks with his own IA_Move
   (nothing teleported) from the main deck at hull (220, -63) up flight 1, the landing and flight 2 onto the turret deck
   (1200, -63) and back down. Limits (never loosened): at most 22.5 cm z per frame (the ramp itself gives 14.6), walking
   on every frame, the CMC floor walkable within 5 cm on the ship's Mesh, never stuck, arrival at the deck heights. Also
   a jump on flight 1 (R3.3: up at least 40 cm, no slide), the hand rails (R3.4: pushing sideways stops at the rails'
   inner faces, y -137 / 11) and the two aft guard rails of the turret deck (R3.5: x at most 1100). Result after the
   2026-11-29 lip fix: all PASS; the largest step per frame 14.6 cm parked, 12.7 / 14.1 cm flying (before the fix:
   23.7 / 25.1 parked, a FAIL on the 10.9 cm lip). By hand (optional): `show Collision` shows the 16 boxes.
3. **Fly with the chase camera (as_94 run `sm_fly`, `run_r3_pie_solo.sh` stage B, StartupMap):** about 100 s at 44-49 m/s,
   grabs at 56, 76, 101 and 130 m and in a turn at 62 m: the plate lines stay thin and navy, with no breaks or doubling,
   and no navy wash at 130 m (`media/ue/r3ue_fly_*`). **Still by hand (Talal, live):** each window grab takes 7-8 s, so
   these were not checked:
   * **shimmer / crawl** frame to frame: fly two ships past each other at 80-120 m and watch the Z7 gantry, the stairs
     and the hull side of the other ship. If the lines crawl: `InkPxFar` 1.6-2.0, or `InkOpacityFar` 0.5 with
     `InkFadeStart` 8000 / `InkFadeEnd` 15000 (cm), or repack the Z7 sub-page with 6-8 px margins (r3_prep);
   * **LOD pops** at 30 m and 80 m (`ShowFlag.LODColoration 1`), and with boost (FOV 107: switches at about 20 m and
     55 m);
   * **far ships** 200-300 m away: no navy wash over the yellow (checked to 130 m only);
   * **mip filtering:** at 40-120 m the line width must not jump as the ship moves through mip boundaries; compare
     `TF_TRILINEAR` with the Project01 group (section 3) once.
4. **Fans from behind:** collision by as_95 `r3_fanback`: Visibility lines from 30 m behind each fan hit the
   Turbine_L / Turbine_R box of PA_Airship at its aft face, 0.0 cm off (R3.8), and test bullets from behind register -3
   each (R3.9). Look: `r3ue_fans_from_behind_startupmap.jpg`, `r3ue_fan_close_L_startupmap.jpg` (open fan backs, collar,
   cuffs, steel tip caps, no gap to HullDetail). The spinning blades were not judged in motion.
5. **Frame time vs before (as_94, L_AirshipTest, `r3_perf.json`):** runs `base_perf` (the round 2 ship, before the
   import), `after_test` (after the import), `ltfix` (the same again on 2026-11-29), `ltlumen` (Lumen GI on, HullDetail
   distance fields A/B, HullDetail hidden), `ltui` (the ship hidden: game-thread check); views chase 65 m and deck eye,
   1 and 4 ships; plus as_95 `r3_flyperf` (flying with the ship's own chase camera, solo and 4 ships). Flag a GPU
   increase over 10 %: the deck view is over it (+11.2 % solo, +16.7 % with 4 ships, no Lumen); the chase views and the
   flying views are under it. ShadowDepths is the largest part on deck (RESULTS_R3.md section 5).
6. **Nanite fallback (done 2026-11-29, `r3ue_fix_nanite0_l_airshiptest.jpg`):** with `r.Nanite 0` HullDetail switches to
   its LODs, sits on the hull and looks the same at 5 m and 50 m (fallback PercentTriangles 1.0). Then `r.Nanite 1`.
7. **Death and wreck (done 2026-11-29, `Aura.Airship.Kill`, `r3ue_fix_wreck_l_airshiptest.jpg`):** HullDetail stays on
   the wreck (it is attached to the Mesh component, which the wreck keeps), and the fans fall with their own details.
8. **StartupMap look (review findings 1 and 2; done):** StartupMap is the match level (moon 2.24 lux (125,160,255), sky
   light 0.7 x (73,203,255), the V2.1 grade). as_94 spawned a ship, pinned it 30 m above the player start with the bow
   toward the moon (`main_at {'player+': [...], 'yaw': 'moon'}`, `pin_main`), hid the pawn and the debug lines, and never
   saved the map.
   * 2026-11-28, look scalars, 3 rounds: the hull must read **golden yellow, not green or lemon-cream**, the rust **rust,
     not slate grey**. Final `LitMix 0.35`, `ShadeLift 0.95`, `LiftSat 1.4` (EXPORT_R3 15.9).
   * 2026-11-29, palette, 2 measured rounds: `idpass` palette ID grabs (black / white / bits 0-4 of the slot index) give
     a slot per pixel (`idsplit.py`); the median screen colour of every slot over 7 views is steered toward targets taken
     from the approved renders (paints, rust, wood, brass, copper: the palette's sRGB x 0.85; dark and grey metals and
     recess x (0.75, 0.76, 0.80); deck x 1.0; steel not tuned, Talal keeps the hand rails light). Mean dE76 16.1 -> 3.8
     (EXPORT_R3 15.10). Values in `as_90` `AS90_PALETTE_TUNED`.
   * Then one daylight check in L_AirshipTest (`r3ue_fix_daylight_l_airshiptest.jpg`): golden yellow, brick rust, no
     cream wash.
   Tuning recipe for a next round: too pale or lemon -> lower `ShadeLift` by 0.05 and raise `LiftSat` by 0.1; too dark or
   green -> raise `ShadeLift`; flat shading -> raise `LitMix`; too much cyan in the shade -> lower `LitMix`; one slot off
   -> its `Pal_*` colour (and `AS90_PALETTE_TUNED`).

### 4.2 Listen server (2 players: `run_r3_pie_mp.sh`, which sets `listen 2` and back)

Final result (`r3_pie_mp.json`): **20 PASS / 1 FAIL / 3 INFO**. The FAIL is R3L.6 and is **accepted** (the lead's call
L2, no change): one movement correction of 1.763 cm, against UE's default limit of 1.73 cm, while the client walked down
flight 1 with the ship at 48 m/s; the client's own track shows no jump. This run took place before the 2026-11-29 fixes
(lip fix, palette, silhouette mask, HullDetail distance fields) and was not repeated (lean rule); its R3L.2 probe already
read the top step at x 1050 at z 655.0, the height the fixed box keeps.

1. **Same ship on both machines (as_96 `r3_look`):** R3L.1, every mesh component of both ships and their turrets has the
   same mesh, materials, visibility, LOD set-up and bounds on server and client, none on an engine material (the
   editor-only CameraProxyMeshComponent is skipped); R3L.2, 12 Mesh line traces on the client's copy (stairs, decks, hull
   side, landing hand rail, both fan backs) hit the same boxes as on the server, 0.0 cm apart. Grabs of both windows at
   50 m and 120 m, plain and with `ShowFlag.LODColoration 1` (a global show flag: VIEWMODE through the client's
   controller is ignored, it has no cheat manager): LOD1 at 53-67 m, LOD2 at 90-123 m on each window.
2. **The client walks the stairs while the host flies (`r3_stairs_fly`, R3L.3 / R3L.4):** at most 22.5 cm z / 45 cm xy
   per frame; standing, the two copies at most 10 cm apart and drifting at most 30 cm (the server copy measured from
   0.3 s into the stand, when it has finished replaying the walk). PASS: 15.3 / 20.9 cm z per frame.
3. **The client mans a cannon and a turret and fires (as_60's g1_ subset):** T5.1 (F mounts L1 in 0.07 s), T5.14,
   fix 6.1, T5.3 (aim within 0.002 deg), T5.4 (one ball, recoil and muzzle FX on both), T5.10, T5.8, T5.6 (11 server
   shots, 11 client tracers), turret aim T5.3. All PASS.
4. **The client rides through turns (R3L.5, grabs R3L.7):** two turns of 90 deg (steer 0.7, up to 56 m/s, 12.6 deg roll),
   the client on the turret deck, then on the main deck: drift at most 20.8 cm (limit 30), copies at most 1.6 cm apart.
   Corrections are counted with `p.NetShowCorrections 1` (R3L.6, above). R3L.8: ship 1's health unchanged over the flight
   (the route hit nothing).
5. **`stat unit` on both windows once**, sent once through the host's controller (sent through both it toggles twice and
   shows nowhere): host / client GPU about 34.6 / 34.8 ms with one process drawing two windows (a rough check only).
6. Also (as_60's g4_ subset): the host's gun hits the client's ship on its PA boxes, -9 on both machines, crew share 2.25;
   a sentinel test bullet into its hull side, -3 on both.

Not covered: 100 ms lag (as_60's g2_ phases), late join (not possible in PIE), the client firing at the host's ship.

## 5. What was captured for Talal

All captures are window grabs (`xgrab_loop.sh` / `xgrab_mp.sh`), put together offline into captioned sheets in
`Docs/Airship/round3/media/ue/` (1600 px). The `r3ue_fix_*` sheets show the current state (tuned palette, silhouette v3);
the older `r3ue_*` sheets of the import, solo and listen runs show the palette and silhouette before the 2026-11-29 fixes.
Raw grabs: `Saved/Airship/r3views/xgrab/`, `round3_pie/xgrab/`, `round3_mp/xgrab/`.

| Planned shot | Taken as | Compare with |
|---|---|---|
| side | `r3ue_side70_startupmap.jpg`; current: `r3ue_fix_colours_startupmap_a.jpg`, `r3ue_fix_silhouette_far_ab.jpg`, daylight `r3ue_fix_daylight_l_airshiptest.jpg` | `side_toon_after.jpg`, `side_baked.jpg` |
| q34_fp | `r3ue_q34_daylight_l_airshiptest.jpg`; current: `r3ue_fix_vs_renders.jpg`, `r3ue_fix_colours_startupmap_a.jpg`, `r3ue_fix_startupmap_lumen.jpg` | `q34_fp_*` |
| talal_back | `r3ue_fans_from_behind_startupmap.jpg`; current: `r3ue_fix_colours_startupmap_a.jpg` (from behind, above) | `talal_back_*` |
| deck_eye | `r3ue_deck_eye_startupmap.jpg`; current: `r3ue_fix_vs_renders.jpg` | `deck_eye_*` |
| stairs_close | `r3ue_stairs_startupmap.jpg`, `r3ue_stairs_top_scenecapture.jpg`; current: `r3ue_fix_vs_renders.jpg`, `r3ue_fix_silhouette_rails_pipes_ab.jpg` | `stairs_close_*` |
| fan_close_L | `r3ue_fan_close_L_startupmap.jpg`; current: `r3ue_fix_vs_renders.jpg` (port fan) | `fan_close_L_*` |
| keel_low | `r3ue_fix_keel_low.jpg` (StartupMap before / after, daylight, the render) | `keel_low_*` |
| chase | `r3ue_chase65_startupmap.jpg`, `r3ue_fly_chase56m` / `76m` / `101m` / `130m_startupmap.jpg`, `r3ue_fly_turn62m_startupmap.jpg`, `r3ue_fly_ink_zoom_startupmap.jpg`, `r3ue_fly_chase_l_airshiptest.jpg` | `media/export/spike_chase.jpg` |
| fleet | `r3ue_fly_chase_fleet4_l_airshiptest.jpg` (4 ships, chase camera) | - |
| LOD1 / LOD2 | `r3ue_mp_lodcolor50m.jpg`, `r3ue_mp_lodcolor120m.jpg` (both windows) | `*_baked_lod1.jpg` |
| silhouette A/B | `r3ue_rails_silhouette_ab.jpg` (2.4 / 1.4 px / off, 2026-11-28); `r3ue_fix_silhouette_rails_pipes_ab.jpg` (4-6 m), `r3ue_fix_silhouette_far_ab.jpg` (50-70 m) | `media/export/silhouette_option.jpg` |
| Lumen, perf A/B | `r3ue_fix_startupmap_lumen.jpg`, `r3ue_fix_hulldetail_df_ab_lumen.jpg` | - |
| fallback, wreck | `r3ue_fix_nanite0_l_airshiptest.jpg`, `r3ue_fix_wreck_l_airshiptest.jpg` | - |
| listen server | `r3ue_mp_gunner_cannon.jpg`, `_gunner_turret`, `_look50m`, `_look120m`, `_statunit`, `_ride_turret_deck`, `_ride_main_deck` (host and client windows side by side) | - |

Not taken: `pilot_45`, `far` (200-300 m; the flight reached 130 m), `chase, stern in shadow` as its own sheet (the
StartupMap views fly toward the moon), and `props A/B` (not needed: Talal said yes to the recolour). There is no in-game
side-by-side with the Burrower.

What differs from the previews (as seen in these captures):
* **Silhouettes:** on (the lead's call) at 1.4 px on the fans, pods and hull; the light steel hand rails and the copper /
  brass pipes have none (they dashed or went ragged), and parts only a few pixels across have none.
* **Lighting:** the look scalars keep the shaded yellow golden in StartupMap; with Lumen GI on (settings GI High) the
  ship reads lighter and paler (`r3ue_fix_startupmap_lumen.jpg`): the colours are tuned for the game's default GI.
* **Ink against the world:** the ship's ink is #1C2230 at full opacity; the world's V2.1 ink is #003E77 and fades with
  distance. At 100 m+ the ship's lines may look darker and harder than the platforms: `InkColor` and the far fade are
  the knobs (a note, not a change: #1C2230 is Talal's comic ink).
* **Plate sides:** they turn from colour to ink beyond about 15 m.
* **Harness marks:** the thin yellow line in the L_AirshipTest grabs is MyPlayerController2's debug arrow, not the ship.

## 6. If something goes wrong

| Symptom | Likely cause | What to do |
|---|---|---|
| lines dashed or doubled along seams up close | half-float UVs or a weld | `as_93`'s build-settings lines must show `use_full_precision_u_vs True` and `threshold_uv 1.53e-05` on every SK LOD and on HullDetail's LODs |
| blocky or blotchy lines | BC7 on the distance field | `AS90_INK_COMPRESSION = 'TC_VECTOR_DISPLACEMENTMAP'`, then re-run as_90 (only the textures change) |
| line width jumps while flying at 40-120 m | nearest-mip sampling (TEXTUREGROUP_World) | as_93's texture lines must show `filter TF_TRILINEAR` (or the Project01 group) |
| lines on Talal's curved hull wobble by a pixel up close | Unreal triangulated some quads along the other diagonal than the bake (measured offline: at most 1-2 px on a few hundred SM_Airship quads at 5 m, `export_tri_check.json`) | if it shows: triangulate SM_Airship from Blender's loop triangles before export (EXPORT_R3 15.4) |
| ship green / grey in StartupMap | v1 look (LitMix 1, ShadeLift 0) | `MI_AirshipR3_Look` look values (section 4.1.8) |
| the turrets keep the paper look and have 1 UV channel | as_53 re-imported round 2's FBX (pass-1 as_91c) | the v2 as_91c re-points the source first; its lines must show `source ... r3` |
| magenta faces | a palette index on a spare slot | report the face; the export's colour check had 0 such pixels |
| black or wrong colours on the props or turrets | a UV1 palette index missing (round 2 meshes still in place) | re-run as_91 / as_91c, and check `UV channels 2/3` |
| HullDetail shifted against the hull | the Hull bone moved (it should not), or the component is not under Mesh | as_93's `Hull bone rest` and `BP_AirshipPawn.HullDetail` lines; set "Parent Socket: Hull" by hand |
| players fall through the stairs | as_11 ran after as_92 | re-run as_92 |
| SK re-import refused or slots wrong | the stored Interchange pipeline | restart, restore `backup_r3/<stamp>_as_91`, run as_91 again; the as_91 report lists the import data type and the stored pipeline values |
| as_91c: turret bounds FAIL by 145 cm / 15 cm, base bottom at z -42 (seen 2026-11-28) | the Interchange re-import with the turrets' stored pipeline (`bake_meshes` False) drops the Y-up to Z-up conversion: both meshes come in rotated 90 deg about X; editing the stored pipeline has no effect | patch 7 (in as_91c since 2026-11-28) sends them through as_53's legacy FbxFactory route; nothing was saved by the FAIL runs |
| as_90 crashes on the comment box (seen 2026-11-28) | UE 5.8 Python does not expose `MaterialExpressionComment.size_x` | wrapped in try / except since then; restart the editor and re-run |
| as_93 / as_90: ink textures read `[32, 32]` | the editor started less than a minute ago: the textures still show their build placeholder | wait a minute and re-run (section 2, expected FAILs) |
| an inbox call times out, then the script finishes minutes later | an MI whose parent material is missing (M_AirshipR3 moved out for a rebuild) compiles its shaders synchronously, about 3.5 min per MI | run as_90 first in that session, before anything loads SK_Airship or BP_AirshipPawn (section 8) |
| a run ignores a knob you set, or uses one from an earlier run | the inbox keeps ONE Python namespace for the editor session: a knob read with `globals().pop()` and assigned under the same name comes back on the next run | as_90 and as_91b clear their knobs at the end; for the others set every knob explicitly in the wrapper (the runners do) or restart |
| a "without Lumen" (or any A/B) measurement looks like the "with" one | console variables set inside PIE stay set in the editor after PIE | reset them by console (or restart) before the next run |
| `r.DynamicGlobalIlluminationMethod 1` changes nothing in the frame time | the game's settings allow Lumen only at GI / reflection quality >= 2 | send the full Lumen set of section 1.5 |
| the editor freezes with a dead inbox | its window sits on a hidden i3 workspace | the runners check `xwininfo` "IsViewable" after a launch, quit and relaunch once, then stop (exit 8) |

## 7. Review fixes (2026-11-28)

A review of the export run found two blocking problems and several smaller ones. Everything was fixed in the scripts
above and checked offline before the editor stage; the editor stage then ran them (2026-11-28 / 29, section 8 for what
changed after). The evidence and the renders are in EXPORT_R3.md section 15.

| # | Finding | Verdict | What changed for this stage |
|---|---|---|---|
| 1 | StartupMap's blue moon and cyan sky light turn the plain lit yellow green and the rust grey; the captures were planned only in L_AirshipTest | **real** (the UE 5.8 display model predicts the shaded hull at sRGB (0,56,39): teal) | M_AirshipR3 v2: `LitMix`, `ShadeLift`, `LiftSat`, `LiftLock` (section 3); StartupMap check and tuning (4.1.8); main captures in StartupMap (5) |
| 2 | shaded faces olive even in neutral light, lit yellow can wash to cream | **real** | the same knobs; L_AirshipTest check in 4.1.8 |
| 3 | no silhouettes on round parts | real (known gap) | `HasSilhouette` switch, off by default then; ON on MI_AirshipR3_Look since the editor stage (the lead's call), with the v3 thin-part mask (section 8) |
| 4 | ink shimmer at 65-120 m | plausible, a PIE check | shimmer test (4.1.3), far fade knobs (3) |
| 5 | props and turrets recoloured without Talal's yes | **real** (process) | question to Talal with `props_option.jpg` (his answer: yes, like the renders); revert knobs, as_93 accepts them (3) |
| 6 | as_91c re-imported round 2's turret FBX | **real** (both turret assets carry Interchange data pointing at `SourceArt/Airship/SM_AirshipTurret_*.fbx`) | as_91c re-points the source to `r3/` first and checks it after (step 4) |
| 7 | far ships get a navy tint | **real** (45 % ink at 200 m on texels with no line) | v2 `R3InkLine`: the band ends at InkDistMax; far shot (5) |
| 8 | ink textures sample the nearest mip | **real** (World group: MipFilter=point, Vulkan NEAREST) | `filter TF_TRILINEAR` (or a Project01 group), as_93 checks it |
| 9 | HasComic on for the hull MI with ComicAmount 0 | **real** | off by default |
| 10 | screen-size JSON route only WARNs when other fields changed | **real** | FAIL, nothing saved; `AS91_SKIP_SCREEN_SIZES` (step 2) |
| 11 | no UV-channel check on the SK | **real** (`get_num_uv_channels` is not a USkeletalMesh function) | GeometryScript `get_num_uv_sets`, 3 per LOD, in as_91 and as_93 |
| nits | hull rivet halo; Nanite fallback; mesh reference skeleton; do-not-run list; as_93 and the keep knobs; budget notes | real | hull dots 1.2 cm (re-baked hull page), fallback PercentTriangles 1.0, SkeletonModifier check in as_91 / as_93, list in 1.4, budget in 1.5 |
| nits | keel-block scribbles; triangulation; ink colour vs the world | measured / noted | not changed (EXPORT_R3 15.4); ink colour noted in 5 |

## 8. Editor-stage fixes (2026-11-29)

After the import, solo and listen runs and their review (evidence and numbers: EXPORT_R3.md 15.10):

| Call | What changed | Result |
|---|---|---|
| L1 stairs lip | `stairs_collision.json` `Stairs_TopStep` x 1050 .. 1065, `Stairs_Landing` x 660 .. 815; generator edited; as_92 | as_92 12/0/0; as_95 re-run 12 PASS / 0 FAIL (largest step 14.6 cm parked, was 25.1); solo 38 PASS / 0 FAIL / 4 INFO |
| L2 R3L.6 | none (accepted): one 1.763 cm correction walking down at 48 m/s, UE's default limit 1.73 cm | stays FAIL in `r3_pie_mp.json` (20 / 1 / 3) |
| L3 silhouette | M_AirshipR3 v3: `SilSkipMask` 896 (steel rails, copper / brass pipes), thin gate 0.35 .. 0.6; HasSilhouette on | rails and pipes clean, fans / pods / hull keep the line |
| L4 colours | 16 palette slots tuned in StartupMap (2 measured rounds), `AS90_PALETTE_TUNED`; look scalars unchanged | mean dE 16.1 -> 3.8 to the render targets; daylight 18.0 -> 10.8 |
| L5 perf | HullDetail Affect Distance Field Lighting off (as_91b); Lumen measured with GI quality High | -0.51 ms on deck with 4 ships (Lumen); see r3_perf.json `lumen` / `fixes` |

Re-run order after these changes: as_92 (if the json changes), as_90 (in place on v3), as_91b with
`AS91B_COMPONENT_ONLY = True` (component flags only), then restart and as_93 (run it again if the ink textures read
32 x 32: they are still building). A v2 M_AirshipR3 must be moved out of Content with the editor closed before as_90
builds v3 (as_90 says so). Load nothing that uses the ship (SK_Airship, BP_AirshipPawn, a map with a ship) before as_90 in
that session: an MI whose parent is missing compiles its shaders synchronously (minutes per MI).

Results of that re-run order (2026-11-29): as_92 PASS 12 / 0 / 0, as_90 PASS 30 / 0 / 0 (16 palette overrides, mask 896),
as_91b PASS 10 / 0 / 0 (component only), as_93 PASS 52 / 0 / 0 (second run in a fresh editor; the first read 5 textures
at 32 x 32). The stairs and fan-back re-run of as_95: 12 PASS / 0 FAIL / 1 WARN (T10.1: this subset sends none of the
commands it counts; it passed in the full run). Also done in that session: `r.Nanite 0` (4.1.6), death and wreck (4.1.7),
the keel_low grab, the Lumen measurements (section 1.5) and the game-thread breakdown: the +1.7 to 2.1 ms after the
import is mostly the editor's own Slate UI tick (`Exclusive/GameThread/UI`, the same with the ship hidden); the ship's
own share is about 0.25 ms per ship (Animation and SyncBodies). Not changed.

Not re-run after these changes: the listen-server session (4.2) and the as_95 regression subset (lean rule; the fixes
touch only the stair boxes, material values and one component flag).
