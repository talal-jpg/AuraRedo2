# Airship round 3: results (the detailed ship in the game)

Round 3 replaces the low-poly drivable airship with a detailed one. It keeps the same shape, has burrower-level detail
and the yellow and rust of the approved renders, and adds stairs to the turret deck and open fan backs. This page is for
Talal. It covers what changed for the player, the in-game captures, the test results, the frame time, the knobs, and
what is left.

**Branch:** `claude/project-thread-0emzt1`, on top of redo3 f25622e (PR #20 and PR #21). It holds the Blender and
export work (commit 79701e4) and the editor stage described here.

**Related docs (all in `Docs/Airship/round3/`):**

* The runbook of the editor stage: `EDITOR_STAGE_R3.md` (what ran, how to run it again, the expected prints).
* The export and its evidence: `EXPORT_R3.md` (section 14: the files; 15.9: the look tuning; 15.10: the editor-stage
  fixes).
* The Blender detail pass: `FULL.md`, `ZONES.md`, `ZONE1.md` to `ZONE_7.md`.
* The numbers: `r3_perf.json`, `r3_pie_solo.json`, `r3_pie_mp.json`.

Contents

1. What changed for the player
2. How to see it
3. Captures from the game
4. Test results
5. Performance
6. Knobs
7. Not tested
8. Open items
9. Questions for you
10. Files

---

## 1. What changed for the player

Your ask: "the ship right now is too low poly. keep the general shape of the ship but have the same level of details as
the burrower ... but take the type and shape of details from the reference image 1."

| What you asked | What the game has now |
|---|---|
| Same shape, more detail: burrower level, zone 1 density, the kind of details of reference 1 | The outline is round 2's. Every zone now has dense plates, bays, hatches, pipes, rivet dots and thin navy plate lines. Up close the ship has 238,430 skinned triangles (round 2: 104,730) plus 258,238 in the hull details, which are one Nanite mesh. The skinned part drops to 186k triangles at 30 m and 165k at 80 m. |
| Yellow and rust | Golden yellow hull, brick rust, beige deck, charcoal metal, orange fan housings. The colours were tuned in StartupMap against the approved renders (`media/ue/r3ue_fix_vs_renders.jpg`). |
| Stairs where they look best | Two flights with a landing, from the main deck up to the turret deck with the two machine guns. You can walk up and down parked or in flight, and so can a friend in a two-player game. |
| Open fan backs | From behind you see into the fans: stator, hub and blades. The fan collision did not change, so shots from behind still hit the fan. |
| Keel block rust ("1. yes") | The block under the bow is rust (`media/ue/r3ue_fix_keel_low.jpg`). |
| Blade collar and tip caps ("2. yes") | A rust collar ring round each hub, a cuff on every blade and a steel cap on every blade tip. From behind the caps read as a light ring. |
| Steel stair hand rails ("3. make them steel") | Light steel top rails on both flights and the landing. They stay light, as you chose. |
| Cannons, helm and turrets recoloured like the renders (yes) | They use the ship's palette now: wood, charcoal metal and grey machinery. |
| Clean outlines only (comic ink at 0) | Thin navy plate lines and no comic scribbles. The outline round the round parts (fans, pods, hull) is on. The thin hand rails and pipes get no outline, because there it came out dashed. One switch turns all outlines off. |

Nothing else in gameplay changed. The controls, health, guns and collision are as before, apart from the 16 new stair
boxes. There is no C++ change in this round.

## 2. How to see it

* **In the match level:** open StartupMap and press Play (standalone). Practice starts. Get onto team 0's ship, or type
  `Aura.Airship.Board 0` in the console to take its helm.
* **The stairs:** from the helm, walk forward along the main deck about 10 m. The stairs are just left of the centre
  line and lead up to the turret deck.
* **Daylight:** `/Game/Assets/MyShip/Drivable/Maps/L_AirshipTest`. In any other map, `Aura.Airship.Spawn` puts a ship in
  front of you.
* **Two players:** Play As Listen Server with 2 players.
* **Useful console commands:** `ShowFlag.LODColoration 1` shows which LOD is in use. `r.Nanite 0` shows the fallback.
  `Aura.Airship.Kill` sinks your ship.

## 3. Captures from the game

All captures are window grabs from PIE, put together into captioned sheets in `media/ue/`. The `r3ue_fix_*` sheets show
the ship as it is now. The other sheets come from the first runs, before the palette and outline fixes of 2026-11-29.

**The ship as it is now**

| Sheet | What it shows |
|---|---|
| [r3ue_fix_vs_renders.jpg](media/ue/r3ue_fix_vs_renders.jpg) | StartupMap next to the approved renders: three-quarter view at 50 m, the stairs, the deck at eye height, the port fan. |
| [r3ue_fix_colours_startupmap_a.jpg](media/ue/r3ue_fix_colours_startupmap_a.jpg), [_b](media/ue/r3ue_fix_colours_startupmap_b.jpg) | StartupMap colours before and after the palette tuning. |
| [r3ue_fix_daylight_l_airshiptest.jpg](media/ue/r3ue_fix_daylight_l_airshiptest.jpg) | Daylight in L_AirshipTest: side at 70 m, three-quarter at 50 m, the stairs, the port fan. |
| [r3ue_fix_keel_low.jpg](media/ue/r3ue_fix_keel_low.jpg) | The rust keel block from below the bow: StartupMap before and after, daylight, and the render. |
| [r3ue_fix_silhouette_rails_pipes_ab.jpg](media/ue/r3ue_fix_silhouette_rails_pipes_ab.jpg) | Outlines up close (4-6 m): the hand rails and pipes before (dashed, ragged), now (clean) and with outlines off. |
| [r3ue_fix_silhouette_far_ab.jpg](media/ue/r3ue_fix_silhouette_far_ab.jpg) | Outlines at 50-70 m: the fans, pods and hull keep theirs. |
| [r3ue_fix_startupmap_lumen.jpg](media/ue/r3ue_fix_startupmap_lumen.jpg) | StartupMap with the game's default lighting (as tuned) and with Lumen GI on: Lumen makes the ship lighter. |
| [r3ue_fix_nanite0_l_airshiptest.jpg](media/ue/r3ue_fix_nanite0_l_airshiptest.jpg) | `r.Nanite 0`: the hull details stay in place and look the same at 5 m and 50 m. |
| [r3ue_fix_wreck_l_airshiptest.jpg](media/ue/r3ue_fix_wreck_l_airshiptest.jpg) | `Aura.Airship.Kill`: the details stay on the wreck, and the fans fall with their own details. |
| [r3ue_fix_hulldetail_df_ab_lumen.jpg](media/ue/r3ue_fix_hulldetail_df_ab_lumen.jpg) | The hull details with and without distance fields (Lumen on): no visible change. |

**From the first runs (palette and outlines before the fixes)**

| Sheet | What it shows |
|---|---|
| [r3ue_chase65_startupmap.jpg](media/ue/r3ue_chase65_startupmap.jpg), [r3ue_side70_startupmap.jpg](media/ue/r3ue_side70_startupmap.jpg) | The default chase view at 65 m and the side at 70 m, StartupMap. |
| [r3ue_fans_from_behind_startupmap.jpg](media/ue/r3ue_fans_from_behind_startupmap.jpg), [r3ue_fan_close_L_startupmap.jpg](media/ue/r3ue_fan_close_L_startupmap.jpg) | The open fan backs, the collar, cuffs and tip caps. |
| [r3ue_stairs_startupmap.jpg](media/ue/r3ue_stairs_startupmap.jpg), [r3ue_deck_eye_startupmap.jpg](media/ue/r3ue_deck_eye_startupmap.jpg) | The stairs and the deck at eye height. |
| [r3ue_stairs_top_scenecapture.jpg](media/ue/r3ue_stairs_top_scenecapture.jpg) | The player on the turret deck (a scene capture, no anti-aliasing). |
| [r3ue_q34_daylight_l_airshiptest.jpg](media/ue/r3ue_q34_daylight_l_airshiptest.jpg) | Three-quarter view in daylight. |
| [r3ue_rails_silhouette_ab.jpg](media/ue/r3ue_rails_silhouette_ab.jpg) | The first outline test on the hand rails (2.4 px, 1.4 px, off). |
| [r3ue_fly_chase56m_startupmap.jpg](media/ue/r3ue_fly_chase56m_startupmap.jpg), [76m](media/ue/r3ue_fly_chase76m_startupmap.jpg), [101m](media/ue/r3ue_fly_chase101m_startupmap.jpg), [130m](media/ue/r3ue_fly_chase130m_startupmap.jpg), [turn 62 m](media/ue/r3ue_fly_turn62m_startupmap.jpg), [ink zoom](media/ue/r3ue_fly_ink_zoom_startupmap.jpg) | Flying with the ship's own chase camera in StartupMap, 44-49 m/s. |
| [r3ue_fly_chase_l_airshiptest.jpg](media/ue/r3ue_fly_chase_l_airshiptest.jpg), [r3ue_fly_chase_fleet4_l_airshiptest.jpg](media/ue/r3ue_fly_chase_fleet4_l_airshiptest.jpg) | Flying in L_AirshipTest, alone and with 4 ships. |
| [r3ue_mp_gunner_cannon.jpg](media/ue/r3ue_mp_gunner_cannon.jpg), [r3ue_mp_gunner_turret.jpg](media/ue/r3ue_mp_gunner_turret.jpg) | Two players: the client fires a cannon and a turret (host and client windows side by side). |
| [r3ue_mp_look50m.jpg](media/ue/r3ue_mp_look50m.jpg), [r3ue_mp_look120m.jpg](media/ue/r3ue_mp_look120m.jpg), [r3ue_mp_lodcolor50m.jpg](media/ue/r3ue_mp_lodcolor50m.jpg), [r3ue_mp_lodcolor120m.jpg](media/ue/r3ue_mp_lodcolor120m.jpg) | Two players: the same ship on both windows, and the LOD each window uses. |
| [r3ue_mp_ride_turret_deck.jpg](media/ue/r3ue_mp_ride_turret_deck.jpg), [r3ue_mp_ride_main_deck.jpg](media/ue/r3ue_mp_ride_main_deck.jpg), [r3ue_mp_statunit.jpg](media/ue/r3ue_mp_statunit.jpg) | Two players: the client rides through a turn on both decks; `stat unit` on both windows. |

The thin yellow line in some L_AirshipTest grabs is the player controller's debug arrow, not part of the ship. The
approved renders to compare with are in `media/full/` (`full_sheet.jpg`, `*_toon_after.jpg`) and the baked previews in
`media/export/*_baked.jpg`.

## 4. Test results

All runs were PIE in the airship clone, following the lean rule: one solo run and one two-player run, with re-runs of
only the checks that failed. No threshold was changed. The runners and their expected results are in
`EDITOR_STAGE_R3.md` section 4.

### 4.1 Import and asset checks

| Script | What it does | Result (last run) |
|---|---|---|
| as_90 | ink textures, the material M_AirshipR3 (v3) and its 5 instances | PASS 30, FAIL 0, WARN 0 |
| as_91 | re-imports SK_Airship with 3 LODs and the new material slots | PASS 31, FAIL 0, WARN 1 (GeometryScript, expected) |
| as_91b | the hull-detail Nanite mesh and its HullDetail component on BP_AirshipPawn | PASS 26, FAIL 0 (import); PASS 10, FAIL 0 (distance fields off) |
| as_91c | the two turret meshes, recoloured | PASS 11, FAIL 0 |
| as_92 | the 16 stair boxes in PA_Airship | PASS 12, FAIL 0 (after the lip fix) |
| as_93 | read-only check of all of it, and that your own assets are untouched | **PASS 52, FAIL 0, WARN 0** |

as_93 also confirms that M_Airship, SM_Airship, T_Airship_ComicLines, T_Airship_ComicMask, M_AirshipDrivable,
M_AirshipProps, CR_Airship, ABP_Airship, A_Airship_TestSweep and IMC_Airship are unchanged.

Failures on the way, all fixed:

* as_90 crashed once on a cosmetic comment-box call that UE 5.8 Python does not have.
* as_91c brought both turrets in turned 90 degrees on its first two runs. They now take the import route round 2 used.
  Nothing was saved by the failing runs.
* as_93's first run in a fresh editor read 5 textures at 32 x 32, because they were still loading. It passed a minute
  later.

### 4.2 Solo (as_95, one standalone session in L_AirshipTest)

**Final: 38 PASS, 0 FAIL, 4 INFO** (the latest run of each check).

* **Everything from round 2 still works:** the cannons fire from the muzzles, the turrets mount, fire, heat, overheat
  and hit ship 2, and traces and test bullets hit the hull, a turret and the player. The helm and walking on the
  planks pass too, including jumps at 50 m/s. 29 checks PASS and 3 INFO. One check (T3.3) first failed because of the
  test sequence, not the ship, and passed on its re-run.
* **Stairs, parked and in flight (R3.1 to R3.7):** the player walks up and down with his own move input, on every
  frame, and never gets stuck. Jumping on a ramp works, and the hand rails and the turret deck's guard rails stop you.
  After the lip fix the largest step in one frame is the ramp's own: 14.6 cm parked and 12.7 / 14.1 cm in flight. The
  limit is 22.5 cm.
* **Fan backs (R3.8, R3.9):** lines from 30 m behind each fan hit its collision box exactly at its face, and test
  bullets from behind take 3 health each.
* **Flying frame time (R3.10):** recorded (section 5).

### 4.3 Two players (as_96, listen server, one session in L_AirshipTest)

**Final: 20 PASS, 1 FAIL (accepted), 3 INFO.**

* **Same ship on both machines:** both ships and their turrets use the same meshes, materials, LODs and bounds on host
  and client. Line traces against the client's copy hit the same collision boxes, 0.0 cm apart. Each window shows the
  LOD its own distance gives.
* **Stairs while the host flies:** the client walks up and down at 30-49 m/s. It walks on the ship's floor every frame
  and never falls.
* **Riding through turns:** the client stays on the turret deck and on the main deck through two 90 degree turns (up to
  56 m/s, 12.6 degrees of roll). The two copies of the client stay within 1.6 cm of each other.
* **Guns:** the client mans cannon L1 and fires one ball, and mans turret L and fires (11 shots on the server, 11
  tracers on the client).
* **Damage:** the host's gun hits the client's ship for 9 on both machines, with a crew share of 2.25. A test bullet
  into the hull side takes 3 on both.
* **The one FAIL, accepted (the lead's call):** walking down the first flight at 48 m/s, the server made one movement
  correction of 1.763 cm. UE's default limit is 1.73 cm. Nothing shows on screen, and the client's own track has no
  jump. Walking up and both turns had no correction.

This session ran before the fixes of 2026-11-29 (stairs lip, palette, outline mask, distance fields) and was not run
again. Its collision probe already read the top step at x 1050 and z 655.0 cm, which is the height of the fixed box.

### 4.4 Fixes after the first runs (the lead's calls L1 to L5)

* **L1, a lip at the top of the stairs: fixed.** The top step's collision box started 15 cm before the ramp reached
  deck height, so it stood 10.9 cm proud there and the player popped up about 10 cm in one frame. It now starts where
  the ramp meets the deck (x 1050 to 1065 cm), and the landing starts at x 660 cm (it had a 3.6 cm lip). The Blender
  generator writes the same numbers, so a re-export keeps the fix. as_92 and the stairs and fan-back re-run pass.
* **L2, the 1.763 cm correction: accepted, no change** (section 4.3).
* **L3, dashed outlines on thin parts: fixed, outlines stay on.** The material skips the outline on the steel hand
  rails and the copper and brass pipes, and on any part only a few pixels across.
* **L4, colours toward the renders: done.** Two measured rounds in StartupMap and one daylight check. 16 palette
  colours changed; the light hand rails were left as they were. The average colour error to the render targets fell
  from 16.1 to 3.8 in StartupMap and from 18.0 to 10.8 in daylight.
* **L5, performance: measured, one change.** Lumen numbers, the hull details' distance fields turned off, and the cause
  of the game-thread growth found (section 5).

## 5. Performance

GPU time per frame in ms, in the editor, L_AirshipTest, median of 10 s. "Round 2 ship" was measured before the import.

| View | Round 2 ship | Round 3 ship | Change | Round 3, Lumen GI on |
|---|---|---|---|---|
| Chase camera 65 m, 1 ship | 18.09 | 18.96 | +4.8 % | 20.50 |
| Chase camera 65 m, 4 ships | 18.72 | 19.99 | +6.8 % | 21.50 |
| On the deck, 1 ship | 15.57 | 17.32 | +11.2 % | 19.06, 18.66 with distance fields off |
| On the deck, 4 ships | 16.37 | 19.10 | +16.7 % | 20.86, 20.35 with distance fields off |
| Flying, the ship's chase camera, 1 ship | 18.09 (parked) | 18.61 | +2.9 % | not measured |
| Flying, 4 ships | 18.72 (parked) | 19.78 | +5.7 % | not measured |

* **The chase views stay under 10 %.** That is what you see most of the time.
* **On the deck it costs more: +11 % alone and +17 % with 4 ships.** Most of it is shadows: up close the new ship's
  triangles are drawn again into the shadow maps. ShadowDepths is 3.25 ms on deck with 4 ships; the hull details are
  only about 0.28 ms of that, and the skinned ship's 238k-triangle LOD0 is most of the rest. Options not taken yet: no far shadows from the hull details, a shadow LOD for the
  skinned ship, or fewer far cascades for the ship.
* **Part of the "after" is the editor itself.** The editor's UI drew about 0.2 ms more GPU time in every run after the
  import. Without it the chase views are +3.6 % / +5.7 % and the deck +9.8 % / +15.4 %.
* **Hull details with distance fields off (now the default):** saves 0.40 ms (deck, 1 ship) and 0.51 ms (deck, 4 ships)
  with Lumen GI on, and 0.10 ms without. Colours change by at most 5 of 255.
* **Game thread +1.7 to 2.1 ms:** most of it is the editor's own UI tick. It is the same with 1 or 4 ships and does not
  change when the ship is hidden, so it is not in a packaged game. The ship's own share is about 0.25 ms per ship
  (animation and physics updates). No cheap setting removes it.
* **Lumen:** your local DefaultEngine.ini turns Lumen on, but the game's settings code allows Lumen GI only at GI
  quality High. Your saved settings are at quality 1, so today you play without Lumen GI and the numbers without Lumen
  are yours. With GI High, Lumen adds 1.3 to 1.7 ms and the ship looks lighter (the colours were tuned for the default).
* **Memory:** about 80 MiB of ship textures, shared by all ships.
* **Two players in one editor process:** about 35 ms GPU for both windows together (a rough check only).

## 6. Knobs

### 6.1 Where they are

Every look value is a live parameter on one material instance:
`Content/Assets/MyShip/Drivable/Materials/MI_AirshipR3_Look`. Open it, change a value, and every ship changes at once,
also in PIE. Its four children (`MI_AirshipR3_Hull`, `_Moving`, `_HullDetail`, `_Props`) only pick the ink texture and a
few switches.

If the import scripts run again, `as_90` writes its own values back. To keep a change for good, also put it into
`Docs/Airship/scripts/ue/as_90_r3_textures_material.py`: `AS90_PALETTE_TUNED` (colours), `AS90_LOOK_DEFAULT` (look),
`AS90_SILHOUETTE`, `AS90_SIL_SKIP_SLOTS`, `AS90_SIL_THIN` and `AS90_SCALARS` (lines). as_93 then checks against them.

### 6.2 Look in the level's light (group Look)

| Parameter | Value | What it does |
|---|---|---|
| `LitMix` | 0.35 | How much of the colour takes the level's light (more = more shading, more of the level's blue). |
| `ShadeLift` | 0.95 | A floor of the palette colour that is the same in any light, so the shade stays yellow, not green. |
| `LiftSat` | 1.4 | Saturation of that floor. |
| `LiftLock` | 1 | Keeps the floor steady under the eye adaptation. |

`LitMix 1` with `ShadeLift 0` is the plain lit look of the first try (green and grey in StartupMap).

### 6.3 Outlines (group Silhouette and Ink)

| Parameter | Value | What it does |
|---|---|---|
| `HasSilhouette` (switch) | on | The outline round round parts. Off removes every such outline: this is the one switch. |
| `SilWidthPx` | 1.4 px | Outline width (2.4, the renders' width, dashed on the rails). |
| `SilSkipMask` | 896 | Palette slots with no outline: add 2 to the power of each slot number. 896 = 128 + 256 + 512 = slot 7 steel (hand rails), 8 copper and 9 brass (pipes). 0 gives every slot an outline again. |
| `SilThinStart`, `SilThinEnd` | 0.35, 0.6 | No outline on parts only a few pixels across (higher numbers keep more outline). |
| `SilFadeStart`, `SilFadeEnd` | 6000, 12000 cm | The outline fades out between these distances. |
| `InkPxNear`, `InkPxFar` | 2.2 px, 1.2 px | Plate line width up close and far, changing between `InkFarStart` 4000 and `InkFarEnd` 12000 cm. |
| `InkColor`, `InkOpacity` | #1C2230, 1 | Your comic ink colour. |
| `InkFadeStart`, `InkFadeEnd`, `InkOpacityFar` | 20000, 40000 cm, 1 | A far fade for the plate lines (1 = no fade). Lower `InkOpacityFar` if far ships ever look too dark. |
| `HasComic` (on `MI_AirshipR3_Hull`), `ComicAmount` | off, 0 | Your comic ink on the hull: off, as you asked. |

### 6.4 Palette colours (group Palette, `Pal_00_paint_yellow` to `Pal_23_spare_23`)

The values are linear RGB, as the colour picker shows them. "On screen" is the median colour of that slot in
StartupMap (sRGB), next to the target taken from the approved renders.

| Slot | Name | Value now (linear) | Export value | On screen | Target |
|---|---|---|---|---|---|
| 0 | paint_yellow | 0.5651, 0.3604, 0.1321 | 0.95, 0.68, 0.21 | (206,172,82) | (212,183,107) |
| 1 | paint_ochre | 0.83, 0.54, 0.15 (kept) | same | (209,172,92) | (200,165,92) |
| 2 | paint_orange | 0.5654, 0.285, 0.1611 | 0.85, 0.38, 0.12 | (200,138,77) | (202,141,83) |
| 3 | rust_red | 0.3266, 0.1734, 0.1457 | 0.5, 0.2, 0.12 | (161,101,85) | (159,105,83) |
| 4 | rust_dark | 0.2173, 0.1374, 0.1125 | 0.34, 0.14, 0.09 | (133,90,73) | (134,89,72) |
| 5 | dark_metal | 0.1815, 0.1763, 0.1783 | 0.17, 0.16, 0.16 | (86,85,90) | (86,85,89) |
| 6 | machinery | 0.2004, 0.2097, 0.2248 | 0.28, 0.29, 0.31 | (105,111,122) | (108,111,121) |
| 7 | steel (hand rails, tip caps) | 0.5, 0.52, 0.55 (kept: light, your choice) | same | (174,171,172) | (188,191,196) |
| 8 | copper | 0.429, 0.2629, 0.1962 | 0.7, 0.36, 0.17 | (182,138,108) | (185,137,97) |
| 9 | brass | 0.6838, 0.4944, 0.2215 | 0.76, 0.58, 0.24 | (200,179,109) | (192,170,114) |
| 10 | bolt | 0.33, 0.3, 0.27 (kept) | same | - | - |
| 11 | wood | 0.2962, 0.2186, 0.16 | 0.45, 0.3, 0.18 | (155,127,94) | (152,127,100) |
| 12 | hull_paint | 0.5416, 0.3521, 0.1539 | 0.9, 0.6, 0.17 | (201,165,80) | (207,173,97) |
| 13 | deck | 0.3629, 0.2989, 0.2275 | 0.52, 0.46, 0.38 | (188,177,160) | (191,181,166) |
| 14 | recess | 0.2087, 0.193, 0.1898 | 0.2, 0.17, 0.16 | (92,87,89) | (93,87,89) |
| 15 | glass | 0.85, 0.85, 0.7 (kept) | same | - | - |
| 16 | keel_block | = rust_red | 0.5, 0.2, 0.12 | (171,111,94) | (159,105,83) |
| 17, 18, 19 | prop_wood, prop_metal, prop_gun (cannons, helm, turrets) | = wood, dark_metal, machinery | as those | not measured alone | - |
| 20-23 | spare | magenta (unused: shows up if a face ever points at it) | same | - | - |

### 6.5 Other knobs

* **Hull-detail distance fields:** `BP_AirshipPawn`, component `HullDetail`, Affect Distance Field Lighting: off. The
  script knob is `AS91B_AFFECT_DF` in `as_91b_r3_hull_detail.py`.
* **LOD distances:** SK_Airship LOD1 at screen size 1.93 (30 m) and LOD2 at 0.72 (80 m). The hull details use Nanite.
* **Back to the paper props:** `AS91_KEEP_PROPS_MATERIAL` / `AS91C_KEEP_PROPS_MATERIAL`, or set SK_Airship slot 1 to
  `M_AirshipProps` by hand.
* The full knob list is in `EDITOR_STAGE_R3.md` section 3.

## 7. Not tested

* **Shimmer and LOD pops in motion.** Every capture is a still: a window grab takes 7-8 s. The stills at 56-130 m show
  clean lines and no navy wash, but whether lines crawl from frame to frame, or LODs pop at 30 m and 80 m, needs a live
  look. The best test: two ships passing at 80-120 m.
* **Far ships at 200-300 m.** The flight reached 130 m.
* **Two players after the 2026-11-29 fixes.** The listen-server session ran before them and was not repeated.
* **Two players with 100 ms lag, a late join, and the client firing at the host's ship.**
* **The look with Lumen GI on** (settings GI High): measured, not tuned.
* **A packaged build.** All numbers are from the editor.
* **An in-game side-by-side with the Burrower.**
* **The `pilot_45` view** and a props A/B (not needed after your yes).

## 8. Open items

1. **Frame time on deck with 4 ships is +17 % (over the 10 % line).** The chase views are under it. Shadows are the
   lever (section 5).
2. **Large files.** About 188 MB of new Unreal assets, of which SK_Airship.uasset alone is 160 MB (round 2: 26 MB).
   Every later re-save of SK_Airship adds another 160 MB to Git LFS. Check the repo's LFS quota before the push.
3. **Colours still a little off.** In StartupMap: paint_yellow (a bit too saturated), brass, copper and hull_paint. In
   daylight the rust leans a touch pink, the dark metal is lighter and the ochre (not tuned) is very saturated.
4. **Lumen look.** If you play with GI High, the colours can be re-tuned for it with the same tools (two rounds).
5. **A faint broken ink line** along the rust stair stringers up close. It comes from the ink texture, not the outline.
6. **R3L.6 stays a FAIL in `r3_pie_mp.json`,** accepted (section 4.3).
7. **`Docs/Airship/HOW_TO_FLY.md`** now says the forward deck has stairs (fixed after this report was written).
8. **Scratch tools are outside the repo:** the view configs, the frame-time summary (`csvsum.py`) and the palette
   decoder (`idsplit.py`) are in `_AirshipWork_logs/scratch/`. Copy them in if they should be kept.
9. **Small stale comments:** fixed after this report was written (`as_95`'s hit-bone note, `as_90`'s palette error
   figure, now 16.1 to 3.8, and its tuned look values).
10. **Script hygiene:** as_90 and as_93 check texture sizes right after an editor start, when textures still read
    32 x 32: a re-run a minute later passes. Only as_90 and as_91b clear their knobs after a run; as_91, as_91c, as_92,
    as_95 and as_96 were not checked for the same stale-knob pattern.

## 9. Questions for you

1. **Outlines:** the outline round round parts is on. The light steel hand rails and the copper and brass pipes have
   none now, because on those thin parts it came out dashed or ragged. The fans, pods and hull keep theirs
   (`media/ue/r3ue_fix_silhouette_rails_pipes_ab.jpg`, `r3ue_fix_silhouette_far_ab.jpg`). Is that fine, or would you
   rather have outlines off everywhere?
2. **Lumen:** your settings keep Lumen lighting off at the default GI quality. It turns on only at High. So the ship's
   colours were tuned with Lumen off, which is what you see now. With GI on High the ship looks lighter and paler
   (`media/ue/r3ue_fix_startupmap_lumen.jpg`). Which setting do you play with?

## 10. Files

**Content (all in `Content/Assets/MyShip/Drivable/`):**

* Changed: `SK_Airship` (3 LODs, the new material slots), `PA_Airship` (16 stair boxes on the Hull body),
  `BP_AirshipPawn` (the new `HullDetail` component), `Turret/SM_AirshipTurret_Base` and `_Gun` (recoloured).
* New: `SM_AirshipR3_HullDetail`; `Materials/M_AirshipR3`, `MI_AirshipR3_Look`, `MI_AirshipR3_Hull`,
  `MI_AirshipR3_Moving`, `MI_AirshipR3_HullDetail`, `MI_AirshipR3_Props`; `Textures/T_AirshipR3_HullInk`,
  `T_AirshipR3_DetailInk_H`, `T_AirshipR3_DetailInk_M`, `T_AirshipR3_PropsInk`, `T_AirshipR3_HullComicMask`.
* Not changed: your `M_Airship`, `SM_Airship` and comic textures, `M_AirshipDrivable`, `M_AirshipProps`, `CR_Airship`,
  `ABP_Airship`, `SKEL_Airship`, `BP_AirshipTurret`, `IMC_Airship`, and every map.

**Scripts:** `Docs/Airship/scripts/ue/as_90` to `as_96` and `as_9x_r3lib.py`; the runners
`Docs/Airship/scripts/harness/run_r3_pie_solo.sh`, `run_as95_insession.sh`, `run_r3_pie_mp.sh`; the stairs generator
`SourceArt/Airship/scripts/detail_z7_stairs.py` and `detail_assemble.py` (the lip fix).

**Source art (in commit 79701e4):** the FBX files in `SourceArt/Airship/r3/` and the ink textures in
`SourceArt/Airship/textures/r3/`.

**Docs:** this page, `EDITOR_STAGE_R3.md`, `EXPORT_R3.md`, `ZONE_7.md`, `FULL.md`, `stairs_collision.json`, the three
result files, `PR_R3_BODY.md`, and the captures in `media/ue/`.
